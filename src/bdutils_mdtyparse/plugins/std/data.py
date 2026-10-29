"""The data plugin — the generic serializations (``json``, ``csv``).

Both are *shapes of the same document*, not the document: ``json`` is the
lossless machine representation (sentinels as string names, annotations and
blocks included) and ``csv`` is the spreadsheet projection (nested objects
flattened to dotted columns, §3.3).
"""

import csv
import io
import json
from collections.abc import Sequence

from ...exceptions import MdtyError
from ...language.embeds import Embed
from ...language.models import Dataset, Document, to_jsonable
from ...language.types import ScalarType, TypeSpec
from ...protocol import Support
from ..base import ConvertOptions, PluginInfo, SimplePlugin, Syntax, SyntaxKind


def to_json(document: Document, options: ConvertOptions) -> str:
    """Emit the parsed document as JSON (sentinels as string names)."""
    return json.dumps(to_jsonable(document), indent=2, default=str) + "\n"


def to_csv(document: Document, options: ConvertOptions) -> str:
    """Flatten every dataset to CSV, datasets separated by a blank line.

    A spreadsheet has no nesting, so an inline-object column expands to
    dotted columns (``address.city``) — the shape dot-path columns already
    have (§3.3).  Arrays keep their JSON form: a cell holds one value, and
    there is no honest way to widen a list of them.
    """
    out = io.StringIO()
    writer = csv.writer(out)
    for ds in document.datasets:
        paths = _csv_paths(ds)
        writer.writerow([".".join(path) for path in paths])
        for row in ds.rows:
            writer.writerow([_csv_cell(_at_path(ds, row, path)) for path in paths])
        out.write("\n")
    return out.getvalue()


def _csv_paths(ds: Dataset) -> list[tuple[str, ...]]:
    """The dotted column paths of *ds*: one per scalar, many per object."""
    paths: list[tuple[str, ...]] = []
    for col in ds.columns:
        index = ds.column_index(col.name)
        values = [row[index] for row in ds.rows] if index is not None else []
        paths.extend(_object_paths((col.name,), col.type_spec, values))
    return paths


def _object_paths(parts: tuple[str, ...], spec: TypeSpec, values: Sequence[object]) -> list[tuple[str, ...]]:
    """Expand an inline-object column to its (possibly nested) field paths.

    Field order is the declared order first — the author's order, which is
    what makes a spreadsheet readable — then any key the data carries that
    the type did not declare, first seen first.  An array stays whole: a list
    of objects is not a set of columns.
    """
    if spec.inline is None or spec.array:
        return [parts]
    keys = list(spec.inline)
    keys += [key for value in values if isinstance(value, dict) for key in value if key not in spec.inline]
    paths: list[tuple[str, ...]] = []
    for key in dict.fromkeys(keys):
        field_spec = spec.inline.get(key, TypeSpec(scalar=ScalarType.STR))
        nested = [value[key] for value in values if isinstance(value, dict) and key in value]
        paths.extend(_object_paths((*parts, key), field_spec, nested))
    return paths


def _at_path(ds: Dataset, row: Sequence[object], path: tuple[str, ...]) -> object:
    """The value at a dotted path — ``None`` when the data stops short."""
    index = ds.column_index(path[0])
    value: object = row[index] if index is not None else None
    for key in path[1:]:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _csv_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, Embed):
        try:
            return value.to_text().replace("\n", " ")
        except MdtyError:
            return value.content
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=str)
    return str(value)


PLUGIN = SimplePlugin(
    info=PluginInfo(
        id="mdty.data",
        title="Data",
        summary="The generic serializations: json (lossless) and csv (flattened).",
        support=Support("1.0"),
    ),
    syntaxes=(
        Syntax(
            "json",
            "application/json",
            SyntaxKind.STRUCTURED,
            (".json",),
            "JSON document — the lossless representation of a parsed document.",
            "object tree",
        ),
        Syntax(
            "csv",
            "text/csv",
            SyntaxKind.STRUCTURED,
            (".csv",),
            "Comma-separated values — flattened tabular data.",
            "one header row + one record per line",
        ),
    ),
    converters={"json": to_json, "csv": to_csv},
)

__all__ = ["PLUGIN", "to_csv", "to_json"]
