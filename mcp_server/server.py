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
from functools import lru_cache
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
SCRIPTS_DIR = REPO_ROOT / "skills" / "antigravity-codex-bridge" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import bridge_core as bc  # noqa: E402
import codex_bridge as cb  # noqa: E402
import context_sync as cs  # noqa: E402
from team import AUDIT_LIMIT, DISCUSSION_LIMIT, REPAIR_LIMIT, NEXT, Collaboration, issue_groups, issue_label, round_counts, pause_notice  # noqa: E402
from team_context import (PREFLIGHT_CODES, preflight, atomic_json, artifact_path, available_artifacts, bound_outputs,
                          delivery_outputs, edition_fingerprints, file_digests, file_stamps, tracked_files, check_shareable, digest,
                          material_changed, private_workspace, read_json)  # noqa: E402

SERVER_INFO = {"name": "monitor", "version": "6.0.1"}
MIME_MCP_APP = "text/html;profile=mcp-app"
SIDEBAR_URI = "ui://codex-bridge/sidebar.html"
DASHBOARD_URI = "ui://codex-bridge/dashboard.html"
UI_DIST_DIR = REPO_ROOT / "ui" / "dist"

RESOURCES: list[dict[str, Any]] = [
    {
        "uri": SIDEBAR_URI,
        "name": "Antigravity-codex-bridge 状态",
        "description": "Clean right-pane execution monitor showing live Codex progress, steps, and changed files.",
        "mimeType": MIME_MCP_APP,
        "_meta": {"ui": {"prefersBorder": False}},
    },
    {
        "uri": DASHBOARD_URI,
        "name": "Antigravity-codex-bridge",
        "description": "Clean global dashboard for official Codex subscription quota, call telemetry, and cache footprint.",
        "mimeType": MIME_MCP_APP,
        "_meta": {"ui": {"prefersBorder": False}},
    },
]

# Antigravity may expose only content[].text to Gemini. Keep this example beside
# the model list as well as in the tool schema, without sending any task data.
REQUEST_HINT = (
    'action 放在 request_json 字符串内部。start 传 goal，按 GPT 的分工选 mode。'
    '共享目录优先选子项目 workdir。writing 用 draft 或 outputs 交当前稿只读审阅，固定依据放 inputs。'
    'building 交目标和硬约束 constraints，授权内可由 GPT 优化架构、实测难例并同轮实施。'
    'design、plan 合并为可调整设计，续轮重传替换，空串撤销。feedback、handoff 合并为本轮要求。'
    'context 可补充背景、文件及已有工作。outputs 只填确定的相对文件路径，预期效果写进 acceptance。按本轮收益、风险、可验证性与时间自主选择 '
    'models.work_model / work_effort 或 review_model / review_effort，models.reason 可说明依据。'
    '实施默认最新旗舰，至少 high。档位从可用清单中选，额外推理值得时可用 xhigh 或更高档。'
    '亲自用原件或成品核对一两个关键样例，缺原件说明边界。达标首轮即可交付。'
    'iterate 带 revision 和失败现象、影响、停止标准或修订稿。第三轮仅处理重大遗留、回归或关键更正。'
    'iterate 省略 outputs 沿用上轮成品，传 [] 重置。iterate 或 deliver 可用 outputs 提升 attachments 或 candidates。'
    '复验 recheck_issues 后记录 checks，未解决的按编号留项。用 issue_resolutions 逐项处置，'
    '如 [{"id":"R1-1","status":"resolved","reason":"已复算"}]，也可按编号映射，状态可用 resolved、declined、remaining。'
    '交付用 deliver 加 revision、presentation，可附成稿 draft、实测 checks、重要未决事项 remaining。只有交付时可将未变动的固定输入显式列入 outputs，临时文件用 temporary_files 单列。'
    'reason 可说明继续或收尾的依据。无需预设轮数，最多三轮。'
)


def team_request(args: dict) -> dict:
    """Accept the observed host envelope without guessing an action or permissions."""
    try:
        data = json.loads(args["request_json"])
    except (TypeError, KeyError, ValueError):
        data = None
    if not isinstance(data, dict):
        raise ValueError("request_json 须为单个 JSON 对象。 " + REQUEST_HINT)
    for key in ("action", "revision"):
        if key in args:
            if key in data and data[key] != args[key]:
                raise ValueError(f"两处 {key} 不一致，未执行操作。请只在 request_json 内填写。")
            data[key] = args[key]
    if data.get("action") not in ("start", "iterate", "deliver", "pause", "cancel", "status"):
        raise ValueError("未收到有效操作，未派工。 " + REQUEST_HINT)
    if data.get("read_only") and (data.get("mode") or data.get("route")) in ("building", "build", "implement"):
        raise ValueError("只读要求与实施模式冲突。请用 writing 审阅。")
    for key, dest in (("reviewer_model", "review_model"), ("reviewer", "review_model"),
                      ("review_model", "review_model"), ("review_effort", "review_effort"),
                      ("work_model", "work_model"), ("work_effort", "work_effort")):
        if key in data:
            choice = data.setdefault("models", {})
            if not isinstance(choice, dict) or dest in choice and choice[dest] != data[key]:
                raise ValueError(f"请在 models 内指定唯一的 {dest}。")
            choice[dest] = data.pop(key)
    return data


TOOLS: list[dict[str, Any]] = [
    {
        "name": "codex_bridge_status",
        "title": "Antigravity-codex-bridge 状态",
        "description": "Open or refresh the right-pane Antigravity-codex-bridge live execution status panel.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "_meta": {
            "ui": {"resourceUri": SIDEBAR_URI},
            "com.google.antigravity/ui": {
                "entrypoints": [{"type": "aux_pane", "title": "Antigravity-codex-bridge 状态"}],
            },
        },
    },
    {
        "name": "codex_bridge_monitor",
        "title": "Antigravity-codex-bridge",
        "description": "Open the global Antigravity-codex-bridge dashboard showing official subscription quota, token usage, and recent calls.",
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
                "entrypoints": [{"type": "global", "title": "Antigravity-codex-bridge"}],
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
        "description": "List the latest GPT flagship and visible models with supported efforts. Set refresh=true after a catalog failure.",
        "inputSchema": {"type": "object", "properties": {"refresh":{"type":"boolean"}}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "codex_bridge_team",
        "title": "Submit one Gemini and Codex exchange",
        "description": "Gemini leads as sole user contact. Choose model and effort. Use a project workdir. writing is read-only. In building GPT may refine the design and implement and test in one turn within existing permissions and constraints. Independently check representative originals or results. Reject low-value advice and deliver once adequate, even after round one. Iterate in the same session only for an observed gap, impact and stopping criterion. Respect stop and the limit of three. Use cancel to end. Report a failed start immediately. See prompt_contract.md.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "conversation": {"type": "string", "description": "Exact active Antigravity conversation ID"},
                "workdir": {"type": "string", "description": "Absolute working directory in this conversation"},
                "wait_seconds": {"type": "integer", "minimum": 0, "maximum": 45, "default": 15},
                "request_json": {"type": "string", "description": REQUEST_HINT},
            },
            "required": ["conversation", "workdir", "request_json"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True},
    },
    {
        "name": "codex_bridge_team_status",
        "title": "Current Gemini and Codex exchange",
        "description": "Read this task’s current version, feedback and delivery options. Immediately report any user_notice to the user. For a running exchange use wait_seconds=45. Requires the active conversation ID and its workdir.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "conversation": {"type": "string"}, "workdir": {"type": "string"},
                "wait_seconds": {"type": "integer", "minimum": 0, "maximum": 45, "default": 0},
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
        "name": "codex_bridge_app_preview",
        "title": "Preview the current result",
        "description": "App-only. Read the selected public draft and artifact locations.",
        "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}},
                        "required": ["task_id"], "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "_meta": {"ui": {"visibility": ["app"]}},
    },
    {
        "name": "codex_bridge_app_end_iterations",
        "title": "Finish after the current version",
        "description": "App-only. Stop future iterations without interrupting a running write.",
        "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}},
                        "required": ["task_id"], "additionalProperties": False},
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
            research = task.get("budget_version") == 5 and task.get("research") is True
            if private_workspace(root, research=research) or private_workspace(root.resolve(), research=research):
                return {}
            if task.get("output_roots"):
                binding = folder / "binding.json"
                current = read_json(binding) if binding.resolve() == binding.absolute() else {}
                task["output_roots"] = bound_outputs(task, current)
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
    try:
        check_shareable(value, model_report=True)
    except ValueError:
        return "已隐藏可能敏感的内容"
    return cs.redact_secrets(value)[0][:limit]


def _distinct_labels(outputs: list) -> list[str]:
    """Only reveal a parent suffix when a basename is ambiguous. Never expose a drive or root."""
    paths = []
    for name in outputs:
        if not isinstance(name, str):
            continue
        relative = name.replace("\\", "/")
        parts = relative.split("/")
        if relative.startswith("/") or ":" in relative or ".." in parts:
            parts = parts[-1:]
        paths.append([part for part in parts if part and part != "."] or ["…"])
    labels = []
    for parts in paths[:8]:
        for n in range(1, len(parts) + 1):
            suffix = "/".join(parts[-n:])
            if sum("/".join(item[-n:]).casefold() == suffix.casefold() for item in paths) == 1:
                break
        label = _summary_text(suffix, len(suffix))
        if len(label) > 160:
            label = digest(label)[:10] + "…" + label[-149:]
        labels.append(label)
    return labels


def _issue_previews(blockers: list, privacy: bool) -> list[str]:
    if privacy:
        return []
    result = []
    for item in blockers[:4]:
        issue = item.get("issue") if isinstance(item, dict) else item
        if not isinstance(issue, str) or not issue.strip():
            continue
        try:
            if re.match(r"^\s*confidential\b", issue, re.I):
                raise ValueError("Legacy restricted display label.")
            check_shareable(issue)
        except ValueError:
            result.append("此项需在本地核对，原文已隐藏。")
            continue
        result.append(_summary_text(" ".join(issue.split()), 144))
    return result


def _permission_summary(record: dict) -> dict | None:
    access = record.get("permissions")
    if not isinstance(access, dict) or access.get("sandbox") not in cb.VALID_SANDBOXES:
        return None
    count = access.get("additional_count")
    return {"sandbox": access["sandbox"], "network_access": access.get("network_access") is True,
            "additional_count": count if type(count) is int and count > 0 else 0,
            "confirmed": access.get("confirmed") is True}


@lru_cache(maxsize=64)
def _stamp_digest(root, name, extras, size, modified_ns):
    """Hash only on a changed timestamp. Cache the digest, never the file contents."""
    return file_digests(root, [name], extras=extras)[name]


def _delivery_changes(task):
    saved = task.get("file_stamps")
    if task.get("stage") != "complete" or not saved:
        return []
    extras = tuple(task.get("output_roots") or [])
    current = file_stamps(task, extras)
    sources, results = tracked_files(task)
    notices = []
    for name, stamp in current.items():
        if name in saved and stamp == saved[name]:
            continue
        original = results.get(name) or sources.get(name)
        kind = "成果" if name in results else "依据"
        if not stamp:
            detail = "缺失或无法访问"
        elif name not in saved:
            detail = "缺少交付时的记录"
        elif not saved[name] or saved[name][0] != stamp[0]:
            detail = "大小已变更"
        elif original and stamp[0] <= 64 * 1024 * 1024:
            try:
                if _stamp_digest(Path(task["workdir"]), name, extras, *stamp) == original:
                    continue
                detail = "内容已变更"
            except (OSError, ValueError):
                detail = "无法读取"
        else:
            detail = "修改时间已变更，内容待核对"
        notices.append(f"{kind}文件《{_summary_text(name, 130)}》{detail}")
    return notices


def _studio_summary(task: dict) -> dict:
    """Expose a bounded, redacted project view, never prompts or session identifiers."""
    def strings(values, width=180):
        return [_summary_text(v, width) for v in (values or [])[:24] if isinstance(v, str)]

    def decisions(source):
        item = source.get("decisions") or {}
        return {name: strings(item.get(name)) for name in ("accepted", "declined", "notes")}

    def selection(item):
        models = item.get("models") or {}
        return {k: _summary_text(models.get(k), 160) for k in
                ("worker", "work_effort", "reviewer", "review_effort", "reason", "effort_source")}

    def resolutions(source):
        return [{"id": _summary_text(row["id"], 40), "status": row["status"],
                 "reason": _summary_text(row.get("reason"), 180)}
                for row in source.get("issue_resolutions", [])[:24]]

    history = []
    for entry in task.get("history", [])[-3:]:
        history.append({
            "round": entry["round"], "duration": entry.get("duration"), "permissions": _permission_summary(entry),
            "summary": _summary_text(entry.get("summary"), 360), "models": selection(entry),
            "decision_reason": _summary_text(entry.get("decision_reason"), 220),
            "ready": entry.get("ready") is True, "decisions": decisions(entry),
            "important": strings([issue_label(item) for item in entry.get("issue_items", [])] or entry.get("important")),
            "issue_resolutions": resolutions(entry),
            **{k: strings(entry.get(k)) for k in ("important_changes", "improvements", "optional", "checks",
                                                 "important_files", "attachments")},
            "changes": [{"path": _summary_text(n, 180), "status": _summary_text(str(label), 35)}
                        for n, label in list((entry.get("changed") or {}).items())[:30]],
        })
    last = history[-1] if history else {}
    stage = task["stage"]
    running = bool(task.get("inflight"))
    closed = task.get("auto_closed") or task.get("stop_requested")
    changes = _delivery_changes(task)
    outputs = delivery_outputs(task)
    primary, carried = issue_groups(task)
    labels = {item["text"]: issue_label(item) for item in task.get("open_issues", [])}
    problem = task.get("problem") or ""
    changed = bool(changes)
    if changed and not problem:
        problem = changes.pop(0)
    return {
        "budget_version": 5, "task_id": task["task_id"], "route": task["route"], "stage": stage,
        "running": running, "running_phase": (task.get("inflight") or {}).get("phase"),
        "workdir_name": _summary_text(Path(task["workdir"]).name, 96),
        "permissions": _permission_summary(task),
        "format": _summary_text(task.get("format"), 70), "updated_at": task.get("updated_at", ""),
        "goal": _summary_text(task.get("goal"), 240), "round": task.get("round", 0) + int(running),
        "limit": task["limit"], "history": history, "selected_round": task.get("selected_round"),
        "outcome": "attention" if changed else task.get("outcome"), "stop_requested": bool(task.get("stop_requested")),
        "can_stop": stage in {"working", "decide"} and not closed and task["round"] + int(running) < task["limit"],
        "summary": _summary_text(task.get("presentation") or last.get("summary"), 460),
        "problem": _summary_text(problem, 240),
        "remaining": strings([labels.get(item, item) for item in primary if item != task.get("problem")]),
        "review_pending": strings([labels.get(item, item) for item in carried]), "additional_problems": strings(changes),
        "issue_resolutions": resolutions(task), "attachments": strings(available_artifacts(task, task.get("attachments", []))),
        "monitor_warning": _summary_text(task.get("monitor_warning"), 180),
        "next_exchange": _summary_text(task.get("next_exchange"), 320) if stage == "decide" and not closed else "",
        "decisions": decisions(task), "checks": strings(task.get("checks")),
        "outputs": strings(outputs), "outputs_count": len(outputs),
        "important_files": strings(task.get("important_files")), "resolution": _summary_text(task.get("resolution"), 280),
        "models": selection(task), "decision_reason": _summary_text(task.get("decision_reason"), 220),
        "next": NEXT.get(stage, ""), "dual_approved": False,
    }


def _artifact_preview(task_id: str) -> dict:
    """App-only. Only reveal the selected, recorded output, never an arbitrary file."""
    if not isinstance(task_id, str) or not re.fullmatch("[a-f0-9]{12}", task_id):
        raise ValueError("Invalid task.")
    root = bc.resolve_telemetry_dir(cb.resolve_defaults().get("state_dir"))
    for folder in _owners(root / "collaboration"):
        for name in ("active.json", task_id + ".json"):
            task = _safe_task(folder / name)
            if task.get("budget_version") != 5 or task.get("task_id") != task_id:
                continue
            history = task.get("history") or []
            number = task.get("selected_round") or len(history)
            selected = history[number - 1] if number else {}
            draft = task.get("final_draft") or selected.get("draft") or ""
            preview = _summary_text(draft, 12000) if draft else ""
            files = []
            historical = number < len(history) and "candidate_snapshot" in selected
            versions = edition_fingerprints(task, selected) if historical else {}
            for rel in delivery_outputs(task)[:30]:
                try:
                    path = artifact_path(Path(task["workdir"]), rel, task.get("output_roots", []))
                    check_shareable(str(path))
                    if historical:
                        # Never present the latest workspace bytes as a selected older edition.
                        stamp = versions.get(Path(rel))
                        if not stamp or not re.fullmatch("[a-f0-9]{64}", stamp):
                            continue
                        if stamp != task.get("snapshot", {}).get(rel):
                            archive = folder / "versions" / task_id / stamp
                            if archive.resolve() != archive.absolute():
                                continue
                            path = artifact_path(archive, path.name)
                            if path.stat().st_size > 8 * 1024 * 1024 or file_digests(archive, [path.name])[path.name] != stamp:
                                continue
                    if path.is_file():
                        files.append(str(path))
                except (OSError, ValueError):
                    continue
            handoffs = []
            for i in range(1, 4):
                for label in ("Gemini-to-GPT", "GPT-to-Gemini"):
                    path = folder / "handoffs" / task_id / f"{i}-{label}.md"
                    if path.is_file() and path.resolve() == path.absolute():
                        handoffs.append(str(path))
            return {"text": preview, "files": files, "handoffs": handoffs, "round": number,
                    "truncated": len(draft) > 12000, "summary": _summary_text(
                        task.get("presentation") or selected.get("summary"), 800)}
    raise ValueError("This version is no longer available.")


def _end_iterations(task_id):
    if not isinstance(task_id, str) or not re.fullmatch("[a-f0-9]{12}", task_id):
        raise ValueError("Invalid task.")
    root = bc.resolve_telemetry_dir(cb.resolve_defaults().get("state_dir"))
    for folder in _owners(root / "collaboration"):
        task = _safe_task(folder / "active.json")
        if (task.get("task_id") == task_id and task.get("budget_version") == 5
                and task["stage"] in ("decide", "working")):
            atomic_json(folder / f"stop-{task_id}.json", {"stop": True})
            return {"ok": True}
    raise ValueError("Task already closed or unavailable.")


def _task_summary(task: dict) -> dict:
    if task.get("budget_version") == 5:
        return _studio_summary(task)
    stage = task.get("stage", "start")
    contract = task.get("contract") or {}
    models = task.get("models") or {}
    feedback = task.get("feedback") or task.get("last_result") or {}
    blockers = feedback.get("blocking_issues") or []
    if feedback.get("worker"):
        blockers = feedback["worker"].get("blockers") or blockers
    problem = task.get("problem")
    notice = pause_notice(task) if stage == "paused" else {}
    previews = _issue_previews(blockers, notice.get("pause_kind") == "privacy")
    if notice.get("pause_kind") == "privacy":
        problem = notice["problem_zh"]
    elif not problem and previews:
        problem = previews[0]
    if not problem and stage == "agree":
        problem = feedback.get("gemini")
    outputs = task.get("outputs") or []
    running = bool(task.get("inflight"))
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
        "verify": "执行环境受限，等待 Gemini 在宿主独立复测。",
        "paused": "先解决阻断问题，再由 Gemini 更新任务并恢复协作。",
    }.get(stage)
    if problem and stage != "paused" and previews and problem == previews[0]:
        problem = "请核对以下退回项。" if not running else None
    if task.get("limit_reached") and notice.get("pause_kind") != "privacy":
        next_step = "Wait for the user's decision. Do not restart this request."
        next_zh = "已达本轮上限，等待用户裁决后再继续。"
        if previews:
            problem = previews[0]
    goal = _summary_text(contract.get("goal") or task.get("goal") or task.get("reason"), 800)
    try:
        check_shareable(problem or "")
    except ValueError:
        problem = "此项需在本地核对，原文已隐藏。"
    return {
        "task_id": task["task_id"], "workdir_name": Path(task.get("workdir") or "").name,
        "route": task.get("route"), "stage": stage, "running": running,
        "running_phase": (task.get("inflight") or {}).get("phase"),
        "pause_kind": notice.get("pause_kind"),
        "problem_zh": notice.get("problem_zh"),
        "user_steps": [key for key in (contract.get("user_words") or {}) if re.fullmatch(r"U[0-9]+", key)],
        "check_step": receipts.get("check_step"), "reads_count": len(receipts.get("reads") or {}),
        "dual_approved": stage == "complete" and not running and bool(task.get("approval") or task.get("dual_approved")),
        "goal": goal[:160], "goal_detail": goal if len(goal)>160 else None,
        **round_counts(task), "repair_pending": bool(task.get("repairing") and stage == "agree"),
        "models": {k: _summary_text(models.get(k), 360 if k == "reason" else 80) or None
                   for k in ("worker", "work_effort", "reviewer", "review_effort", "reason")},
        "criteria_count": len(task.get("criteria") or contract.get("criteria") or {}) + len(task.get("regressions") or {}),
        "outputs_count": len(outputs),
        "outputs": _distinct_labels(outputs),
        "blockers": previews, "assessed": bool(task.get("independent")),
        "fix_hints": _issue_previews([b["suggested_fix"] for b in blockers[:4]
                                      if isinstance(b, dict) and b.get("suggested_fix")],
                                     notice.get("pause_kind") == "privacy"),
        "problem": _summary_text(problem, 240) or None,
        "blocking_count": len(blockers), "advisory_count": len(feedback.get("advisory_notes") or []),
        "next": _summary_text(next_step, 300), "next_zh": _summary_text(notice.get("next_zh") or next_zh, 300),
        "updated_at": task.get("updated_at") or "",
        "paused_phase": task.get("paused_phase"), "limit_reached": bool(task.get("limit_reached")),
    }


def recent_preflight(directory: Path) -> dict | None:
    """An uncreated task has no row in the activity log. Only project a short-lived code."""
    newest = None
    now = time.time()
    for owner in _owners(directory / "collaboration"):
        path = owner / "preflight.json"
        try:
            if not path.is_file() or path.stat().st_mtime < now - 601 or path.stat().st_size > 256:
                continue
            event = _safe_task(path)
            code, at = event.get("code"), event.get("at")
            if not isinstance(code, str) or code not in PREFLIGHT_CODES or type(at) not in (int, float):
                continue
            if code == "preparing" and event.get("request_key"):
                # Keep a long local edit visible only while its own tool activity continues.
                touched = path.stat().st_mtime
                if at <= touched <= now:
                    at = touched
            if 0 <= now - at < 600 and (not newest or at > newest["at"]):
                newest = {"code": code, "at": at}
        except (OverflowError, OSError, ValueError):
            continue
    if newest and newest["code"] in ("preparing", "checking") and now - newest["at"] >= 90:
        newest["code"] = "waiting"
    return newest if newest and newest["code"] != "cleared" else None


def recent_workflows(directory: Path, *, read_task=_safe_task) -> list[dict]:
    """Expose a bounded projection, including previous tasks in the same conversation."""
    recent = []

    def add(task, archived):
        if (not task.get("workdir") or not isinstance(task.get("task_id"), str)
                or task.get("route") not in ("build", "write", "direct")):
            return
        try:
            view = _task_summary(task)
            stamp = view["updated_at"]
            key = datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() if stamp else 0
            view["archived"] = archived
            if archived:
                view.update(running=False, running_phase=None)
            recent.append((key, view))
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError):
            return  # One incomplete record must not hide other tasks.

    for owner in _owners(directory / "collaboration"):
        active = read_task(owner / "active.json")
        if active.get("budget_version") == 5 and re.fullmatch("[a-f0-9]{12}", str(active.get("task_id"))):
            active = {**active, "stop_requested": (owner / f"stop-{active['task_id']}.json").is_file()}
        add(active, False)
        if not active.get("task_id"):
            continue
        try:
            archive = [p for p in owner.iterdir() if re.fullmatch(r"[0-9a-f]{12}\.json",p.name)
                       and p.stem != active["task_id"] and not p.is_symlink()]
            for path in sorted(archive, key=lambda p: p.lstat().st_mtime_ns, reverse=True)[:4]:
                prior = read_task(path)
                if prior.get("task_id") == path.stem and prior.get("stage") in {"complete","direct","paused","cancelled","interrupted"}:
                    add(prior, True)
        except OSError:
            continue
    recent.sort(key=lambda pair: pair[0], reverse=True)
    return [view for index, (_, view) in enumerate(recent) if index < 5 or view["running"]]


def annotate_calls(snapshot: dict, directory: Path, known_owners: dict | None = None, *,
                   read_task=_safe_task) -> None:
    """Attach the recorded decision and choice for each call, without returning raw conversations."""
    calls = {}
    owners = known_owners if known_owners is not None else {}
    @lru_cache(maxsize=128)
    def restricted(workdir, research):
        path = Path(workdir)
        return private_workspace(path, research=research) or private_workspace(path.resolve(), research=research)

    for row in snapshot["active_calls"] + snapshot["recent_calls"]:
        linked = row.get("workflow") or {}
        research = linked.get("budget_version") == 5 and linked.get("research") is True
        if row.get("workdir") and restricted(row["workdir"], research):
            keep = ("call_id", "mode", "phase", "model", "effort", "ok", "status", "started_at", "finished_at", "duration_sec")
            safe = {key: row.get(key) for key in keep}
            row.clear()
            row.update(safe, alias="本地受限任务")
            continue
        match = re.fullmatch(r"team-([a-f0-9]{12})-(planner|worker|auditor|reviewer|builder)", str(row.get("alias", "")))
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
            task = read_task(path)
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
            if summary.get("budget_version") == 5:
                for row in matched.values():
                    meta = row.setdefault("workflow", {}) or {}
                    meta.update(id=task_id, budget_version=5, limit=summary["limit"], goal=summary["goal"],
                                route=summary["route"], outcome=summary.get("outcome"))
                    edition = next((v for v in summary["history"] if v["round"] == meta.get("round")), None)
                    access = (edition or summary).get("permissions")
                    if access:
                        meta["permissions"] = access
                    row["workflow"] = meta
                continue
            count = audit_round = 0
            indexed = {}
            for event in events:
                phase = event.get("stage")
                count += int((phase == "plan" and not event.get("repair_round")) or
                             (phase == "consult" and task.get("budget_version") != 2))
                audit_round += int(phase == "audit")
                indexed[event.get("call_id")] = (event, count, audit_round)
            # A running call has a telemetry row before it has a completed GPT event.
            for call_id, row in matched.items():
                event, current, audit = indexed.get(call_id, ({}, summary["discussions"], summary["audits"]))
                meta = row.get("workflow") or {}
                phase = event.get("stage") or meta.get("stage") or (task.get("inflight") or {}).get("phase")
                meta.update(id=task_id, stage=phase, budget_version=summary["budget_version"],
                            repair_round=meta.get("repair_round") or event.get("repair_round"), repair_limit=REPAIR_LIMIT, round=meta.get("round", current), limit=DISCUSSION_LIMIT,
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
        self._quota_good: tuple[float, dict[str, Any]] | None = None
        self._quota_cache: tuple[float, dict[str, Any]] | None = None
        self._footprint: tuple[float, Path, dict[str, Any]] | None = None
        self._task_owners: dict[str, str] = {}
        self._telemetry: bc.BridgeTelemetryStore | None = None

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

    def _store(self, directory: Path) -> bc.BridgeTelemetryStore:
        store = self._telemetry
        if store is None or store.base_dir != directory:
            store = bc.BridgeTelemetryStore(directory)
            self._telemetry = store
            self._task_owners.clear()
        return store

    def get_snapshot(self, limit: int = 40) -> dict[str, Any]:
        defaults = cb.resolve_defaults()
        tel_dir = bc.resolve_telemetry_dir(defaults.get("state_dir"))
        snap = self._store(tel_dir).read_snapshot(limit=limit)
        # Share the same task revision between the overview and individual
        # calls, then discard it. Never cache approval across snapshots.
        read_task = lru_cache(maxsize=128)(_safe_task)
        snap["workflows"] = recent_workflows(tel_dir, read_task=read_task)
        snap["preflight"] = recent_preflight(tel_dir)
        if len(self._task_owners) > 500:
            self._task_owners.clear()
        annotate_calls(snap, tel_dir, self._task_owners, read_task=read_task)
        # A dropped finish_call must not make a completed task appear to run for an hour.
        finished = {item["task_id"] for item in snap["workflows"]
                    if item.get("budget_version") == 5 and not item.get("running")}
        snap["active_calls"] = [row for row in snap["active_calls"]
                                if (row.get("workflow") or {}).get("id") not in finished]
        snap["summary"]["active_count"] = len(snap["active_calls"])
        if snap.get("telemetry_delayed") and snap["workflows"]:
            snap["workflows"][0]["monitor_warning"] = "进度明细暂时延迟，任务状态仍可查看。"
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
            "workflow_version": 5, "max_rounds": 3,
            "min_work_effort": "high",
            "review_model": defaults.get("review_model") or "Gemini 按任务选择",
            "review_effort": defaults.get("review_effort") or "Gemini 按任务选择",
            "max_review_rounds": int(defaults.get("max_review_rounds") or 2),
            "discussion_limit": DISCUSSION_LIMIT,
            "audit_limit": AUDIT_LIMIT, "repair_limit": REPAIR_LIMIT, "budget_version": 5,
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
        # Single-flight within a server. Failed probes never replace the last good reading.
        requested_at = time.monotonic()
        with self._quota_lock:
            cached = self._quota_cache
            if cached:
                age = requested_at - cached[0]
                ttl = 60 if cached[1].get("ok") and not cached[1].get("stale") else 15
                valid = (not cached[1].get("stale") or
                         self._quota_good and requested_at - self._quota_good[0] < 300)
                if (age < 0 or (not force and age < ttl)) and valid and not self._expired(cached[1]):
                    return dict(cached[1])
            defaults = cb.resolve_defaults()
            try:
                res = bc.query_codex_quota(codex_bin=defaults.get("codex_bin"),
                                           allow_api_key=bool(defaults.get("allow_api_key")), timeout_sec=12.0)
            except TimeoutError:
                res = {"ok":False, "mode":"timeout"}
            except (OSError, ValueError, RuntimeError) as exc:
                res = {"ok":False, "mode":"unavailable", "reason":str(exc)}
            now = time.monotonic()
            if res.get("available") and res.get("windows") and res.get("ok"):
                self._quota_good = (now, dict(res))
            else:
                msg = str(res.get("reason") or "").lower()
                code = "unavailable"
                if res.get("mode") == "api_key" or defaults.get("allow_api_key"):
                    code = "api_key"
                elif any(x in msg for x in ("unauthorized","authentication","sign in","401","403")):
                    code = "auth"
                elif res.get("mode") == "timeout" or "timed out" in msg:
                    code = "timeout"
                elif any(x in msg for x in ("error sending request","network","connect","dns","transport")):
                    code = "network"
                messages = {"api_key":"No subscription window in this billing mode.",
                            "auth":"Check the Codex sign-in status.", "timeout":"Quota lookup timed out.",
                            "network":"Quota service temporarily unreachable.", "unavailable":"Quota unavailable."}
                res = {"ok":False, "available":False, "windows":[], "reason_code":code,
                       "mode":code, "reason":messages[code], "retry_after_sec":15}
                previous = self._quota_good
                if code in ("auth", "api_key"):
                    self._quota_good = None
                elif (code in ("timeout", "network") and previous and now - previous[0] < 300
                      and not self._expired(previous[1])):
                    res = {**previous[1], "ok":False, "available":True, "stale":True,
                           "reason_code":code, "reason":messages[code], "retry_after_sec":15}
            self._quota_cache = (now, res)
            return dict(res)

    @staticmethod
    def _expired(payload: dict) -> bool:
        return any(isinstance(w.get("resets_at"), (int,float)) and 0 < w["resets_at"] <= time.time()
                   for w in payload.get("windows", []))

    def get_models(self, refresh=False) -> dict[str, Any]:
        defaults = cb.resolve_defaults()
        cat = bc.read_codex_models_catalog(codex_bin=defaults.get("codex_bin"), refresh=refresh)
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
        return self._store(tel_dir).clear_history()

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
    parts = ["Last known reading (offline)"] if q.get("stale") else []
    parts += [f"Plan: {q.get('plan_type') or 'unknown'}"]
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
        self._jobs_lock = threading.Lock()

    @staticmethod
    def _live_progress(instance: Collaboration) -> dict | None:
        """Poll only the current task's role, never the last call in a shared workspace."""
        try:
            task = _safe_task(instance.path)
            if private_workspace(instance.root, research=task.get("research") is True):
                return None
            phase = (task.get("inflight") or {}).get("phase")
            slot = {"consult": "planner", "plan": "planner", "work": "worker", "audit": "auditor"}.get(phase)
            if task.get("budget_version") == 5 and phase:
                slot = "builder" if task["route"] == "build" else "reviewer"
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
        try:
            instance = Collaboration(request, cb)
        except (OSError, ValueError):
            # Only a host-bound directory can receive a notice.
            if submit and isinstance(request.conversation, str) and request.conversation.strip():
                folder = bc.resolve_telemetry_dir(cb.resolve_defaults().get("state_dir")) / "collaboration" / digest(request.conversation)[:24]
                if _safe_task(folder / "binding.json").get("conversation") == request.conversation:
                    preflight(folder, "workspace")
            raise
        key = request.conversation
        with self._jobs_lock:
            job = self._jobs.get(key)
            if submit:
                try:
                    data = team_request(args)
                except ValueError:
                    if not job or job[1].done():
                        preflight(instance.folder, "request")
                    raise
                signature = digest([str(instance.root), data])
                if job and not job[1].done() and job[0] != signature:
                    raise ValueError("Previous action is running. Check team status instead of queuing more work.")
                if not job or job[1].done():
                    if len(self._jobs) >= 32:
                        self._jobs = {k: value for k, value in self._jobs.items() if not value[1].done()}
                    job = (signature, self._pool.submit(instance.apply, data))
                    self._jobs[key] = job
        wait = min(45, max(0, int(args.get("wait_seconds", 15 if submit else 0) or 0)))
        if job:
            try:
                job[1].result(timeout=wait)
            except FutureTimeout:
                if not job[1].done():
                    pending = {"running": True, "dual_approved": False,
                               "next": "Wait via codex_bridge_team_status with wait_seconds=45. Do not resubmit."}
                    progress = self._live_progress(instance)
                    if progress:
                        pending["live_progress"] = progress
                    return pending
                raise
            finally:
                with self._jobs_lock:
                    if job[1].done() and self._jobs.get(key) is job:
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
            if name == "codex_bridge_app_preview":
                preview = _artifact_preview(args.get("task_id"))
                return {"content": [{"type": "text", "text": "成果预览"}], "structuredContent": preview}
            if name == "codex_bridge_app_end_iterations":
                result = _end_iterations(args.get("task_id"))
                return {"content": [{"type": "text", "text": "已要求结束后续迭代"}], "structuredContent": result}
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
                cat = self.service.get_models(refresh=True) if args.get("refresh") is True else self.service.get_models()
                # Antigravity can expose only content[].text to Gemini, omitting structuredContent.
                worker = cat["bridge_defaults"]["model"] or "unavailable, refresh before implementation"
                levels = ", ".join(cat["bridge_defaults"]["worker_efforts"]) or "unavailable"
                lines = [REQUEST_HINT, f"Worker = {worker}. Choose work_effort from [{levels}], minimum high.",
                         "Choose the model and effort for this exchange. Models [supported efforts]"]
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

    def _reply(self, msg):
        reply = self.handle_request(msg)
        if reply is not None:
            self._send(reply)

    def serve_forever(self) -> None:
        # Keep quota I/O and long polls off the stdio reader so the UI can keep refreshing.
        with ThreadPoolExecutor(max_workers=6, thread_name_prefix="bridge-wait") as waiters:
            self._read_loop(waiters)

    def _read_loop(self, waiters):
        slow = {"codex_bridge_team", "codex_bridge_team_status", "codex_bridge_app_quota",
                "codex_bridge_quota", "codex_bridge_monitor", "codex_bridge_models"}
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
            params = msg.get("params")
            if msg.get("method") == "tools/call" and isinstance(params, dict) and params.get("name") in slow:
                waiters.submit(self._reply, msg)
            else:
                self._reply(msg)


def main() -> int:
    StdioMcpServer().serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
