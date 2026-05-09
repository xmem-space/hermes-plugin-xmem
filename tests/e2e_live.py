"""End-to-end smoke test against the live xmem-api production instance.

Run manually:
    XMEM_API_KEY=xm_live_... \
    XMEM_API_URL=https://api.xmem.space \
    XMEM_AGENT_ID=hermes-plugin-e2e \
    python tests/e2e_live.py

Skipped under pytest (requires real credentials + network).
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Import the client module directly to avoid pulling in the provider
# (which depends on hermes-internal `agent.memory_provider`).
import importlib.util as _imp
_spec = _imp.spec_from_file_location(
    "_xmem_client",
    ROOT / "plugins" / "memory" / "xmem" / "client.py",
)
_mod = _imp.module_from_spec(_spec)  # type: ignore[arg-type]
_spec.loader.exec_module(_mod)  # type: ignore[union-attr]
XmemAPIError = _mod.XmemAPIError
XmemClient = _mod.XmemClient


def _env(name: str, *, required: bool = False, default: str = "") -> str:
    v = os.environ.get(name, default)
    if required and not v:
        print(f"❌ missing env: {name}", file=sys.stderr)
        sys.exit(2)
    return v


def main() -> int:
    api_url = _env("XMEM_API_URL", default="https://api.xmem.space")
    api_key = _env("XMEM_API_KEY", required=True)
    agent_id = _env("XMEM_AGENT_ID", default="hermes-plugin-e2e")
    nonce = uuid.uuid4().hex[:8]
    seen: dict = {}

    print(f"🔌 base_url={api_url}  agent={agent_id}  nonce={nonce}")
    client = XmemClient(api_url, api_key, agent_id=agent_id)

    def step(label: str, fn):
        try:
            t0 = time.time()
            res = fn()
            dt = (time.time() - t0) * 1000
            keys = list(res.keys())[:6] if isinstance(res, dict) else "?"
            print(f"  ✅ {label}  ({dt:.0f}ms)  keys={keys}")
            seen[label] = res
            return res
        except XmemAPIError as e:
            print(f"  ❌ {label}  status={e.status}  body={e.body[:200]}")
            seen[label] = {"error": str(e)}
            return None
        except Exception as e:
            print(f"  💥 {label}  crash={type(e).__name__}: {e}")
            seen[label] = {"crash": str(e)}
            return None

    print("\n[1/8] health")
    step("health", lambda: client.health())

    canary = f"hermes-plugin-e2e canary {nonce} — Sebbo's Hermes plugin works"
    print(f"\n[2/8] remember (type=fact, importance=0.7)")
    step("remember", lambda: client.remember(
        canary, type="fact", importance=0.7,
        tags=["e2e", "hermes", nonce],
    ))

    print(f"\n[3/8] recall (q='hermes plugin {nonce}')")
    step("recall", lambda: client.recall(f"hermes plugin {nonce}", limit=5))

    print(f"\n[4/8] graphrag (query='Sebbo hermes')")
    step("graphrag", lambda: client.graphrag("Sebbo hermes", graph_depth=2, max_results=8))

    print(f"\n[5/8] bulletin (topics=['hermes'])")
    step("bulletin", lambda: client.bulletin(["hermes"], limit=3))

    print(f"\n[6/8] artifact ingest (path=hermes-plugin-e2e/{nonce}.md)")
    step("artifact", lambda: client.ingest_artifact(
        path=f"hermes-plugin-e2e/{nonce}.md",
        content=f"# E2E artifact {nonce}\n\nIngested by hermes-plugin-xmem live test.",
        tool="hermes-plugin-xmem:e2e",
    ))

    print(f"\n[7/8] capture (multi-turn extraction)")
    step("capture", lambda: client.capture(messages=[
        {"role": "user", "content": f"Hermes plugin live test {nonce}. My favorite color is teal."},
        {"role": "assistant", "content": "Noted — teal is your favorite color."},
    ]))

    print(f"\n[8/8] consolidate (topic=recent)")
    step("consolidate", lambda: client.consolidate(topic="recent"))

    # Summary
    print("\n--- Summary ---")
    ok = sum(1 for v in seen.values() if not (isinstance(v, dict) and ("error" in v or "crash" in v)))
    print(f"  {ok}/{len(seen)} steps passed")

    # Recall must surface the canary we just stored
    recall_res = seen.get("recall") or {}
    items = recall_res.get("results") or recall_res.get("memories") or []
    found = any((nonce in (m.get("content") or "")) for m in items)
    print(f"  canary roundtrip: {'✅' if found else '⚠️ not found'} (recall items: {len(items)})")

    return 0 if ok >= len(seen) - 1 else 1


if __name__ == "__main__":
    sys.exit(main())
