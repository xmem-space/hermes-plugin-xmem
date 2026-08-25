"""xmem MemoryProvider implementation for Hermes Agent.

Wires the xmem REST API into Hermes' MemoryProvider lifecycle:
- prefetch / sync_turn for live recall + capture
- on_pre_compress for context-flush capture
- on_session_end for end-of-session consolidation
- on_memory_write for mirroring built-in /memory tool calls
- on_turn_start for periodic workspace re-scan (every N hours)

Exposes the canonical xmem tool surface (slimmed for Hermes naming):
    xmem_remember, xmem_recall, xmem_graphrag, xmem_bulletin,
    xmem_scan, xmem_dream, xmem_health
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent.memory_provider import MemoryProvider
from tools.registry import tool_error

from plugins.memory.xmem.client import XmemAPIError, XmemClient
from plugins.memory.xmem.scanner import (
    discover_files,
    read_text_safe,
    relative_to_root,
    workspace_root,
)

logger = logging.getLogger(__name__)

# -----------------------------------------------------------------------------
# Defaults
# -----------------------------------------------------------------------------

_DEFAULT_API_URL = "https://api.xmem.space"
_DEFAULT_RESCAN_HOURS = 2
_MIN_CAPTURE_LEN = 80     # mirrors OpenClaw plugin captureMinLength default
_MAX_SCAN_FILES = 500     # safety cap per scan run

# -----------------------------------------------------------------------------
# Tool schemas
# -----------------------------------------------------------------------------

REMEMBER_SCHEMA = {
    "name": "xmem_remember",
    "description": (
        "Store a fact, decision, preference, or pattern in xmem's graph memory. "
        "Use for anything worth remembering across sessions: architectural "
        "decisions, user preferences, project context, recurring patterns."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "content": {"type": "string", "description": "What to remember."},
            "importance": {"type": "number", "description": "0.0–1.0 (default 0.5)."},
            "tags": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["content"],
    },
}

RECALL_SCHEMA = {
    "name": "xmem_recall",
    "description": (
        "Semantic search across stored memories. Returns relevant facts, "
        "decisions, and context from previous sessions."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "What to search for."},
            "limit": {"type": "integer", "description": "Max results (default 10)."},
        },
        "required": ["query"],
    },
}

GRAPHRAG_SCHEMA = {
    "name": "xmem_graphrag",
    "description": (
        "Multi-hop graph search — traverses entity/relation edges to surface "
        "indirect context. Use for 'how is X related to Y?' style queries."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "hops": {"type": "integer", "description": "Graph traversal depth (default 2)."},
            "limit": {"type": "integer", "description": "Max results (default 15)."},
        },
        "required": ["query"],
    },
}

BULLETIN_SCHEMA = {
    "name": "xmem_bulletin",
    "description": (
        "Fetch a top-of-mind bulletin — recent + important memories, "
        "graph-expanded. Useful at the start of a session."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "topics": {"type": "array", "items": {"type": "string"}},
        },
        "required": [],
    },
}

SCAN_SCHEMA = {
    "name": "xmem_scan",
    "description": (
        "Deep-scan the workspace and ingest relevant files (docs, config, "
        "infra, code) into xmem as artifacts + attachments + graph nodes. "
        "Up to 4 levels deep, files ≤512 KB, skipping noisy directories."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "root": {"type": "string", "description": "Optional override path; defaults to workspace root."},
            "max_files": {"type": "integer", "description": f"Cap files per run (default {_MAX_SCAN_FILES})."},
        },
        "required": [],
    },
}

DREAM_SCHEMA = {
    "name": "xmem_dream",
    "description": "Trigger memory consolidation (LLM-driven dedup, summarization, decay).",
    "parameters": {"type": "object", "properties": {}, "required": []},
}

HEALTH_SCHEMA = {
    "name": "xmem_health",
    "description": "Check xmem server status, account info, and quota.",
    "parameters": {"type": "object", "properties": {}, "required": []},
}

_ALL_SCHEMAS = [
    REMEMBER_SCHEMA, RECALL_SCHEMA, GRAPHRAG_SCHEMA, BULLETIN_SCHEMA,
    SCAN_SCHEMA, DREAM_SCHEMA, HEALTH_SCHEMA,
]


# -----------------------------------------------------------------------------
# Config loader
# -----------------------------------------------------------------------------

def _load_config() -> dict:
    """Build config dict from env vars + ``$HERMES_HOME/xmem.json`` overrides."""
    cfg: Dict[str, Any] = {
        "api_url": os.environ.get("XMEM_API_URL", _DEFAULT_API_URL),
        "api_key": os.environ.get("XMEM_API_KEY", ""),
        "agent_id": os.environ.get("XMEM_AGENT_ID", ""),
        "workspace": os.environ.get("XMEM_WORKSPACE", ""),
        "auto_capture": _coerce_bool(os.environ.get("XMEM_AUTO_CAPTURE", "true"), True),
        "bulletin": _coerce_bool(os.environ.get("XMEM_BULLETIN", "true"), True),
        "rescan_hours": _coerce_float(os.environ.get("XMEM_RESCAN_HOURS"), _DEFAULT_RESCAN_HOURS),
        "capture_min_length": _coerce_int(os.environ.get("XMEM_CAPTURE_MIN_LENGTH"), _MIN_CAPTURE_LEN),
    }

    try:
        from hermes_constants import get_hermes_home  # type: ignore
        path = get_hermes_home() / "xmem.json"
    except Exception:
        path = Path(os.path.expanduser("~/.hermes/xmem.json"))

    if path.exists():
        try:
            file_cfg = json.loads(path.read_text(encoding="utf-8"))
            for k, v in file_cfg.items():
                if v is None or v == "":
                    continue
                cfg[k] = v
        except Exception as e:
            logger.warning("Could not parse %s: %s", path, e)

    return cfg


def _coerce_bool(raw: Any, default: bool = False) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return default


def _coerce_int(raw: Any, default: int) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _coerce_float(raw: Any, default: float) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


# -----------------------------------------------------------------------------
# Provider
# -----------------------------------------------------------------------------

class XmemMemoryProvider(MemoryProvider):
    """xmem — graph-based memory provider for Hermes."""

    def __init__(self):
        self._cfg = _load_config()
        self._client: Optional[XmemClient] = None
        self._workspace: Path = workspace_root(self._cfg.get("workspace") or None)
        self._session_id: str = ""
        self._agent_id: str = self._cfg.get("agent_id") or ""
        self._last_scan_ts: float = 0.0
        self._scan_lock = threading.Lock()
        self._sync_thread: Optional[threading.Thread] = None
        self._initialized: bool = False

    # -- Identity ------------------------------------------------------------

    @property
    def name(self) -> str:
        return "xmem"

    def is_available(self) -> bool:
        """No network call — just check that an API key is configured."""
        return bool(self._cfg.get("api_key"))

    def get_config_schema(self):
        return [
            {
                "key": "api_key",
                "description": "xmem API key (xm_live_* / xm_test_*)",
                "secret": True,
                "env_var": "XMEM_API_KEY",
                "url": "https://xmem.space/dashboard",
            },
            {
                "key": "api_url",
                "description": "xmem REST API base URL",
                "env_var": "XMEM_API_URL",
                "default": _DEFAULT_API_URL,
            },
            {
                "key": "agent_id",
                "description": "Logical agent identity for memory scoping",
                "env_var": "XMEM_AGENT_ID",
            },
            {
                "key": "workspace",
                "description": "Workspace root for deep-scan",
                "env_var": "XMEM_WORKSPACE",
            },
        ]

    # -- Lifecycle -----------------------------------------------------------

    def initialize(self, session_id: str, **kwargs) -> None:
        self._session_id = session_id

        # Prefer profile / agent_identity from Hermes if no explicit override
        if not self._agent_id:
            self._agent_id = (
                kwargs.get("agent_identity")
                or kwargs.get("agent_workspace")
                or "main"
            )

        # Honour Hermes profile-scoped home if no explicit workspace override
        if not self._cfg.get("workspace"):
            hermes_home = kwargs.get("hermes_home")
            if hermes_home:
                self._workspace = Path(hermes_home)

        self._client = XmemClient(
            base_url=self._cfg["api_url"],
            api_key=self._cfg["api_key"],
            agent_id=self._agent_id,
        )
        self._initialized = True

        # Kick off a lazy first scan in the background — don't block the agent.
        if self._cfg.get("rescan_hours", _DEFAULT_RESCAN_HOURS) > 0:
            t = threading.Thread(
                target=self._scan_workspace_safe,
                kwargs={"root": self._workspace, "trigger": "init"},
                daemon=True,
                name="xmem-scan-init",
            )
            t.start()

    def shutdown(self) -> None:
        if self._sync_thread and self._sync_thread.is_alive():
            self._sync_thread.join(timeout=10.0)

    # -- System prompt + recall ---------------------------------------------

    def system_prompt_block(self) -> str:
        if not self._initialized:
            return ""
        return (
            "# xmem Memory\n"
            "Active. Graph-based long-term memory with workspace deep-scan, "
            "auto-capture, and GraphRAG.\n"
            "Tools: xmem_recall (search), xmem_remember (store), "
            "xmem_graphrag (multi-hop), xmem_bulletin (top-of-mind), "
            "xmem_scan (re-ingest workspace), xmem_dream (consolidate), "
            "xmem_health (status)."
        )

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        if not self._client or not self._cfg.get("bulletin"):
            return ""
        if not query or len(query.strip()) < 8:
            return ""
        try:
            # [v8.1] Prefer the multi-signal fused endpoint (BM25 + importance +
            # recency + graph-proximity); superseded facts are filtered server-side.
            res = self._client.recall_fused(query.strip()[:1000], limit=6)
        except XmemAPIError as e:
            logger.debug("xmem prefetch failed: %s", e)
            return ""
        items = res.get("results") or res.get("memories") or []
        if not items:
            return ""

        # [v8.1] Relevance gate relative to the top hit — never surface weak matches
        # that would produce forced/aha-killing references.
        scored = [m for m in items if isinstance(m.get("score"), (int, float))]
        if scored:
            top = max((m.get("score") or 0) for m in scored) or 0.0001
            items = [m for m in items
                     if not isinstance(m.get("score"), (int, float))
                     or (m.get("score") or 0) >= top * 0.55]
        items = items[:5]
        if not items:
            return ""

        lines = [
            "<xmem-memories>",
            "The following are relevant memories from YOUR long-term memory (via xmem), "
            "with how long ago each was recorded.",
            "If any directly informs the user's question, acknowledge it naturally in your "
            'reply — e.g. "Based on what we worked out ~2 months ago, ...". Only when a '
            "memory genuinely informs the answer; never force it or invent connections.",
            "",
        ]
        for m in items:
            content = (m.get("summary") or m.get("content") or "").strip()
            if not content:
                continue
            age = _format_age(m.get("created") or m.get("created_at"))
            mtype = m.get("type") or "memory"
            head = f"{mtype} · {age}" if age else mtype
            lines.append(f"- [{head}] {content}")
        lines.append("</xmem-memories>")
        return "\n".join(lines) if len(lines) > 4 else ""

    def sync_turn(self, user_content: str, assistant_content: str, *,
                  session_id: str = "") -> None:
        """Auto-capture a completed turn in the background."""
        if not self._client or not self._cfg.get("auto_capture"):
            return
        min_len = self._cfg.get("capture_min_length", _MIN_CAPTURE_LEN)
        if len(user_content.strip()) + len(assistant_content.strip()) < min_len:
            return

        def _capture():
            try:
                assert self._client is not None
                msgs = [
                    {"role": "user", "content": user_content[:8000]},
                    {"role": "assistant", "content": assistant_content[:8000]},
                ]
                self._client.capture(messages=msgs)
            except XmemAPIError as e:
                logger.debug("xmem capture failed: %s", e)
            except Exception as e:  # noqa: BLE001 — never break the agent loop
                logger.debug("xmem capture crashed: %s", e)

        if self._sync_thread and self._sync_thread.is_alive():
            self._sync_thread.join(timeout=5.0)
        self._sync_thread = threading.Thread(
            target=_capture, daemon=True, name="xmem-capture",
        )
        self._sync_thread.start()

    # -- Optional hooks ------------------------------------------------------

    def on_turn_start(self, turn_number: int, message: str, **kwargs) -> None:
        """Periodic re-scan trigger (workspace deep-scan every N hours)."""
        rescan_hours = float(self._cfg.get("rescan_hours") or 0)
        if rescan_hours <= 0:
            return
        now = time.time()
        if now - self._last_scan_ts < rescan_hours * 3600:
            return
        # Spawn in background — don't block the turn
        t = threading.Thread(
            target=self._scan_workspace_safe,
            kwargs={"root": self._workspace, "trigger": "rescan"},
            daemon=True, name="xmem-scan-tick",
        )
        t.start()

    def on_session_end(self, messages: List[Dict[str, Any]]) -> None:
        """Flush a final consolidation pass at session boundary."""
        if not self._client:
            return
        try:
            self._client.consolidate(topic="recent")
        except XmemAPIError as e:
            logger.debug("xmem on_session_end consolidate failed: %s", e)

    def on_pre_compress(self, messages: List[Dict[str, Any]]) -> str:
        """Flush condensed turn-buffer to xmem before context compression."""
        if not self._client or not messages:
            return ""
        parts = []
        for msg in messages[-12:]:
            role = msg.get("role")
            content = msg.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            if role in ("user", "assistant"):
                parts.append(f"{role}: {content[:600]}")
        if not parts:
            return ""
        text = "\n".join(parts)

        def _flush():
            try:
                assert self._client is not None
                msgs = [
                    {"role": "user", "content": "[pre-compression context flush]"},
                    {"role": "assistant", "content": text},
                ]
                self._client.capture(messages=msgs)
            except Exception as e:  # noqa: BLE001
                logger.debug("xmem pre_compress flush failed: %s", e)

        threading.Thread(target=_flush, daemon=True, name="xmem-precompress").start()
        return ""

    def on_memory_write(self, action: str, target: str, content: str,
                        metadata: Optional[Dict[str, Any]] = None) -> None:
        """Mirror Hermes built-in /memory writes into xmem."""
        if not self._client or action not in {"add", "replace"} or not content:
            return
        label = "user" if target == "user" else "agent"

        def _mirror():
            try:
                assert self._client is not None
                self._client.remember(
                    content=f"[{label}] {content}",
                    importance=0.6,
                    tags=["mirror", label],
                    metadata=metadata or {},
                )
            except Exception as e:  # noqa: BLE001
                logger.debug("xmem memory mirror failed: %s", e)

        threading.Thread(target=_mirror, daemon=True, name="xmem-memwrite").start()

    def on_session_switch(self, new_session_id: str, *, parent_session_id: str = "",
                          reset: bool = False, **kwargs) -> None:
        self._session_id = new_session_id

    # -- Tool surface --------------------------------------------------------

    def get_tool_schemas(self) -> List[Dict[str, Any]]:
        return list(_ALL_SCHEMAS)

    def handle_tool_call(self, tool_name: str, args: Dict[str, Any], **kwargs) -> str:
        if not self._client:
            return tool_error("xmem provider not initialized")
        try:
            if tool_name == "xmem_remember":
                return self._tool_remember(args)
            if tool_name == "xmem_recall":
                return self._tool_recall(args)
            if tool_name == "xmem_graphrag":
                return self._tool_graphrag(args)
            if tool_name == "xmem_bulletin":
                return self._tool_bulletin(args)
            if tool_name == "xmem_scan":
                return self._tool_scan(args)
            if tool_name == "xmem_dream":
                return self._tool_dream()
            if tool_name == "xmem_health":
                return self._tool_health()
        except XmemAPIError as e:
            return tool_error(str(e))
        except Exception as e:  # noqa: BLE001
            return tool_error(f"{type(e).__name__}: {e}")
        return tool_error(f"Unknown tool: {tool_name}")

    # -- Tool impls ----------------------------------------------------------

    def _tool_remember(self, args: dict) -> str:
        content = (args.get("content") or "").strip()
        if not content:
            return tool_error("content is required")
        importance = float(args.get("importance") or 0.5)
        tags = args.get("tags") or []
        mem_type = args.get("type") or "fact"
        assert self._client is not None
        res = self._client.remember(content, importance=importance, tags=tags, type=mem_type)
        return json.dumps({"result": "stored", "memory": res})

    def _tool_recall(self, args: dict) -> str:
        query = (args.get("query") or "").strip()
        if not query:
            return tool_error("query is required")
        limit = int(args.get("limit") or 10)
        assert self._client is not None
        res = self._client.recall(query, limit=limit)
        return json.dumps(res)

    def _tool_graphrag(self, args: dict) -> str:
        query = (args.get("query") or "").strip()
        if not query:
            return tool_error("query is required")
        graph_depth = int(args.get("hops") or 2)
        max_results = int(args.get("limit") or 15)
        assert self._client is not None
        res = self._client.graphrag(
            query,
            graph_depth=graph_depth,
            max_results=max_results,
        )
        return json.dumps(res)

    def _tool_bulletin(self, args: dict) -> str:
        topics = args.get("topics") or ["recent"]
        assert self._client is not None
        res = self._client.bulletin(topics=topics)
        return json.dumps(res)

    def _tool_scan(self, args: dict) -> str:
        root_arg = args.get("root")
        root = Path(os.path.expanduser(root_arg)) if root_arg else self._workspace
        max_files = int(args.get("max_files") or _MAX_SCAN_FILES)
        stats = self._scan_workspace_safe(root=root, trigger="manual", max_files=max_files)
        return json.dumps({"result": "scan complete", **stats})

    def _tool_dream(self) -> str:
        assert self._client is not None
        res = self._client.consolidate(topic="recent")
        return json.dumps({"result": "consolidated", **(res or {})})

    def _tool_health(self) -> str:
        assert self._client is not None
        res = self._client.health()
        return json.dumps(res)

    # -- Workspace scanner ---------------------------------------------------

    def _scan_workspace_safe(self, *, root: Path, trigger: str,
                             max_files: int = _MAX_SCAN_FILES) -> Dict[str, Any]:
        """Run a deep-scan with a single-flight lock; returns stats dict."""
        stats = {"trigger": trigger, "root": str(root), "ingested": 0,
                 "skipped": 0, "errors": 0, "files": 0}

        if not self._client:
            stats["errors"] = 1
            return stats

        if not self._scan_lock.acquire(blocking=False):
            stats["skipped"] = 1
            stats["note"] = "another scan is running"
            return stats

        try:
            count = 0
            for path in discover_files(root):
                if count >= max_files:
                    break
                stats["files"] += 1
                text = read_text_safe(path)
                if text is None:
                    stats["skipped"] += 1
                    continue
                try:
                    rel = relative_to_root(path, root)
                    self._client.ingest_artifact(
                        path=rel,
                        content=text,
                        tool=f"hermes-plugin-xmem:{trigger}",
                    )
                    stats["ingested"] += 1
                    count += 1
                except XmemAPIError as e:
                    stats["errors"] += 1
                    logger.debug("xmem ingest failed for %s: %s", path, e)
                except Exception as e:  # noqa: BLE001
                    stats["errors"] += 1
                    logger.debug("xmem ingest crashed for %s: %s", path, e)
            self._last_scan_ts = time.time()
            logger.info(
                "xmem scan (%s) %s: %d/%d files ingested (%d skipped, %d errors)",
                trigger, root, stats["ingested"], stats["files"],
                stats["skipped"], stats["errors"],
            )
        finally:
            self._scan_lock.release()
        return stats
