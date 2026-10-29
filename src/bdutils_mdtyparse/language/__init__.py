"""The language layer — the format itself (L0).

Lexer → parser → model → writer, plus the value/type system the document is
made of.  Nothing here knows about plugins, themes or any output target: a
module in this package may import stdlib, ``..exceptions`` and its siblings,
and nothing else.  ``tests/test_architecture.py`` enforces that.
"""

from .limits import TRUSTED_LIMITS, UNTRUSTED_LIMITS, Limit, ParseLimits
from .models import Block, Column, Dataset, Document, Metadata, Template
from .parser import parse, parse_file
from .writer import write_document

__all__ = [
    "TRUSTED_LIMITS",
    "UNTRUSTED_LIMITS",
    "Block",
    "Column",
    "Dataset",
    "Document",
    "Limit",
    "Metadata",
    "ParseLimits",
    "Template",
    "parse",
    "parse_file",
    "write_document",
]
