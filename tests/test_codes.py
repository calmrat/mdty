"""Every code this package can emit is declared once — in the manifest, and in SPEC §14.9.

The shared checks manifest (``bdutils_checkszero``) is where a label's policy group and its per-level
severity live; an undeclared label raises ``ChecksDataError`` when a report is built, so a new code nobody
declared would only surface at the first lint run. This suite makes it a test failure instead, and the
SPEC claim ("``codes.py`` is their one declaration", §14.9) likewise: the area of every emitted code must be
named in that section, so a new family cannot appear in code without the spec saying what it means.
"""

from __future__ import annotations

import re
from pathlib import Path

from bdutils_checkszero import MANIFEST, ChecksDataError, Group, Level, parse_label

from bdutils_mdtyparse.codes import LIMIT_CODE_PREFIX, Code, SecurityCode
from bdutils_mdtyparse.language.limits import Limit
from bdutils_mdtyparse.lint import SOURCE_RULES

SECURITY_CODES = frozenset(member.value for member in SecurityCode)

#: Every code this package can put on an :class:`~bdutils_mdtyparse.validate.Issue` — the closed enums plus
#: the open limit family. The screen's ``html.*`` codes are docsparse's (``test_lint`` binds those).
EMITTED = frozenset(
    {member.value for member in Code}
    | SECURITY_CODES
    | {f"{LIMIT_CODE_PREFIX}{member.value}" for member in Limit}
    | {code for code, *_ in SOURCE_RULES}
)

SPEC = Path(__file__).parent.parent / "SPEC.md"


def test_every_emitted_code_is_declared_in_the_shared_manifest() -> None:
    """Declared, with a group, and graded at the publish level — the door's level, where nothing is off."""
    undeclared: list[str] = []
    for code in sorted(EMITTED):
        try:
            group = MANIFEST.group_of(code)
        except ChecksDataError:
            undeclared.append(code)
            continue
        if code in SECURITY_CODES:
            assert group is Group.SAFETY
        assert MANIFEST.severity_for(code, Level.PUBLISH) is not None
    assert undeclared == []


def test_the_source_rules_use_the_declared_security_codes() -> None:
    """A rule's code is a :class:`SecurityCode` member — the rule table and the enum cannot diverge."""
    assert {code for code, *_ in SOURCE_RULES} <= SECURITY_CODES


def test_the_spec_names_every_area_it_claims_to_declare() -> None:
    """§14.9's area table is the list — a family named only in prose elsewhere does not count."""
    section = SPEC.read_text(encoding="utf-8").split("### 14.9", 1)[1].split("\n### ", 1)[0]
    assert {parse_label(code).area.value for code in EMITTED} == {"mdty"}
    table = "\n".join(line for line in section.splitlines() if line.startswith("|"))
    named = set(re.findall(r"`([a-z_]+)`", table))
    missing = sorted({code.split(".")[1] for code in EMITTED} - named)
    assert missing == [], f"families absent from the §14.9 area table: {missing}"
