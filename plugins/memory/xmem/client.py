"""HTTP client for the xmem REST API (api.xmem.space).

Thin wrapper around urllib so the plugin has zero non-stdlib runtime
dependencies (matches Hermes' approach for byterover/mem0). All calls
are synchronous; the provider invokes them from background threads
where appropriate.

Endpoints map to the xmem-api server (verified against the live k3s
``xmem-api`` deployment, May 2026):

    GET  /v1/health
    POST /v1/memories                  — create a memory
    GET  /v1/recall/?q=...&agent=...   — BM25 fulltext search
    POST /v1/graphrag/query            — vector + graph traversal
    POST /v1/bulletin                  — top-of-mind by topic
    POST /v1/capture                   — server-side LLM extraction
    POST /v1/artifacts                 — workspace ingest (idempotent by hash)
    POST /v1/consolidation/trigger     — dream-mode consolidation
    POST /v1/maintenance/run-all       — decay/dedup/contradictions report

Auth header: ``Authorization: Bearer <api_key>``.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 15  # seconds
SCAN_TIMEOUT = 60     # workspace ingest can be slow on large repos
CAPTURE_TIMEOUT = 60  # server-side LLM extraction is the slowest path
DREAM_TIMEOUT = 120   # consolidation can iterate over many memories


class XmemAPIError(Exception):
    """Raised when the xmem API returns a non-2xx response."""

    def __init__(self, status: int, body: str):
        super().__init__(f"xmem API error {status}: {body[:200]}")
        self.status = status
        self.body = body


class XmemClient:
    """Minimal REST client for the xmem server."""

    def __init__(self, base_url: str, api_key: str, *, agent_id: str = "main",
                 default_timeout: int = DEFAULT_TIMEOUT):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.agent_id = agent_id
        self.default_timeout = default_timeout

    # -- Internal HTTP -------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[Dict[str, Any]] = None,
        *,
        query: Optional[Dict[str, Any]] = None,
        timeout: Optional[int] = None,
    ) -> Dict[str, Any]:
        if query:
            qs_pairs = [(k, str(v)) for k, v in query.items() if v is not None]
            qs = urllib.parse.urlencode(qs_pairs)
            full_path = f"{path}?{qs}" if qs else path
        else:
            full_path = path
        url = f"{self.base_url}{full_path}"
        data: Optional[bytes] = None
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "User-Agent": "hermes-plugin-xmem/0.1.1",
        }
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.default_timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                if not raw:
                    return {}
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    return {"raw": raw}
        except urllib.error.HTTPError as e:
            body_text = ""
            try:
                body_text = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            raise XmemAPIError(e.code, body_text) from e
        except urllib.error.URLError as e:
            raise XmemAPIError(0, f"network error: {e.reason}") from e

    # -- Public surface ------------------------------------------------------

    def health(self) -> Dict[str, Any]:
        """``GET /v1/health`` (also available unversioned at ``/health``)."""
        return self._request("GET", "/v1/health", timeout=5)

    def remember(
        self,
        content: str,
        *,
        agent_id: Optional[str] = None,
        type: str = "fact",
        importance: float = 0.5,
        confidence: float = 1.0,
        summary: Optional[str] = None,
        tags: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """``POST /v1/memories`` — create a memory.

        ``type`` is required by the server (e.g. ``fact``, ``decision``,
        ``preference``, ``note``). ``importance`` is normalized server-side.
        """
        return self._request("POST", "/v1/memories", {
            "agent": agent_id or self.agent_id,
            "type": type,
            "content": content,
            "summary": summary,
            "importance": importance,
            "confidence": confidence,
            "tags": tags or [],
        })

    def recall(
        self,
        query: str,
        *,
        agent_id: Optional[str] = None,
        limit: int = 10,
        types: Optional[List[str]] = None,
        min_importance: float = 0.0,
    ) -> Dict[str, Any]:
        """``GET /v1/recall/`` — BM25 fulltext search."""
        params: Dict[str, Any] = {
            "q": query,
            "agent": agent_id or self.agent_id,
            "limit": limit,
            "minImportance": min_importance,
        }
        if types:
            params["types"] = ",".join(types)
        return self._request("GET", "/v1/recall/", query=params)

    def recall_fused(
        self,
        query: str,
        *,
        agent_id: Optional[str] = None,
        limit: int = 6,
        max_depth: int = 2,
    ) -> Dict[str, Any]:
        """``POST /v1/recall/fused`` — multi-signal fused recall (BM25 + importance
        + recency + graph-proximity). Superseded facts are filtered server-side.
        Falls back to classic recall if the endpoint is unavailable."""
        try:
            return self._request("POST", "/v1/recall/fused", {
                "q": query,
                "agent": agent_id or self.agent_id,
                "limit": limit,
                "maxDepth": max_depth,
            })
        except XmemAPIError:
            return self.recall(query, agent_id=agent_id, limit=limit)

    def graphrag(
        self,
        query: str,
        *,
        agent_id: Optional[str] = None,
        embedding_top_k: int = 5,
        graph_depth: int = 2,
        max_results: int = 20,
    ) -> Dict[str, Any]:
        """``POST /v1/graphrag/query`` — vector seed + graph traversal."""
        return self._request("POST", "/v1/graphrag/query", {
            "query": query,
            "agent": agent_id or self.agent_id,
            "embeddingTopK": embedding_top_k,
            "graphDepth": graph_depth,
            "maxResults": max_results,
        })

    def bulletin(
        self,
        topics: List[str],
        *,
        agent_id: Optional[str] = None,
        limit: int = 3,
    ) -> Dict[str, Any]:
        """``POST /v1/bulletin`` — top-of-mind memories per topic."""
        return self._request("POST", "/v1/bulletin", {
            "topics": topics or [],
            "agent": agent_id or self.agent_id,
            "limit": limit,
        })

    def capture(
        self,
        messages: List[Dict[str, str]],
        *,
        agent_id: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """``POST /v1/capture`` — server-side LLM extraction.

        ``messages`` is a list of ``{"role": "user"|"assistant", "content": "..."}``
        — single turn or multi-turn. The server runs LLM-driven memory
        extraction and stores results.
        """
        return self._request("POST", "/v1/capture", {
            "agent": agent_id or self.agent_id,
            "conversation": {"messages": messages},
            "options": options or {},
        }, timeout=CAPTURE_TIMEOUT)

    def ingest_artifact(
        self,
        *,
        path: str,
        content: str,
        agent_id: Optional[str] = None,
        tool: str = "hermes-plugin-xmem",
        timestamp: Optional[str] = None,
    ) -> Dict[str, Any]:
        """``POST /v1/artifacts`` — workspace deep-scan ingest (idempotent)."""
        body: Dict[str, Any] = {
            "agent": agent_id or self.agent_id,
            "path": path,
            "tool": tool,
            "content": content,
        }
        if timestamp:
            body["timestamp"] = timestamp
        return self._request("POST", "/v1/artifacts", body, timeout=SCAN_TIMEOUT)

    def consolidate(
        self,
        *,
        agent_id: Optional[str] = None,
        entity: Optional[str] = None,
        topic: Optional[str] = None,
    ) -> Dict[str, Any]:
        """``POST /v1/consolidation/trigger`` — dream-mode pass.

        At least one of ``entity`` or ``topic`` is required by the server.
        Defaults to a generic ``topic="recent"`` if neither is provided so
        that the lifecycle hook can call this without arguments.
        """
        payload: Dict[str, Any] = {"agent": agent_id or self.agent_id}
        if entity:
            payload["entity"] = entity
        if topic:
            payload["topic"] = topic
        if not entity and not topic:
            payload["topic"] = "recent"
        return self._request(
            "POST", "/v1/consolidation/trigger", payload, timeout=DREAM_TIMEOUT,
        )

    def maintenance_report(self) -> Dict[str, Any]:
        """``POST /v1/maintenance/run-all`` — decay/dedup/contradictions report."""
        return self._request("POST", "/v1/maintenance/run-all", {}, timeout=60)
