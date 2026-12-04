"""The layer boundaries, enforced instead of merely intended.

The package is layered, and each layer may only see the ones below it::

    language/     the format: lexer → parser → model → writer
    prose/        the CommonMark-subset engine (moved from docsparse, plan §43 MD-P2)
    vocabulary/   declared vocabulary: concepts + catalog, resources
    plugins/      the extension SPI (base, registry) and the minimal core pack
    plugins/std/  the standard plugins (theme, data, html, md, reveal, charts…)
    cli/ tools/   applications — nothing below them may import them

A pack whose dependency is another package (docsparse's pdf/docx/xlsx targets) is a
plugin like any other and arrives through the entry-point group, so no layer here
knows it exists.

A module's imports are read from its AST, so the check is on what the code
*says*, not on what happens to be loaded at runtime.  If a boundary has to
move, it moves here first — which is the point.
"""

from __future__ import annotations

import ast
import functools
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parent.parent / "src" / "bdutils_mdtyparse"

#: Root modules that are not part of any layer: the façade and the platform
#: (``validate`` and ``lint`` are the checks; they sit here beside the
#: exceptions/protocol/config platform and may import any lower layer).
ROOT_MODULES = {
    "__init__",
    "validate",
    "lint",
    "exceptions",
    "protocol",
    "config",
    "logging_config",
    "codes",
    "document_checks",
    "includes",
    "kinds",
    "preview",
    "report",
    "structure",
}

#: layer → the layers it may import (a module in ``X`` may always import ``X``).
#: ``root`` is the façade and the platform (``exceptions``, ``protocol``,
#: ``config``, ``validate``) — every layer may use it, and it may use any of
#: them; the one rule that still binds everything is the leaf rule below.
ALLOWED: dict[str, frozenset[str]] = {
    "language": frozenset({"language", "root"}),
    "prose": frozenset({"language", "prose", "root"}),
    "vocabulary": frozenset({"language", "prose", "vocabulary", "root"}),
    "plugins": frozenset({"language", "prose", "vocabulary", "plugins", "root"}),
    "plugins.std": frozenset({"language", "prose", "vocabulary", "plugins", "root"}),
    "cli": frozenset({"language", "prose", "vocabulary", "plugins", "cli", "tools", "root"}),
    "tools": frozenset({"language", "prose", "vocabulary", "plugins", "cli", "tools", "root"}),
    "root": frozenset({"language", "prose", "vocabulary", "plugins", "root"}),
}

#: Applications are leaves: nothing in the library may import them.
LEAF_LAYERS = frozenset({"cli", "tools"})


def _layer_of(path: Path) -> str:
    """The layer a module belongs to, from its path."""
    parts = path.relative_to(PACKAGE).parts
    if len(parts) == 1:
        if path.suffix == ".py":
            if path.stem not in ROOT_MODULES:
                raise AssertionError(f"top-level module {path.stem!r} is not declared in ROOT_MODULES")
            return "root"
        return parts[0]
    if parts[0] == "plugins":
        return "plugins.std" if len(parts) > 2 and parts[1] == "std" else "plugins"
    return parts[0]


#: Layers that are packages of their own; any other first segment is a root module.
_PACKAGE_LAYERS = frozenset({"language", "prose", "vocabulary", "cli", "tools"})

#: The deliberate lateral or lazy links (ARCHITECTURE.md *Layering*) — the only imports allowed to
#: break the direction, each with the reason it exists. Anything else that appears is a violation.
DELIBERATE_LINKS: dict[tuple[str, str], str] = {
    ("plugins/registry.py", "plugins.std"): "default_registry() decides to load the standard set",
    (
        "preview.py",
        "plugins.std",
    ): "the preview contract composes the standard renderers (one node, one element)",
}


def _layer_of_parts(parts: tuple[str, ...]) -> str:
    """The layer a package-relative dotted path (``("plugins", "std", "web")``) belongs to."""
    if not parts:
        return "root"
    if parts[0] in _PACKAGE_LAYERS:
        return parts[0]
    if parts[0] == "plugins":
        return "plugins.std" if len(parts) > 1 and parts[1] == "std" else "plugins"
    return "root"


def _targets(module: Path, node: ast.ImportFrom) -> list[str]:
    """The layers an import statement reaches — by the module it names, not only by the dots."""
    if node.level == 0:
        # An absolute import of this package counts the same as the relative form.
        if node.module is None or not node.module.startswith("bdutils_mdtyparse"):
            return []
        base: tuple[str, ...] = ()
        named = node.module.split(".")[1:]
    else:
        base_dir = module.parent
        for _ in range(node.level - 1):
            base_dir = base_dir.parent
        base = base_dir.relative_to(PACKAGE).parts
        named = node.module.split(".") if node.module else []
    if named:
        return [_layer_of_parts((*base, *named))]
    # ``from .. import language, protocol`` — every imported name is a module of its own.
    return [_layer_of_parts((*base, alias.name)) for alias in node.names]


def _modules() -> list[Path]:
    return sorted(path for path in PACKAGE.rglob("*.py") if "__pycache__" not in path.parts)


@functools.cache
def _import_nodes(path: Path) -> tuple[ast.ImportFrom, ...]:
    """The relative-import statements of one module, parsed once for the whole file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[ast.ImportFrom] = []
    pending: list[ast.AST] = [tree]
    while pending:
        # An import is a statement: descend only through statements and the blocks that hold them
        # (never into an expression, which cannot contain one) — a fifth of the nodes `ast.walk` visits.
        for child in ast.iter_child_nodes(pending.pop()):
            if isinstance(child, ast.ImportFrom):
                found.append(child)
            elif isinstance(child, (ast.stmt, ast.excepthandler, ast.match_case)):
                pending.append(child)
    return tuple(sorted(found, key=lambda node: (node.lineno, node.col_offset)))


@pytest.fixture(scope="module", autouse=True)
def _parsed_package() -> None:
    """Parse the package once, in setup, so no single test carries the whole cost."""
    for path in _modules():
        _import_nodes(path)


def test_every_module_declares_its_layer():
    layers = {_layer_of(path) for path in _modules()}
    assert layers <= set(ALLOWED), f"unknown layers: {sorted(layers - set(ALLOWED))}"


def test_no_module_imports_across_a_forbidden_boundary():
    """Each layer may only reach *down*: language ← vocabulary ← plugins ← std."""
    violations: list[str] = []
    for path in _modules():
        layer = _layer_of(path)
        allowed = ALLOWED[layer]
        relative = path.relative_to(PACKAGE).as_posix()
        for node in _import_nodes(path):
            for target in _targets(path, node):
                if target == layer or target in allowed or (relative, target) in DELIBERATE_LINKS:
                    continue
                violations.append(f"{relative} ({layer}) imports {target}: line {node.lineno}")
    assert violations == []


def test_the_deliberate_links_are_all_still_in_use():
    """An allowlist entry that no import needs any more is a stale hole in the rule."""
    used: set[tuple[str, str]] = set()
    for path in _modules():
        relative = path.relative_to(PACKAGE).as_posix()
        for node in _import_nodes(path):
            for target in _targets(path, node):
                if (relative, target) in DELIBERATE_LINKS:
                    used.add((relative, target))
    assert used == set(DELIBERATE_LINKS)


def test_the_boundary_check_can_fail():
    """The rule is only worth having if a real violation trips it (it once could not)."""
    sample = PACKAGE / "language" / "parser.py"
    for source, expected in (
        ("from ..plugins import default_registry", "plugins"),
        ("from ..plugins.std import web", "plugins.std"),
        ("from .. import vocabulary", "vocabulary"),
        ("from ..validate import validate", "root"),
        ("from .models import Document", "language"),
        ("from bdutils_mdtyparse.cli.app import app", "cli"),
    ):
        node = ast.parse(source).body[0]
        assert isinstance(node, ast.ImportFrom)
        assert _targets(sample, node) == [expected], source
    assert "plugins" not in ALLOWED["language"]


def test_applications_are_leaves():
    """``cli`` and ``tools`` may import anything; nothing may import them."""
    violations: list[str] = []
    for path in _modules():
        if _layer_of(path) in LEAF_LAYERS:
            continue
        for node in _import_nodes(path):
            if set(_targets(path, node)) & LEAF_LAYERS:
                violations.append(f"{path.relative_to(PACKAGE)} imports an application: line {node.lineno}")
    assert violations == []


def test_the_core_pack_is_one_small_module():
    """Core is the protocol minimum and must stay that way.

    The size ceiling is deliberately generous — it is not a style rule, it is
    a tripwire: the moment a converter, a theme or a block moves in here, the
    module roughly doubles and this fails before the boundary rots.
    """
    core = PACKAGE / "plugins" / "core.py"
    lines = [line for line in core.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) < 80, f"plugins/core.py has grown to {len(lines)} non-blank lines"
