"""Built-in presentation pack — the default theme, icon set and emoji table.

This is a *provider* plugin (§10.7): it ships the resources a document gets
when it names none, and it registers through the same path as any third-party
pack — declaring ``themes``, ``icons`` and ``emojis``, which the registry
indexes.  Another plugin may add a theme (``acme.solar``), an icon set
(``acme.brand``) or more shortcodes; a document picks one by id.

Icons are SVG *inner* markup on a 24x24 grid, drawn with ``currentColor``
strokes, so a renderer wraps them once and they inherit size and colour.
Emoji are characters by shortcode, with aliases for the spellings people
actually type (``+1``, ``confetti``).
"""

from ...protocol import Support
from ...vocabulary.resources import ColorScheme, Emoji, Icon, Layout, SchemeKind, Theme
from ..base import PluginInfo, SimplePlugin

# ---------------------------------------------------------------------------
# Themes — the built-in palettes
# ---------------------------------------------------------------------------

#: The default palette: neutral slate surfaces with a blue accent, in a light
#: and a dark scheme that share one token set (light is the base, dark the
#: ``prefers-color-scheme: dark`` override).
DEFAULT_THEME = Theme(
    id="default",
    title="Default",
    summary="Neutral slate surfaces with a blue accent — light and dark schemes.",
    light=ColorScheme(
        SchemeKind.LIGHT,
        {
            "bg": "#ffffff",
            "panel": "#f8fafc",
            "text": "#1e293b",
            "muted": "#64748b",
            "border": "#e2e8f0",
            "accent": "#1c5fbf",
            "accent-text": "#ffffff",
            "positive": "#0a7d2c",
            "warning": "#b45309",
            "danger": "#b91c1c",
            "info": "#0e7490",
            "code": "#f1f5f9",
        },
    ),
    dark=ColorScheme(
        SchemeKind.DARK,
        {
            "bg": "#0f172a",
            "panel": "#1e293b",
            "text": "#e2e8f0",
            "muted": "#94a3b8",
            "border": "#334155",
            "accent": "#7ab0ff",
            "accent-text": "#0b1220",
            "positive": "#4ade80",
            "warning": "#fbbf24",
            "danger": "#f87171",
            "info": "#67e8f9",
            "code": "#111c33",
        },
    ),
)

#: A high-contrast theme for print-outs, projectors and accessibility —
#: maximum separation, no reliance on hue alone.
CONTRAST_THEME = Theme(
    id="contrast",
    title="High contrast",
    summary="Maximum separation for projectors, printing and low-vision reading.",
    light=ColorScheme(
        SchemeKind.LIGHT,
        {
            "bg": "#ffffff",
            "panel": "#ffffff",
            "text": "#000000",
            "muted": "#3f3f46",
            "border": "#000000",
            "accent": "#0b3ea8",
            "accent-text": "#ffffff",
            "positive": "#065f46",
            "warning": "#92400e",
            "danger": "#991b1b",
            "info": "#155e75",
            "code": "#f4f4f5",
        },
    ),
    dark=ColorScheme(
        SchemeKind.DARK,
        {
            "bg": "#000000",
            "panel": "#0a0a0a",
            "text": "#ffffff",
            "muted": "#d4d4d8",
            "border": "#ffffff",
            "accent": "#8ab4ff",
            "accent-text": "#000000",
            "positive": "#6ee7a8",
            "warning": "#fcd34d",
            "danger": "#fca5a5",
            "info": "#7dd3fc",
            "code": "#18181b",
        },
    ),
)

THEMES = (DEFAULT_THEME, CONTRAST_THEME)


# ---------------------------------------------------------------------------
# Layouts — how wide a section is, and how its children arrange (§10.10)
# ---------------------------------------------------------------------------

#: The built-in layouts.  ``narrow`` is the default (`DEFAULT_LAYOUT_ID`):
#: one readable column.  The CSS is emitted once per document, scoped to the
#: container class the renderer derives from the id — a layout may style its
#: container and its direct children, and nothing else.  ``--mdty-cols``
#: carries the column count from ``@ui.layout(mode=grid, columns=3)``.
LAYOUTS: tuple[Layout, ...] = (
    Layout(
        id="narrow",
        title="Narrow",
        summary="One readable column — the default page width.",
        css="max-width:780px;",
    ),
    Layout(
        id="wide",
        title="Wide",
        summary="A wider column for tables, dashboards and side-by-side blocks.",
        css="max-width:1150px;",
    ),
    Layout(
        id="full",
        title="Full bleed",
        summary="The whole viewport — for walls, embeds and long tables.",
        css="max-width:none;width:100%;",
    ),
    Layout(
        id="grid",
        title="Grid",
        summary="Sections/blocks in a grid, `columns` wide (--mdty-cols, default 2).",
        css=(
            "max-width:1150px;display:grid;"
            "grid-template-columns:repeat(var(--mdty-cols),minmax(0,1fr));"
            "gap:1rem;align-items:start;"
            "> table,.dataset>figure{grid-column:span 1;}"
        ),
    ),
    Layout(
        id="flex",
        title="Flex row",
        summary="Children side by side, wrapping — a tolerant row of blocks.",
        css=(
            "max-width:1150px;display:flex;flex-wrap:wrap;gap:1rem;align-items:flex-start;"
            "> *{flex:1 1 280px;min-width:0;}"
        ),
    ),
)


# ---------------------------------------------------------------------------
# Icons — 24x24, stroke-based, currentColor
# ---------------------------------------------------------------------------


def _icon(name: str, title: str, *shapes: str) -> Icon:
    return Icon(name=name, svg="".join(shapes), title=title)


ICONS: tuple[Icon, ...] = (
    _icon("check", "Check", '<path d="M4 12.5 9.5 18 20 6"/>'),
    _icon("x", "Cross", '<path d="M6 6l12 12M18 6 6 18"/>'),
    _icon("circle-check", "Confirmed", '<circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.5 2.5 4.5-5"/>'),
    _icon("circle-x", "Rejected", '<circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/>'),
    _icon("plus", "Add", '<path d="M12 5v14M5 12h14"/>'),
    _icon("minus", "Remove", '<path d="M5 12h14"/>'),
    _icon("dot", "Dot", '<circle cx="12" cy="12" r="4" fill="currentColor" stroke="none"/>'),
    _icon("arrow-right", "Next", '<path d="M4 12h16M13 5l7 7-7 7"/>'),
    _icon("arrow-left", "Previous", '<path d="M20 12H4M11 5l-7 7 7 7"/>'),
    _icon("arrow-up-right", "Outward", '<path d="M7 17 17 7M8 7h9v9"/>'),
    _icon("arrow-down", "Downward", '<path d="M12 4v16M5 13l7 7 7-7"/>'),
    _icon(
        "external-link",
        "External link",
        '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
    ),
    _icon("info", "Info", '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 8h.01"/>'),
    _icon("warning", "Warning", '<path d="M12 3 2 20h20Z"/><path d="M12 9v5M12 17h.01"/>'),
    _icon(
        "star",
        "Star",
        '<path d="m12 3 2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.8 6.2 20.9l1.1-6.5L2.6 9.8l6.5-.9Z"/>',
    ),
    _icon(
        "heart",
        "Heart",
        '<path d="M12 20s-7-4.4-7-9.3A4 4 0 0 1 12 7.4 4 4 0 0 1 19 10.7C19 15.6 12 20 12 20Z"/>',
    ),
    _icon("clock", "Clock", '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
    _icon(
        "calendar",
        "Calendar",
        '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/>',
    ),
    _icon("search", "Search", '<circle cx="11" cy="11" r="6"/><path d="m20 20-3.5-3.5"/>'),
    _icon("user", "Person", '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6 8-6s8 2 8 6"/>'),
    _icon(
        "users",
        "People",
        '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.5 3-5.5 6.5-5.5s6.5 2 6.5 5.5"/><path d="M16 5.2a3.5 3.5 0 0 1 0 6.6M18 20c0-2.2-.6-3.9-1.7-5"/>',
    ),
    _icon("mail", "Mail", '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3.5 7 8.5 6 8.5-6"/>'),
    _icon(
        "lock",
        "Locked",
        '<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
    ),
    _icon("shield", "Shield", '<path d="M12 3 5 6v6c0 4.4 3 7.6 7 9 4-1.4 7-4.6 7-9V6Z"/>'),
    _icon("zap", "Lightning", '<path d="M13 2 4 14h6l-1 8 9-12h-6Z"/>'),
    _icon(
        "fire",
        "Fire",
        '<path d="M12 3c3 3.5 5 6 5 9a5 5 0 0 1-10 0c0-1.6.8-3 2-4.5.5 1 1.2 1.6 2 2 .3-2.4.6-4.4 1-6.5Z"/>',
    ),
    _icon(
        "bulb",
        "Idea",
        '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9V16h7v-2.1A6 6 0 0 0 12 3Z"/>',
    ),
    _icon(
        "globe",
        "Globe",
        '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3c2.5 2.4 3.8 5.4 3.8 9S14.5 18.6 12 21c-2.5-2.4-3.8-5.4-3.8-9S9.5 5.4 12 3Z"/>',
    ),
    _icon("download", "Download", '<path d="M12 4v11M7 11l5 5 5-5"/><path d="M4 20h16"/>'),
    _icon("play", "Play", '<path d="M8 5.5v13l11-6.5Z"/>'),
    _icon("flag", "Flag", '<path d="M6 21V4"/><path d="M6 5h11l-2 4 2 4H6"/>'),
    _icon("tag", "Tag", '<path d="M3 12V4h8l9 9-8 8Z"/><circle cx="7.5" cy="8" r="1.5"/>'),
    _icon("file", "Document", '<path d="M6 3h8l4 4v14H6Z"/><path d="M14 3v5h4"/>'),
    _icon("folder", "Folder", '<path d="M3 6h6l2 2h10v11H3Z"/>'),
    _icon("bookmark", "Bookmark", '<path d="M7 3h10v18l-5-4-5 4Z"/>'),
    _icon("chart", "Chart", '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>'),
    _icon("code", "Code", '<path d="m9 8-5 4 5 4M15 8l5 4-5 4"/>'),
    _icon(
        "eye",
        "View",
        '<path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Z"/><circle cx="12" cy="12" r="2.5"/>',
    ),
    _icon(
        "bolt-circle", "Quick action", '<circle cx="12" cy="12" r="9"/><path d="M13 7 9 13h3l-1 4 4-6h-3Z"/>'
    ),
)


# ---------------------------------------------------------------------------
# Emoji — shortcodes, with the aliases people actually type
# ---------------------------------------------------------------------------


def _e(name: str, char: str, title: str, *aliases: str) -> Emoji:
    return Emoji(name=name, char=char, title=title, aliases=aliases)


EMOJIS: tuple[Emoji, ...] = (
    # faces & feelings
    _e("grinning", "\U0001f600", "Grinning"),
    _e("smile", "\U0001f604", "Smile"),
    _e("joy", "\U0001f602", "Tears of joy"),
    _e("laughing", "\U0001f606", "Laughing", "satisfied"),
    _e("wink", "\U0001f609", "Wink"),
    _e("thinking", "\U0001f914", "Thinking"),
    _e("neutral", "\U0001f610", "Neutral"),
    _e("unamused", "\U0001f612", "Unamused"),
    _e("cry", "\U0001f622", "Crying"),
    _e("angry", "\U0001f620", "Angry"),
    _e("open-mouth", "\U0001f62e", "Surprised"),
    _e("sunglasses", "\U0001f60e", "Cool"),
    _e("smiling-hearts", "\U0001f970", "Adoring", "love"),
    _e("partying", "\U0001f973", "Partying"),
    _e("shrug", "\U0001f937", "Shrug"),
    _e("facepalm", "\U0001f926", "Facepalm"),
    # hands & people
    _e("wave", "\U0001f44b", "Wave"),
    _e("thumbsup", "\U0001f44d", "Thumbs up", "+1"),
    _e("thumbsdown", "\U0001f44e", "Thumbs down", "-1"),
    _e("clap", "\U0001f44f", "Applause"),
    _e("pray", "\U0001f64f", "Thanks", "thanks"),
    _e("muscle", "\U0001f4aa", "Strong"),
    _e("hand", "\u270b", "Raised hand"),
    _e("ok-hand", "\U0001f44c", "OK", "ok"),
    _e("eyes", "\U0001f440", "Eyes"),
    _e("brain", "\U0001f9e0", "Brain"),
    # symbols & status
    _e("heart", "\u2764\ufe0f", "Heart"),
    _e("fire", "\U0001f525", "Fire"),
    _e("star", "\u2b50", "Star"),
    _e("sparkles", "\u2728", "Sparkles"),
    _e("rocket", "\U0001f680", "Rocket"),
    _e("boom", "\U0001f4a5", "Explosion"),
    _e("zap", "\u26a1", "Lightning"),
    _e("bulb", "\U0001f4a1", "Idea"),
    _e("bell", "\U0001f514", "Bell"),
    _e("tada", "\U0001f389", "Celebration", "confetti"),
    _e("check", "\u2705", "Check", "heavy_check_mark"),
    _e("x", "\u274c", "Cross"),
    _e("warning", "\u26a0\ufe0f", "Warning", "warn"),
    _e("info", "\u2139\ufe0f", "Info"),
    _e("question", "\u2753", "Question"),
    _e("exclamation", "\u2757", "Exclamation"),
    _e("plus", "\u2795", "Plus"),
    _e("minus", "\u2796", "Minus"),
    _e("recycle", "\u267b\ufe0f", "Recycle"),
    _e("lock", "\U0001f512", "Locked"),
    _e("unlock", "\U0001f513", "Unlocked"),
    _e("key", "\U0001f511", "Key"),
    _e("shield", "\U0001f6e1\ufe0f", "Shield"),
    _e("gear", "\u2699\ufe0f", "Settings"),
    _e("wrench", "\U0001f527", "Tool"),
    _e("hammer", "\U0001f528", "Build"),
    _e("bug", "\U0001f41b", "Bug"),
    _e("package", "\U0001f4e6", "Package"),
    _e("gem", "\U0001f48e", "Gem"),
    _e("crown", "\U0001f451", "Crown"),
    _e("trophy", "\U0001f3c6", "Trophy"),
    _e("medal", "\U0001f3c5", "Medal"),
    _e("target", "\U0001f3af", "Target"),
    _e("money", "\U0001f4b0", "Money"),
    _e("chart-up", "\U0001f4c8", "Trending up"),
    _e("chart-down", "\U0001f4c9", "Trending down"),
    # objects & documents
    _e("calendar", "\U0001f4c5", "Calendar"),
    _e("clock", "\U0001f552", "Clock"),
    _e("hourglass", "\u231b", "Hourglass"),
    _e("bookmark", "\U0001f516", "Bookmark"),
    _e("paperclip", "\U0001f4ce", "Paperclip"),
    _e("pushpin", "\U0001f4cc", "Pin"),
    _e("link", "\U0001f517", "Link"),
    _e("memo", "\U0001f4dd", "Memo"),
    _e("book", "\U0001f4d8", "Book"),
    _e("mail", "\u2709\ufe0f", "Mail"),
    _e("phone", "\U0001f4f1", "Phone"),
    _e("desktop", "\U0001f5a5\ufe0f", "Desktop"),
    _e("floppy", "\U0001f4be", "Disk"),
    # nature & places
    _e("sun", "\u2600\ufe0f", "Sun"),
    _e("moon", "\U0001f319", "Moon"),
    _e("cloud", "\u2601\ufe0f", "Cloud"),
    _e("rain", "\U0001f327\ufe0f", "Rain"),
    _e("snow", "\u2744\ufe0f", "Snow"),
    _e("wave-water", "\U0001f30a", "Water wave", "ocean"),
    _e("earth", "\U0001f30d", "Earth"),
    _e("mountain", "\u26f0\ufe0f", "Mountain"),
    _e("tree", "\U0001f333", "Tree"),
    _e("seedling", "\U0001f331", "Seedling"),
    _e("leaf", "\U0001f343", "Leaf"),
    _e("bee", "\U0001f41d", "Bee"),
    _e("butterfly", "\U0001f98b", "Butterfly"),
    _e("dog", "\U0001f436", "Dog"),
    _e("cat", "\U0001f431", "Cat"),
    _e("bird", "\U0001f426", "Bird"),
    _e("fish", "\U0001f41f", "Fish"),
    # food
    _e("coffee", "\u2615", "Coffee"),
    _e("pizza", "\U0001f355", "Pizza"),
    _e("cake", "\U0001f370", "Cake"),
    _e("beer", "\U0001f37a", "Beer"),
    _e("apple", "\U0001f34e", "Apple"),
    _e("banana", "\U0001f34c", "Banana"),
    _e("carrot", "\U0001f955", "Carrot"),
    # arrows & directions
    _e("arrow-right", "\u27a1\ufe0f", "Right arrow"),
    _e("arrow-left", "\u2b05\ufe0f", "Left arrow"),
    _e("arrow-up", "\u2b06\ufe0f", "Up arrow"),
    _e("arrow-down", "\u2b07\ufe0f", "Down arrow"),
    _e("flag", "\U0001f6a9", "Flag"),
    _e("white-flag", "\U0001f3f3\ufe0f", "White flag", "done-flag"),
)

PLUGIN = SimplePlugin(
    info=PluginInfo(
        id="mdty.theme",
        title="Default theme, glyphs and layouts",
        summary="The built-in palettes (default, contrast), a 24x24 icon set, an emoji table and the layouts.",
        support=Support("1.0"),
    ),
    themes=THEMES,
    icons=ICONS,
    emojis=EMOJIS,
    layouts=LAYOUTS,
)


__all__ = ["CONTRAST_THEME", "DEFAULT_THEME", "EMOJIS", "ICONS", "LAYOUTS", "PLUGIN", "THEMES"]
