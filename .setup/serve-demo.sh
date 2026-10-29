#!/usr/bin/env bash
# =============================================================================
# mdtyparse demo server — browse examples/_demo/ in a browser.
#
# Why a server is needed: the html mirror links between pages *relatively* and
# the panes let htmx fetch fragments, and a `file://` page treats every file as
# its own origin (htmx logs "unsafe attempt to load URL file://…" and the fetch
# cannot happen).  Over HTTP the export behaves the way it was built to.
#
# Self-contained: bash + python3 stdlib only, no dependencies, idempotent.
#
#   .setup/serve-demo.sh                # build the export if missing, serve :8798
#   .setup/serve-demo.sh --rebuild      # re-run .setup/scripts/rebuild.py first
#   .setup/serve-demo.sh --port 9000
#   .setup/serve-demo.sh --open         # open the index in the default browser
#
# It serves the whole examples/_demo/ tree, so the html index, the Markdown
# indexes and every exported target stay reachable by URL.
# =============================================================================
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
DEMO="$ROOT/examples/_demo"
PORT="${PORT:-8798}"
REBUILD=0
OPEN=0

usage() {
    cat <<'USAGE'
mdtyparse demo server — browse examples/_demo/ over HTTP.

  .setup/serve-demo.sh [--port N] [--rebuild] [--open]

  --port N    port to bind on 127.0.0.1 (default 8798, or $PORT)
  --rebuild   re-run .setup/scripts/rebuild.py before serving
  --open      open the index in the default browser
USAGE
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --port)
            PORT="${2:-}"
            shift 2
            ;;
        --rebuild)
            REBUILD=1
            shift
            ;;
        --open)
            OPEN=1
            shift
            ;;
        -h | --help)
            usage
            exit 0
            ;;
        *)
            echo "serve-demo: unknown argument '$1' (try --help)" >&2
            exit 2
            ;;
    esac
done

if [[ ! "$PORT" =~ ^[0-9]+$ ]] || ((PORT < 1 || PORT > 65535)); then
    echo "serve-demo: --port must be a number in 1-65535, got '$PORT'" >&2
    exit 2
fi

# The workspace venv has the package installed; plain python3 can serve too.
PY="$ROOT/../../../../.venv/bin/python"
[[ -x "$PY" ]] || PY="$(command -v python3 || true)"
if [[ -z "$PY" ]]; then
    echo "serve-demo: no python found (looked for the workspace .venv and python3)" >&2
    exit 1
fi

if ((REBUILD)) || [[ ! -f "$DEMO/html/index.html" ]]; then
    echo "serve-demo: building the demo export (.setup/scripts/rebuild.py)"
    if ! "$PY" "$ROOT/.setup/scripts/rebuild.py" --out "$DEMO"; then
        echo "serve-demo: rebuild failed — run 'uv sync' at the repo root, or build with" >&2
        echo "            'python .setup/scripts/rebuild.py' once the workspace venv exists." >&2
        exit 1
    fi
fi

URL="http://127.0.0.1:${PORT}/html/index.html"
echo "serve-demo: $URL"
echo "serve-demo: serving $DEMO  (Ctrl-C to stop)"
if ((OPEN)); then
    (
        sleep 1
        if command -v open >/dev/null 2>&1; then open "$URL"; else xdg-open "$URL" 2>/dev/null || true; fi
    ) &
fi
exec "$PY" -m http.server "$PORT" --bind 127.0.0.1 --directory "$DEMO"
