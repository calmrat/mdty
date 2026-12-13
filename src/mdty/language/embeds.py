"""Embedded content — typed payloads carried inside a document (§10.5).

An **embed** is content that belongs to *another* syntax but travels inside
the ``.mdty`` file: a mermaid diagram, an HTML fragment, a JavaScript
snippet, a base64 SVG, a gzipped blob.  The payload is always *typed* — the
syntax id resolves against the declared syntaxes (§10.2) — and always decoded
the same way: **decode, then decompress** (``base64``/``hex`` to bytes first,
then the compression stream).

Two delivery forms, one value type:

*inline* (a column type, one payload per cell)::

    | icon: embed(svg, encoding=base64) |
    |-----------------------------------|
    | PHN2ZyB4bWxucz0iLi4u |

*fenced* (a whole payload, between fences)::

    ```embed(mermaid, compression=gzip, encoding=base64)
    H4sIAAAA...
    ```

Rules that keep the payload trustworthy:

* ``text`` is UTF-8 as written; ``base64``/``hex`` decode to bytes;
* ``gzip``/``zlib``/``zstd`` decompress *after* decoding — and therefore
  require a binary-safe encoding (compression with ``text`` is a parse error);
* the fenced body is **raw**: comment markers and ``key: value`` lines inside
  it are payload, never syntax.
"""

import base64
import binascii
import gzip
import re
import zlib
from collections.abc import Callable
from dataclasses import dataclass

from ..exceptions import LimitError, MdtyTypeError
from .limits import Limit, ParseLimits

#: Syntax ids are simple lowercase identifiers (``svg``, ``mermaid``).
_SYNTAX_ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")

#: A decompressor: compressed bytes → plain bytes (``gzip.decompress`` …).
Decompressor = Callable[["bytes"], "bytes"]

#: How the payload is written down.
ENCODINGS: tuple[str, ...] = ("text", "base64", "hex")

#: Optional compression applied before encoding.
COMPRESSIONS: tuple[str, ...] = ("none", "gzip", "zlib", "zstd")

_TEXT = "text"
_BASE64 = "base64"
_HEX = "hex"
_NONE = "none"


@dataclass(frozen=True, slots=True)
class Embed:
    """One typed payload: its syntax, its wire form, and how to decode it."""

    syntax: str
    content: str
    encoding: str = _TEXT
    compression: str = _NONE
    source: str = "inline"  # "inline" | "fence"
    line: int = 0

    def to_bytes(self, *, limits: ParseLimits | None = None) -> bytes:
        """The decoded, decompressed payload.

        Raises :class:`MdtyTypeError` when the wire form does not decode
        (bad base64/hex, bad compression stream).  *limits* bounds the
        decode: ``embed_bytes`` is enforced **while decompressing** (each
        codec's own output cap stops a decompression bomb at the bound
        instead of materialising it — ``LimitError.actual`` stays ``None``
        when the count is never finished) and ``embed_ratio`` after it
        (decoded : encoded).  ``None`` keeps the unbounded read trusted
        callers always had.
        """
        raw = self._wire_bytes()
        match self.compression:
            case "none":
                decoded = raw
            case "gzip":
                decoded = (
                    _decompress(gzip.decompress, raw, self)
                    if limits is None
                    else _bounded_inflate(raw, self, limits, wbits=16 + zlib.MAX_WBITS)
                )
            case "zlib":
                decoded = (
                    _decompress(zlib.decompress, raw, self)
                    if limits is None
                    else _bounded_inflate(raw, self, limits, wbits=zlib.MAX_WBITS)
                )
            case "zstd":
                decoded = (
                    _decompress(_zstd_decompress(), raw, self)
                    if limits is None
                    else _bounded_zstd(raw, self, limits)
                )
            case _:
                raise MdtyTypeError(f"unsupported compression {self.compression!r}")
        if limits is not None:
            limits.check(Limit.EMBED_BYTES, len(decoded), line=self.line or None)
            # A small, highly repetitive payload is not a bomb: the ratio only bites past the free bytes.
            max_by_ratio = max(limits.embed_ratio * len(raw), limits.embed_ratio_free_bytes)
            if len(decoded) > max_by_ratio:
                raise LimitError("embed_ratio", max_by_ratio, len(decoded), line=self.line or None)
        return decoded

    def to_text(self, *, limits: ParseLimits | None = None) -> str:
        """The payload as text — replacement characters instead of a raise."""
        return self.to_bytes(limits=limits).decode("utf-8", errors="replace")

    def size(self, *, limits: ParseLimits | None = None) -> int:
        """Decoded payload size in bytes (bounded by *limits* when given)."""
        return len(self.to_bytes(limits=limits))

    def wire(self) -> str:
        """The payload exactly as written (the ``content`` field)."""
        return self.content

    def to_jsonable(self) -> dict[str, object]:
        return {
            "syntax": self.syntax,
            "encoding": self.encoding,
            "compression": self.compression,
            "source": self.source,
            "content": self.content,
        }

    # ── internals ───────────────────────────────────────────────────────

    def _wire_bytes(self) -> bytes:
        match self.encoding:
            case "text":
                return self.content.encode("utf-8")
            case "base64":
                try:
                    return base64.b64decode("".join(self.content.split()), validate=True)
                except (binascii.Error, ValueError) as exc:
                    raise MdtyTypeError(f"invalid base64 payload: {exc}") from exc
            case "hex":
                try:
                    return bytes.fromhex("".join(self.content.split()))
                except ValueError as exc:
                    raise MdtyTypeError(f"invalid hex payload: {exc}") from exc
        raise MdtyTypeError(f"unsupported encoding {self.encoding!r}")


def check_embed_spec(syntax: str, encoding: str, compression: str, *, where: str) -> None:
    """Validate an embed's parameters — shared by the type parser and fences.

    Raises :class:`MdtyTypeError` with a message naming *where* the problem is.
    """
    if not syntax:
        raise MdtyTypeError(f"{where}: embed(...) requires a syntax id, e.g. embed(svg)")
    if not _SYNTAX_ID_RE.match(syntax):
        raise MdtyTypeError(f"{where}: invalid syntax id {syntax!r} (lowercase letters, digits, dashes)")
    if encoding not in ENCODINGS:
        raise MdtyTypeError(f"{where}: unknown encoding {encoding!r} (expected one of {ENCODINGS})")
    if compression not in COMPRESSIONS:
        raise MdtyTypeError(f"{where}: unknown compression {compression!r} (expected one of {COMPRESSIONS})")
    if compression != _NONE and encoding == _TEXT:
        raise MdtyTypeError(
            f"{where}: compression={compression} needs a binary-safe encoding "
            "(use encoding=base64 or encoding=hex)"
        )


def _decompress(decompress: Decompressor, raw: bytes, embed: Embed) -> bytes:
    try:
        return decompress(raw)
    except Exception as exc:
        raise MdtyTypeError(f"invalid {embed.compression} payload for embed({embed.syntax}): {exc}") from exc


def _bounded_inflate(raw: bytes, embed: Embed, limits: ParseLimits, *, wbits: int) -> bytes:
    """Inflate under ``embed_bytes`` using the decompressor's own output cap.

    ``decompressobj(..., max_length)`` is the point: the bomb is refused the
    moment the bound is crossed, without the inflated tail ever existing.
    """
    cap = limits.embed_bytes
    obj = zlib.decompressobj(wbits)
    try:
        out = obj.decompress(raw, cap + 1)
        if len(out) > cap or obj.unconsumed_tail:
            raise LimitError("embed_bytes", cap, None, line=embed.line or None)
        out += obj.flush()
    except zlib.error as exc:
        raise MdtyTypeError(f"invalid {embed.compression} payload for embed({embed.syntax}): {exc}") from exc
    if len(out) > cap:
        raise LimitError("embed_bytes", cap, None, line=embed.line or None)
    if not obj.eof:
        raise MdtyTypeError(
            f"invalid {embed.compression} payload for embed({embed.syntax}): stream ended before its end marker"
        )
    return out


def _bounded_zstd(raw: bytes, embed: Embed, limits: ParseLimits) -> bytes:
    """zstd's bounded twin of :func:`_bounded_inflate` — same ``max_length`` cap."""
    try:
        from compression import zstd  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover — 3.14+ is the pinned target
        raise MdtyTypeError("zstd compression requires Python 3.14's compression.zstd") from exc
    cap = limits.embed_bytes
    obj = zstd.ZstdDecompressor()
    try:
        out = obj.decompress(raw, cap + 1)
    except Exception as exc:
        raise MdtyTypeError(f"invalid zstd payload for embed({embed.syntax}): {exc}") from exc
    if len(out) > cap or (not obj.eof and not obj.needs_input):
        raise LimitError("embed_bytes", cap, None, line=embed.line or None)
    if not obj.eof:
        raise MdtyTypeError(
            f"invalid zstd payload for embed({embed.syntax}): stream ended before its end marker"
        )
    return out


def _zstd_decompress() -> Decompressor:
    """``compression.zstd.decompress`` (PEP 784, Python 3.14+)."""
    try:
        from compression import zstd  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover — 3.14+ is the pinned target
        raise MdtyTypeError("zstd compression requires Python 3.14's compression.zstd") from exc
    return zstd.decompress


__all__ = ["COMPRESSIONS", "ENCODINGS", "Decompressor", "Embed", "check_embed_spec"]
