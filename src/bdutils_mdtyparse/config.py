"""mdtyparse configuration management.

Settings are loaded from (in priority order):
1. CLI arguments
2. Environment variables (MDTY_ prefix)
3. ~/.bdutils/mdtyparse/config.toml (tenant home default)
4. Default values
"""

from pathlib import Path

from bdutils_corezero.paths import tenant_root
from bdutils_corezero.settings import BdutilsBaseSettings
from pydantic import Field
from pydantic_settings import SettingsConfigDict

# Canonical home data root for this project — everything mdtyparse writes
# (logs, config) lives under ~/.bdutils/mdtyparse/.
MDTY_HOME = tenant_root("mdtyparse")


class MdtySettings(BdutilsBaseSettings):
    """mdtyparse runtime configuration."""

    model_config = BdutilsBaseSettings.model_config | SettingsConfigDict(
        env_prefix="MDTY_",
        case_sensitive=False,
    )

    log_level: str = Field(default="INFO", description="App log level (MDTY_LOG_LEVEL)")
    logs_dir: Path = Field(
        default=MDTY_HOME / "logs",
        description="Directory for rotating DEBUG logs",
    )

    @classmethod
    def load(cls) -> MdtySettings:
        """Load settings from env + shared env file, falling back to defaults."""
        return cls()
