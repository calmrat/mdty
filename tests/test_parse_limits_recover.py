"""Limits enforced everywhere, recover mode, and the hostile matrix (SPEC §14.1, §15.2).

Every bound is a ``ParseLimits`` field; each test shrinks one and proves the parser stops at it with a
typed, located, *coded* error — strict — or an issue and a stopped read — recover. Nothing here relies
on wall-clock time: the proof that a bound holds is what was (not) built.
"""

# ruff: noqa: RUF001 — this file's subject is the exotic Unicode separators (line/paragraph separator, NEL, VT, FF): they are data, not line breaks (§1.2).
from __future__ import annotations

from dataclasses import replace

import pytest

from bdutils_mdtyparse import (
    UNTRUSTED_LIMITS,
    Limit,
    LimitError,
    MdtyParseError,
    MdtyTypeError,
    parse,
    parse_document,
    validate,
    write_document,
)
from bdutils_mdtyparse.language.limits import TRUSTED_LIMITS, ParseLimits


def tight(**bounds: int) -> ParseLimits:
    return replace(UNTRUSTED_LIMITS, **bounds)


TABLE = "| a: int |\n|---|\n"


def _limit_error(text: str, limits: ParseLimits) -> LimitError:
    with pytest.raises(LimitError) as caught:
        parse(text, limits=limits)
    return caught.value


# ── every bound, strict ───────────────────────────────────────────────────

# (limit, a text one past the bound, the bound used)
CASES = [
    (Limit.SOURCE_BYTES, "# S\n\n" + "x" * 64, 32),
    (Limit.LINES, "# S\n" + "\n".join(["x"] * 10), 5),
    (Limit.LINE_CHARS, "# S\n\n" + "x" * 50, 20),
    (Limit.DATASETS, "# A\n# B\n# C\n", 2),
    (Limit.COLUMNS, "# S\n\n| a: int | b: int | c: int |\n|---|---|---|\n", 2),
    (Limit.ROWS_PER_DATASET, "# S\n\n" + TABLE + "| 1 |\n| 2 |\n| 3 |\n", 2),
    (Limit.CELLS, "# S\n\n| a: int | b: int |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n", 3),
    (Limit.CELL_CHARS, "# S\n\n| a: str |\n|---|\n| " + "x" * 40 + " |\n", 20),
    (Limit.PROSE_NODES, "# S\n\n" + "\n\n".join(["para"] * 6) + "\n", 4),
    (Limit.LIST_DEPTH, "# S\n\n- a\n  - b\n    - c\n      - d\n", 2),
    (Limit.INCLUDES, "# S\n\n```include(a:b)\n```\n\n```include(a:c)\n```\n", 1),
    (Limit.EMBED_BYTES, "# S\n\n```embed(md)\n" + "x" * 40 + "\n```\n", 20),
]


@pytest.mark.parametrize(
    ("limit", "text", "bound"), [pytest.param(*case, id=case[0].value) for case in CASES]
)
def test_each_bound_stops_the_parse_with_a_typed_coded_error(limit: Limit, text: str, bound: int):
    error = _limit_error(text, replace(TRUSTED_LIMITS, **{limit.value: bound}))
    assert error.limit == limit.value and error.maximum == bound
    assert error.code == f"mdty.limit.{limit.value}"
    assert isinstance(error, MdtyParseError)  # a limit is a parse error to anyone who only knows 1.0


def test_a_limit_error_carries_the_line_that_crossed_it():
    error = _limit_error("# S\n\n" + TABLE + "| 1 |\n| 2 |\n| 3 |\n", tight(rows_per_dataset=2))
    assert error.line == 7  # the third data row, the row that does not fit


def test_the_untrusted_preset_is_never_looser_and_is_what_a_service_uses():
    for name, value in UNTRUSTED_LIMITS.to_jsonable().items():
        if not isinstance(value, bool):
            assert value <= getattr(TRUSTED_LIMITS, name), name


def test_recover_stops_at_the_bound_and_keeps_what_fit():
    parsed = parse_document(
        "# S\n\n" + TABLE + "| 1 |\n| 2 |\n| 3 |\n| 4 |\n", limits=tight(rows_per_dataset=2)
    )
    assert list(parsed.document.datasets[0].rows) == [[1], [2]]  # nothing past the cap was built
    assert [issue.code for issue in parsed.issues] == ["mdty.limit.rows_per_dataset"]
    assert parsed.issues[0].line == 7  # the third data row, the one that did not fit


def test_an_oversized_source_is_refused_unread_in_recover_mode_too():
    parsed = parse_document("# S\n" + "x" * 100, limits=tight(source_bytes=10))
    assert parsed.document.datasets == []
    assert [issue.code for issue in parsed.issues] == ["mdty.limit.source_bytes"]


def test_a_file_over_the_byte_limit_is_refused_before_it_is_read(tmp_path):
    from bdutils_mdtyparse import parse_file

    big = tmp_path / "big.mdty"
    big.write_text("# S\n" + "x" * 100, encoding="utf-8")
    with pytest.raises(LimitError) as caught:
        parse_file(big, limits=tight(source_bytes=10))
    assert caught.value.actual == big.stat().st_size


# ── nesting and amplification bombs ───────────────────────────────────────


def test_an_inline_object_nesting_bomb_is_a_limit_error_not_a_recursion_error():
    bomb = "{a: " * 5000 + "str" + "}" * 5000
    error = _limit_error(f"# S\n\n| a: {bomb} |\n|---|\n", TRUSTED_LIMITS)
    assert error.limit == "nesting_depth" and error.line == 3


def test_a_json_nesting_bomb_is_a_limit_error():
    bomb = "[" * 5000 + "]" * 5000
    error = _limit_error(f"# S\n\n| a: json |\n|---|\n| {bomb} |\n", tight(nesting_depth=16))
    assert error.limit == "nesting_depth" and error.line == 5


def test_a_quote_and_a_list_nesting_bomb_hit_the_depth_limit():
    assert _limit_error("# S\n\n" + ">" * 200 + " deep\n", tight(list_depth=8)).limit == "list_depth"
    nested = "\n".join(" " * (2 * level) + "- item" for level in range(200))
    assert _limit_error("# S\n\n" + nested + "\n", tight(list_depth=8)).limit == "list_depth"


def test_an_unclosed_backtick_cell_is_bounded_not_quadratic():
    rows = "\n".join(["more text in the same cell"] * 5000)
    error = _limit_error(f"# S\n\n| a: str |\n|---|\n| `open\n{rows}\n", tight(cell_chars=4096))
    assert error.limit == "cell_chars"


def test_a_compression_bomb_in_an_embed_is_refused_while_decoding():
    import base64
    import gzip

    bomb = base64.b64encode(gzip.compress(b"\0" * 5_000_000)).decode()
    text = f"# S\n\n```embed(bin, encoding=base64, compression=gzip)\n{bomb}\n```\n"
    document = parse(text)
    assert [i.code for i in validate(document, limits=tight(embed_bytes=1000))] == ["mdty.limit.embed_bytes"]
    assert document.datasets[0].embeds[0].size() == 5_000_000  # the trusted read is unchanged


def test_a_regex_the_screen_refuses_is_never_run():
    document = parse("# S\n\n| a: str [(a+)+$] |\n|---|\n| aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa! |\n")
    issues = validate(document, limits=UNTRUSTED_LIMITS)
    assert [i.code for i in issues] == ["mdty.regex.unsafe"]  # and no hang evaluating it


def test_a_regex_subject_over_the_cap_is_not_matched():
    value = "x" * (UNTRUSTED_LIMITS.regex_subject + 1)
    document = parse(f"# S\n\n| a: str [x+] |\n|---|\n| {value} |\n")
    assert [i.code for i in validate(document, limits=UNTRUSTED_LIMITS)] == ["mdty.limit.regex_subject"]


# ── recover mode ──────────────────────────────────────────────────────────

BAD_ROW = "# S\n\n| a: int | b: str |\n|---|---|\n| 1 | x |\n| nope | y |\n| 3 | z |\n"


def test_a_bad_row_is_an_issue_and_the_rest_still_parses():
    parsed = parse_document(BAD_ROW)
    assert parsed.document.datasets[0].rows == [[1, "x"], [3, "z"]]
    (issue,) = parsed.issues
    assert (issue.code, issue.line, issue.col) == ("mdty.type.syntax", 6, 3)
    assert not parsed.ok
    validate(parsed.document)  # and the partial document validates without raising


def test_a_wrong_cell_count_has_its_own_code():
    parsed = parse_document("# S\n\n| a: int | b: int |\n|---|---|\n| 1 |\n| 2 | 3 |\n")
    assert parsed.document.datasets[0].rows == [[2, 3]]
    assert [issue.code for issue in parsed.issues] == ["mdty.parse.row_width"]


def test_a_bad_header_costs_only_that_table():
    parsed = parse_document("# One\n\n| a: nosuchtype |\n|---|\n| 1 |\n\n# Two\n\n| b: int |\n|---|\n| 2 |\n")
    one, two = parsed.document.datasets
    assert one.columns == [] and one.rows == []
    assert two.rows == [[2]]
    assert [issue.code for issue in parsed.issues] == ["mdty.type.syntax"]
    assert parsed.issues[0].dataset == "One"


@pytest.mark.parametrize(
    ("text", "code", "line"),
    [
        ("# S\n\n<!-- never closed\n\n# T\n", "mdty.parse.comment", 3),
        ("# S\n\n```timeline\nx: a\n", "mdty.fence.unclosed", 3),
        ("# S\n\n```timeline\nnot a property\n```\n", "mdty.parse.syntax", 4),
        ("---\nformat: mdty\n\n# S\n", "mdty.parse.frontmatter", 1),
        ("```template(a)\nx: nosuchtype\n```\n\n# S\n", "mdty.type.syntax", 2),
        ("> @ui.\n\n# S\n", "mdty.parse.syntax", 1),
        ("# S\n\n```embed(nosuch syntax here)\nx\n```\n", "mdty.type.syntax", 3),
    ],
)
def test_each_recoverable_error_becomes_one_coded_located_issue(text: str, code: str, line: int):
    parsed = parse_document(text, blocks={"timeline"})
    assert [(issue.code, issue.line) for issue in parsed.issues] == [(code, line)]
    assert write_document(parsed.document)  # whatever was recovered writes


def test_what_could_not_be_read_is_kept_as_text_not_dropped():
    parsed = parse_document("# S\n\n```timeline\nnot a property\n```\n", blocks={"timeline"})
    assert "not a property" in write_document(parsed.document)


def test_recover_false_is_strict_parse_in_a_wrapper():
    with pytest.raises(MdtyTypeError):
        parse_document(BAD_ROW, recover=False)
    assert parse_document("# S\n", recover=False).ok


def test_strict_parse_still_raises_where_it_always_did():
    with pytest.raises(MdtyTypeError, match="invalid int literal 'nope'"):
        parse(BAD_ROW)


# ── fence confusion and line endings, hostile edition ─────────────────────


@pytest.mark.parametrize("payload", ["```", "````", "```\n```", "~~~", "```embed(md)\nx\n```"])
def test_a_payload_that_looks_like_a_fence_cannot_close_or_open_anything(payload: str):
    from bdutils_mdtyparse.language.embeds import Embed
    from bdutils_mdtyparse.language.models import Dataset, Document

    section = Dataset(name="S", embeds=[Embed(syntax="md", content=payload, source="fence")])
    text = write_document(Document(datasets=[section]))
    assert parse(text).datasets[0].embeds[0].content == payload


def test_fence_confusion_cannot_smuggle_a_section_or_a_row():
    text = "# S\n\n```embed(txt)\n```\n# Smuggled\n| a: int |\n```\n"
    document = parse(text)
    assert [d.name for d in document.datasets] == [
        "S",
        "Smuggled",
    ]  # the first fence closed at its first closer
    nested = "# S\n\n````embed(txt)\n```\n# Hidden\n```\n````\n"
    assert [d.name for d in parse(nested).datasets] == ["S"]


def test_a_hostile_mix_of_endings_and_separators_still_round_trips():
    text = "# S\r\n\r\nline two\x0bthree\r\rnext\n\n| a: str |\r\n|---|\r\n| x y |\r\n"
    document = parse(text)
    assert document.datasets[0].rows == [["x y"]]
    once = write_document(document)
    assert write_document(parse(once)) == once
