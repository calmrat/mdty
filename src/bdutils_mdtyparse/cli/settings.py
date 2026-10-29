"""Cached MdtySettings accessor shared across CLI command modules."""

from bdutils_mdtyparse.config import MdtySettings

_settings_cache: MdtySettings | None = None


def load_settings() -> MdtySettings:
    global _settings_cache
    if _settings_cache is None:
        _settings_cache = MdtySettings.load()
    return _settings_cache
