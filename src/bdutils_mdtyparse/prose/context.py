"""State shared by the prose block and inline parsers: options, profile, limits, budget, findings, nodes.

The budget is the pathologically-nested-input guard: every loop ticks it and it raises once the
``ops`` bound of the running :class:`~bdutils_mdtyparse.language.limits.ParseLimits` is spent, so a
hostile document raises a located ``mdty.limit.ops`` error instead of hanging.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from ..codes import Severity
from ..exceptions import LimitError
from ..language.issue import Issue
from ..language.limits import Limit, ParseLimits
from .dom import Element, Tag, element
from .profile import ProseProfile

#: A heading offset shifts h1 down by at most this many levels (h6 is the floor).
MAX_HEADING_OFFSET = 5

__all__ = ["Ctx", "ImageMode", "ProseOptions", "SoftBreak", "WorkBudget"]


class SoftBreak(StrEnum):
    """What a single newline inside a paragraph becomes."""

    BR = "br"  # a line break, as the platform's copy is written (one line per line)
    SPACE = "space"  # CommonMark: the paragraph reflows


class ImageMode(StrEnum):
    """What ``![alt](url)`` becomes."""

    ALT = "alt"  # the alt text only: no remote or embedded content (the platform's emoji-image degrade)
    KEEP = "keep"  # an img element, for the profile's image schemes only


@dataclass(frozen=True)
class ProseOptions:
    """Rendering switches (the defaults match the platform's copy)."""

    heading_offset: int = 0  # added to every heading level, clamped to h6 (a section heading under an h1)
    soft_breaks: SoftBreak = SoftBreak.BR
    autolink: bool = True  # bare http(s) URLs and email addresses become links
    images: ImageMode = ImageMode.ALT
    allow_relative_links: bool = False  # a scheme-less link target is refused unless this is set

    def __post_init__(self) -> None:
        if not 0 <= self.heading_offset <= MAX_HEADING_OFFSET:
            msg = f"heading_offset must be between 0 and {MAX_HEADING_OFFSET}"
            raise ValueError(msg)


class WorkBudget:
    """A work counter: ``tick`` raises once the ``ops`` bound is spent."""

    __slots__ = ("_left", "_total")

    def __init__(self, limits: ParseLimits) -> None:
        self._total = limits.ops
        self._left = limits.ops

    def tick(self, n: int = 1) -> None:
        self._left -= n
        if self._left < 0:
            raise LimitError(Limit.OPS.value, self._total)


@dataclass
class Ctx:
    options: ProseOptions
    profile: ProseProfile
    limits: ParseLimits
    budget: WorkBudget
    warnings: list[Issue] = field(default_factory=list)
    raw_html: int = 0
    nodes: int = 0
    _seen: set[tuple[str, str]] = field(default_factory=set)

    def warn(self, code: str, message: str) -> None:
        """Record a warning once per distinct message."""
        key = (code, message)
        if key not in self._seen:
            self._seen.add(key)
            self.warnings.append(
                Issue(
                    severity=Severity.WARNING.value,
                    dataset=None,
                    column=None,
                    row=None,
                    message=message,
                    code=code,
                )
            )

    def mk(self, tag: Tag, children: Sequence[Element | str] = (), **attrs: str) -> Element:
        """Build an element, counting it against the ``prose_nodes`` bound."""
        self.nodes += 1
        self.limits.check(Limit.PROSE_NODES, self.nodes)
        return element(tag, children, **attrs)
