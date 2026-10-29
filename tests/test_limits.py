"""`ParseLimits` — the bounds contract itself, the stable error codes, and
the bounded embed decode that enforces the byte/ratio bounds *while*
decompressing (the decompression-bomb guard).
"""

import base64
import gzip
from dataclasses import fields, replace

import pytest

from bdutils_mdtyparse.exceptions import LimitError, MdtyParseError, MdtyTypeError
from bdutils_mdtyparse.language.embeds import Embed
from bdutils_mdtyparse.language.limits import (
    TRUSTED_LIMITS,
    UNTRUSTED_LIMITS,
    Limit,
    ParseLimits,
)


def test_every_limit_name_is_a_dataclass_field():
    """The contract: `Limit` values name fields of `ParseLimits` — the code
    `mdty.limit.<name>` and the field a check reads can never drift."""
    names = {f.name for f in fields(ParseLimits)}
    assert {limit.value for limit in Limit} <= names


def test_presets_are_finite_and_untrusted_is_never_looser():
    for field in fields(ParseLimits):
        trusted = getattr(TRUSTED_LIMITS, field.name)
        untrusted = getattr(UNTRUSTED_LIMITS, field.name)
        if isinstance(trusted, bool):
            continue
        assert trusted > 0, field.name
        assert untrusted > 0, field.name
        assert untrusted <= trusted, field.name  # the untrusted profile never loosens a bound


def test_check_raises_a_located_limit_error_and_passes_at_the_bound():
    limits = replace(TRUSTED_LIMITS, rows_per_dataset=2)
    limits.check(Limit.ROWS_PER_DATASET, 2)  # exactly at the bound is fine
    with pytest.raises(LimitError) as err:
        limits.check(Limit.ROWS_PER_DATASET, 3, line=7, column=2)
    assert err.value.code == "mdty.limit.rows_per_dataset"
    assert str(err.value) == "limit rows_per_dataset exceeded: 3 > 2"
    assert (err.value.line, err.value.column) == (7, 2)


def test_error_classes_carry_stable_codes_without_touching_the_message():
    assert MdtyParseError("x").code == "mdty.parse.syntax"
    assert MdtyTypeError("x").code == "mdty.type.syntax"
    located = MdtyTypeError("x").locate(4, 2)
    assert (located.line, located.column, located.code) == (4, 2, "mdty.type.syntax")
    assert MdtyTypeError("x", code="mdty.custom.code").code == "mdty.custom.code"
    assert str(MdtyTypeError("x")) == "x"  # the code never leaks into str(exc)


def _gzip_embed(payload: bytes) -> Embed:
    return Embed(
        syntax="bin",
        content=base64.b64encode(gzip.compress(payload)).decode(),
        encoding="base64",
        compression="gzip",
    )


def test_embed_decode_is_unbounded_by_default_and_bounded_when_asked():
    embed = _gzip_embed(b"\0" * 100_000)
    assert embed.size() == 100_000  # the trusted read is unchanged

    tight = replace(UNTRUSTED_LIMITS, embed_bytes=1024, embed_ratio=100_000)
    with pytest.raises(LimitError) as err:
        embed.to_bytes(limits=tight)
    assert err.value.code == "mdty.limit.embed_bytes"
    # Stopped at the bound, never counted past it — the inflated tail does
    # not exist at any point.
    assert err.value.actual is None


def test_embed_ratio_refuses_a_bomb_the_size_cap_alone_would_allow():
    embed = _gzip_embed(b"\0" * 100_000)
    ratio_guarded = replace(UNTRUSTED_LIMITS, embed_bytes=10 * 1024 * 1024, embed_ratio=5)
    with pytest.raises(LimitError) as err:
        embed.to_bytes(limits=ratio_guarded)
    assert err.value.code == "mdty.limit.embed_ratio"
    assert err.value.actual == 100_000


def test_embed_zstd_is_bounded_too():
    from compression import zstd

    embed = Embed(
        syntax="bin",
        content=base64.b64encode(zstd.compress(b"\0" * 100_000)).decode(),
        encoding="base64",
        compression="zstd",
    )
    assert embed.size() == 100_000
    tight = replace(UNTRUSTED_LIMITS, embed_bytes=1024, embed_ratio=100_000)
    with pytest.raises(LimitError) as err:
        embed.to_bytes(limits=tight)
    assert err.value.code == "mdty.limit.embed_bytes"


def test_uncompressed_payload_is_checked_against_the_byte_bound():
    embed = Embed(syntax="text", content="x" * 2048, encoding="text")
    tight = replace(UNTRUSTED_LIMITS, embed_bytes=1024, embed_ratio=50)
    with pytest.raises(LimitError) as err:
        embed.to_text(limits=tight)
    assert err.value.code == "mdty.limit.embed_bytes"


def test_truncated_stream_stays_a_type_error_not_a_limit():
    """A cut-off frame is a malformed payload, never reported as a limit."""
    raw = gzip.compress(b"hello " * 100)[:20]
    embed = Embed(syntax="bin", content=base64.b64encode(raw).decode(), encoding="base64", compression="gzip")
    with pytest.raises(MdtyTypeError):
        embed.to_bytes(limits=UNTRUSTED_LIMITS)
