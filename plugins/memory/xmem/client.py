"""HTTP client for the xmem REST API (api.xmem.space).

Thin wrapper around urllib so the plugin has zero non-stdlib runtime
dependencies (matches Hermes' approach for byterover/mem0). All calls
are synchronous; the provider invokes them from background threads
where appropriate.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 15  # seconds
SCAN_TIMEOUT = 60     # workspace ingest can be slow on large repos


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
        timeout: Optional[int] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        data: Optional[bytes] = None
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "User-Agent": "hermes-plugin-xmem/0.1.0",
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
        return self._request("GET", "/health", timeout=5)

    def remember(self, content: str, *, agent_id: Optional[str] = None,
                 importance: float = 0.5, tags: Optional[list] = None,
                 metadata: Optional[dict] = None) -> Dict[str, Any]:
        return self._request("POST", "/v1/memories", {
            "agentId": agent_id or self.agent_id,
            "content": content,
            "importance": importance,
            "tags": tags or [],
            "metadata": metadata or {},
        })

    def recall(self, query: str, *, agent_id: Optional[str] = None,
               limit: int = 10, mode: str = "semantic") -> Dict[str, Any]:
        return self._request("POST", "/v1/memories/search", {
            "agentId": agent_id or self.agent_id,
            "query": query,
            "limit": limit,
            "mode": mode,
        })

    def graphrag(self, query: str, *, agent_id: Optional[str] = None,
                 hops: int = 2, limit: int = 15) -> Dict[str, Any]:
        return self._request("POST", "/v1/graphrag", {
            "agentId": agent_id or self.agent_id,
            "query": query,
            "hops": hops,
            "limit": limit,
        })

    def bulletin(self, *, agent_id: Optional[str] = None,
                 topics: Optional[list] = None) -> Dict[str, Any]:
        return self._request("POST", "/v1/bulletin", {
            "agentId": agent_id or self.agent_id,
            "topics": topics or [],
        })

    def capture(self, user_text: str, assistant_text: str, *,
                agent_id: Optional[str] = None,
                session_id: str = "",
                allow_unsafe_external_content: bool = False) -> Dict[str, Any]:
        return self._request("POST", "/v1/capture", {
            "agentId": agent_id or self.agent_id,
            "sessionId": session_id,
            "user": user_text,
            "assistant": assistant_text,
            "allowUnsafeExternalContent": allow_unsafe_external_content,
        }, timeout=30)

    def ingest_artifact(self, *, path: str, content: str, kind: str,
                        agent_id: Optional[str] = None,
                        metadata: Optional[dict] = None) -> Dict[str, Any]:
        return self._request("POST", "/v1/artifacts", {
            "agentId": agent_id or self.agent_id,
            "path": path,
            "content": content,
            "kind": kind,
            "metadata": metadata or {},
        }, timeout=SCAN_TIMEOUT)

    def dream(self, *, agent_id: Optional[str] = None) -> Dict[str, Any]:
        return self._request("POST", "/v1/dream", {
            "agentId": agent_id or self.agent_id,
        }, timeout=120)

    def maintenance(self, *, agent_id: Optional[str] = None,
                    action: str = "decay") -> Dict[str, Any]:
        return self._request("POST", "/v1/maintenance", {
            "agentId": agent_id or self.agent_id,
            "action": action,
        }, timeout=60)
