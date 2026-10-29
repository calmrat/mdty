#!/usr/bin/env python3
"""Auto-bump a package's trailing ``-N`` revision.

Shared pre-commit helper (not inline). Usage:

    bump_version.py [repo-dir]        # defaults to cwd

Rules (as decided):
  * The package version is STATIC in the repo's manifest — ``[project] version``
    in ``pyproject.toml`` (Python) or ``version`` in ``package.json`` (npm).
  * Only bump when the repo actually has changes: any staged/working-tree diff
    on tracked files OTHER than the version manifest itself. If nothing else
    changed, we do nothing (no phantom bumps on no-op commits).
  * Bump semantics: ``X.Y.Z-N`` -> ``X.Y.Z-(N+1)``. A manifest with no trailing
    revision (e.g. ``0.1.0``) becomes ``0.1.0-1``.
  * After bumping we ``git add`` the manifest so the new version rides along on
    the commit the hook is running for.

Exit 0 always (pre-commit hooks must not fail the commit on a version bump);
we print what we did (or "unchanged") for visibility.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

_VERSION_RE = re.compile(r"^(?P<base>\d+\.\d+\.\d+)(?:-(?P<rev>\d+))?$")


def run(cmd: list[str], cwd: Path) -> str:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True).stdout.strip()


def repo_changed_other_than(cwd: Path, manifest: Path) -> bool:
    """True when tracked files other than the manifest differ from HEAD."""
    diff = (
        run(["git", "diff", "--name-only", "HEAD"], cwd)
        + "\n"
        + run(["git", "diff", "--cached", "--name-only"], cwd)
    )
    rel = str(manifest.relative_to(cwd))
    return any(line and line != rel for line in diff.splitlines())


def next_version(current: str) -> str | None:
    m = _VERSION_RE.match(current.strip())
    if not m:
        # Not our X.Y.Z[-N] shape — leave it alone.
        return None
    base = m.group("base")
    rev = int(m.group("rev") or "0") + 1
    return f"{base}-{rev}"


def bump_manifest(manifest: Path, next_ver: str) -> None:
    if manifest.name == "package.json":
        data = json.loads(manifest.read_text())
        data["version"] = next_ver
        manifest.write_text(json.dumps(data, indent=2) + "\n")
    else:  # pyproject.toml — static [project] version =
        text = manifest.read_text()
        text, n = re.subn(
            r'^version\s*=\s*"[^"]*"',
            f'version = "{next_ver}"',
            text,
            count=1,
            flags=re.MULTILINE,
        )
        if n != 1:
            print(f"!! {manifest}: could not locate static [project] version")
            return
        manifest.write_text(text)


def main() -> int:
    cwd = (Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()).resolve()
    manifest: Path | None = None
    for candidate in ("pyproject.toml", "package.json"):
        p = cwd / candidate
        if p.exists():
            manifest = p
            break
    if manifest is None:
        print(f"!! {cwd}: no pyproject.toml / package.json")
        return 0

    current = ""
    if manifest.name == "package.json":
        current = json.loads(manifest.read_text()).get("version", "")
    else:
        m = re.search(r'^version\s*=\s*"([^"]*)"', manifest.read_text(), re.MULTILINE)
        current = m.group(1) if m else ""

    if not repo_changed_other_than(cwd, manifest):
        print(f":: {cwd.name}: unchanged (no source changes) — skip bump")
        return 0

    next_ver = next_version(current)
    if next_ver is None:
        print(f"!! {manifest.name}: version '{current}' not in X.Y.Z[-N] shape")
        return 0

    bump_manifest(manifest, next_ver)
    run(["git", "add", str(manifest.relative_to(cwd))], cwd)
    print(f":: {cwd.name}: {current or '(none)'} -> {next_ver} (bumped + staged)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
