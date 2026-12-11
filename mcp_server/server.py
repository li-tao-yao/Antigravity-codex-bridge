#!/usr/bin/env python3
"""Lightweight zero-dependency Python stdio MCP Server & MCP Apps host for Codex Bridge.

Exposes:
- Right-pane live execution monitor (`codex_bridge_status`, aux_pane entrypoint)
- Global subscription quota & telemetry dashboard (`codex_bridge_monitor`, global entrypoint)
- Read-only `codex_bridge_quota` & `codex_bridge_models` tools for the agent
- App-only tools for live UI polling without bloating the model's context
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

# Ensure unbuffered UTF-8 stdio on Windows
if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "codex-bridge" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import bridge_core as bc  # noqa: E402
import codex_bridge as cb  # noqa: E402

SERVER_INFO = {"name": "codex-bridge-monitor", "version": "2.4.1"}
MIME_MCP_APP = "text/html;profile=mcp-app"
SIDEBAR_URI = "ui://codex-bridge/sidebar.html"
DASHBOARD_URI = "ui://codex-bridge/dashboard.html"
UI_DIST_DIR = REPO_ROOT / "ui" / "dist"

RESOURCES: list[dict[str, Any]] = [
    {
        "uri": SIDEBAR_URI,
        "name": "Codex Status",
        "description": "Clean right-pane execution monitor showing live Codex progress, steps, and changed files.",
        "mimeType": MIME_MCP_APP,
        "_meta": {"ui": {"prefersBorder": False}},
    },
    {
        "uri": DASHBOARD_URI,
        "name": "Codex Monitor",
        "description": "Clean global dashboard for official Codex subscription quota, call telemetry, and cache footprint.",
        "mimeType": MIME_MCP_APP,
        "_meta": {"ui": {"prefersBorder": False}},
    },
]

TOOLS: list[dict[str, Any]] = [
    {
        "name": "codex_bridge_status",
        "title": "Codex Status",
        "description": "Open or refresh the right-pane Codex Bridge live execution status panel.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "_meta": {
            "ui": {"resourceUri": SIDEBAR_URI},
            "com.google.antigravity/ui": {
                "entrypoints": [{"type": "aux_pane", "title": "Codex Status"}],
            },
        },
    },
    {
        "name": "codex_bridge_monitor",
        "title": "Codex Monitor",
        "description": "Open the global Codex Bridge dashboard showing official subscription quota, token usage, and recent calls.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 40},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "_meta": {
            "ui": {"resourceUri": DASHBOARD_URI},
            "com.google.antigravity/ui": {
                "entrypoints": [{"type": "global", "title": "Codex Monitor"}],
            },
        },
    },
    {
        "name": "codex_bridge_quota",
        "title": "Codex Subscription Quota",
        "description": "Read official ChatGPT subscription rate-limit windows (used/remaining percent and reset time) via local Codex.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "force": {"type": "boolean", "default": False, "description": "Bypass 60s cache and query Codex live."},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "codex_bridge_models",
        "title": "Codex Local Models",
        "description": "List locally available Codex models, supported reasoning levels, and current bridge defaults.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    # App-only tools (hidden from the LLM; invoked exclusively by the MCP App UI)
    {
        "name": "codex_bridge_app_snapshot",
        "title": "App Snapshot",
        "description": "App-only: read live active calls, recent call history, defaults, and $CODEX_HOME cache size.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 40},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "_meta": {"ui": {"visibility": ["app"]}},
    },
    {
        "name": "codex_bridge_app_quota",
        "title": "App Quota",
        "description": "App-only: read official Codex subscription rate limits with 60s caching.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "force": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "_meta": {"ui": {"visibility": ["app"]}},
    },
    {
        "name": "codex_bridge_app_clear_history",
        "title": "Clear Telemetry History",
        "description": "App-only: clear persisted Codex Bridge telemetry history log (never deletes workspace deliverables).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False},
        "_meta": {"ui": {"visibility": ["app"]}},
    },
]


class BridgeMonitorService:
    def __init__(self) -> None:
        self._quota_lock = threading.Lock()
        self._quota_cache: tuple[float, dict[str, Any]] | None = None

    def _dir_size(self, path: Path) -> dict[str, int]:
        if not path.is_dir():
            return {"files": 0, "bytes": 0}
        files = 0
        total = 0
        try:
            for p in path.rglob("*"):
                if p.is_file():
                    files += 1
                    try:
                        total += p.stat().st_size
                    except OSError:
                        pass
        except OSError:
            pass
        return {"files": files, "bytes": total}

    def _sqlite_size(self, codex_home: Path) -> dict[str, int]:
        if not codex_home.is_dir():
            return {"files": 0, "bytes": 0}
        files = 0
        total = 0
        try:
            for p in codex_home.iterdir():
                if not p.is_file():
                    continue
                name = p.name.lower()
                if name.endswith((".sqlite", ".sqlite-wal", ".sqlite-shm")):
                    files += 1
                    try:
                        total += p.stat().st_size
                    except OSError:
                        pass
        except OSError:
            pass
        return {"files": files, "bytes": total}

    def get_snapshot(self, limit: int = 40) -> dict[str, Any]:
        defaults = cb.resolve_defaults()
        tel_dir = bc.resolve_telemetry_dir(defaults.get("state_dir"))
        snap = bc.BridgeTelemetryStore(tel_dir).read_snapshot(limit=limit)
        codex_home = bc.get_codex_home()
        sessions_stat = self._dir_size(codex_home / "sessions")
        images_stat = self._dir_size(codex_home / "generated_images")
        sqlite_stat = self._sqlite_size(codex_home)
        snap["config"] = {
            "model": defaults.get("model") or "(codex default)",
            "effort": defaults.get("effort") or "(codex default)",
            "review_model": defaults.get("review_model") or defaults.get("model") or "(codex default)",
            "review_effort": defaults.get("review_effort") or defaults.get("effort") or "(codex default)",
            "max_review_rounds": int(defaults.get("max_review_rounds") or 2),
            "idle_timeout": int(defaults.get("idle_timeout") if defaults.get("idle_timeout") is not None else 600),
            "sandbox": defaults.get("sandbox") or cb.DEFAULT_SANDBOX,
            "ephemeral": bool(defaults.get("ephemeral")),
            "prune_generated_images": bool(defaults.get("prune_generated_images")),
            "auth_guard": "api_key_allowed" if defaults.get("allow_api_key") else "subscription_only",
            "state_dir": str(tel_dir),
            "codex_home": str(codex_home),
        }
        snap["cache_footprint"] = {
            "sessions": sessions_stat,
            "sqlite": sqlite_stat,
            "generated_images": images_stat,
            "total_bytes": sessions_stat["bytes"] + sqlite_stat["bytes"] + images_stat["bytes"],
        }
        return snap

    def get_quota(self, *, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._quota_lock:
            cached = self._quota_cache
        if not force and cached is not None and (now - cached[0]) < 60.0:
            return dict(cached[1])
        defaults = cb.resolve_defaults()
        res = bc.query_codex_quota(
            codex_bin=defaults.get("codex_bin"),
            allow_api_key=bool(defaults.get("allow_api_key")),
            timeout_sec=15.0,
        )
        with self._quota_lock:
            self._quota_cache = (time.monotonic(), res)
        return dict(res)

    def get_models(self) -> dict[str, Any]:
        defaults = cb.resolve_defaults()
        cat = bc.read_codex_models_catalog(codex_bin=defaults.get("codex_bin"))
        cat["bridge_defaults"] = {
            "model": defaults.get("model") or "(codex default)",
            "effort": defaults.get("effort") or "(codex default)",
            "sandbox": defaults.get("sandbox") or cb.DEFAULT_SANDBOX,
        }
        return cat

    def clear_history(self) -> dict[str, Any]:
        defaults = cb.resolve_defaults()
        tel_dir = bc.resolve_telemetry_dir(defaults.get("state_dir"))
        return bc.BridgeTelemetryStore(tel_dir).clear_history()


def read_ui_html(uri: str) -> str:
    if uri == SIDEBAR_URI:
        p = UI_DIST_DIR / "sidebar.html"
    elif uri == DASHBOARD_URI:
        p = UI_DIST_DIR / "dashboard.html"
    else:
        raise FileNotFoundError(f"Unknown resource URI: {uri}")
    if not p.is_file():
        raise FileNotFoundError(f"UI bundle missing: {p}. Run `npm run build` under ui/.")
    return p.read_text(encoding="utf-8")


def _format_quota_text(q: dict[str, Any]) -> str:
    if not q.get("available"):
        return f"Codex quota unavailable ({q.get('mode')}): {q.get('reason') or 'unknown'}"
    parts = [f"Plan: {q.get('plan_type') or 'unknown'}"]
    for w in q.get("windows") or []:
        parts.append(
            f"{w['label']}: {w['remaining_percent']}% remaining ({w['used_percent']}% used, resets {w.get('resets_at_local') or 'n/a'})"
        )
    if q.get("reset_credits_available"):
        parts.append(f"Reset credits: {q['reset_credits_available']}")
    return " | ".join(parts)


class StdioMcpServer:
    def __init__(self, service: BridgeMonitorService | None = None) -> None:
        self.service = service or BridgeMonitorService()
        self._write_lock = threading.Lock()

    def _send(self, obj: dict[str, Any]) -> None:
        line = json.dumps(obj, ensure_ascii=False)
        with self._write_lock:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()

    def _ok(self, req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def _err(self, req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    def handle_request(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params") or {}

        # Notifications have no id and expect no reply
        if req_id is None:
            return None

        if method == "initialize":
            client_ver = params.get("protocolVersion") or "2025-03-26"
            return self._ok(
                req_id,
                {
                    "protocolVersion": client_ver,
                    "capabilities": {"tools": {}, "resources": {}},
                    "serverInfo": SERVER_INFO,
                },
            )

        if method == "ping":
            return self._ok(req_id, {})

        if method == "tools/list":
            return self._ok(req_id, {"tools": TOOLS})

        if method == "resources/list":
            return self._ok(req_id, {"resources": RESOURCES})

        if method == "resources/read":
            uri = str(params.get("uri") or "")
            try:
                html = read_ui_html(uri)
            except FileNotFoundError as exc:
                return self._err(req_id, -32002, str(exc))
            return self._ok(
                req_id,
                {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": MIME_MCP_APP,
                            "text": html,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    ]
                },
            )

        if method == "tools/call":
            name = str(params.get("name") or "")
            args = params.get("arguments") or {}
            return self._ok(req_id, self._dispatch_tool(name, args))

        return self._err(req_id, -32601, f"Method not found: {method}")

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            if name == "codex_bridge_status":
                snap = self.service.get_snapshot(limit=10)
                active = snap["summary"]["active_count"]
                txt = (
                    f"Codex Status opened ({active} active, {snap['summary']['total_calls']} total calls)."
                )
                return {"content": [{"type": "text", "text": txt}], "structuredContent": snap}

            if name == "codex_bridge_monitor":
                limit = int(args.get("limit") or 40)
                snap = self.service.get_snapshot(limit=limit)
                quota = self.service.get_quota(force=False)
                payload = {"snapshot": snap, "quota": quota}
                txt = f"Codex Monitor opened. {_format_quota_text(quota)}"
                return {"content": [{"type": "text", "text": txt}], "structuredContent": payload}

            if name == "codex_bridge_quota":
                quota = self.service.get_quota(force=bool(args.get("force", False)))
                return {"content": [{"type": "text", "text": _format_quota_text(quota)}], "structuredContent": quota}

            if name == "codex_bridge_models":
                cat = self.service.get_models()
                slugs = ", ".join(m["slug"] for m in cat.get("models") or [])
                txt = f"Default: {cat['bridge_defaults']['model']} ({cat['bridge_defaults']['effort']}) | Available: {slugs}"
                return {"content": [{"type": "text", "text": txt}], "structuredContent": cat}

            if name == "codex_bridge_app_snapshot":
                limit = int(args.get("limit") or 40)
                snap = self.service.get_snapshot(limit=limit)
                return {"content": [{"type": "text", "text": "ok"}], "structuredContent": snap}

            if name == "codex_bridge_app_quota":
                quota = self.service.get_quota(force=bool(args.get("force", False)))
                return {"content": [{"type": "text", "text": "ok"}], "structuredContent": quota}

            if name == "codex_bridge_app_clear_history":
                res = self.service.clear_history()
                return {"content": [{"type": "text", "text": "cleared"}], "structuredContent": res}

            return {"isError": True, "content": [{"type": "text", "text": f"Unknown tool: {name}"}]}
        except Exception as exc:
            return {"isError": True, "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}]}

    def serve_forever(self) -> None:
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            reply = self.handle_request(msg)
            if reply is not None:
                self._send(reply)


def main() -> int:
    StdioMcpServer().serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
