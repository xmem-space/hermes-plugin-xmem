"""Shared test fixtures — stub Hermes-internal modules before imports run.

The plugin's ``provider.py`` imports ``agent.memory_provider.MemoryProvider``
and ``tools.registry.tool_error``. Those modules only exist inside a real
Hermes checkout. For unit tests we register lightweight shims so the package
can be imported standalone.
"""

from __future__ import annotations

import sys
import types


def _stub_hermes_modules() -> None:
    if "agent" not in sys.modules:
        sys.modules["agent"] = types.ModuleType("agent")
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
