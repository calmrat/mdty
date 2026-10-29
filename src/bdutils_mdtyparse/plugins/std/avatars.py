"""Standard avatar pack — ``@ui.avatar``, the entity kinds and the pure providers (§10.7).

An *avatar* is the small image that makes an entity recognisable in a table or a card: a person's
photo, an organization's logo, a generated mark for a thing that has none. A document asks for one
with an annotation on the column that names the entity::

    | holder: str @ui.avatar(kind=contact, src=photo, hash=gravatar) | photo: str? | gravatar: str? |

and the renderer resolves it **row by row** through a chain of *providers* — the row's own image
first, then identity services, then the kind's generated art, and always, last, offline initials, so
no entity renders without one:

``src``       the row's explicit image (``https://…`` or a ``data:image/…`` URI)
``gravatar``  Gravatar from a precomputed MD5 *hash* column (never an email) — ``d=404``, so a person
              without one falls through to the next layer instead of showing Gravatar's art
``favicon``   the Google favicon CDN for a ``domain`` column (same URL the platform's ``@osslc/favicon`` and
              scrapezero build)
``dicebear``  DiceBear's per-kind collection, seeded by the entity (same URL as the portal's
              ``dicebearAvatar``)
``initials``  a self-contained SVG ``data:`` URI — deterministic colour, one or two letters; offline
              and the guaranteed last resort

A host adds providers through the plugin API (a Logo.dev brand-logo provider, a blob-cached avatar
store …): they are pure URL builders registered under their own id and named in a chain. Remote
providers are skipped in an ``offline`` request (untrusted documents, ``avatar_network=False``).

The entity kinds mirror the portal's ``entityAvatarCollections`` (and the platform's per-tenant
``EntityKindConfig.avatar_collection``): a host re-skins a kind by registering one under a new id.
"""

import hashlib
import re
from urllib.parse import quote, urlsplit

from ...protocol import Support
from ...vocabulary.concepts import Concept, Param, ParamKind
from ...vocabulary.resources import Avatar, AvatarKind, AvatarProvider, AvatarRequest
from ..base import PluginInfo, SimplePlugin

DICEBEAR_BASE = "https://api.dicebear.com/9.x"
GRAVATAR_BASE = "https://www.gravatar.com/avatar"
GOOGLE_FAVICON = "https://t1.gstatic.com/faviconV2"

_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_SAFE_IMAGE_URI = re.compile(r"^(https://|data:image/(png|jpeg|gif|webp|svg\+xml)[;,])", re.IGNORECASE)
_SEED_UNSAFE = re.compile(r"[^a-zA-Z0-9_-]")


# -- kinds -------------------------------------------------------------------------------


def _kind(kind_id: str, collection: str, shape: str = "rounded") -> AvatarKind:
    return AvatarKind(kind_id, kind_id.replace("_", " ").title(), collection, shape)


#: Mirrors ``entityAvatarCollections`` (uiux ``entity-tokens.ts``) with snake_case platform entity types,
#: plus the generic ``person`` / ``group`` kinds a document with no platform entity can use.
KINDS: tuple[AvatarKind, ...] = (
    _kind("person", "adventurer", "circle"),
    _kind("contact", "adventurer", "circle"),
    _kind("contributor", "micah", "circle"),
    _kind("actor", "bottts", "circle"),
    _kind("user", "initials", "circle"),
    _kind("account", "initials", "circle"),
    _kind("team", "initials"),
    _kind("group", "shapes"),
    _kind("committee", "shapes"),
    _kind("organization", "initials"),
    _kind("event", "rings"),
    _kind("ticket", "fun-emoji"),
    _kind("paper", "glass"),
    _kind("paper_category", "glass"),
    _kind("theme", "shapes"),
    _kind("product", "bottts"),
    _kind("product_line", "bottts"),
    _kind("product_profile", "bottts"),
    _kind("product_variant", "bottts"),
    _kind("release", "shapes"),
    _kind("repository", "identicon"),
    _kind("engagement", "thumbs"),
    _kind("campaign", "gridy"),
    _kind("campaign_strategy", "gridy"),
    _kind("campaign_wave", "gridy"),
    _kind("support_agreement", "shapes"),
    _kind("opportunity", "shapes"),
    _kind("task", "initials"),
    _kind("contract", "initials"),
    _kind("note", "icons"),
    _kind("activity", "icons"),
    _kind("occasion", "icons"),
    _kind("conference_room", "shapes"),
    _kind("conference_session", "micah"),
    _kind("conference_sponsorship", "initials"),
    _kind("email", "initials"),
    _kind("message", "initials"),
    _kind("domain", "shapes"),
    _kind("link", "shapes"),
    _kind("identity", "identicon"),
    _kind("contact_group", "initials"),
    _kind("loomio", "initials"),
)


# -- providers ---------------------------------------------------------------------------


def _seed_of(request: AvatarRequest) -> str:
    return (request.seed or request.name or request.kind).strip()


def _safe_seed(seed: str, fallback: str) -> str:
    """The seed as the portal's ``dicebearAvatar`` sanitises it (so both build the same URL)."""
    raw = (seed.strip() or fallback)[:64] or "entity"
    safe = _SEED_UNSAFE.sub("-", raw)
    safe = re.sub(r"-+", "-", safe).strip("-")
    return safe or fallback


def host_of(value: str) -> str:
    """A bare lower-case host from a domain, URL or ``user@host`` — ``''`` when there is none."""
    text = value.strip().lower()
    if not text:
        return ""
    if "@" in text and "/" not in text:
        text = text.rsplit("@", 1)[1]
    host = urlsplit(text if "://" in text else f"//{text}").hostname or ""
    return host.removeprefix("www.")


def src_provider(request: AvatarRequest, kind: AvatarKind | None) -> Avatar | None:
    """The row's own image: an ``https://`` URL or an image ``data:`` URI (anything else is refused)."""
    src = request.src.strip()
    if not src or not _SAFE_IMAGE_URI.match(src):
        return None
    return Avatar(src, "src", network=not src.lower().startswith("data:"))


def gravatar_provider(request: AvatarRequest, kind: AvatarKind | None) -> Avatar | None:
    """Gravatar for a precomputed MD5 hash; ``d=404`` so a missing image falls through, not to Gravatar art."""
    digest = request.gravatar_hash.strip().lower()
    if not _HEX32.match(digest):
        return None
    return Avatar(f"{GRAVATAR_BASE}/{digest}?s={min(512, max(16, request.size * 2))}&d=404", "gravatar", True)


def favicon_provider(request: AvatarRequest, kind: AvatarKind | None) -> Avatar | None:
    """The Google favicon CDN for the row's domain — the platform-wide favicon URL shape."""
    host = host_of(request.domain)
    if not host or "." not in host:
        return None
    size = min(256, max(16, request.size * 4))
    url = (
        f"{GOOGLE_FAVICON}?client=SOCIAL&type=FAVICON&fallback_opts=TYPE%2CSIZE%2CURL"
        f"&url=https%3A%2F%2F{quote(host, safe='')}&size={size}"
    )
    return Avatar(url, "favicon", True)


def dicebear_provider(request: AvatarRequest, kind: AvatarKind | None) -> Avatar | None:
    """DiceBear art from the kind's collection, seeded by the entity (the portal's ``dicebearAvatar`` URL)."""
    collection = kind.collection if kind is not None else "initials"
    seed = _safe_seed(_seed_of(request), request.kind or "entity")
    return Avatar(
        f"{DICEBEAR_BASE}/{quote(collection, safe='')}/svg?seed={quote(seed, safe='')}", "dicebear", True
    )


def initials_of(name: str) -> str:
    """One or two letters standing for *name* (first letters of the first two words; ``?`` when empty)."""
    words = [w for w in re.split(r"[\s._]+", name.strip()) if w and w[0].isalnum()]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def initials_svg(name: str, seed: str, *, shape: str = "circle") -> str:
    """A self-contained avatar SVG: deterministic hue from *seed*, initials in white."""
    hue = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16) % 360
    letters = initials_of(name or seed)
    rx = 32 if shape == "circle" else 12
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
        f'<rect width="64" height="64" rx="{rx}" fill="hsl({hue},52%,40%)"/>'
        '<text x="32" y="32" dy=".35em" text-anchor="middle" font-family="system-ui,sans-serif" '
        f'font-size="26" font-weight="600" fill="#fff">{letters}</text></svg>'
    )


def initials_provider(request: AvatarRequest, kind: AvatarKind | None) -> Avatar:
    """Offline last resort — always resolves (a ``data:`` URI, no network)."""
    svg = initials_svg(request.name, _seed_of(request), shape=kind.shape if kind else "circle")
    return Avatar("data:image/svg+xml;charset=utf-8," + quote(svg, safe="/:=,;'()"), "initials", False)


PROVIDERS: tuple[AvatarProvider, ...] = (
    AvatarProvider(
        "src", "Explicit image", src_provider, "The row's own image URL or data: URI.", network=False
    ),
    AvatarProvider("gravatar", "Gravatar", gravatar_provider, "From a precomputed MD5 hash column."),
    AvatarProvider("favicon", "Favicon", favicon_provider, "Google favicon CDN for a domain column."),
    AvatarProvider(
        "dicebear", "DiceBear", dicebear_provider, "Generated art from the entity kind's collection."
    ),
    AvatarProvider(
        "initials",
        "Initials",
        initials_provider,
        "Offline SVG initials — the guaranteed fallback.",
        network=False,
    ),
)

# `src` is `network=False` as a *provider* (it also serves data: URIs offline); a remote URL it yields is
# still flagged `network=True` on the Avatar, which `Resources.avatars` refuses in an offline request.


# -- the concept -------------------------------------------------------------------------

AVATAR_CONCEPT = Concept(
    id="ui.avatar",
    title="Avatar",
    summary=(
        "An entity's avatar beside its label: the row's own image, identity services (Gravatar, favicon/logo "
        "CDNs), the kind's DiceBear art, then offline initials — resolved row by row (§10.7)."
    ),
    params=(
        Param(
            "kind",
            ParamKind.STR,
            "Entity kind (`contact`, `organization`, …): picks the generated look",
            default="user",
        ),
        Param("src", ParamKind.COLUMN, "Column with an explicit image URL or data: URI"),
        Param(
            "hash",
            ParamKind.COLUMN,
            "Column with the MD5 hex of the contact's email (Gravatar) — never the email",
        ),
        Param("domain", ParamKind.COLUMN, "Column with an organization's domain/URL (favicon, logo)"),
        Param(
            "seed", ParamKind.COLUMN, "Column that makes a generated avatar stable (default: the cell itself)"
        ),
        Param(
            "providers",
            ParamKind.STR,
            "Comma-separated provider ids, best first (default: src,gravatar,logodev,favicon,dicebear,initials)",
        ),
        Param("size", ParamKind.INT, "Rendered size in pixels", default="24"),
        Param(
            "shape",
            ParamKind.ENUM,
            "Frame: the kind's own, or forced",
            choices=("auto", "circle", "rounded"),
            default="auto",
        ),
    ),
)

HIDDEN_CONCEPT = Concept(
    id="ui.hidden",
    title="Hidden column",
    summary=(
        "A column the table keeps as data but does not show — the image/hash/domain a neighbouring "
        "`@ui.avatar` reads, an id a link is built from."
    ),
)

PLUGIN = SimplePlugin(
    info=PluginInfo(
        id="mdty.avatars",
        title="Avatars",
        summary="@ui.avatar, entity kinds and the standard providers: src, gravatar, favicon, dicebear, initials.",
        support=Support("1.0"),
    ),
    concepts=(AVATAR_CONCEPT, HIDDEN_CONCEPT),
    avatar_providers=PROVIDERS,
    avatar_kinds=KINDS,
)

__all__ = [
    "AVATAR_CONCEPT",
    "DICEBEAR_BASE",
    "HIDDEN_CONCEPT",
    "KINDS",
    "PLUGIN",
    "PROVIDERS",
    "host_of",
    "initials_of",
    "initials_svg",
]
