# hermes-plugin-xmem

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**Graph-based long-term memory for [Hermes Agent](https://github.com/NousResearch/hermes-agent), powered by [xmem](https://xmem.space).**

xmem gives your Hermes agent persistent memory across sessions — semantic recall, multi-hop GraphRAG, and a workspace deep-scanner that keeps your project files synced into the same graph the agent reasons over.

## Features

- **Triple-ingest**: every memory lands as artifact + attachment + graph node, so semantic search, full-text, and traversal queries all work on the same store.
- **Workspace deep-scan**: 4 levels deep, all relevant file types (docs / config / infra / code), 512 KB cap, periodic re-scan every 2 h.
- **Auto-capture**: each turn flows through `POST /v1/capture` for server-side LLM extraction. No tool call needed.
- **GraphRAG**: multi-hop entity/relation traversal for "how is X connected to Y?" queries.
- **Dream mode**: consolidation pass at session end (dedup, summarize, decay).
- **MemoryProvider native**: implements every relevant lifecycle hook (`prefetch`, `sync_turn`, `on_pre_compress`, `on_session_end`, `on_memory_write`, `on_turn_start`, `on_session_switch`).

## Quickstart

```bash
# 1. Install into Hermes' user-plugin directory
mkdir -p ~/.hermes/plugins
cd ~/.hermes/plugins
git clone https://github.com/xmem-space/hermes-plugin-xmem.git
mv hermes-plugin-xmem/plugins/memory/xmem ./xmem
rm -rf hermes-plugin-xmem

# 2. Configure
hermes xmem setup                    # creates ~/.hermes/xmem.json

# 3. Activate
hermes config set memory.provider xmem

# 4. Verify
hermes xmem status
```

Get an API key at <https://xmem.space/dashboard>.

## Tool surface

| Tool | What it does |
|---|---|
| `xmem_remember` | Store a fact, decision, preference, or pattern |
| `xmem_recall` | Semantic search across all stored memories |
| `xmem_graphrag` | Multi-hop graph traversal search |
| `xmem_bulletin` | Recent + important memories, graph-expanded |
| `xmem_scan` | Trigger workspace deep-scan |
| `xmem_dream` | Run consolidation (dedup / summarize / decay) |
| `xmem_health` | Server, account, quota status |

## Configuration

| Env var | Default | Description |
|---|---|---|
| `XMEM_API_KEY` | — | **Required.** Your xmem API key (`xm_live_*` / `xm_test_*`) |
| `XMEM_API_URL` | `https://api.xmem.space` | Server endpoint |
| `XMEM_AGENT_ID` | profile name | Logical agent identity (memory scope) |
| `XMEM_WORKSPACE` | `$HERMES_HOME` | Workspace root for deep-scan |
| `XMEM_AUTO_CAPTURE` | `true` | Server-side LLM capture per turn |
| `XMEM_BULLETIN` | `true` | Inject prefetched recall into prompts |
| `XMEM_RESCAN_HOURS` | `2` | Re-scan interval (`0` to disable) |
| `XMEM_CAPTURE_MIN_LENGTH` | `80` | Min combined turn length to trigger capture |

Or write `~/.hermes/xmem.json`:

```json
{
  "api_url": "https://api.xmem.space",
  "api_key": "xm_live_...",
  "agent_id": "main",
  "auto_capture": true,
  "bulletin": true,
  "rescan_hours": 2
}
```

## Repo layout

```
plugins/memory/xmem/
├── __init__.py          # plugin entry point (register(ctx))
├── plugin.yaml          # manifest
├── provider.py          # MemoryProvider implementation
├── client.py            # urllib REST client (zero deps)
├── scanner.py           # workspace deep-scan
├── cli.py               # `hermes xmem ...` subcommands
└── README.md            # plugin-local docs
```

The repo deliberately mirrors the upstream `plugins/memory/<name>/` layout used by Hermes' bundled providers (byterover, mem0, honcho, supermemory, …) so the install path is "drop the directory in".

## Sister plugins

- **OpenClaw**: <https://github.com/xmem-space/plugin-openclaw>
- **MCP**: <https://github.com/xmem-space/plugin-mcp>

Same backend, same tool surface, three runtimes.

## Develop

```bash
git clone https://github.com/xmem-space/hermes-plugin-xmem.git
cd hermes-plugin-xmem
python -m pip install -e ".[dev]"
python -m pytest -q tests/
```

## License

MIT © [psifactory LLC](https://psifactory.io)
