#!/usr/bin/env bash
# Suite budget guard — the repo's DEFAULT pytest lane must stay inside its budget.
#
# Policy (root agents.md): every subproject's default lane is hermetic and cheap, so a full local check stays a
# reflex.  The budget is **G instructions retired** by the lane's pytest process (macOS ``proc_pid_rusage``, the
# same counter ``scripts/test-all.sh``'s ``TEST_ALL_CPU=1`` prints): this Mac is shared with other sessions, so
# wall time inflates 2-5x and even CPU seconds inflate 1.5-2.5x under load (measured 2026-10-05 at 8 CPUs with load
# 12-40), while the work a lane does is a fixed instruction count.  CPU seconds (user + sys) and wall are printed
# with every verdict; the wall is also bounded by a hard timeout, so a hung lane fails either way.  Where the
# platform cannot count instructions (not macOS) the verdict falls back to the CPU-seconds budget.
#
# Wired as the `suite-under-5s` pre-commit hook; runs whenever Python files or pyproject.toml change.  Bypass
# intentionally when a change genuinely needs the full lane: SKIP=suite-under-5s git commit
#
# Verdicts:
#   exit 0 — lane green and inside its budget
#   exit 1 — lane red, hung, or over budget
# One retry when a sample is over budget (the cheaper sample wins), so a lane must be slow twice to fail a commit.
#
# Env:
#   SUITE_BUDGET_G   budget in G instructions (default 5).  Each repo's `entry:` line carries its own, sized from a
#                    measured sweep of that lane with ~8% headroom (backoffice 122 G, docsparse 36 G, contentzero 31 G,
#                    …); the 5 G floor keeps a tiny lane from ratcheting on its own noise.
#   SUITE_BUDGET_S   budget in CPU seconds, used only where instructions cannot be counted (default 5)
#   SUITE_TIMEOUT_S  hard per-run wall timeout (default 60, kill-after 5) — a hung lane, not a budget problem
#
# Usage: check-suite-under-5s.sh [suite-subdir]
# (Only submodules/infra passes one: its lane lives in gcpcloud/.)
set -uo pipefail
export LC_ALL=C

if [ -z "${EPOCHREALTIME:-}" ]; then
  echo "✗ suite-under-5s: needs bash 5+ (Homebrew bash first on PATH — see .setup/brew/Brewfile)"
  exit 1
fi

BUDGET_G="${SUITE_BUDGET_G:-5}"
BUDGET_S="${SUITE_BUDGET_S:-5}"
TIMEOUT_S="${SUITE_TIMEOUT_S:-60}"
REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
SUITE_DIR="$REPO_ROOT${1:+/$1}"
NAME="$(basename "$REPO_ROOT")"

# Locate the lane's python. Candidates = every `.venv/bin/python` walking up from the suite
# dir; the TOPMOST candidate that can import pytest wins — inside this workspace that is the
# root .venv (carrying every member editable), so a stale repo-local .venv leftover (no deps,
# or no pytest) can never shadow it. For a standalone checkout the local venv is the only
# candidate. Last resorts: nearest candidate, then PATH python3. The probe cost sits outside
# the measured run, so it cannot eat into the budget.
CANDIDATES=()
d="$SUITE_DIR"
while [ "$d" != "/" ]; do
  [ -x "$d/.venv/bin/python" ] && CANDIDATES+=("$d/.venv/bin/python")
  d="$(dirname "$d")"
done
PY=""
for ((i = ${#CANDIDATES[@]} - 1; i >= 0; i--)); do
  if "${CANDIDATES[$i]}" -c "import pytest" >/dev/null 2>&1; then
    PY="${CANDIDATES[$i]}"
    break
  fi
done
[ -n "$PY" ] || PY="${CANDIDATES[0]:-}"
[ -n "$PY" ] || PY="$(command -v python3 || true)"
if [ -z "$PY" ]; then
  echo "✗ suite-under-5s: no python interpreter found"
  exit 1
fi

# The lane runs pytest IN this interpreter (as `scripts/libs/zygote.py` does for the fleet) so it can report its own
# retired instructions; a separate process could only report its children's CPU, never their instructions.  It
# writes "cpu inst" to the measure file and exits with pytest's status.
MEASURE='
import ctypes, os, resource, sys, time

import pytest

started = time.time()
try:
    code = int(pytest.main(["-q"]))
except SystemExit as exc:  # pytest.exit() / --exitfirst paths
    code = int(getattr(exc, "code", 1) or 0)
usage = resource.getrusage(resource.RUSAGE_SELF)
cpu = usage.ru_utime + usage.ru_stime
inst = 0
try:
    info = (ctypes.c_uint64 * 40)()
    if ctypes.CDLL("libproc.dylib").proc_pid_rusage(os.getpid(), 4, ctypes.byref(info)) == 0:
        inst = int(info[31])  # 16-byte uuid (2 words), then u64 fields: ri_instructions is the 30th
except Exception:
    inst = 0
with open(os.environ["SUITE_MEASURE"], "w") as fh:
    fh.write(f"{cpu:.2f} {inst / 1e9:.3f} {time.time() - started:.2f}\n")
raise SystemExit(code)
'

OUT="$(mktemp "${TMPDIR:-/tmp}/suite-budget.XXXXXX")"
MEASURED="$(mktemp "${TMPDIR:-/tmp}/suite-measure.XXXXXX")"
trap 'rm -f "$OUT" "$MEASURED"' EXIT

RUN_RC=0
RUN_CPU=""
RUN_G=""
RUN_WALL=0
run_once() {
  local t0 t1
  : >"$MEASURED"
  t0=$EPOCHREALTIME
  (cd "$SUITE_DIR" && SUITE_MEASURE="$MEASURED" timeout -k 5 "$TIMEOUT_S" "$PY" -c "$MEASURE") >"$OUT" 2>&1
  RUN_RC=$?
  t1=$EPOCHREALTIME
  RUN_WALL="$(awk -v a="$t0" -v b="$t1" 'BEGIN { printf "%.2f", b - a }')"
  read -r RUN_CPU RUN_G _ <"$MEASURED" 2>/dev/null || true
  # A failed capture must never read as "fast": the never-cheaper wall time is the conservative stand-in, and with
  # no instruction count the verdict falls back to the CPU-seconds budget.
  [ -n "$RUN_CPU" ] || RUN_CPU="$RUN_WALL"
  [ -n "$RUN_G" ] || RUN_G=0
}

# How the lane is judged: instructions where the platform counts them (load-independent), CPU seconds otherwise.
COUNTS_INST="$("$PY" -c 'import ctypes, os; info = (ctypes.c_uint64 * 40)(); print(1 if ctypes.CDLL("libproc.dylib").proc_pid_rusage(os.getpid(), 4, ctypes.byref(info)) == 0 else 0)' 2>/dev/null || echo 0)"
UNITS="G instructions"
BUDGET="$BUDGET_G"
[ "$COUNTS_INST" = "1" ] || { UNITS="CPU seconds"; BUDGET="$BUDGET_S"; }

over_budget() { awk -v t="$1" -v b="$2" 'BEGIN { exit !(t >= b) }'; }

# A sample whose instruction count failed to land is judged by its CPU seconds, never as "zero".
measured_value() {
  if [ "$COUNTS_INST" = "1" ] && [ "$(awk -v g="$RUN_G" 'BEGIN { print (g > 0) ? 1 : 0 }')" = "1" ]; then
    printf '%s' "$RUN_G"
  else
    printf '%s' "$RUN_CPU"
  fi
}

fail() { # fail <what>
  echo "✗ $NAME default lane $1 (${RUN_CPU}s cpu, ${RUN_G}G, ${RUN_WALL}s wall, budget ${BUDGET} ${UNITS})"
  if [ "$RUN_RC" -eq 124 ] || [ "$RUN_RC" -eq 137 ]; then
    echo "  timed out after ${TIMEOUT_S}s wall — hung lane, not a budget problem (SUITE_TIMEOUT_S raises it)"
  fi
  echo "  last lines:"
  tail -n 12 "$OUT" | sed 's/^/    /'
  exit 1
}

# Warm-up, OUTSIDE the measured run: a cold bytecode cache measures the COMPILER, not the lane. Every module the
# lane imports is compiled on first use, and that cost lands in the sample: the shugo lane (12.5 G warm) measured
# 77.8 G and 15.7 G in the same afternoon, on a run right after a commit, a `uv sync` or a touched conftest —
# failing a hook whose whole point is a load-independent number. A collection pass imports everything the tests
# will import, and one unjudged sample pays whatever cache miss is left (a red lane still fails at once).
(cd "$SUITE_DIR" && timeout -k 5 "$TIMEOUT_S" "$PY" -m pytest -q --collect-only >/dev/null 2>&1) || true
run_once
[ "$RUN_RC" -eq 0 ] || fail "failed"

run_once
[ "$RUN_RC" -eq 0 ] || fail "failed"

best="$(measured_value)"
if over_budget "$best" "$BUDGET"; then
  first_line="$(measured_value) (${RUN_CPU}s cpu, ${RUN_G}G, ${RUN_WALL}s wall)"
  run_once
  [ "$RUN_RC" -eq 0 ] || fail "failed on retry"
  best="$(printf '%s\n%s\n' "$best" "$(measured_value)" | sort -g | head -1)"
  if over_budget "$best" "$BUDGET"; then
    echo "✗ $NAME default lane is over budget: ${first_line}, then ${RUN_CPU}s cpu, ${RUN_G}G, ${RUN_WALL}s wall (best ${best}, budget ${BUDGET} ${UNITS})"
    echo "  keep the default lane hermetic and cheap (see agents.md) — or bypass once:"
    echo "  SKIP=suite-under-5s git commit"
    tail -n 6 "$OUT" | sed 's/^/    /'
    exit 1
  fi
  echo "✓ $NAME default lane ${best} ${UNITS} < ${BUDGET} budget (${RUN_CPU}s cpu, ${RUN_G}G, ${RUN_WALL}s wall; retried under load)"
else
  echo "✓ $NAME default lane ${best} ${UNITS} < ${BUDGET} budget (${RUN_CPU}s cpu, ${RUN_G}G, ${RUN_WALL}s wall)"
fi
