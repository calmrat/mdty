"""The untrusted-render profile: nothing executes, nothing is fetched (SPEC §15.2) — and the md target's empty-section rule."""

from __future__ import annotations

import base64
import re
from dataclasses import replace

import pytest

from bdutils_mdtyparse import UNTRUSTED_LIMITS, LimitError, MdtyConversionError, parse
from bdutils_mdtyparse.plugins import ConvertOptions, default_registry
from bdutils_mdtyparse.plugins.std.html_render import UNTRUSTED_CSP

#: A 1x1 transparent PNG.
PNG = base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"
    )
).decode()

HOSTILE = (
    "# Page\n\n"
    "Text with <script>alert(1)</script> and <img src=x onerror=alert(2)> and [x](javascript:alert(3)).\n\n"
    "![alt](https://tracker.example.org/pixel.png)\n\n"
    '```embed(html)\n<script>alert(4)</script><iframe src="https://evil.example.org"></iframe>\n```\n\n'
    '```embed(svg)\n<svg xmlns="http://www.w3.org/2000/svg" onload="alert(5)"><script>alert(6)</script></svg>\n```\n'
)


def render(text: str, target: str = "html", **options: object) -> str:
    result = default_registry().convert(parse(text), target, options=ConvertOptions(**options))
    assert isinstance(result, str)
    return result


def test_untrusted_html_has_no_script_no_handler_no_remote_reference():
    page = render(HOSTILE, untrusted=True)
    assert "<script" not in page.lower()
    assert not re.search(
        r"<[a-z][^>]*\son[a-z]+=", page
    )  # no tag carries an inline handler (as text it is harmless)
    assert "<iframe" not in page
    assert not re.search(r'(?:src|href)="https?:', page)  # nothing is fetched, nothing is linked out
    assert "hx-" not in page  # htmx is a script runtime
    assert f'content="{UNTRUSTED_CSP}"' in page
    assert "alert(1)" in page  # the hostile text is shown as text, escaped


def test_untrusted_embeds_are_inert_code_or_an_image_a_script_cannot_run_in():
    page = render(HOSTILE, untrusted=True, standalone=False)
    assert '<code class="language-html">&lt;script&gt;' in page
    assert re.search(r'<img src="data:image/svg\+xml;base64,[A-Za-z0-9+/=]+"', page)
    assert "<svg" not in page


def test_a_trusted_render_still_inlines_the_documents_own_embeds():
    page = render(HOSTILE, standalone=False)
    assert (
        "<script>alert(4)</script>" in page
    )  # trusted input: the CLI default, pinned as the documented contrast
    assert "<script>alert(1)</script>" not in page  # prose raw HTML is never passed through, trusted or not


def test_the_trusted_page_keeps_its_htmx_runtime_and_the_untrusted_one_has_none():
    assert "htmx.org" in render("# S\n")
    assert "htmx.org" not in render("# S\n", untrusted=True)


def test_an_allowed_raster_image_is_inlined_and_a_disallowed_one_is_a_note():
    page = render(f"# S\n\n```embed(png, encoding=base64)\n{PNG}\n```\n", untrusted=True, standalone=False)
    assert f'src="data:image/png;base64,{PNG}"' in page
    other = render(f"# S\n\n```embed(bin, encoding=base64)\n{PNG}\n```\n", untrusted=True, standalone=False)
    assert "data:image" not in other


def test_an_image_over_the_size_limit_is_omitted_with_a_label():
    limits = replace(UNTRUSTED_LIMITS, image_bytes=8)
    page = render(
        f"# S\n\n```embed(png, encoding=base64)\n{PNG}\n```\n",
        untrusted=True,
        limits=limits,
        standalone=False,
    )
    assert "image omitted" in page and "data:image" not in page


def test_a_decompression_bomb_in_an_untrusted_render_is_a_note_not_a_crash():
    import gzip

    bomb = base64.b64encode(gzip.compress(b"\0" * 200_000)).decode()
    limits = replace(UNTRUSTED_LIMITS, embed_bytes=1000)
    page = render(
        f"# S\n\n```embed(txt, encoding=base64, compression=gzip)\n{bomb}\n```\n",
        untrusted=True,
        limits=limits,
        standalone=False,
    )
    assert "could not be decoded" in page and "embed_bytes" in page


def test_render_limits_refuse_an_output_that_is_too_large_or_too_image_heavy():
    with pytest.raises(LimitError) as too_big:
        render(
            "# S\n\n" + "word " * 100 + "\n",
            untrusted=True,
            limits=replace(UNTRUSTED_LIMITS, render_bytes=500),
        )
    assert too_big.value.code == "mdty.limit.render_bytes"
    images = (
        f"# S\n\n```embed(png, encoding=base64)\n{PNG}\n```\n\n```embed(png, encoding=base64)\n{PNG}\n```\n"
    )
    with pytest.raises(LimitError) as too_many:
        render(images, untrusted=True, limits=replace(UNTRUSTED_LIMITS, images=1), standalone=False)
    assert too_many.value.code == "mdty.limit.images"


def test_the_reveal_target_refuses_an_untrusted_document():
    with pytest.raises(MdtyConversionError, match="untrusted"):
        render("# S\n", "reveal", untrusted=True)


# ── the preview contract: one hashed, line-numbered element per prose node ──


def test_each_prose_node_carries_a_content_hash_and_its_lines():
    page = render("# S\n\nOne.\n\nTwo.\n", standalone=False)
    marks = re.findall(r'data-mdty-node="([0-9a-f]{16})" data-mdty-lines="(\d+-\d+)"', page)
    assert [lines for _, lines in marks] == ["3-3", "5-5"]
    assert len({hash_ for hash_, _ in marks}) == 2


def test_editing_one_paragraph_changes_only_that_nodes_hash():
    before = re.findall(r'data-mdty-node="([0-9a-f]+)"', render("# S\n\nOne.\n\nTwo.\n", standalone=False))
    after = re.findall(
        r'data-mdty-node="([0-9a-f]+)"', render("# S\n\nOne.\n\nTwo changed.\n", standalone=False)
    )
    assert before[0] == after[0] and before[1] != after[1]


def test_headings_and_figures_carry_their_ids():
    page = render("# S\n\n## Sub {#chosen}\n\n![a](blob:x){#fig}\n", standalone=False)
    assert 'id="chosen"' in page and 'id="fig"' in page and 'id="s"' in page


# ── the md target no longer prints junk for a section with no table ──


def test_the_md_target_writes_no_table_for_a_section_without_one():
    text = render("# Prose\n\n```embed(md)\nbody\n```\n\n# Data\n\n| a: int |\n|---|\n| 1 |\n", "md")
    assert "|  |" not in text and "||" not in text
    assert text.count("| a |") == 1
