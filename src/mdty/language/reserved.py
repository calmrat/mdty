"""The reserved ``mdty.*`` datasets — provenance, facts, mentions and assets as typed data (SPEC §5.4).

A section whose name starts with ``mdty.`` belongs to the format, not to the author: its columns are
fixed so that any tool can read it. Four exist; an unknown ``mdty.*`` name is an error (the
namespace is closed so a typo cannot masquerade as data). Each is an ordinary typed dataset —
validated by the ordinary type system — and an ordinary section of the document, so it travels,
diffs and renders like any other.

=================  ====================================================================
``mdty.provenance``  how the document came to be: who did what, when (append-only by convention)
``mdty.facts``       a portable snapshot of the facts the prose cites by ``urn:<scope>:fact:…`` link
``mdty.mentions``    a snapshot of the people and organisations the prose mentions by URN link
``mdty.assets``      the inventory of ``blob:`` / embedded assets, for packaging
=================  ====================================================================

The header of each is declared here as type expressions; :func:`reserved_dataset` builds an empty
:class:`Dataset` with those columns, which is how a converter appends a provenance row without
writing a header by hand.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from .models import Column, Dataset
from .types import parse_type_spec
from .writer import write_type

#: Every reserved dataset name starts with this.
RESERVED_PREFIX = "mdty."

PROVENANCE = "mdty.provenance"
FACTS = "mdty.facts"
MENTIONS = "mdty.mentions"
ASSETS = "mdty.assets"

#: The ``action`` column of the provenance dataset.
PROVENANCE_ACTIONS = ("created", "derived", "edited", "imported", "converted", "approved", "rejected")

#: The URN scope the reserved link columns are validated against; consuming platforms substitute their own.
URN_SCOPE = "mdty"
FACT_URN_KIND = "fact"
MENTION_URN_KINDS = ("person", "org")

#: A sha256 in lowercase hex — the content address of an asset.
SHA256_HEX = "[0-9a-f]{64}"


@dataclass(frozen=True, slots=True)
class ReservedDataset:
    """One reserved dataset: its name, what it is for, and its columns as ``(name, type expression)``."""

    name: str
    summary: str
    columns: tuple[tuple[str, str], ...]

    def build_columns(self) -> list[Column]:
        """The columns as parsed :class:`Column` objects (fresh, safe to mutate)."""
        return [Column(name=name, type_spec=parse_type_spec(spec)) for name, spec in self.columns]

    def signature(self) -> tuple[tuple[str, str], ...]:
        """``(name, written type)`` per column — what a document's header is compared against."""
        return tuple((column.name, _written(column)) for column in self.build_columns())

    @property
    def header(self) -> str:
        """The typed header row as it is written in a document."""
        return "| " + " | ".join(f"{name}: {_written_spec(spec)}" for name, spec in self.columns) + " |"


def _written(column: Column) -> str:
    """A column's type expression without its annotations: presentation never changes what a column *is*."""
    return write_type(replace(column.type_spec, annotations=()))


def _written_spec(spec: str) -> str:
    return write_type(parse_type_spec(spec))


RESERVED: Mapping[str, ReservedDataset] = {
    dataset.name: dataset
    for dataset in (
        ReservedDataset(
            PROVENANCE,
            "how the document came to be",
            (
                ("step", "int"),
                ("actor", "str"),
                ("action", f"str enum({'|'.join(PROVENANCE_ACTIONS)})"),
                ("at", "datetime"),
                ("source", "url?"),
                ("ref", "str?"),
                ("note", "str?"),
            ),
        ),
        ReservedDataset(
            FACTS,
            "the facts the prose cites by URN link",
            (
                ("urn", f"str [^urn:{URN_SCOPE}:{FACT_URN_KIND}:.+$]"),
                ("claim", "str"),
                ("source", "str?"),
                ("confidence", "float? [0..1]"),
            ),
        ),
        ReservedDataset(
            MENTIONS,
            "the people and organisations the prose mentions by URN link",
            (("urn", "str"), ("handle", "str"), ("label", "str")),
        ),
        ReservedDataset(
            ASSETS,
            "the inventory of blob and embedded assets",
            (
                ("ref", "str"),
                ("sha256", f"str [^{SHA256_HEX}$]"),
                ("mime", "str"),
                ("bytes", "int"),
                ("alt", "str?"),
            ),
        ),
    )
}


def is_reserved_name(name: str) -> bool:
    """Whether *name* is in the reserved namespace (known or not)."""
    return name.startswith(RESERVED_PREFIX)


def reserved_dataset(name: str) -> Dataset:
    """An empty section named *name* with the reserved columns, ready for rows.

    Raises :class:`KeyError` for a name that is not one of the reserved datasets.
    """
    return Dataset(name=name, columns=RESERVED[name].build_columns())


__all__ = [
    "ASSETS",
    "FACTS",
    "FACT_URN_KIND",
    "MENTIONS",
    "MENTION_URN_KINDS",
    "PROVENANCE",
    "PROVENANCE_ACTIONS",
    "RESERVED",
    "RESERVED_PREFIX",
    "SHA256_HEX",
    "URN_SCOPE",
    "ReservedDataset",
    "is_reserved_name",
    "reserved_dataset",
]
