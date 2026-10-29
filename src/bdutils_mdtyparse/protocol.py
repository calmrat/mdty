"""Protocol identity and plugin support ranges (§10.4).

The **protocol** is the spec this library is the reference implementation of;
it is versioned independently of the package.  ``SPEC.md`` is v1.1.0 (the
document layer: ordered sections, preserved prose, ids, includes, the reserved
``mdty.*`` datasets — additive over 1.0, which every 1.0 file still satisfies), so
:data:`PROTOCOL_VERSION` is ``1.1.0`` while the installed distribution
reports its own version.

Every plugin — every concept pack, syntax, block, converter or connector —
MUST declare the protocol versions it works with: a **minimum** (``>=``) and,
when it cannot float, an exact **pin**::

    PluginInfo("acme.bridge", "Acme bridge", support=Support("1.1", pinned="1.1.0"))

A plugin whose range does not cover this build's :data:`PROTOCOL_VERSION` is
refused by the registry.  Third-party entry points are skipped with a logged
reason instead of taking the CLI down (see
:meth:`bdutils_mdtyparse.plugins.registry.PluginRegistry.load_entry_points`).

Versions are the protocol's own vocabulary: strict dotted numbers (``1.0``,
``1.0.0``, ``1.1``, ``2.0``), compared component-wise with missing components
read as zero — so ``1.0`` and ``1.0.0`` are the *same* protocol version, just
as they are aliases in the file format (§5.1).
"""

from dataclasses import dataclass

#: The protocol version this build implements.  ``SPEC.md`` is v1.1.0.
PROTOCOL_VERSION = "1.1.0"

#: Components a version is padded to before comparison (``1.0`` == ``1.0.0``).
_COMPONENTS = 3


def version_key(version: str) -> tuple[int, ...]:
    """Parse a protocol version into a comparable key.

    Raises :class:`ValueError` for anything that is not dotted numbers.
    """
    text = version.strip()
    if not text:
        raise ValueError("empty protocol version")
    parts = text.split(".")
    if any(not part.isdigit() for part in parts):
        raise ValueError(f"invalid protocol version {version!r} (expected dotted numbers like '1.0.0')")
    key = tuple(int(part) for part in parts)
    return key + (0,) * max(0, _COMPONENTS - len(key))


@dataclass(frozen=True, slots=True)
class Support:
    """The protocol range a plugin claims: ``>= minimum``, optionally pinned.

    ``Support()`` is ``>=1.0`` — the base spec every v1.0 document is written
    against.  A plugin that cannot float (it implements one exact revision of
    the vocabulary) pins instead: ``Support("1.0", pinned="1.0.0")``.
    """

    minimum: str = "1.0"
    pinned: str | None = None

    def supports(self, version: str = PROTOCOL_VERSION) -> bool:
        """Whether *version* is inside this range."""
        if self.pinned is not None:
            return version_key(version) == version_key(self.pinned)
        return version_key(version) >= version_key(self.minimum)

    def check(self) -> str | None:
        """Why the declaration itself is malformed, or ``None`` when it is fine."""
        for label, value in (("minimum", self.minimum), ("pin", self.pinned)):
            if value is None:
                continue
            try:
                version_key(value)
            except ValueError as exc:
                return f"invalid {label}: {exc}"
        return None

    def rejection(self, version: str = PROTOCOL_VERSION) -> str | None:
        """Why *version* is out of range, or ``None`` when it is supported.

        Used by the registry, which needs the reason for its error and log
        messages rather than a bare boolean.
        """
        problem = self.check()
        if problem is not None:
            return problem
        if self.pinned is not None:
            if version_key(version) != version_key(self.pinned):
                return f"pinned to {self.pinned}, this build implements {version}"
            return None
        if version_key(version) < version_key(self.minimum):
            return f"needs protocol {self}"
        return None

    def to_jsonable(self) -> dict[str, str | None]:
        return {"minimum": self.minimum, "pinned": self.pinned}

    def __str__(self) -> str:
        return f"=={self.pinned}" if self.pinned is not None else f">={self.minimum}"


__all__ = ["PROTOCOL_VERSION", "Support", "version_key"]
