"""Tests for protocol versioning — ``Support`` declarations and registry gates (§10.4)."""

from __future__ import annotations

import pytest

from bdutils_mdtyparse.plugins import PluginRegistry, default_registry
from bdutils_mdtyparse.plugins.base import PluginInfo, SimplePlugin
from bdutils_mdtyparse.protocol import PROTOCOL_VERSION, Support, version_key

# ---------------------------------------------------------------------------
# Support values
# ---------------------------------------------------------------------------


def test_padded_comparison_ignores_trailing_zero_components():
    assert version_key("1.0") == version_key("1.0.0")
    assert version_key("1.1") > version_key("1.0.0")
    assert version_key("2") > version_key("1.99.99")


def test_minimum_is_open_ended():
    support = Support("1.0")
    assert support.supports("1.0.0")
    assert support.supports("1.7.3")
    assert support.supports("2.0")  # a minimum means "this and newer"
    assert not support.supports("0.9")


def test_pin_is_an_exact_range():
    support = Support("1.0", pinned="1.0.0")
    assert support.supports("1.0.0")
    assert support.supports("1.0")  # same key as 1.0.0
    assert not support.supports("1.0.1")


def test_rendering_and_json():
    assert str(Support("1.0")) == ">=1.0"
    assert str(Support("1.0", pinned="1.0.0")) == "==1.0.0"
    assert Support("1.0", pinned="1.0.0").to_jsonable() == {"minimum": "1.0", "pinned": "1.0.0"}
    assert Support("1.0").to_jsonable() == {"minimum": "1.0", "pinned": None}


def test_check_and_rejection_reasons():
    assert Support("1.0").check() is None
    assert Support("1.0", pinned="1.0.0").check() is None
    assert "needs protocol >=2.0" in Support("2.0").rejection()
    assert "pinned to 0.9.0" in Support("0.9", pinned="0.9.0").rejection()
    assert Support("1.0").rejection() is None
    assert Support("nightly").check() is not None


def test_the_default_supports_this_build():
    assert Support().supports(PROTOCOL_VERSION)
    assert Support().minimum == "1.0"


def test_invalid_versions_are_rejected():
    with pytest.raises(ValueError):
        version_key("one")
    with pytest.raises(ValueError):
        version_key("")
    assert "invalid minimum" in (Support("").check() or "")
    assert "invalid pin" in (Support("1.0", pinned="1.x").check() or "")


# ---------------------------------------------------------------------------
# Registry enforcement (§10.4)
# ---------------------------------------------------------------------------


def _plugin(plugin_id: str, support: object, target: str = "txt") -> SimplePlugin:
    return SimplePlugin(
        info=PluginInfo(id=plugin_id, title=plugin_id, support=support),  # type: ignore[arg-type]
        converters={target: lambda document, options: "ok"},
    )


def test_registry_refuses_an_incompatible_plugin():
    registry = PluginRegistry()
    with pytest.raises(ValueError, match="does not support protocol"):
        registry.register(_plugin("acme.future", Support("2.0")))


def test_registry_refuses_a_plugin_without_support_knowledge():
    registry = PluginRegistry()
    with pytest.raises(ValueError, match="no protocol support declared"):
        registry.register(_plugin("acme.unknown", None))


def test_registry_accepts_a_pinned_and_a_minimum_plugin():
    registry = PluginRegistry()
    registry.register(_plugin("acme.now", Support(PROTOCOL_VERSION), target="now"))
    registry.register(_plugin("acme.pin", Support("1.0", pinned=PROTOCOL_VERSION), target="pin"))
    assert registry.support("acme.pin") == Support("1.0", pinned=PROTOCOL_VERSION)
    assert registry.support("acme.missing") is None


def test_registry_refuses_a_malformed_range():
    registry = PluginRegistry()
    with pytest.raises(ValueError, match="invalid protocol range"):
        registry.register(_plugin("acme.bogus", Support("nightly")))


def test_entry_point_plugins_are_skipped_when_incompatible(monkeypatch):
    from bdutils_mdtyparse.plugins import registry as registry_module

    class _Entry:
        def __init__(self, plugin: SimplePlugin) -> None:
            self.name = plugin.info.id
            self._plugin = plugin

        def load(self) -> SimplePlugin:
            return self._plugin

    registry = PluginRegistry()
    entries = [
        _Entry(_plugin("acme.good", Support("1.0"), target="good")),
        _Entry(_plugin("acme.bad", Support("2.0"), target="bad")),
    ]
    monkeypatch.setattr(registry_module, "entry_points", lambda **kwargs: entries)

    assert registry.load_entry_points() == ["acme.good"]
    assert registry.get("acme.bad") is None


# ---------------------------------------------------------------------------
# Built-ins
# ---------------------------------------------------------------------------


def test_every_builtin_declares_support():
    for plugin in default_registry().plugins():
        assert plugin.info.support.supports(PROTOCOL_VERSION), plugin.info.id


def test_web_plugin_is_pinned_to_this_build():
    plugin = default_registry().get("mdty.web")
    assert plugin is not None
    assert plugin.info.support.pinned == PROTOCOL_VERSION
    assert str(plugin.info.support) == f"=={PROTOCOL_VERSION}"
