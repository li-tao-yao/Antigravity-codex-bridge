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
import re
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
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
import context_sync as cs  # noqa: E402
from team import AUDIT_LIMIT, DISCUSSION_LIMIT, NEXT, Collaboration, discussion_count, pause_notice  # noqa: E402
from team_context import digest, material_changed, private_workspace, read_json  # noqa: E402

SERVER_INFO = {"name": "monitor", "version": "4.2.0"}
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
        "description": "List the latest GPT flagship, worker effort options (minimum high), and available reviewers with their own supported efforts. Gemini decides per task.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "codex_bridge_team",
        "title": "Submit one Gemini and Codex exchange",
        "description": "Submit one action for public or synthetic tasks. Discuss twice, at most 3 rounds. Gemini selects reviewer and efforts per task. The latest GPT flagship implements declared files only, minimum high effort. Never pass secrets or confidential content. If running, wait via codex_bridge_team_status. If paused, immediately tell the user why and stop dispatch.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "conversation": {"type": "string", "description": "Exact active Antigravity conversation ID"},
                "workdir": {"type": "string", "description": "Absolute working directory in this conversation"},
                "request_json": {"type": "string", "description": "One JSON object per prompt_contract.md. Use the newest revision."},
            },
            "required": ["conversation", "workdir", "request_json"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True},
    },
    {
        "name": "codex_bridge_team_status",
        "title": "Current Gemini and Codex exchange",
        "description": "Read the active conversation's decisions, user steps and verification receipts. Immediately report any user_notice to the user. Requires the active conversation ID and its workdir.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "conversation": {"type": "string"}, "workdir": {"type": "string"},
                "wait_seconds": {"type": "integer", "minimum": 0, "maximum": 20, "default": 0},
            },
            "required": ["conversation", "workdir"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "codex_bridge_workspace_context",
        "title": "Codex Workspace Orchestration Context",
        "description": "Read the workspace board. Pass the active conversation ID for its ledger and calls. Multiple sessions without an ID return ambiguous.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workdir": {"type": "string", "description": "Absolute workspace directory path."},
                "conversation": {"type": "string", "minLength": 1, "description": "Current Antigravity conversation ID"},
            },
            "required": ["workdir"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "codex_bridge_handoff",
        "title": "Codex Executive Handoff Brief",
        "description": "Read the compact Markdown Executive Handoff Brief (handoff.md) for the latest or named Codex run in a workspace without raw JSON truncation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workdir": {"type": "string", "description": "Absolute workspace directory path."},
                "session": {"type": "string", "description": "Optional session alias (defaults to most recent)."},
            },
            "required": ["workdir"],
            "additionalProperties": False,
        },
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


def _safe_task(path: Path) -> dict:
    """Read only regular task files under an actual conversation directory, never links/junctions."""
    folder = path.parent
    if not re.fullmatch(r"[0-9a-f]{24}", folder.name):
        return {}
    try:
        if (folder.parent.is_symlink() or folder.is_symlink() or path.is_symlink()
                or not path.is_file() or path.resolve() != path.absolute()):
            return {}
        task = read_json(path)
        wd = task.get("workdir")
        if wd is not None:
            if not isinstance(wd, str) or not Path(wd).is_absolute():
                return {}
            root = Path(wd)
            if private_workspace(root) or private_workspace(root.resolve()):
                return {}
        return task
    except (OSError, ValueError, RuntimeError):
        return {}


def _owners(base: Path):
    try:
        if not base.is_symlink() and base.is_dir() and base.resolve() == base.absolute():
            for path in base.iterdir():
                if re.fullmatch(r"[0-9a-f]{24}", path.name) and not path.is_symlink() and path.is_dir():
                    yield path
    except OSError:
        return


def _summary_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return cs.redact_secrets(value)[0][:limit]


def _task_summary(task: dict) -> dict:
    stage = task.get("stage", "start")
    contract = task.get("contract") or {}
    models = task.get("models") or {}
    feedback = task.get("feedback") or task.get("last_result") or {}
    blockers = feedback.get("blocking_issues") or []
    if feedback.get("worker"):
        blockers = feedback["worker"].get("blockers") or blockers
    problem = task.get("problem")
    if not problem and blockers:
        problem = blockers[0].get("issue") if isinstance(blockers[0], dict) else blockers[0]
    if not problem and stage == "agree":
        problem = feedback.get("gemini")
    outputs = task.get("outputs") or []
    running = bool(task.get("inflight"))
    notice = pause_notice(task) if stage == "paused" else {}
    inputs, snapshot = contract.get("inputs") or {}, task.get("snapshot") or {}
    if stage in {"finish", "complete"} and (inputs or snapshot) and task.get("workdir"):
        try:
            root = Path(task["workdir"]).resolve()
            stale = material_changed(root, inputs) or material_changed(root, snapshot)
        except (OSError, ValueError, RuntimeError):
            stale = True
        if stale:
            stage = "audit"
            problem = "Files changed or unavailable. The previous verdict is no longer current."
            notice = {"problem_zh": "验收后的文件已变化或无法读取，旧结论失效。",
                      "next_zh": "先核对输入，再重读产物、复测和复核。"}
    receipts = task.get("receipts") or {}
    next_step = task.get("next") or NEXT.get(stage, "")
    next_zh = task.get("next") or {
        "agree": "Gemini 核对阻断证据，合并修正方案后交给 GPT 复核。",
        "verify": "执行环境无法启动 Git Bash，等待 Gemini 在宿主独立复测。",
        "paused": "先解决阻断问题，再由 Gemini 更新任务并恢复协作。",
    }.get(stage)
    if task.get("limit_reached"):
        next_step = "Wait for the user's decision. Do not restart this request."
        next_zh = "已达本轮上限，等待用户裁决后再继续。"
        if blockers and isinstance(blockers[0], dict) and blockers[0].get("issue"):
            problem = blockers[0]["issue"]
    return {
        "task_id": task["task_id"], "workdir_name": Path(task.get("workdir") or "").name,
        "route": task.get("route"), "stage": stage, "running": running,
        "running_phase": (task.get("inflight") or {}).get("phase"),
        "pause_kind": notice.get("pause_kind"),
        "problem_zh": notice.get("problem_zh"),
        "user_steps": [key for key in (contract.get("user_words") or {}) if re.fullmatch(r"U[0-9]+", key)],
        "check_step": receipts.get("check_step"), "reads_count": len(receipts.get("reads") or {}),
        "dual_approved": stage == "complete" and not running and bool(task.get("approval") or task.get("dual_approved")),
        "goal": _summary_text(contract.get("goal") or task.get("goal") or task.get("reason"), 160),
        "discussions": discussion_count(task), "discussion_limit": DISCUSSION_LIMIT,
        "audits": task.get("audits", 0), "audit_limit": AUDIT_LIMIT,
        "models": {k: _summary_text(models.get(k), 360 if k == "reason" else 80) or None
                   for k in ("worker", "work_effort", "reviewer", "review_effort", "reason")},
        "criteria_count": len(task.get("criteria") or contract.get("criteria") or {}) + len(task.get("regressions") or {}),
        "outputs_count": len(outputs),
        "outputs": [_summary_text(Path(name.replace("\\", "/")).name, 160)
                    for name in outputs[:8] if isinstance(name, str)],
        "problem": _summary_text(problem, 240) or None,
        "blocking_count": len(blockers), "advisory_count": len(feedback.get("advisory_notes") or []),
        "next": _summary_text(next_step, 300), "next_zh": _summary_text(notice.get("next_zh") or next_zh, 300),
        "updated_at": task.get("updated_at") or "",
        "paused_phase": task.get("paused_phase"), "limit_reached": bool(task.get("limit_reached")),
    }


def recent_workflows(directory: Path) -> list[dict]:
    """Project a small, allowlisted view of active tasks. History files and transcripts stay out."""
    recent = []
    for owner in _owners(directory / "collaboration"):
        task = _safe_task(owner / "active.json")
        if (not task.get("workdir") or not isinstance(task.get("task_id"), str)
                or task.get("route") not in ("build", "write", "direct")):
            continue
        try:
            view = _task_summary(task)
            stamp = view["updated_at"]
            sort_key = datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() if stamp else 0
            recent.append((sort_key, view))
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError):
            continue  # One incomplete local record must not hide other tasks.
    recent.sort(key=lambda pair: pair[0], reverse=True)
    # A slow active call can be older than five finished tasks.
    return [view for index, (_, view) in enumerate(recent) if index < 5 or view["running"]]


def annotate_calls(snapshot: dict, directory: Path, known_owners: dict | None = None) -> None:
    """Attach the recorded decision and choice for each call, without returning raw conversations."""
    calls = {}
    owners = known_owners if known_owners is not None else {}
    for row in snapshot["active_calls"] + snapshot["recent_calls"]:
        if row.get("workdir") and private_workspace(Path(row["workdir"]).resolve()):
            keep = ("call_id", "mode", "phase", "model", "effort", "ok", "status", "started_at", "finished_at", "duration_sec")
            safe = {key: row.get(key) for key in keep}
            row.clear()
            row.update(safe, alias="本地受限任务")
            continue
        match = re.fullmatch(r"team-([a-f0-9]{12})-(planner|worker|auditor)", str(row.get("alias", "")))
        if match:
            calls.setdefault(match[1], {})[row["call_id"]] = row
            owner = (row.get("workflow") or {}).get("owner_key")
            if isinstance(owner, str) and re.fullmatch(r"[a-f0-9]{24}", owner):
                owners[match[1]] = owner
    if not calls:
        return
    base = directory / "collaboration"
    # Current entries carry a hashed owner. Discover old entries once, then poll only their owner.
    targeted = {base / owners[key] for key in calls if key in owners}
    legacy = set(calls) - owners.keys()
    folders = sorted(targeted)
    if legacy:
        folders.extend(folder for folder in _owners(base) if folder not in targeted)
    for folder in folders:
        keys = [key for key in calls if key in legacy or owners.get(key) == folder.name]
        if not keys or not re.fullmatch(r"[a-f0-9]{24}", folder.name):
            continue
        for path in [folder / "active.json", *(folder / f"{key}.json" for key in keys)]:
            task = _safe_task(path)
            task_id = task.get("task_id")
            if task_id not in keys or task_id not in calls:
                continue
            try:
                summary = _task_summary(task)
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
            owners[task_id] = folder.name
            matched = calls.pop(task_id)
            events = [e for e in task.get("events") or [] if isinstance(e, dict) and e.get("actor") == "GPT"]
            count = audit_round = 0
            indexed = {}
            for event in events:
                phase = event.get("stage")
                count += int(phase in ("consult", "plan"))
                audit_round += int(phase == "audit")
                indexed[event.get("call_id")] = (event, count, audit_round)
            # A running call has a telemetry row before it has a completed GPT event.
            for call_id, row in matched.items():
                event, current, audit = indexed.get(call_id, ({}, summary["discussions"], summary["audits"]))
                meta = row.get("workflow") or {}
                phase = event.get("stage") or meta.get("stage") or (task.get("inflight") or {}).get("phase")
                meta.update(id=task_id, stage=phase, round=meta.get("round", current), limit=DISCUSSION_LIMIT,
                            pause_kind=summary["pause_kind"], problem_zh=summary["problem_zh"],
                            goal=summary["goal"], route=summary["route"] or meta.get("route"),
                            audits=summary["audits"], audit_limit=AUDIT_LIMIT,
                            audit_round=(meta.get("audit_round") or audit) if phase == "audit" else None,
                            dual_approved=summary["dual_approved"], criteria_count=summary["criteria_count"],
                            outputs_count=summary["outputs_count"],
                            problem=summary["problem"] if summary["stage"] == "paused" else None,
                            selection_reason=_summary_text(event.get("selection_reason") or meta.get("selection_reason")
                                                          or summary["models"]["reason"], 360))
                if events and event is events[-1] and not summary["running"]:
                    meta["recorded_stage"] = summary["stage"]
                row["workflow"] = meta
        if not calls:
            break


class BridgeMonitorService:
    def __init__(self) -> None:
        self._quota_lock = threading.Lock()
        self._quota_cache: tuple[float, dict[str, Any]] | None = None
        self._footprint: tuple[float, Path, dict[str, Any]] | None = None
        self._task_owners: dict[str, str] = {}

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
        snap["workflows"] = recent_workflows(tel_dir)
        if len(self._task_owners) > 500:
            self._task_owners.clear()
        annotate_calls(snap, tel_dir, self._task_owners)
        codex_home = bc.get_codex_home()
        now = time.monotonic()
        if self._footprint is None or self._footprint[1] != codex_home or now - self._footprint[0] >= 60:
            sessions_stat = self._dir_size(codex_home / "sessions")
            images_stat = self._dir_size(codex_home / "generated_images")
            sqlite_stat = self._sqlite_size(codex_home)
            self._footprint = (now, codex_home, {
                "sessions": sessions_stat,
                "sqlite": sqlite_stat,
                "generated_images": images_stat,
                "total_bytes": sessions_stat["bytes"] + sqlite_stat["bytes"] + images_stat["bytes"],
            })
        worker = defaults.get("model")
        if worker in bc.FLAGSHIP_POLICIES:
            try:
                worker = bc.latest_flagship(bc.read_codex_models_catalog(allow_cli_fallback=False))
            except ValueError:
                worker = "GPT 旗舰 · 请刷新模型目录"
        snap["config"] = {
            "model": worker or "(codex default)",
            "effort": "Gemini 按任务选择，执行至少 high",
            "min_work_effort": "high",
            "review_model": defaults.get("review_model") or "Gemini 按任务选择",
            "review_effort": defaults.get("review_effort") or "Gemini 按任务选择",
            "max_review_rounds": int(defaults.get("max_review_rounds") or 2),
            "discussion_limit": DISCUSSION_LIMIT,
            "audit_limit": AUDIT_LIMIT,
            "idle_timeout": int(defaults.get("idle_timeout") if defaults.get("idle_timeout") is not None else 600),
            "sandbox": defaults.get("sandbox") or cb.DEFAULT_SANDBOX,
            "ephemeral": bool(defaults.get("ephemeral")),
            "prune_generated_images": bool(defaults.get("prune_generated_images")),
            "auth_guard": "api_key_allowed" if defaults.get("allow_api_key") else "subscription_only",
            "state_dir": str(tel_dir),
            "codex_home": str(codex_home),
        }
        snap["cache_footprint"] = self._footprint[2]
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
        try:
            worker = bc.latest_flagship(cat) if not cat.get("stale") else None
        except ValueError:
            worker = None
        cat["bridge_defaults"] = {
            "model": worker,
            "effort": "Gemini 按任务选择，执行至少 high",
            "min_work_effort": "high",
            "worker_efforts": bc.worker_efforts(cat, worker),
            "team_selection": "Gemini selects the reviewer and both efforts per task.",
            "sandbox": defaults.get("sandbox") or cb.DEFAULT_SANDBOX,
        }
        return cat

    def clear_history(self) -> dict[str, Any]:
        defaults = cb.resolve_defaults()
        tel_dir = bc.resolve_telemetry_dir(defaults.get("state_dir"))
        return bc.BridgeTelemetryStore(tel_dir).clear_history()

    def get_workspace_context(self, workdir: str, conversation: str | None = None) -> dict[str, Any]:
        if private_workspace(Path(workdir).resolve()):
            raise ValueError("Local-only workspace. No shared board.")
        defaults = cb.resolve_defaults()
        return cs.read_workspace_board(Path(workdir), state_dir=defaults.get("state_dir"), conversation_id=conversation)

    def get_handoff(self, workdir: str, session: str | None = None) -> dict[str, Any]:
        defaults = cb.resolve_defaults()
        state_dir = defaults.get("state_dir")
        wd = Path(workdir).expanduser().resolve()
        if private_workspace(wd):
            raise ValueError("Local-only workspace. No shared handoff.")
        store = cb.load_sessions(wd, state_dir)
        return cs.read_verified_handoff(
            wd,
            state_dir=state_dir,
            sessions_store=store,
            session=session,
            turn=None,
        )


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
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="bridge-team")
        self._jobs: dict[str, tuple[str, Future]] = {}

    @staticmethod
    def _live_progress(instance: Collaboration) -> dict | None:
        """Poll only the current task's role, never the last call in a shared workspace."""
        try:
            if private_workspace(instance.root):
                return None
            task = _safe_task(instance.path)
            phase = (task.get("inflight") or {}).get("phase")
            slot = {"consult": "planner", "plan": "planner", "work": "worker", "audit": "auditor"}.get(phase)
            if not slot or task.get("workdir") != str(instance.root):
                return None
            alias = f"team-{task['task_id']}-{slot}"
            directory = bc.resolve_telemetry_dir(instance.state_dir)
            snap = bc.BridgeTelemetryStore(directory).read_snapshot(active_only=True)
            for row in snap.get("active_calls", []):
                meta = row.get("workflow") or {}
                if (row.get("alias") != alias or not row.get("workdir")
                        or Path(row["workdir"]).resolve() != instance.root
                        or meta.get("owner_key", instance.folder.name) != instance.folder.name
                        or meta.get("stage", phase) != phase):
                    continue
                return {"alias": alias, "model": row.get("model"), "effort": row.get("effort"),
                        "activity": row.get("activity"), "current_step": _summary_text(row.get("current_step"), 180),
                        "elapsed_sec": row.get("elapsed_sec")}
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError):
            pass  # Telemetry may not have been written yet. Polling must still work.
        return None

    def _team_call(self, args: dict, submit: bool) -> dict:
        """Keep the host responsive. Only the verified current workspace can advance an exchange."""
        request = SimpleNamespace(conversation=args["conversation"], workdir=args["workdir"], state_dir=None)
        if not Path(request.workdir).is_absolute():
            raise ValueError("Use an absolute workdir from the active workspace.")
        instance = Collaboration(request, cb)
        key = request.conversation
        job = self._jobs.get(key)
        if submit:
            data = json.loads(args["request_json"])
            if not isinstance(data, dict):
                raise ValueError("request_json must encode one action object.")
            signature = digest([str(instance.root), data])
            if job and not job[1].done() and job[0] != signature:
                raise ValueError("Previous action is running. Check team status instead of queuing more work.")
            if not job or job[1].done():
                if len(self._jobs) >= 32:
                    self._jobs = {k: value for k, value in self._jobs.items() if not value[1].done()}
                job = (signature, self._pool.submit(instance.handle, data))
                self._jobs[key] = job
        wait = 2 if submit else min(20, max(0, int(args.get("wait_seconds") or 0)))
        if job:
            try:
                job[1].result(timeout=wait)
            except FutureTimeout:
                if not job[1].done():
                    pending = {"running": True, "dual_approved": False,
                               "next": "Wait via codex_bridge_team_status with wait_seconds=20. Do not resubmit."}
                    progress = self._live_progress(instance)
                    if progress:
                        pending["live_progress"] = progress
                    return pending
                raise
            finally:
                if job[1].done():
                    self._jobs.pop(key, None)
        # Always recalculate validity from current files and user turns.
        return instance.status()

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
                # Antigravity can expose only content[].text to Gemini, omitting structuredContent.
                worker = cat["bridge_defaults"]["model"] or "unavailable, refresh before implementation"
                levels = ", ".join(cat["bridge_defaults"]["worker_efforts"]) or "unavailable"
                lines = [f"Worker = {worker}. Choose work_effort from [{levels}], minimum high.",
                         "Gemini chooses each effort and reviewer per task. Reviewers [supported review efforts]"]
                for m in cat.get("models") or []:
                    levels = ", ".join(m.get("supported_reasoning_levels") or []) or "unconfirmed"
                    description = " ".join((m.get("description") or "").split())[:105]
                    lines.append(f"{m['slug']} [{levels}] {description}".rstrip())
                txt = "\n".join(lines)
                return {"content": [{"type": "text", "text": txt}], "structuredContent": cat}

            if name in ("codex_bridge_team", "codex_bridge_team_status"):
                view = self._team_call(args, submit=name == "codex_bridge_team")
                content = json.dumps(view, ensure_ascii=False)
                return {"content": [{"type": "text", "text": content}], "structuredContent": view}

            if name == "codex_bridge_workspace_context":
                wd = str(args.get("workdir") or "").strip()
                if not wd:
                    return {"isError": True, "content": [{"type": "text", "text": "workdir is required"}]}
                info = self.service.get_workspace_context(wd, conversation=args.get("conversation"))
                txt = info.get("markdown") or f"No Codex Bridge board yet for {wd} (ledger: {info.get('active_ledger') or 'none'})."
                return {"content": [{"type": "text", "text": txt}], "structuredContent": info}

            if name == "codex_bridge_handoff":
                wd = str(args.get("workdir") or "").strip()
                if not wd:
                    return {"isError": True, "content": [{"type": "text", "text": "workdir is required"}]}
                res = self.service.get_handoff(wd, session=args.get("session"))
                if not res.get("ok"):
                    return {
                        "isError": True,
                        "content": [{"type": "text", "text": str(res.get("error") or "No handoff found")}],
                        "structuredContent": res,
                    }
                return {"content": [{"type": "text", "text": res["markdown"]}], "structuredContent": res}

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
