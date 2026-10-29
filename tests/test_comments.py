"""Tests for comments — ``%%`` line comments and ``<!-- … -->`` blocks (§7)."""

from __future__ import annotations

import pytest

from bdutils_mdtyparse.exceptions import MdtyParseError
from bdutils_mdtyparse.language.parser import parse

DOCUMENT = """%% leading comment
<!-- one-line block comment -->
<!-- a multi-line
     block comment -->
> format: mdty
> version: 1.0
> %% comment inside the metadata block
> count: 1

%% comment between datasets

# T

| a: int | b: str |
|--------|--------|
| 1      | %% not a comment, this is data |

```timeline
# a hash comment
%% a percent comment
<!-- a comment
     spanning lines -->
x: a
```
"""


def test_document_level_comments_are_ignored():
    ds = parse(DOCUMENT).datasets[0]
    assert ds.name == "T"
    assert len(ds.rows) == 1
    assert ds.metadata is not None
    assert ds.metadata.count == 1


def test_comment_markers_inside_a_cell_are_data():
    ds = parse(DOCUMENT).datasets[0]
    assert ds.rows[0][1] == "%% not a comment, this is data"


def test_comments_inside_a_block_body_are_ignored():
    block = parse(DOCUMENT).datasets[0].blocks[0]
    assert block.properties == {"x": "a"}
    # The raw body still carries the comments — renderers may want the source.
    assert "# a hash comment" in block.body


def test_html_comment_may_share_a_line_with_a_property():
    ds = parse("# T\n\n```timeline\n<!-- note --> x: a\n```\n").datasets[0]
    assert ds.blocks[0].properties == {"x": "a"}


def test_unterminated_html_comment_is_a_parse_error():
    # §7: swallowing the rest of the document silently is the failure mode the
    # rule exists to prevent — an unclosed marker must be reported.
    with pytest.raises(MdtyParseError, match="unclosed"):
        parse("<!-- open\n# Not a dataset\n")


def test_unterminated_html_comment_in_a_block_body_is_a_parse_error():
    with pytest.raises(MdtyParseError, match="unclosed"):
        parse("# T\n\n```timeline\n<!-- open\nx: a\n```\n")
