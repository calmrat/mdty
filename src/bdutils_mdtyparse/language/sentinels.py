"""TMD sentinel singletons — module-level, ``is``-comparable, never ``None``.

The spec (§4.5) defines a small vocabulary of sentinel literals that carry
meaning beyond the data itself. They follow the Python sentinel pattern:
module-level singletons, compared with ``is``, never conflated with ``None``.

- ``null`` means *"we know this is null"* (e.g. a contact with no email).
- an empty cell means *"no data was provided"* (e.g. the model skipped it).

A parser MUST return the ``MISSING`` sentinel for empty cells, never ``None``,
so downstream code can distinguish the two.
"""

from typing import ClassVar


class _Sentinel:
    """A named singleton sentinel with a stable repr and pickling support.

    Pickling round-trips to the *same* singleton (``is`` identity is
    preserved) via :func:`_get_sentinel`.
    """

    __slots__ = ("_name",)

    _REGISTRY: ClassVar[dict[str, _Sentinel]] = {}

    def __init__(self, name: str) -> None:
        self._name = name
        self._REGISTRY[name] = self

    def __repr__(self) -> str:
        return self._name

    def __reduce__(self) -> tuple[object, tuple[str]]:
        return (_get_sentinel, (self._name,))


def _get_sentinel(name: str) -> _Sentinel:
    return _Sentinel._REGISTRY[name]


#: Cell left empty — no information was provided. Defaults apply to this.
MISSING = _Sentinel("MISSING")

#: Value exists but is not known.
UNKNOWN = _Sentinel("UNKNOWN")

#: Not applicable to this row.
NA = _Sentinel("NA")

#: All sentinels, for iteration/validation.
SENTINELS: tuple[_Sentinel, ...] = (MISSING, UNKNOWN, NA)

__all__ = ["MISSING", "NA", "SENTINELS", "UNKNOWN"]
