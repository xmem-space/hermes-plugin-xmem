"""CLI commands for the xmem Hermes plugin.

Hermes auto-discovers ``register_cli`` from the active memory plugin
(see ``plugins/memory/__init__.py::discover_plugin_cli_commands``) and
exposes its commands under ``hermes <plugin_name> ...``.

For xmem this gives users:
    hermes xmem setup    — interactive setup (api key, agent id)
    hermes xmem status   — health check + account info
    hermes xmem scan     — manually trigger a workspace deep-scan
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from plugins.memory.xmem.client import XmemAPIError, XmemClient
from plugins.memory.xmem.provider import _DEFAULT_API_URL, _load_config
from plugins.memory.xmem.scanner import workspace_root


def register_cli(subparser: argparse._SubParsersAction) -> None:
    """Wire ``hermes xmem ...`` subcommands."""
    actions = subparser.add_subparsers(dest="action", required=False)

    actions.add_parser("setup", help="Interactive setup (API key, agent id)")
    actions.add_parser("status", help="Health check + quota info")

    p_scan = actions.add_parser("scan", help="Trigger a workspace deep-scan")
    p_scan.add_argument("--root", help="Override workspace root", default=None)
    p_scan.add_argument("--max-files", type=int, default=500)


def xmem_command(args: argparse.Namespace) -> int:
    action = getattr(args, "action", None) or "status"
    if action == "setup":
        return _cmd_setup()
    if action == "status":
        return _cmd_status()
    if action == "scan":
        return _cmd_scan(args)
    print(f"Unknown action: {action}", file=sys.stderr)
    return 2


def _cmd_setup() -> int:
    cfg = _load_config()
    print("xmem setup — https://xmem.space/dashboard")
    api_url = input(f"API URL [{cfg.get('api_url') or _DEFAULT_API_URL}]: ").strip() or cfg.get("api_url") or _DEFAULT_API_URL
    api_key = input("API key (xm_live_… / xm_test_…): ").strip()
    if not api_key:
        print("API key is required.", file=sys.stderr)
        return 2
    agent_id = input(f"Agent id [{cfg.get('agent_id') or 'main'}]: ").strip() or cfg.get("agent_id") or "main"

    try:
        from hermes_constants import get_hermes_home  # type: ignore
        path = get_hermes_home() / "xmem.json"
    except Exception:
        path = Path(os.path.expanduser("~/.hermes/xmem.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "api_url": api_url,
        "api_key": api_key,
        "agent_id": agent_id,
    }, indent=2), encoding="utf-8")
    print(f"Wrote {path}")
    print("Activate the provider:")
    print("    hermes config set memory.provider xmem")
    return 0


def _cmd_status() -> int:
    cfg = _load_config()
    if not cfg.get("api_key"):
        print("xmem: no API key configured. Run `hermes xmem setup`.", file=sys.stderr)
        return 1
    client = XmemClient(cfg["api_url"], cfg["api_key"], agent_id=cfg.get("agent_id") or "main")
    try:
        health = client.health()
    except XmemAPIError as e:
        print(f"xmem health check failed: {e}", file=sys.stderr)
        return 1
    print(json.dumps(health, indent=2))
    return 0


def _cmd_scan(args: argparse.Namespace) -> int:
    cfg = _load_config()
    if not cfg.get("api_key"):
        print("xmem: no API key configured. Run `hermes xmem setup`.", file=sys.stderr)
        return 1
    from plugins.memory.xmem.provider import XmemMemoryProvider
    prov = XmemMemoryProvider()
    prov.initialize(session_id="cli")
    root = Path(args.root).expanduser() if args.root else workspace_root()
    stats = prov._scan_workspace_safe(root=root, trigger="cli", max_files=args.max_files)
    print(json.dumps(stats, indent=2))
    return 0
