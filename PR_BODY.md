# feat(memory): add xmem provider — graph-based long-term memory

## What does this PR do?

Adds [xmem](https://xmem.space) as a bundled `MemoryProvider`, joining the existing `byterover`, `mem0`, `honcho`, `supermemory`, etc. providers. xmem gives Hermes graph-based persistent memory with workspace deep-scan, triple-ingest, GraphRAG, server-side auto-capture, and dream-mode consolidation.

The integration is **fully optional**: it gracefully degrades when no API key is configured, adds zero overhead to users who don't opt in, and requires no changes to existing workflows.

### Key capabilities

- **Workspace deep-scan** — every 2 hours (configurable, off-by-default for free accounts), the plugin walks the workspace 4 levels deep, ingests all relevant files (docs / config / infra / code, ≤ 512 KB each, skipping `node_modules`, `.git`, `dist`, `target`, `.venv`, …) as artifacts + attachments + graph nodes.
- **Triple-ingest** — `POST /v1/artifacts` deduplicates by content hash and stores text + chunks + graph mentions in one shot.
- **Auto-capture** — every turn flows through `sync_turn` → `POST /v1/capture` for server-side LLM extraction (facts, entities, relationships). No tool call needed.
- **GraphRAG** — multi-hop entity traversal as a first-class tool (`xmem_graphrag`).
- **Dream mode** — `on_session_end` triggers `POST /v1/consolidation/trigger` for dedup + summarization.
- **Hermes-native** — implements every relevant lifecycle hook: `prefetch`, `sync_turn`, `on_turn_start`, `on_pre_compress`, `on_session_end`, `on_memory_write`, `on_session_switch`.

## Type of Change

- [x] ✨ New feature (non-breaking change that adds functionality)
- [x] 📝 Documentation update
- [x] ✅ Tests (adding or improving test coverage)

## Changes Made

### New plugin: `plugins/memory/xmem/`

Mirrors the layout of the existing bundled providers (`plugins/memory/byterover/`, `plugins/memory/mem0/`, `plugins/memory/honcho/`):

| File | Purpose |
|---|---|
| `__init__.py` | Plugin entry point — `register(ctx).register_memory_provider(...)` |
| `plugin.yaml` | Manifest (name / version / hooks declared / external deps) |
| `provider.py` | `XmemMemoryProvider(MemoryProvider)` — full ABC implementation |
| `client.py` | urllib REST client (zero non-stdlib runtime deps) |
| `scanner.py` | Workspace deep-scanner (BFS, 4 levels, 512 KB cap, ignore-list) |
| `cli.py` | `register_cli` for `hermes xmem setup \| status \| scan` |
| `README.md` | Plugin-local docs |

### Tool surface

| Tool | Description |
|---|---|
| `xmem_remember` | Store fact / decision / preference |
| `xmem_recall` | BM25 semantic search |
| `xmem_graphrag` | Multi-hop graph traversal search |
| `xmem_bulletin` | Recent + important memories per topic |
| `xmem_scan` | Manually trigger workspace deep-scan |
| `xmem_dream` | Run consolidation (dedup / summarize / decay) |
| `xmem_health` | Server / account / quota status |

### Configuration

Env vars (or `$HERMES_HOME/xmem.json`):

| Variable | Default | Description |
|---|---|---|
| `XMEM_API_KEY` | — | **Required.** `xm_live_*` / `xm_test_*` |
| `XMEM_API_URL` | `https://api.xmem.space` | Server endpoint |
| `XMEM_AGENT_ID` | profile name | Logical agent identity |
| `XMEM_WORKSPACE` | `$HERMES_HOME` | Deep-scan root |
| `XMEM_AUTO_CAPTURE` | `true` | Server-side LLM extraction per turn |
| `XMEM_BULLETIN` | `true` | Inject prefetched recall into prompts |
| `XMEM_RESCAN_HOURS` | `2` | Re-scan interval (`0` to disable) |

## Validation

- 15 unit tests passing locally (scanner + provider smoke, no network)
- E2E smoke against `https://api.xmem.space`: 7/8 endpoints green:
  - ✅ `/v1/health`
  - ✅ `POST /v1/memories` (remember)
  - ✅ `GET /v1/recall/` (recall)
  - ⚠️ `POST /v1/graphrag/query` (server-side tier check returned 403; plugin surfaces error correctly)
  - ✅ `POST /v1/bulletin`
  - ✅ `POST /v1/artifacts` (workspace ingest, idempotent)
  - ✅ `POST /v1/capture` (server-side LLM extraction returns memories + entities + relationships)
  - ✅ `POST /v1/consolidation/trigger` (dream mode)

## Risk profile

- Pure additive: zero changes to existing files
- Plugin discovery already handles `plugins/memory/<name>/` (see `plugins/memory/__init__.py`)
- Failure modes degrade silently to log lines — never break the agent loop
- No new pip deps (urllib only)

## Reference

- Reference plugin repo: <https://github.com/xmem-space/hermes-plugin-xmem>
- Product: <https://xmem.space>
- Sister plugins: [`plugin-openclaw`](https://github.com/xmem-space/plugin-openclaw) (TS for OpenClaw) · [`plugin-mcp`](https://github.com/xmem-space/plugin-mcp) (MCP)

## Related Issue

Fixes # _(TBD: open feature-request issue first if maintainers prefer)_
