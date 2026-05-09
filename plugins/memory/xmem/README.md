# xmem Memory Provider for Hermes

> **xmem** — graph-based long-term memory for AI agents. Workspace deep-scan,
> triple-ingest (artifacts + attachments + graph), GraphRAG multi-hop recall,
> auto-capture, and scheduled dream-mode consolidation.

This plugin makes [xmem](https://xmem.space) the active `MemoryProvider` for
[Hermes Agent](https://github.com/NousResearch/hermes-agent).

## Why xmem

- **Graph-based** — semantic recall plus multi-hop traversal over entities and relations.
- **Workspace-aware** — periodic deep-scan of your project files (docs, config, infra, code) into the same memory store the agent uses.
- **DBaaS** — sign up, get an API key, and you're done. No vector DB to host.
- **Multi-agent** — one account, many agents, scoped per `agent_id`.

## Install

```bash
# Clone into Hermes' user-plugins directory
mkdir -p ~/.hermes/plugins
cd ~/.hermes/plugins
git clone https://github.com/xmem-space/hermes-plugin-xmem.git
mv hermes-plugin-xmem/plugins/memory/xmem ./xmem
rm -rf hermes-plugin-xmem
```

> **Heads up:** Hermes discovers user memory plugins in `$HERMES_HOME/plugins/<name>/`,
> so the final layout has to be `~/.hermes/plugins/xmem/` (not nested under
> `plugins/memory/`). The repo keeps the bundled-style layout for parity with
> upstream — the install snippet above flattens it into place.

## Setup

```bash
hermes xmem setup                 # writes ~/.hermes/xmem.json
hermes config set memory.provider xmem
```

Or set env vars in `~/.hermes/.env`:

| Variable | Required | Default | Description |
|---|---|---|---|
| `XMEM_API_KEY` | ✅ | — | Your xmem API key (`xm_live_*` / `xm_test_*`) |
| `XMEM_API_URL` |  | `https://api.xmem.space` | Server endpoint |
| `XMEM_AGENT_ID` |  | profile name | Logical agent identity for memory scoping |
| `XMEM_WORKSPACE` |  | `$HERMES_HOME` | Root for workspace deep-scan |
| `XMEM_AUTO_CAPTURE` |  | `true` | Auto-extract memories from each turn |
| `XMEM_BULLETIN` |  | `true` | Inject prefetched recall into prompts |
| `XMEM_RESCAN_HOURS` |  | `2` | Re-scan interval; set `0` to disable |

Get a key at <https://xmem.space/dashboard>.

## Tools

| Tool | Description |
|---|---|
| `xmem_remember` | Store a fact, decision, preference |
| `xmem_recall` | Semantic search across memories |
| `xmem_graphrag` | Multi-hop graph traversal search |
| `xmem_bulletin` | Top-of-mind recent + important memories |
| `xmem_scan` | Trigger workspace deep-scan |
| `xmem_dream` | Run consolidation (dedup, summarize, decay) |
| `xmem_health` | Server / account / quota check |

## Hooks

The provider implements every relevant `MemoryProvider` lifecycle hook:

- `prefetch` — semantic recall before each LLM call
- `sync_turn` — async auto-capture (`POST /v1/capture`)
- `on_turn_start` — periodic workspace re-scan (every `XMEM_RESCAN_HOURS`)
- `on_pre_compress` — flush condensed turn-buffer before compression
- `on_session_end` — trigger consolidation
- `on_memory_write` — mirror Hermes' built-in `/memory` writes
- `on_session_switch` — re-scope writes when the session id changes

## Workspace deep-scan

Mirrors the OpenClaw plugin's contract:

- 4 levels deep, BFS (root docs and configs ingest first)
- File types: `.md / .mdx / .rst / .txt`, `.json / .yaml / .toml / .ini`,
  source code (`.ts / .py / .go / .rs / …`), web (`.html / .vue / .svelte / .css`),
  plus `Dockerfile`, `Makefile`, `package.json`, `pyproject.toml`, etc.
- Files ≤ 512 KB; binaries are skipped automatically (UTF-8 decode check)
- Skips `node_modules`, `.git`, `dist`, `build`, `target`, `vendor`, `.venv`,
  `__pycache__`, `.cache`, `.idea`, `.vscode`, `secrets/`, `credentials/`, `.ssh`
- Manual trigger: `hermes xmem scan` or the `xmem_scan` tool from inside Hermes

## Status

Run `hermes xmem status` for a server health check, or use the `xmem_health`
tool from inside a Hermes conversation.

## License

MIT © psifactory LLC
