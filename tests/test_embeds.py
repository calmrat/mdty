"""Tests for embedded content — ``embed(...)`` (§10.5).

Payloads are typed by syntax, may be raw text, decoded bytes (base64/hex) or
compressed (gzip/zlib/zstd), and arrive either inline (a column) or fenced.
"""

from __future__ import annotations

import base64
import gzip
import zlib

import pytest

from bdutils_mdtyparse import parse, validate
from bdutils_mdtyparse.exceptions import MdtyParseError, MdtyTypeError
from bdutils_mdtyparse.language.embeds import Embed
from bdutils_mdtyparse.language.types import EmbedSpec, parse_type_spec
from bdutils_mdtyparse.plugins import default_registry

SVG = '<svg xmlns="http://www.w3.org/2000/svg"><circle r="4"/></svg>'
SVG_B64 = base64.b64encode(SVG.encode()).decode()
MERMAID = "graph TD; A-->B"
MERMAID_GZ_B64 = base64.b64encode(gzip.compress(MERMAID.encode())).decode()


def test_embed_type_parses_into_a_spec():
    spec = parse_type_spec("embed(mermaid)")
    assert spec.embed == EmbedSpec("mermaid", "text", "none")
    assert spec.scalar is None


def test_embed_type_accepts_encoding_and_compression():
    spec = parse_type_spec("embed(png, encoding=base64, compression=gzip)")
    assert spec.embed == EmbedSpec("png", "base64", "gzip")


def test_embed_type_composes_with_annotations():
    spec = parse_type_spec("embed(svg) @ui.legend")
    assert spec.annotations[0].concept == "ui.legend"


@pytest.mark.parametrize(
    "type_text",
    [
        "embed()",
        "embed(mermaid, svg)",
        "embed(mermaid, flavour=x)",
        "embed(mermaid, encoding=quoted-printable)",
        "embed(mermaid, compression=lzma)",
        "embed(mermaid, compression=gzip)",  # compression needs a binary-safe encoding
        "embed(svg)[]",
        "embed",
    ],
)
def test_bad_embed_types_are_rejected(type_text):
    with pytest.raises(MdtyTypeError):
        parse_type_spec(type_text)


def test_inline_cell_is_an_embed_value():
    text = f"# T\n\n| icon: embed(svg, encoding=base64) |\n|---|\n| {SVG_B64} |\n"
    value = parse(text).datasets[0].rows[0][0]
    assert isinstance(value, Embed)
    assert value.syntax == "svg"
    assert value.source == "inline"
    assert value.to_text() == SVG
    assert value.size() == len(SVG.encode())


def test_fenced_embed_keeps_the_body_raw():
    text = (
        "# T\n\n| a: int |\n|---|\n| 1 |\n\n"
        "```embed(mermaid)\n"
        "# not a comment here\n"
        "x: not a property here\n"
        "```\n"
    )
    embed = parse(text).datasets[0].embeds[0]
    assert embed.source == "fence"
    assert embed.content == "# not a comment here\nx: not a property here"


def test_fenced_embed_with_compression():
    text = f"# T\n\n| a: int |\n|---|\n| 1 |\n\n```embed(mermaid, encoding=base64, compression=gzip)\n{MERMAID_GZ_B64}\n```\n"
    embed = parse(text).datasets[0].embeds[0]
    assert embed.to_text() == MERMAID


@pytest.mark.parametrize("compression", ["gzip", "zlib"])
def test_compression_round_trips(compression):
    raw = b"payload \x00 bytes"
    compressed = gzip.compress(raw) if compression == "gzip" else zlib.compress(raw)
    embed = Embed("bin", base64.b64encode(compressed).decode(), "base64", compression)
    assert embed.to_bytes() == raw


def test_zstd_round_trips():
    from compression import zstd  # Python 3.14+ (PEP 784)

    raw = b"payload \x00 bytes"
    embed = Embed("bin", base64.b64encode(zstd.compress(raw)).decode(), "base64", "zstd")
    assert embed.to_bytes() == raw


def test_hex_encoding():
    embed = Embed("bin", "00ff10", "hex")
    assert embed.to_bytes() == b"\x00\xff\x10"


@pytest.mark.parametrize(
    "embed",
    [
        Embed("bin", "not base64!!", "base64"),
        Embed("bin", "zz", "hex"),
        Embed("bin", base64.b64encode(b"not gzip").decode(), "base64", "gzip"),
    ],
)
def test_undecodable_payloads_raise(embed):
    with pytest.raises(MdtyTypeError):
        embed.to_bytes()


def test_fence_embed_without_a_syntax_is_rejected():
    with pytest.raises(MdtyParseError, match="embed fence needs"):
        parse("# T\n\n```embed\nx\n```\n")
    with pytest.raises(MdtyParseError, match="exactly one syntax id"):
        parse("# T\n\n```embed(mermaid, svg)\nx\n```\n")


def test_fence_embed_with_bad_arguments_is_rejected():
    with pytest.raises(MdtyParseError, match="unknown embed argument"):
        parse("# T\n\n```embed(mermaid, flavour=x)\nx\n```\n")


def test_unknown_syntax_is_a_warning():
    doc = parse("# T\n\n| a: embed(nope) |\n|---|\n| x |\n")
    issues = validate(doc)
    assert [i.severity for i in issues] == ["warning"]
    assert "unknown syntax 'nope'" in issues[0].message


def test_undecodable_payload_is_a_warning():
    doc = parse("# T\n\n| a: embed(bin, encoding=base64) |\n|---|\n| not base64!! |\n")
    assert any("payload does not decode" in i.message for i in validate(doc))


def test_html_renders_images_as_data_uris_and_markup_inline():
    registry = default_registry()
    html = registry.convert(
        parse(f"# T\n\n| a: int | icon: embed(svg, encoding=base64) |\n|---|---|\n| 1 | {SVG_B64} |\n"),
        "html",
    )
    assert "<circle" in html


def test_html_renders_binary_embeds_as_notes_and_mermaid_as_pre():
    text = (
        f"# T\n\n| a: int |\n|---|\n| 1 |\n\n"
        f"```embed(png, encoding=base64)\n{SVG_B64}\n```\n\n```embed(mermaid)\n{MERMAID}\n```\n"
    )
    html = default_registry().convert(parse(text), "html")
    assert "data:image/png;base64," in html
    assert 'class="mermaid"' in html


def test_markdown_renders_fences_and_data_uri_images():
    text = (
        f"# T\n\n| a: int |\n|---|\n| 1 |\n\n"
        f"```embed(mermaid)\n{MERMAID}\n```\n\n```embed(png, encoding=base64)\n{SVG_B64}\n```\n"
    )
    md = default_registry().convert(parse(text), "md")
    assert "```mermaid" in md
    assert "![png embed](data:image/png;base64," in md


def test_json_exports_embeds_and_embed_cells():
    text = f"# T\n\n| icon: embed(svg, encoding=base64) |\n|---|\n| {SVG_B64} |\n\n```embed(mermaid, compression=gzip, encoding=base64)\n{MERMAID_GZ_B64}\n```\n"
    exported = default_registry().convert(parse(text), "json")
    assert '"syntax": "svg"' in exported
    assert '"syntax": "mermaid"' in exported
    assert '"compression": "gzip"' in exported
