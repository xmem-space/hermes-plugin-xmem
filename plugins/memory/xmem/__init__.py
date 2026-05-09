"""xmem memory plugin for Hermes Agent.

Graph-based long-term memory for AI agents. Triple-ingest (artifacts +
attachments + graph), workspace deep-scan, GraphRAG multi-hop search,
auto-capture from conversations, scheduled dream-mode consolidation.

Backend: REST API at https://api.xmem.space (DBaaS, multi-tenant).
Auth:    API key (xm_live_* / xm_test_*).

Config (env vars / ``$HERMES_HOME/xmem.json``):
  XMEM_API_KEY      — required; xm_live_* / xm_test_* / mt_live_* (legacy)
  XMEM_API_URL      — default https://api.xmem.space
  XMEM_AGENT_ID     — default: profile name (e.g. ``coder``)
  XMEM_WORKSPACE    — default: $HERMES_HOME (root for deep-scan)
  XMEM_AUTO_CAPTURE — default true (server-side LLM extraction per turn)
  XMEM_BULLETIN     — default true (inject bulletin into system prompt)
  XMEM_RESCAN_HOURS — default 2 (workspace re-scan interval)

Adapted from the OpenClaw plugin (xmem-space/plugin-openclaw).
Copyright (c) psifactory LLC. MIT licensed.
"""

from __future__ import annotations

from plugins.memory.xmem.provider import XmemMemoryProvider


def register(ctx) -> None:
    """Plugin entry point — register xmem as a memory provider."""
    ctx.register_memory_provider(XmemMemoryProvider())


__all__ = ["XmemMemoryProvider", "register"]
