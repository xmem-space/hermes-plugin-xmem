# Submission Plan: Bundled `xmem` MemoryProvider for Hermes Agent

## Goal

Add `plugins/memory/xmem/` to upstream `NousResearch/hermes-agent` as a
**bundled memory provider**, joining `byterover`, `mem0`, `honcho`,
`supermemory`, `hindsight`, `holographic`, `openviking`, and `retaindb`.

## Status

- Live + tested in this repo: <https://github.com/xmem-space/hermes-plugin-xmem>
- E2E roundtrip against `https://api.xmem.space`: **7/8 endpoints green**
  (graphrag returned a tier-gating false-negative; not a plugin issue)
- Implements every relevant `MemoryProvider` lifecycle hook
- Zero non-stdlib runtime deps (matches byterover/mem0 style)

## Why this should ship bundled

xmem is the only Hermes-compatible provider that combines:

1. **Workspace deep-scan** — periodic re-ingest of project files into the
   same memory store the agent reasons over (no other bundled provider does
   this; ByteRover ingests text only).
2. **Triple-ingest** — every memory becomes artifact + attachment + graph
   node, so BM25, vector, and traversal queries all hit the same data.
3. **GraphRAG out of the box** — multi-hop traversal is a built-in tool, not
   a separate add-on.
4. **DBaaS** — users sign up at xmem.space and get a key; no local server,
   no vector DB to host. Identical onboarding curve to mem0/byterover.

## How to land it (manual steps for Sebbo)

The OpenClaw-side fine-grained token in this workspace cannot fork
`NousResearch/hermes-agent` or open issues there, so the final push has
to be a manual step:

```bash
# 1. Fork the repo via the GitHub UI: https://github.com/NousResearch/hermes-agent/fork

# 2. Clone the fork
git clone https://github.com/<your-username>/hermes-agent.git
cd hermes-agent
git checkout -b feat/memory-provider-xmem

# 3. Drop the plugin in
cp -r ~/xmem/hermes-plugin-xmem/plugins/memory/xmem plugins/memory/xmem

# 4. Commit + push
git add plugins/memory/xmem/
git commit -m "feat(memory): add xmem provider — graph-based long-term memory

xmem provides graph-based persistent memory with workspace deep-scan,
triple-ingest (artifacts + attachments + graph), GraphRAG multi-hop
search, server-side LLM auto-capture, and dream-mode consolidation.

Backend: REST API at https://api.xmem.space (DBaaS, multi-tenant).
Auth:    XMEM_API_KEY=xm_live_*

Plugin layout matches the bundled byterover/mem0/honcho providers:
  plugins/memory/xmem/
  ├── __init__.py     (register(ctx) entry point)
  ├── plugin.yaml     (manifest)
  ├── provider.py     (XmemMemoryProvider — MemoryProvider ABC impl)
  ├── client.py       (urllib REST client, zero non-stdlib deps)
  ├── scanner.py      (workspace deep-scanner: 4 levels, 512 KB cap)
  ├── cli.py          (\`hermes xmem setup|status|scan\`)
  └── README.md       (plugin-local docs)

Implements every relevant lifecycle hook:
  - prefetch              recall before each LLM call
  - sync_turn             async auto-capture (POST /v1/capture)
  - on_turn_start         periodic workspace re-scan
  - on_pre_compress       flush turn-buffer before compression
  - on_session_end        consolidation pass
  - on_memory_write       mirror Hermes /memory writes
  - on_session_switch     re-scope writes on session id rotation

Tools (7): xmem_remember, xmem_recall, xmem_graphrag, xmem_bulletin,
xmem_scan, xmem_dream, xmem_health.

Reference impl: https://github.com/xmem-space/hermes-plugin-xmem
E2E verified against api.xmem.space (7/8 endpoints green).

Closes # (TBD: open a feature-request issue first)
"

git push origin feat/memory-provider-xmem

# 5. Open the PR via the GitHub UI, using the body in this file (PR_BODY.md)
```

## PR body

See [PR_BODY.md](./PR_BODY.md) — copy/paste into the PR description.

## Issue body (optional, opens conversation first)

See [ISSUE_BODY.md](./ISSUE_BODY.md) — open at
<https://github.com/NousResearch/hermes-agent/issues/new>.

## Risk profile

- Zero changes to existing files — pure additive plugin under `plugins/memory/xmem/`.
- Plugin discovery already handles the layout (see `plugins/memory/__init__.py`).
- Tier-gating on the server side (e.g. graphrag for free accounts) is handled
  by the server returning HTTP 403; the plugin surfaces the error to the agent
  cleanly via `tool_error()`.
- Failure modes (no API key, network down, server error) all degrade to no-op
  log lines — never break the agent loop.

## Reference

- xmem product: <https://xmem.space>
- API docs: <https://docs.xmem.space>
- Reference plugin repo: <https://github.com/xmem-space/hermes-plugin-xmem>
- Sister plugins: `xmem-space/plugin-openclaw` (TS) · `xmem-space/plugin-mcp` (MCP)
