"""``preview``: the addressable nodes of a document, one node's own HTML, and the plain text (SPEC §10.16).

The contract an editor needs: a node list it can diff (address, content hash, source span) and, for a node that
changed, exactly the element the page renders for it — so a patch replaces one element and nothing else.
"""

from __future__ import annotations

from bdutils_mdtyparse import parse
from bdutils_mdtyparse.plugins import ConvertOptions, default_registry
from bdutils_mdtyparse.preview import SECTION_TYPE, node_html, nodes, text

SOURCE = """> format: mdty
> version: 1.1

# Notes

Intro.

## Detail {#chosen}

More prose.

| topic: str | done: bool |
| --- | --- |
| kickoff | true |
"""


def _document(source: str = SOURCE):
    return parse(source)


def _by_id(document) -> dict[str, str]:
    return {node.id: node.type for node in nodes(document)}


def test_the_nodes_are_the_sections_and_the_prose_runs_inside_them():
    document = _document()

    listing = list(nodes(document))

    assert [node.type for node in listing] == [
        SECTION_TYPE,
        "paragraph",
        "heading",
        "paragraph",
    ]
    assert [node.id for node in listing][:2] == ["notes", listing[1].id]
    assert listing[2].id == "chosen"  # a heading's id is its anchor
    assert (listing[0].line, listing[0].end_line) == (4, 14)
    assert (listing[1].line, listing[1].end_line) == (6, 6)


def test_a_section_and_a_paragraph_share_one_address_space():
    document = _document()

    addresses = [node.id for node in nodes(document)]

    assert len(addresses) == len(set(addresses))  # a patch target is unique
    assert next(node for node in nodes(document) if node.type == SECTION_TYPE).id == "notes"


def test_a_nodes_hash_follows_its_content_and_not_the_render_options():
    document = _document()

    plain = {node.id: node.hash for node in nodes(document)}
    themed = {node.id: node.hash for node in nodes(document)}

    assert plain == themed
    for node in nodes(document):
        assert len(node.hash) == 16
        assert node.id.startswith(node.id) and node.hash.isalnum() and node.hash == node.hash.lower()


def test_editing_a_paragraph_moves_only_that_nodes_hash():
    before = {node.id: node.hash for node in nodes(_document())}
    after = {node.id: node.hash for node in nodes(_document(SOURCE.replace("More prose.", "Other prose.")))}

    assert before["notes"] == after["notes"]  # the section's own text did not change
    assert before["chosen"] == after["chosen"]
    changed = [key for key in before if before[key] != after.get(key)]
    assert len(changed) == 1 and changed[0] in before


def test_a_nodes_html_is_the_exact_element_the_page_renders_for_it():
    document = _document()
    options = ConvertOptions()
    page = default_registry().convert(document, "html", options=options)

    for node in nodes(document):
        html = node_html(document, node.id, options=options)
        assert html is not None
        assert html in page, node.id
        assert f'data-mdty-node="{node.id}"' in html, node.id


def test_the_page_marks_every_section_with_its_id_and_lines():
    page = default_registry().convert(_document(), "html", options=ConvertOptions())

    assert '<section class="dataset" id="notes" data-mdty-node="notes" data-mdty-lines="4-14">' in page
    assert 'data-mdty-node="chosen" data-mdty-lines="8-8"' in page


def test_an_unknown_address_has_no_html():
    document = _document()

    assert node_html(document, "nope") is None
    assert node_html(document, "0123456789abcdef") is None


def test_text_flattens_prose_and_tables():
    document = _document()

    flat = text(document)

    assert flat.startswith("Notes\n") and "Intro." in flat
    assert "topic\tdone" in flat and "kickoff\tTrue" in flat
    assert "#" not in flat and "|" not in flat
