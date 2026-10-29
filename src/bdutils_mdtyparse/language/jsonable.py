"""The lossless JSON form of a document — what two documents are equal by (SPEC §9.2).

:func:`~bdutils_mdtyparse.language.models.to_jsonable` is the 1.0 oracle: datasets only, columns as
a summary. :func:`to_jsonable_document` is the **lossless** one: every section in order with its
prose, blocks, embeds and includes where they stand, every column as its written type expression
(range, regex, foreign key, inline and embed specs, defaults, descriptions and annotations all
included), templates, the preamble and the metadata. Source positions are not part of a document's
content and are left out, so two documents compare equal exactly when they would be written the
same way.
"""

import datetime as _dt
import math
import uuid as _uuid
from typing import Any

from .embeds import Embed
from .models import Block, Column, Dataset, Document, Include, Item, Metadata, Template
from .prose import Prose
from .sentinels import MISSING, NA, UNKNOWN
from .writer import write_annotation, write_type

#: The JSON key under which a sentinel is tagged — distinct from any string a cell could hold.
SENTINEL_KEY = "sentinel"


def to_jsonable_document(document: Document) -> dict[str, Any]:
    """*document* as plain JSON values, losslessly (comments excepted — they are not data)."""
    return {
        "metadata": _metadata(document.leading_metadata),
        "templates": [_template(template) for template in document.templates.values()],
        "preamble": [prose.source for prose in document.preamble],
        "sections": [_section(section) for section in document.datasets],
    }


def _metadata(meta: Metadata | None) -> dict[str, Any] | None:
    if meta is None:
        return None
    return {
        "format": meta.format,
        "version": meta.version,
        "description": meta.description,
        "source": meta.source,
        "count": meta.count,
        "schema": meta.schema_url,
        "generated": meta.generated,
        "required": meta.required,
        "template": meta.template,
        "theme": meta.theme,
        "scheme": meta.scheme,
        "layout": meta.layout,
        "extra": dict(sorted(meta.extra.items())),
        "annotations": [write_annotation(annotation) for annotation in meta.annotations],
    }


def _column(column: Column) -> dict[str, Any]:
    return {
        "name": column.name,
        "type": write_type(column.type_spec),
        "origin": column.origin,
        "inherited": column.inherited,
    }


def _template(template: Template) -> dict[str, Any]:
    return {
        "name": template.name,
        "extends": template.extends,
        "merge": template.merge,
        "columns": [_column(column) for column in template.columns],
        "annotations": [write_annotation(annotation) for annotation in template.annotations],
    }


def _value(value: object) -> object:
    """A cell value as JSON: sentinels tagged (``"MISSING"`` the string is not the sentinel), the rest plain."""
    if value is MISSING:
        return {SENTINEL_KEY: "missing"}
    if value is UNKNOWN:
        return {SENTINEL_KEY: "unknown"}
    if value is NA:
        return {SENTINEL_KEY: "na"}
    if isinstance(value, Embed):
        return value.to_jsonable()
    if isinstance(value, float) and math.isnan(value):
        return {SENTINEL_KEY: "nan"}
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, _uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {key: _value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_value(item) for item in value]
    return value


def _item(item: Item) -> dict[str, Any]:
    if isinstance(item, Prose):
        return {"kind": "prose", "source": item.source}
    if isinstance(item, Block):
        return {"kind": "block", "type": item.type, "properties": dict(item.properties)}
    if isinstance(item, Embed):
        return {"kind": "embed", **item.to_jsonable()}
    assert isinstance(item, Include)
    return {
        "kind": "include",
        "ref": item.ref,
        "only": list(item.only),
        "as": item.as_name,
        "binds": dict(item.binds),
    }


def _section(section: Dataset) -> dict[str, Any]:
    content = section.content()
    return {
        "name": section.name,
        "id": section.id,
        "description": list(section.description),
        "metadata": _metadata(section.metadata),
        "columns": [_column(column) for column in section.columns],
        "rows": [[_value(value) for value in row] for row in section.rows],
        "before_table": [_item(item) for item in content.before_table],
        "after_table": [_item(item) for item in content.after_table],
    }


__all__ = ["to_jsonable_document"]
