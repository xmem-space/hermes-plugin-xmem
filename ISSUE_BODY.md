# Memory provider proposal: xmem (graph-based long-term memory)

## Summary

I'd like to contribute [xmem](https://xmem.space) as a bundled `MemoryProvider` alongside `byterover`, `mem0`, `honcho`, `supermemory`, etc.

## Why xmem fills a gap

Of the existing bundled providers, none combine all of:

- **Workspace deep-scan** — periodically ingest project files (docs / config / infra / code, 4 levels deep, 512 KB cap) into the same memory store the agent reasons over.
- **Triple-ingest** — each memory lands as artifact + attachment + graph node, so BM25, vector, and traversal queries all hit the same data.
- **GraphRAG** — multi-hop entity/relation traversal as a first-class tool.
- **DBaaS** — users sign up at <https://xmem.space>, get an API key, done. Identical onboarding to mem0/byterover.

Workspace deep-scan in particular is unique: ByteRover stores text only, mem0/honcho extract from conversations only. xmem treats the project files as part of the same graph, with periodic re-scan keeping it fresh.

## Implementation status

A complete reference implementation of the plugin lives at <https://github.com/xmem-space/hermes-plugin-xmem>:

- Implements every relevant `MemoryProvider` lifecycle hook (`prefetch`, `sync_turn`, `on_turn_start`, `on_pre_compress`, `on_session_end`, `on_memory_write`, `on_session_switch`)
- Mirrors the bundled-provider layout (`plugins/memory/xmem/{__init__.py, plugin.yaml, provider.py, client.py, scanner.py, cli.py, README.md}`)
- Zero non-stdlib runtime deps (urllib client, like byterover/mem0)
- 15 unit tests passing locally, 7/8 endpoints E2E-verified against `https://api.xmem.space`
- 7 tools: `xmem_remember`, `xmem_recall`, `xmem_graphrag`, `xmem_bulletin`, `xmem_scan`, `xmem_dream`, `xmem_health`
- CLI: `hermes xmem setup | status | scan`

## Proposed contribution

If maintainers agree this is worth bundling, I'll open a PR that adds `plugins/memory/xmem/` and nothing else (pure additive change). Discovery is already handled by `plugins/memory/__init__.py`.

If you'd rather have it ship as a third-party plugin loaded from `$HERMES_HOME/plugins/`, the same layout works there too — happy to take that route instead.

Either way, would love your guidance on which path you prefer for new memory backends going forward.

## Reference

- Product: <https://xmem.space>
- Reference plugin: <https://github.com/xmem-space/hermes-plugin-xmem>
- Sister plugins: [`plugin-openclaw`](https://github.com/xmem-space/plugin-openclaw) (TS for OpenClaw) · [`plugin-mcp`](https://github.com/xmem-space/plugin-mcp) (MCP)
