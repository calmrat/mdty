"""Which fences are structure — the one place the parser learns the registered block ids.

A fenced code block is *structure* only when its info string is ``embed(…)``, ``template(…)``,
``include(…)`` or the id of a **registered block** (SPEC §2.4); every other fence is a prose code
block and belongs to the surrounding text. Which ids are blocks is the plugin registry's
knowledge, and the registry sits above the language layer, so the parser takes the set as a
parameter and this module — a root module, which may reach every layer — supplies the default.
"""

from collections.abc import Collection


def registered_block_ids() -> frozenset[str]:
    """The block ids of the standard plugin set (plus every entry-point plugin), from the cached registry."""
    from .plugins import default_registry  # lazy: the registry imports the language layer

    return frozenset(block.id for block in default_registry().blocks())


def resolve_block_ids(blocks: Collection[str] | None) -> frozenset[str]:
    """*blocks* when the caller supplied them, else the default registry's."""
    return frozenset(blocks) if blocks is not None else registered_block_ids()


__all__ = ["registered_block_ids", "resolve_block_ids"]
