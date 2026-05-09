"""Smoke tests that don't need the xmem server.

These confirm the module loads, schemas are well-formed, and config is
read correctly. Provider methods that hit the network are *not* called.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _stub_hermes_modules():
    """Provide minimal stubs for the Hermes-internal imports used by the plugin.

    The plugin imports ``agent.memory_provider.MemoryProvider`` and
    ``tools.registry.tool_error``. When tested standalone (no Hermes checkout),
    we register lightweight shims under those names so the provider module
    can be imported.
    """
    import types

    if "agent" not in sys.modules:
        agent_mod = types.ModuleType("agent")
        sys.modules["agent"] = agent_mod
    if "agent.memory_provider" not in sys.modules:
        mp_mod = types.ModuleType("agent.memory_provider")

        class _StubMemoryProvider:
            @property
            def name(self) -> str:  # pragma: no cover
                return ""

            def is_available(self) -> bool:  # pragma: no cover
                return False

            def initialize(self, session_id, **kwargs):  # pragma: no cover
                pass

            def get_tool_schemas(self):  # pragma: no cover
                return []

        mp_mod.MemoryProvider = _StubMemoryProvider
        sys.modules["agent.memory_provider"] = mp_mod

    if "tools" not in sys.modules:
        sys.modules["tools"] = types.ModuleType("tools")
    if "tools.registry" not in sys.modules:
        reg_mod = types.ModuleType("tools.registry")
        reg_mod.tool_error = lambda msg, **kw: '{"error": "%s"}' % msg
        reg_mod.tool_result = lambda payload, **kw: payload
        sys.modules["tools.registry"] = reg_mod


_stub_hermes_modules()

from plugins.memory.xmem import provider  # noqa: E402


def test_module_imports_clean():
    assert hasattr(provider, "XmemMemoryProvider")
    assert hasattr(provider, "_load_config")


def test_all_tool_schemas_have_required_fields():
    for schema in provider._ALL_SCHEMAS:
        assert "name" in schema
        assert "description" in schema
        assert "parameters" in schema
        assert isinstance(schema["parameters"], dict)
        assert schema["parameters"].get("type") == "object"


def test_tool_names_namespaced():
    names = {s["name"] for s in provider._ALL_SCHEMAS}
    assert all(n.startswith("xmem_") for n in names), names
    assert {
        "xmem_remember", "xmem_recall", "xmem_graphrag",
        "xmem_bulletin", "xmem_scan", "xmem_dream", "xmem_health",
    }.issubset(names)


def test_load_config_defaults(monkeypatch):
    for var in ("XMEM_API_KEY", "XMEM_API_URL", "XMEM_AGENT_ID",
                "XMEM_WORKSPACE", "XMEM_AUTO_CAPTURE", "XMEM_BULLETIN",
                "XMEM_RESCAN_HOURS", "XMEM_CAPTURE_MIN_LENGTH"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(provider.Path, "exists", lambda self: False)

    cfg = provider._load_config()
    assert cfg["api_url"] == "https://api.xmem.space"
    assert cfg["api_key"] == ""
    assert cfg["auto_capture"] is True
    assert cfg["bulletin"] is True
    assert cfg["rescan_hours"] == 2.0


def test_provider_is_available_requires_api_key(monkeypatch):
    monkeypatch.setenv("XMEM_API_KEY", "")
    p = provider.XmemMemoryProvider()
    assert p.is_available() is False

    monkeypatch.setenv("XMEM_API_KEY", "xm_test_dummy")
    p2 = provider.XmemMemoryProvider()
    assert p2.is_available() is True
    assert p2.name == "xmem"
