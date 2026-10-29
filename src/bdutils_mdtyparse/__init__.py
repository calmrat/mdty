"""mdtyparse — Typed Markdown (TMD) v1.0 parser for `.mdty` / `.mdtyped` files.

Public API surface — import the most commonly needed names so callers can do::

    from bdutils_mdtyparse import parse, parse_file, validate, Document

instead of knowing the full module path.  Extensions live beside the core::

    from bdutils_mdtyparse.vocabulary import default_taxonomy
    from bdutils_mdtyparse.plugins import convert, default_registry
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("bdutils-mdtyparse")
except PackageNotFoundError:
    __version__ = "0.0.0"

from .codes import Code, Severity
from .exceptions import (
    LimitError,
    MdtyConversionError,
    MdtyError,
    MdtyFileError,
    MdtyIncludeError,
    MdtyParseError,
    MdtyTypeError,
    MdtyValidationError,
)
from .language.annotations import Annotation, parse_annotation
from .language.embeds import Embed
from .language.jsonable import to_jsonable_document
from .language.limits import TRUSTED_LIMITS, UNTRUSTED_LIMITS, Limit, ParseLimits
from .language.models import Column, Dataset, DocMeta, Document, Include, Metadata, to_jsonable
from .language.parser import Parsed, parse, parse_document, parse_file
from .language.prose import Prose, ProseKind, ProseNode
from .language.sentinels import MISSING, NA, UNKNOWN
from .language.types import ScalarType, TypeSpec, parse_type_spec
from .language.writer import write_document, write_type
from .validate import Issue, validate
from .vocabulary.resources import COLOR_TOKENS, ColorScheme, SchemeKind, Theme, ThemeRef, parse_theme_ref

__all__ = [
    "COLOR_TOKENS",
    "MISSING",
    "NA",
    "TRUSTED_LIMITS",
    "UNKNOWN",
    "UNTRUSTED_LIMITS",
    "Annotation",
    "Code",
    "ColorScheme",
    "Column",
    "Dataset",
    "DocMeta",
    "Document",
    "Embed",
    "Include",
    "Issue",
    "Limit",
    "LimitError",
    "MdtyConversionError",
    "MdtyError",
    "MdtyFileError",
    "MdtyIncludeError",
    "MdtyParseError",
    "MdtyTypeError",
    "MdtyValidationError",
    "Metadata",
    "ParseLimits",
    "Parsed",
    "Prose",
    "ProseKind",
    "ProseNode",
    "ScalarType",
    "SchemeKind",
    "Severity",
    "Theme",
    "ThemeRef",
    "TypeSpec",
    "parse",
    "parse_annotation",
    "parse_document",
    "parse_file",
    "parse_theme_ref",
    "parse_type_spec",
    "to_jsonable",
    "to_jsonable_document",
    "validate",
    "write_document",
    "write_type",
]
