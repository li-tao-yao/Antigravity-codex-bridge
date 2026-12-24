#!/usr/bin/env python3
"""Antigravity <-> Codex CLI bridge for structured, multi-turn task execution.

Cross-platform (Windows / macOS / Linux), zero third-party dependencies.
Wraps local `codex exec` / `codex exec resume` / `codex exec fork` with:
- Configurable defaults via CLI flags > environment variables (`CODEX_BRIDGE_*`) >
  optional user-local `~/.codex-bridge.json` > Codex `~/.codex/config.toml`
- Subscription-first API-key guard (strips OPENAI_API_KEY / CODEX_API_KEY unless opted in)
- Strict JSON Schema output enforcement to strip defensive fluff and boilerplate
- Streaming JSONL execution with live progress telemetry & objective workspace file-change audit
- Official subscription quota (`quota`), local model catalog (`models`), and cache cleanup (`cleanup`)
- Disk-cache controls: `--ephemeral`, `--prune-generated-images`, `--state-dir`
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from collections import deque
from pathlib import Path
from typing import Any, Iterator

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from bridge_core import (  # noqa: E402
    FLAGSHIP_POLICIES,
    USER_CONFIG_FILENAME,
    BridgeTelemetryStore,
    build_codex_env,
    diff_workspace_snapshot,
    find_codex_binary,
    flagship_worker,
    get_codex_home,
    now_iso,
    query_codex_quota,
    read_codex_models_catalog,
    resolve_telemetry_dir,
    select_model,
    snapshot_workspace,
)
from context_sync import (  # noqa: E402
    BOARD_MD_FILENAME,
    HANDOFF_MD_FILENAME,
    acknowledge_board_actions,
    build_context_pack,
    build_recommended_next_command,
    event_milestone,
    find_legacy_workspace_dirs,
    merge_legacy_sessions_data,
    migrate_workspace_state,
    read_verified_handoff,
    read_workspace_board,
    resolve_workspace_state_dir,
    write_event_log,
    write_handoff_and_update_board,
)

# Ensure clean UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_SANDBOX = "workspace-write"
DEFAULT_APPROVAL = "never"
DEFAULT_MAX_REVIEW_ROUNDS = 2
DEFAULT_IDLE_TIMEOUT_SEC = 600

VALID_EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")
VALID_SANDBOXES = ("read-only", "workspace-write", "danger-full-access")
VALID_PHASES = ("implement", "revise", "review", "explore")
STATE_DIR_NAME = ".codex-bridge"

DEFAULT_SCHEMA_PATH = SCRIPT_DIR.parent / "schemas" / "codex_report.schema.json"
DEFAULT_REVIEW_SCHEMA_PATH = SCRIPT_DIR.parent / "schemas" / "codex_review.schema.json"

HUMAN_FACING_EXTS = {
    ".docx",
    ".doc",
    ".md",
    ".markdown",
    ".html",
    ".htm",
    ".pptx",
    ".pdf",
    ".txt",
    ".rst",
    ".tex",
    ".tsx",
    ".jsx",
    ".vue",
    ".svelte",
    ".css",
}

EXECUTION_CONTRACT_HEADER = """[EXECUTION CONTRACT — ORCHESTRATOR-TO-EXECUTOR]
You are executing a delegated technical/scientific engineering task inside a local workspace. Your output is an intermediate engineering work-in-progress subject to independent orchestrator review and final-authoring polish.
Rules:
1. Execute directly using workspace tools/scripts when authorized by the sandbox; prefer empirical execution and real measurements over speculation.
2. Be thorough: when updating a rule, symbol, parameter, or behavior, inspect sibling occurrences across the scoped files so edits are never half-done.
3. Keep your JSON execution report strictly factual and concise: numbers, equations, file paths, verification outcomes, and material assumptions only. Omit greetings, meta-commentary, generic disclaimers, and defensive caveats in the JSON report.
4. For any human-readable deliverable requested in the task spec, follow the audience, explanatory intent, and readability requirements explicitly — do NOT let the terse JSON-report style make deliverable prose choppy or unreadable.
5. Distinguish clearly between actually executed/verified results and unverified estimates.
6. If a concrete blocker or missing input prevents completion, stop cleanly and report the exact blocker in `blockers`.
7. Follow the required JSON output schema strictly when provided.
[TASK SPECIFICATION]
"""

REVISION_CONTRACT_HEADER = """[REVISION CONTRACT — ORCHESTRATOR REVIEW FEEDBACK]
You are applying targeted revisions based on the orchestrator's independent inspection of your previous output.
Rules:
1. Fix EVERY blocking issue listed below — including factual/code defects, missing sibling edits, and goal/stance/explanatory-logic gaps — with concrete edits.
2. Inspect sibling occurrences of each defect class across the allowed scope so the same omission does not remain elsewhere.
3. Where mechanically checkable, add or update a test, assertion, or check so this defect class cannot silently recur.
4. Keep all items listed under `Keep Unchanged` intact; do not introduce regressions or unrelated rewrites.
5. Re-run verification empirically and report measured before/after outcomes.
6. Keep your JSON execution report strictly factual following the required JSON schema; omit apologies, meta-narration, and boilerplate disclaimers.
[REVIEW FEEDBACK]
"""

REVIEW_CONTRACT_HEADER = """[READ-ONLY AUDIT CONTRACT — TWO-TIER TECHNICAL REVIEW]
You are performing a read-only technical review of a plan, diff, codebase, or calculation inside the workspace.
Rules:
1. Do NOT modify workspace files. Inspect actual files, diffs, tests, and data before forming judgments.
2. Enforce strict two-tier severity classification:
   - `blocking_issues`: ONLY provable defects that cause wrong calculations/results, broken interfaces, data loss, crashes, security/permission bugs, missing sibling updates, or unfulfilled requirements. Each item MUST state exact location and concrete evidence/failure path.
   - `advisory_notes`: Style preferences, minor polish, or speculative multi-coincidence edge cases. Never put these in `blocking_issues`.
3. Return `verdict: "approve"` whenever `blocking_issues` is empty.
4. Omit filler, pleasantries, and generic disclaimers; follow the required JSON output schema strictly.
[AUDIT TARGET]
"""


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip()).strip("-_").lower()
    return cleaned[:48] or f"task-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}"


def parse_env_bool(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return None
    val = raw.strip().lower()
    if val in ("1", "true", "yes", "on"):
        return True
    if val in ("0", "false", "no", "off"):
        return False
    return None


def load_user_config() -> dict[str, Any]:
    """Load optional machine-local defaults from `~/.codex-bridge.json` (never committed to git)."""
    cfg_path = Path.home() / USER_CONFIG_FILENAME
    if not cfg_path.exists():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def building_permissions(workdir: Path) -> dict[str, Any]:
    """Resolve the three permission settings only. Never import commands or credentials from a project."""
    defaults = resolve_defaults()
    path = workdir / USER_CONFIG_FILENAME
    local = {}
    if path.is_symlink() or path.resolve() != path.absolute():
        raise ValueError("请使用工作目录中的普通 .codex-bridge.json 文件。")
    if path.exists():
        try:
            if not path.is_file() or path.stat().st_size > 65536:
                raise ValueError
            local = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(local, dict):
                raise ValueError
        except (ValueError, OSError):
            raise ValueError("项目 .codex-bridge.json 格式无效，未启动实施。") from None

    def setting(key, fallback):
        env = os.environ.get("CODEX_BRIDGE_" + key.upper(), "").strip()
        return env or local.get(key, defaults.get(key, fallback))

    sandbox = setting("sandbox", DEFAULT_SANDBOX)
    approval = setting("approval", DEFAULT_APPROVAL)
    if sandbox not in VALID_SANDBOXES:
        raise ValueError("无效的 sandbox。可选 read-only、workspace-write 或 danger-full-access。")
    if approval not in ("never", "on-request", "untrusted", "on-failure"):
        raise ValueError("无效的 approval。请核对本机和项目的权限配置。")
    network = local.get("network_access", defaults.get("network_access", False))
    if os.environ.get("CODEX_BRIDGE_NETWORK_ACCESS", "").strip():
        network = parse_env_bool("CODEX_BRIDGE_NETWORK_ACCESS")
    if type(network) is not bool:
        raise ValueError("network_access 需要布尔值 true 或 false。")
    return {"sandbox": sandbox, "approval": approval,
            "network_access": sandbox == "danger-full-access" or (sandbox == "workspace-write" and network)}


def resolve_defaults() -> dict[str, Any]:
    """Resolve effective defaults with precedence: env (`CODEX_BRIDGE_*`) > `~/.codex-bridge.json` > built-in."""
    user_cfg = load_user_config()

    def pick_str(env_key: str, cfg_key: str, builtin: str | None) -> str | None:
        env_val = os.environ.get(env_key)
        if env_val is not None and env_val.strip():
            return env_val.strip()
        cfg_val = user_cfg.get(cfg_key)
        if isinstance(cfg_val, str) and cfg_val.strip():
            return cfg_val.strip()
        return builtin

    def pick_bool(env_key: str, cfg_key: str, builtin: bool) -> bool:
        env_val = parse_env_bool(env_key)
        if env_val is not None:
            return env_val
        cfg_val = user_cfg.get(cfg_key)
        if isinstance(cfg_val, bool):
            return cfg_val
        return builtin

    def pick_int(env_key: str, cfg_key: str, builtin: int, minimum: int = 1) -> int:
        env_val = os.environ.get(env_key)
        if env_val is not None and env_val.strip():
            try:
                parsed = int(env_val.strip())
                if parsed >= minimum:
                    return parsed
            except ValueError:
                pass
        cfg_val = user_cfg.get(cfg_key)
        if isinstance(cfg_val, int) and not isinstance(cfg_val, bool) and cfg_val >= minimum:
            return cfg_val
        return builtin

    return {
        "model": pick_str("CODEX_BRIDGE_MODEL", "model", None),
        "effort": pick_str("CODEX_BRIDGE_EFFORT", "effort", None),
        "review_model": pick_str("CODEX_BRIDGE_REVIEW_MODEL", "review_model", None),
        "review_effort": pick_str("CODEX_BRIDGE_REVIEW_EFFORT", "review_effort", None),
        "max_review_rounds": pick_int(
            "CODEX_BRIDGE_MAX_REVIEW_ROUNDS", "max_review_rounds", DEFAULT_MAX_REVIEW_ROUNDS, minimum=1
        ),
        "idle_timeout": pick_int(
            "CODEX_BRIDGE_IDLE_TIMEOUT", "idle_timeout", DEFAULT_IDLE_TIMEOUT_SEC, minimum=0
        ),
        "sandbox": pick_str("CODEX_BRIDGE_SANDBOX", "sandbox", DEFAULT_SANDBOX),
        "network_access": pick_bool("CODEX_BRIDGE_NETWORK_ACCESS", "network_access", False),
        "approval": pick_str("CODEX_BRIDGE_APPROVAL", "approval", DEFAULT_APPROVAL),
        "state_dir": pick_str("CODEX_BRIDGE_STATE_DIR", "state_dir", None),
        "codex_bin": pick_str("CODEX_BRIDGE_CODEX_BIN", "codex_bin", None),
        "ephemeral": pick_bool("CODEX_BRIDGE_EPHEMERAL", "ephemeral", False),
        "prune_generated_images": pick_bool(
            "CODEX_BRIDGE_PRUNE_GENERATED_IMAGES", "prune_generated_images", False
        ),
        "no_inherit_path": pick_bool("CODEX_BRIDGE_NO_INHERIT_PATH", "no_inherit_path", False),
        "allow_api_key": pick_bool("CODEX_BRIDGE_ALLOW_API_KEY", "allow_api_key", False),
    }


def state_paths(workdir: Path, state_dir: str | None = None) -> tuple[Path, Path, Path]:
    return resolve_workspace_state_dir(workdir, state_dir)


def load_sessions(workdir: Path, state_dir: str | None = None) -> dict[str, Any]:
    _, sessions_file, _ = state_paths(workdir, state_dir)
    store: dict[str, Any] = {"version": 1, "last_alias": None, "sessions": {}}
    if sessions_file.exists():
        try:
            data = json.loads(sessions_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("sessions"), dict):
                store = data
        except (json.JSONDecodeError, OSError):
            pass
    legacy_dirs = find_legacy_workspace_dirs(workdir, state_dir)
    if legacy_dirs:
        store, _ = merge_legacy_sessions_data(store, legacy_dirs)
    return store


@contextmanager
def sessions_lock(workdir: Path, state_dir: str | None = None, timeout_sec: float = 15.0) -> Iterator[None]:
    """Cross-platform lockfile preventing races when multiple Codex turns run in parallel."""
    root, _, _ = state_paths(workdir, state_dir)
    root.mkdir(parents=True, exist_ok=True)
    lock_file = root / "sessions.lock"
    deadline = time.monotonic() + max(0.0, float(timeout_sec))
    acquired = False
    while True:
        try:
            fd = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            os.close(fd)
            acquired = True
            break
        except FileExistsError:
            try:
                if time.time() - lock_file.stat().st_mtime > 30.0:
                    lock_file.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out after {timeout_sec}s waiting for sessions lock: {lock_file}")
            time.sleep(0.05)
    try:
        yield
    finally:
        if acquired:
            lock_file.unlink(missing_ok=True)


def save_sessions(workdir: Path, data: dict[str, Any], state_dir: str | None = None) -> None:
    root, sessions_file, _ = state_paths(workdir, state_dir)
    root.mkdir(parents=True, exist_ok=True)
    tmp_file = sessions_file.with_suffix(f".{os.getpid()}.json.tmp")
    tmp_file.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp_file.replace(sessions_file)


def resolve_session(
    workdir: Path, selector: str | None, use_last: bool, state_dir: str | None = None
) -> tuple[str | None, str]:
    """Return (alias_or_none, codex_session_id)."""
    store = load_sessions(workdir, state_dir)
    sessions: dict[str, Any] = store.get("sessions", {})

    if use_last:
        last_alias = store.get("last_alias")
        if last_alias and last_alias in sessions and sessions[last_alias].get("session_id"):
            if sessions[last_alias].get("resumable") is False:
                raise ValueError(
                    f"Most recent session '{last_alias}' was ephemeral and cannot be resumed."
                )
            return last_alias, sessions[last_alias]["session_id"]
        raise ValueError("No saved resumable session found for --last in this workspace.")

    if not selector:
        raise ValueError("Must specify --session <alias_or_uuid> or --last.")

    if selector in sessions and sessions[selector].get("session_id"):
        if sessions[selector].get("resumable") is False:
            raise ValueError(f"Session '{selector}' was ephemeral and cannot be resumed.")
        return selector, sessions[selector]["session_id"]

    for alias, meta in sessions.items():
        if meta.get("session_id") == selector:
            if meta.get("resumable") is False:
                raise ValueError(f"Session '{alias}' ({selector}) was ephemeral and cannot be resumed.")
            return alias, selector

    return None, selector


def read_prompt_text(args: argparse.Namespace) -> str:
    sources = [bool(args.prompt), bool(args.prompt_file), bool(args.stdin)]
    if sum(sources) != 1:
        raise ValueError("Provide exactly one of --prompt, --prompt-file, or --stdin.")

    if args.prompt is not None:
        text = args.prompt
    elif args.prompt_file is not None:
        text = Path(args.prompt_file).read_text(encoding="utf-8")
    else:
        text = sys.stdin.read()

    text = text.strip()
    if not text:
        raise ValueError("Prompt text is empty.")
    return text


def wrap_prompt(
    raw_prompt: str,
    raw_mode: bool,
    *,
    phase: str = "implement",
    context_text: str = "",
) -> str:
    if raw_mode:
        return (context_text + raw_prompt) if context_text else raw_prompt
    if phase == "revise":
        header = REVISION_CONTRACT_HEADER
    elif phase == "review":
        header = REVIEW_CONTRACT_HEADER
    else:
        header = EXECUTION_CONTRACT_HEADER
    if context_text:
        return header + "\n" + context_text + raw_prompt + "\n"
    return header + raw_prompt + "\n"


def _extract_id_from_obj(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return None
    for key in ("thread_id", "session_id", "conversation_id"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for nested_key in ("thread", "session", "data", "payload"):
        nested = obj.get(nested_key)
        if isinstance(nested, dict):
            nested_id = _extract_id_from_obj(nested)
            if nested_id:
                return nested_id
            val = nested.get("id")
            if isinstance(val, str) and val.strip():
                return val.strip()
    return None


_SHELL_WRAPPER_RE = re.compile(
    r'^(?:"[^"]*(?:pwsh|powershell|cmd|bash|zsh|sh)(?:\.exe)?"|'
    r'(?:[A-Za-z]:\\[^\s]+\\|/[^\s]+/)?(?:pwsh|powershell|cmd|bash|zsh|sh)(?:\.exe)?)\s+'
    r'(?:(?:-[A-Za-z]+|/[A-Za-z])\s+)*'
    r'(?:-Command|-c|-lc|/c|/C)\s+',
    re.IGNORECASE,
)

_PS_PREAMBLE_RE = re.compile(
    r"^(?:\$OutputEncoding\s*=\s*[^;\r\n]+[;\s]*|"
    r"\[Console\]::(?:Output|Input)Encoding\s*=\s*[^;\r\n]+[;\s]*|"
    r"chcp\s+65001[^;\r\n]*[;\s]*)+",
    re.IGNORECASE,
)


def clean_shell_command(raw_cmd: str, max_len: int = 120) -> str:
    """Strip outer shell wrappers, unmatched quotes, and PowerShell UTF-8 preambles."""
    text = re.sub(r"\s+", " ", (raw_cmd or "").strip())
    if not text:
        return ""
    stripped = _SHELL_WRAPPER_RE.sub("", text).strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ("'", '"'):
        stripped = stripped[1:-1].strip()
    elif stripped and stripped[0] in ("'", '"') and stripped.count(stripped[0]) % 2 == 1:
        stripped = stripped[1:].strip()
    stripped = _PS_PREAMBLE_RE.sub("", stripped).strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ("'", '"'):
        stripped = stripped[1:-1].strip()
    if len(stripped) > max_len:
        return stripped[: max_len - 1].rstrip() + "…"
    return stripped


def summarize_command_for_user(clean_cmd: str) -> str:
    """Turn verbose inline scripts into concise human-readable action labels while keeping short commands intact."""
    c = (clean_cmd or "").strip()
    if not c:
        return "Shell command"
    low = c.lower()
    if any(tok in c for tok in ("@'", '@"', "import json", "from pathlib", "python -c", "python - <<")):
        if "git" in low and "status" in low:
            return "Python: check git workspace status"
        if "pytest" in low or "unittest" in low:
            return "Python: run verification tests"
        return "Run inline Python script"
    if re.match(r"^(?:py|python3?)\s+([^\s]+\.py)", c, flags=re.IGNORECASE):
        m = re.match(r"^(?:py|python3?)\s+([^\s]+\.py)", c, flags=re.IGNORECASE)
        assert m is not None
        return f"Run {Path(m.group(1)).name}"
    if re.match(r"^pytest\b", low) or "unittest" in low:
        return "Run test suite"
    if re.match(r"^git\s+(status|diff|log|rev-parse)\b", low):
        sub = c.split()[1] if len(c.split()) > 1 else "inspect"
        return f"Git {sub}"
    if re.match(r"^(?:npm|pnpm|yarn)\s+run\s+(\S+)", low):
        m = re.match(r"^(?:npm|pnpm|yarn)\s+run\s+(\S+)", low)
        assert m is not None
        return f"Run npm {m.group(1)}"
    if re.match(r"^(?:get-childitem|gci|ls|dir|rg|grep|select-string)\b", low):
        return "Scan workspace files"
    if len(c) > 64:
        return c[:63].rstrip() + "…"
    return c


def clean_reasoning_text(raw_text: str, max_len: int = 160) -> str:
    """Extract a crisp single-line summary from Codex reasoning items (strips Markdown bold)."""
    text = (raw_text or "").strip()
    if not text:
        return ""
    first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", first_line)
    cleaned = re.sub(r"^[#>*\-\s]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def extract_prompt_summary(raw_prompt: str, max_len: int = 180) -> str:
    """Extract the concise task objective from structured or plain-text prompts."""
    lines = [ln.strip() for ln in (raw_prompt or "").splitlines()]
    in_priority_section = False
    priority_headers = ("objective", "audit target", "blocking issues", "user feedback")
    candidate = ""
    for ln in lines:
        if not ln:
            continue
        if ln.startswith("#"):
            hdr = ln.lstrip("#").strip().lower()
            in_priority_section = any(h in hdr for h in priority_headers)
            continue
        if in_priority_section:
            candidate = re.sub(r"^[-*0-9.)\s]+", "", ln).strip()
            if candidate:
                break
    if not candidate:
        for ln in lines:
            if ln and not ln.startswith("#") and not ln.startswith("["):
                candidate = re.sub(r"^[-*0-9.)\s]+", "", ln).strip()
                if candidate:
                    break
    candidate = re.sub(r"\s+", " ", candidate).strip()
    if len(candidate) > max_len:
        return candidate[: max_len - 1].rstrip() + "…"
    return candidate


def normalize_rel_path(path_str: str, workdir: Path | None) -> str:
    """Format a file path cleanly relative to workdir when possible."""
    raw = (path_str or "").strip()
    if not raw:
        return ""
    if workdir is not None:
        try:
            p = Path(raw)
            if p.is_absolute():
                return p.resolve().relative_to(workdir.resolve()).as_posix()
            return p.as_posix()
        except Exception:
            pass
    return raw.replace("\\", "/")


def extract_live_event_update(evt: dict[str, Any], *, workdir: Path | None = None) -> dict[str, Any] | None:
    """Extract structured live progress telemetry (activity, thought, command, files, counters) from a Codex JSONL event."""
    evt_type = str(evt.get("type", ""))
    sid = _extract_id_from_obj(evt)

    if evt_type == "thread.started":
        return {"session_id": sid, "activity": "starting", "step_kind": "session", "step_label": "Session initialized"}
    if evt_type == "turn.started":
        return {"session_id": sid, "activity": "thinking", "step_kind": "thinking", "step_label": "Analyzing task"}
    if evt_type == "turn.completed":
        usage = evt.get("usage") if isinstance(evt.get("usage"), dict) else None
        return {
            "session_id": sid,
            "activity": "finishing",
            "step_kind": "done",
            "step_label": "Turn completed",
            "clear_current_command": True,
            "usage": usage,
        }
    if evt_type in ("error", "turn.failed", "stream_error"):
        msg = evt.get("message") or evt.get("error") or "Error reported by Codex"
        if isinstance(msg, dict):
            msg = msg.get("message") or json.dumps(msg, ensure_ascii=False)
        return {
            "session_id": sid,
            "activity": "error",
            "step_kind": "error",
            "step_label": f"Error: {str(msg)[:140]}",
            "clear_current_command": True,
        }

    item = evt.get("item")
    if not isinstance(item, dict):
        return {"session_id": sid} if sid else None

    itype = str(item.get("type", ""))

    if evt_type == "item.started":
        if itype == "command_execution":
            cmd_clean = clean_shell_command(str(item.get("command") or ""))
            cmd_short = summarize_command_for_user(cmd_clean)
            return {
                "session_id": sid,
                "activity": "command",
                "current_command": cmd_short,
                "inc_metrics": {"commands_run": 1},
            }
        if itype == "file_change":
            return {"session_id": sid, "activity": "editing", "step_kind": "file", "step_label": "Editing workspace files"}
        if itype in ("image_generation", "image_generation_call"):
            return {
                "session_id": sid,
                "activity": "image",
                "inc_metrics": {"images_generated": 1},
                "step_kind": "image",
                "step_label": "Generating image",
            }
        if itype == "mcp_tool_call":
            srv = str(item.get("server") or "").strip()
            tool_name = str(item.get("tool") or item.get("name") or "tool").strip()
            full_tool = f"{srv}.{tool_name}" if srv else tool_name
            return {
                "session_id": sid,
                "activity": "tool",
                "step_kind": "tool",
                "step_label": f"Tool: {full_tool}",
            }
        if itype == "web_search":
            q = str(item.get("query") or "").strip()
            return {
                "session_id": sid,
                "activity": "searching",
                "step_kind": "search",
                "step_label": f"Search: {q[:100]}" if q else "Searching web",
            }

    elif evt_type == "item.completed":
        if itype == "reasoning":
            thought = clean_reasoning_text(str(item.get("text") or ""))
            return {
                "session_id": sid,
                "activity": "thinking",
                "latest_thought": thought or None,
                "inc_metrics": {"reasoning_steps": 1},
                "step_kind": "thinking",
                "step_label": thought or "Reasoning step completed",
            }
        if itype == "command_execution":
            cmd_clean = clean_shell_command(str(item.get("command") or ""))
            cmd_short = summarize_command_for_user(cmd_clean)
            exit_code = item.get("exit_code")
            failed = isinstance(exit_code, int) and exit_code != 0
            inc = {"commands_failed": 1} if failed else None
            tag = f"exit {exit_code}" if isinstance(exit_code, int) else str(item.get("status") or "done")
            label = f"{'✕' if failed else '✓'} {cmd_short}" + (f" ({tag})" if failed else "")
            return {
                "session_id": sid,
                "activity": "thinking",
                "clear_current_command": True,
                "last_command": {"command": cmd_short, "exit_code": exit_code},
                "inc_metrics": inc,
                "step_kind": "command_err" if failed else "command_ok",
                "step_label": label,
            }
        if itype == "file_change":
            changes = item.get("changes")
            touched: list[dict[str, str]] = []
            if isinstance(changes, list):
                kind_map = {"add": "added", "create": "added", "update": "modified", "modify": "modified", "delete": "deleted", "remove": "deleted"}
                for c in changes:
                    if not isinstance(c, dict) or not c.get("path"):
                        continue
                    rel = normalize_rel_path(str(c["path"]), workdir)
                    st = kind_map.get(str(c.get("kind") or "").lower(), "modified")
                    touched.append({"path": rel, "status": st})
            paths_preview = ", ".join(t["path"] for t in touched[:3])
            label = f"Updated {paths_preview}" + (f" (+{len(touched) - 3})" if len(touched) > 3 else "") if touched else "File changes applied"
            return {
                "session_id": sid,
                "activity": "editing",
                "touched_files": touched or None,
                "step_kind": "file",
                "step_label": label,
            }
        if itype == "mcp_tool_call":
            srv = str(item.get("server") or "").strip()
            tool_name = str(item.get("tool") or item.get("name") or "tool").strip()
            full_tool = f"{srv}.{tool_name}" if srv else tool_name
            has_err = bool(item.get("error")) or str(item.get("status") or "").lower() == "failed"
            return {
                "session_id": sid,
                "activity": "thinking",
                "inc_metrics": {"tool_calls": 1},
                "step_kind": "error" if has_err else "tool",
                "step_label": f"{'✕' if has_err else '✓'} Tool: {full_tool}",
            }
        if itype == "web_search":
            q = str(item.get("query") or "").strip()
            res_list = item.get("results")
            cnt = len(res_list) if isinstance(res_list, list) else 0
            label = f"Searched: {q[:95]}" + (f" ({cnt})" if cnt else "") if q else "Web search completed"
            return {
                "session_id": sid,
                "activity": "thinking",
                "inc_metrics": {"web_searches": 1},
                "step_kind": "search",
                "step_label": label,
            }
        if itype == "agent_message":
            txt = str(item.get("text") or "").strip()
            if txt and not txt.startswith("{"):
                snippet = re.sub(r"\s+", " ", txt)[:140]
                return {
                    "session_id": sid,
                    "activity": "writing",
                    "step_kind": "message",
                    "step_label": snippet,
                }
            return {"session_id": sid, "activity": "writing", "step_kind": "message", "step_label": "Preparing structured report"}

    return {"session_id": sid} if sid else None


def describe_jsonl_milestone(evt: dict[str, Any]) -> tuple[str, str] | None:
    """Convert a `codex exec --json` event into a concise human-readable progress milestone."""
    upd = extract_live_event_update(evt)
    if upd and upd.get("step_label"):
        return str(upd.get("step_kind") or "step"), str(upd["step_label"])
    return None


def parse_jsonl_events(raw_stdout: str) -> dict[str, Any]:
    """Extract session_id, usage, last agent message fallback, and errors from `codex exec --json` output."""
    session_id: str | None = None
    usage: dict[str, Any] | None = None
    errors: list[str] = []
    agent_messages: list[str] = []
    event_count = 0
    event_tail = deque(maxlen=8)
    touched = set()

    # Match text-mode archive iteration. Unicode separators are JSON string data.
    for line in io.StringIO(raw_stdout, newline=None):
        s = line.strip()
        if not s:
            continue
        try:
            evt = json.loads(s)
        except json.JSONDecodeError:
            continue
        if not isinstance(evt, dict):
            continue

        event_count += 1
        if step := event_milestone(evt):
            event_tail.append(step)
        evt_type = str(evt.get("type", ""))

        if session_id is None:
            candidate = _extract_id_from_obj(evt)
            if candidate:
                session_id = candidate

        if "usage" in evt and isinstance(evt["usage"], dict):
            usage = evt["usage"]

        if evt_type in ("error", "turn.failed", "stream_error"):
            msg = evt.get("message") or evt.get("error")
            if isinstance(msg, dict):
                msg = msg.get("message") or json.dumps(msg, ensure_ascii=False)
            if msg:
                errors.append(str(msg))

        item = evt.get("item")
        if isinstance(item, dict):
            item_type = str(item.get("type", ""))
            if item_type == "file_change":
                # Independent of telemetry and workspace observations. Even a
                # write later reverted by the worker matters in read-only mode.
                changes = item.get("changes")
                paths = {str(c["path"]) for c in (changes if isinstance(changes, list) else [])
                         if isinstance(c, dict) and c.get("path")}
                touched.update(paths or {"<unknown>"})
            if item_type in ("agent_message", "assistant_message", "message"):
                text = item.get("text")
                if isinstance(text, str) and text.strip():
                    agent_messages.append(text.strip())
                elif isinstance(item.get("content"), list):
                    parts = [
                        p.get("text", "")
                        for p in item["content"]
                        if isinstance(p, dict) and isinstance(p.get("text"), str)
                    ]
                    joined = "\n".join(p for p in parts if p).strip()
                    if joined:
                        agent_messages.append(joined)

    return {
        "session_id": session_id,
        "usage": usage,
        "errors": errors,
        "last_agent_message": agent_messages[-1] if agent_messages else None,
        "event_count": event_count,
        "files_touched": len(touched),
        "event_tail": list(event_tail),
    }


def _is_safe_session_segment(session_id: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{3,127}", session_id))


def prune_session_generated_images(session_id: str | None, codex_home: Path | None = None) -> dict[str, int]:
    """Remove only this session's raw intermediate image cache under `$CODEX_HOME/generated_images/<session_id>`."""
    if not session_id or not _is_safe_session_segment(session_id):
        return {"files": 0, "bytes": 0}
    home = codex_home or get_codex_home()
    target_dir = home / "generated_images" / session_id
    if not target_dir.exists() or not target_dir.is_dir():
        return {"files": 0, "bytes": 0}

    files_count = 0
    bytes_count = 0
    for p in target_dir.rglob("*"):
        if p.is_file():
            files_count += 1
            try:
                bytes_count += p.stat().st_size
            except OSError:
                pass
    shutil.rmtree(target_dir, ignore_errors=True)
    return {"files": files_count, "bytes": bytes_count}


def build_codex_command(
    *,
    codex_bin: str,
    mode: str,
    workdir: Path,
    model: str | None,
    effort: str | None,
    sandbox: str,
    approval: str,
    output_file: Path,
    schema_file: Path | None,
    images: list[str],
    add_dirs: list[str],
    worktree: bool,
    skip_git_repo_check: bool,
    ephemeral: bool = False,
    inherit_path: str | None = None,
    platform_name: str | None = None,
    session_id: str | None = None,
    extra_configs: list[str] | None = None,
) -> list[str]:
    if effort is not None and effort not in VALID_EFFORTS:
        raise ValueError(f"Unsupported reasoning effort '{effort}'. Valid: {', '.join(VALID_EFFORTS)}")
    if sandbox not in VALID_SANDBOXES:
        raise ValueError(f"Unsupported sandbox '{sandbox}'. Valid: {', '.join(VALID_SANDBOXES)}")

    config_overrides: list[str] = [
        f'sandbox_mode="{sandbox}"',
        f'approval_policy="{approval}"',
    ]
    is_windows = (platform_name or os.name) == "nt"
    if is_windows and sandbox in ("workspace-write", "read-only"):
        # Match the desktop preference without changing the user's saved configuration.
        config_overrides.append("features.prefer_mxc=true")
    if effort:
        config_overrides.insert(0, f'model_reasoning_effort="{effort}"')
    if inherit_path:
        path_key = "Path" if is_windows else "PATH"
        config_overrides.append(f"shell_environment_policy.set.{path_key}={json.dumps(inherit_path)}")
        config_overrides.append('shell_environment_policy.set.PYTHONUTF8="1"')
        config_overrides.append('shell_environment_policy.set.PYTHONIOENCODING="utf-8"')
    if extra_configs:
        config_overrides.extend(extra_configs)

    cmd: list[str] = [codex_bin, "exec"]

    if mode in ("run", "review"):
        cmd.extend(["-C", str(workdir), "-s", sandbox])
    # --add-dir belongs to exec, before the resume subcommand.
    if mode in ("run", "resume"):
        for d in add_dirs:
            cmd.extend(["--add-dir", str(Path(d).resolve())])
    if mode == "resume":
        if not session_id:
            raise ValueError("session_id is required for resume mode.")
        cmd.append("resume")
    elif mode == "fork":
        if not session_id:
            raise ValueError("session_id is required for fork mode.")
        cmd.append("fork")
    elif mode not in ("run", "review"):
        raise ValueError(f"Unknown mode: {mode}")

    if model:
        cmd.extend(["-m", model])
    for ov in config_overrides:
        cmd.extend(["-c", ov])

    if skip_git_repo_check:
        cmd.append("--skip-git-repo-check")
    if ephemeral:
        cmd.append("--ephemeral")
    if worktree:
        cmd.append("--worktree")
    for img in images:
        cmd.extend(["-i", str(Path(img).resolve())])
    if schema_file is not None:
        cmd.extend(["--output-schema", str(schema_file.resolve())])

    cmd.extend(["--json", "-o", str(output_file)])

    if mode in ("resume", "fork") and session_id:
        cmd.append(session_id)

    cmd.append("-")
    return cmd


def _run_codex_streaming(
    cmd: list[str],
    *,
    prompt_text: str,
    workdir: Path,
    env: dict[str, str],
    timeout_sec: int,
    idle_timeout_sec: int = 0,
    on_event: Any = None,
) -> tuple[int, str, str, str | None]:
    """Execute Codex via Popen, streaming JSONL events with wall-clock and idle-stall watchdogs."""
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(workdir),
        env=env,
    )

    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    timeout_reason: str | None = None
    stop_watch = threading.Event()
    started_at = time.monotonic()
    last_activity = [started_at]

    def _drain_stderr() -> None:
        assert proc.stderr is not None
        with proc.stderr:
            for line in proc.stderr:
                stderr_lines.append(line)

    def _feed_stdin() -> None:
        assert proc.stdin is not None
        try:
            proc.stdin.write(prompt_text)
        except OSError:
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    def _watchdog() -> None:
        nonlocal timeout_reason
        while not stop_watch.wait(0.5):
            now = time.monotonic()
            if timeout_sec and timeout_sec > 0 and (now - started_at) >= float(timeout_sec):
                timeout_reason = "wall_clock"
            elif idle_timeout_sec and idle_timeout_sec > 0 and (now - last_activity[0]) >= float(idle_timeout_sec):
                timeout_reason = "idle_stall"
            if timeout_reason is not None:
                try:
                    proc.terminate()
                except OSError:
                    pass
                return

    err_thread = threading.Thread(target=_drain_stderr, daemon=True)
    in_thread = threading.Thread(target=_feed_stdin, daemon=True)
    err_thread.start()
    in_thread.start()

    watch_thread: threading.Thread | None = None
    if (timeout_sec and timeout_sec > 0) or (idle_timeout_sec and idle_timeout_sec > 0):
        watch_thread = threading.Thread(target=_watchdog, daemon=True)
        watch_thread.start()

    try:
        assert proc.stdout is not None
        with proc.stdout:
            for line in proc.stdout:
                last_activity[0] = time.monotonic()
                stdout_lines.append(line)
                if on_event is not None:
                    s = line.strip()
                    if s:
                        try:
                            evt = json.loads(s)
                            if isinstance(evt, dict):
                                on_event(evt)
                        except ValueError:
                            pass
        proc.wait()
    finally:
        stop_watch.set()
        if watch_thread is not None:
            watch_thread.join(timeout=2.0)
        in_thread.join(timeout=2.0)
        err_thread.join(timeout=2.0)

    exit_code = 124 if timeout_reason else int(proc.returncode or 0)
    return exit_code, "".join(stdout_lines), "".join(stderr_lines), timeout_reason


def execute_codex_turn(
    *,
    mode: str,
    args: argparse.Namespace,
    alias: str,
    target_session_id: str | None,
) -> dict[str, Any]:
    defaults = resolve_defaults()
    workdir = Path(args.workdir).resolve()
    if not workdir.exists() or not workdir.is_dir():
        raise FileNotFoundError(f"Working directory does not exist: {workdir}")

    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    codex_bin = find_codex_binary(args.codex_bin or defaults["codex_bin"])
    raw_prompt = read_prompt_text(args)
    from team_context import private_workspace
    workflow = getattr(args, "workflow", None) or {}
    if private_workspace(workdir, research=workflow.get("budget_version") == 5 and workflow.get("research") is True):
        raise ValueError("Local-only workspace. Do not transmit private files or excerpts to remote Codex.")

    default_phase_by_mode = {"run": "implement", "resume": "revise", "review": "review", "fork": "explore"}
    effective_phase = getattr(args, "phase", None) or default_phase_by_mode.get(mode, "implement")
    is_review_phase = mode == "review" or effective_phase == "review"

    schema_file: Path | None = None
    if not args.no_schema:
        default_schema = DEFAULT_REVIEW_SCHEMA_PATH if is_review_phase else DEFAULT_SCHEMA_PATH
        schema_file = Path(args.schema).resolve() if args.schema else default_schema
        if not schema_file.exists():
            raise FileNotFoundError(f"Output schema not found: {schema_file}")

    store = load_sessions(workdir, state_dir)
    sessions = store.setdefault("sessions", {})
    existing = sessions.get(alias, {})

    auto_context_enabled = not bool(getattr(args, "no_auto_context", False))
    explicit_ledger = getattr(args, "ledger", None)
    extra_ctx_files = list(getattr(args, "context_file", None) or [])
    if auto_context_enabled or explicit_ledger or extra_ctx_files:
        ctx_pack = build_context_pack(
            workdir,
            state_dir=state_dir,
            explicit_ledger=explicit_ledger,
            extra_context_files=extra_ctx_files,
            last_context_fingerprint=existing.get("last_context_fingerprint") if mode == "resume" else None,
            force_include=bool(explicit_ledger or extra_ctx_files),
            include_auto_sources=auto_context_enabled,
            conversation_id=getattr(args, "conversation", None),
        )
    else:
        ctx_pack = {
            "included": False,
            "delta_skipped": False,
            "fingerprint": None,
            "chars": 0,
            "redacted_count": 0,
            "ledger_path": None,
            "board_path": None,
            "sources": [],
            "text": "",
        }
    context_sync_meta = {k: v for k, v in ctx_pack.items() if k != "text"}
    if getattr(args, "workflow", None):
        context_sync_meta.update(included=True, chars=len(raw_prompt), fingerprint=args.workflow["packet_sha256"],
                                 sources=[{"kind": "selected_user_turns", "steps": args.workflow["user_steps"]}])
    final_prompt = wrap_prompt(
        raw_prompt,
        raw_mode=args.raw_prompt,
        phase=effective_phase,
        context_text=ctx_pack["text"],
    )
    parent_meta: dict[str, Any] = {}
    if mode in ("resume", "fork") and target_session_id:
        for meta in sessions.values():
            if meta.get("session_id") == target_session_id:
                parent_meta = meta
                break

    if mode in ("resume", "fork"):
        effective_model = args.model or existing.get("model") or parent_meta.get("model") or defaults["model"]
        effective_effort = args.effort or existing.get("effort") or parent_meta.get("effort") or defaults["effort"]
        effective_sandbox = (
            args.sandbox or existing.get("sandbox") or parent_meta.get("sandbox") or defaults["sandbox"]
        )
    elif mode == "review":
        effective_model = (
            args.model if args.model is not None else (defaults["review_model"] or defaults["model"])
        )
        effective_effort = (
            args.effort if args.effort is not None else (defaults["review_effort"] or defaults["effort"])
        )
        effective_sandbox = args.sandbox if args.sandbox is not None else "read-only"
    else:
        effective_model = args.model if args.model is not None else defaults["model"]
        effective_effort = args.effort if args.effort is not None else defaults["effort"]
        effective_sandbox = args.sandbox if args.sandbox is not None else defaults["sandbox"]

    if is_review_phase:
        if args.sandbox not in (None, "read-only") or getattr(args, "add_dir", None):
            raise ValueError("Audit sessions require read-only access without writable --add-dir.")
        if args.config and any(re.match(r"\s*(?:sandbox|approval_policy|permissions|profile|model)", c) for c in args.config):
            raise ValueError("Use explicit review settings. Permission overrides are not allowed.")
        effective_sandbox = "read-only"
    # Only the bound team dispatcher can select a validated alternative worker.
    explicit_worker = getattr(args, "selected_team_worker", None)
    auto_worker = defaults["model"] in FLAGSHIP_POLICIES and not is_review_phase and not explicit_worker
    if effective_model in FLAGSHIP_POLICIES or auto_worker:
        catalog = getattr(args, "worker_catalog", None) or read_codex_models_catalog(
            codex_bin=codex_bin, refresh=not is_review_phase)
        if catalog.get("stale") and not is_review_phase:
            raise ValueError("Cannot confirm the current flagship. Refresh the model catalog before execution.")
        if is_review_phase:
            flagship = select_model(catalog, "latest-flagship", effective_effort)
        else:
            flagship, effective_effort = flagship_worker(catalog, effective_effort)
        if auto_worker and args.model and args.model not in FLAGSHIP_POLICIES and args.model != flagship:
            raise ValueError(f"This worker requires {flagship}. Omit --model to select it automatically.")
        if not is_review_phase and any(re.match(r"\s*(model|profile|model_reasoning_effort)\s*=", opt)
                                       for opt in (args.config or [])):
            raise ValueError("Use --effort for workers. The latest flagship and minimum high are enforced.")
        effective_model = flagship
    effective_approval = args.approval if args.approval is not None else defaults["approval"]
    # Quality-first guard: never let a global ephemeral default break an active resume/fork session
    if args.ephemeral is not None:
        effective_ephemeral = bool(args.ephemeral)
    elif mode in ("resume", "fork"):
        effective_ephemeral = False
    else:
        effective_ephemeral = bool(defaults["ephemeral"])
    effective_prune_images = (
        bool(args.prune_generated_images)
        if args.prune_generated_images is not None
        else bool(defaults["prune_generated_images"])
    )
    effective_inherit_path = (
        bool(args.inherit_path) if args.inherit_path is not None else (not bool(defaults["no_inherit_path"]))
    )
    effective_allow_api_key = (
        bool(args.allow_api_key) if args.allow_api_key is not None else bool(defaults["allow_api_key"])
    )

    prior_turns = existing.get("turns", [])
    turn_num = len(prior_turns) + 1
    prior_revisions = sum(
        1 for t in prior_turns if (t.get("phase") == "revise" or (t.get("phase") is None and t.get("mode") == "resume"))
    )
    revision_round = (prior_revisions + 1) if effective_phase == "revise" else prior_revisions
    max_review_rounds = int(defaults["max_review_rounds"])
    review_loop_warning: str | None = None
    if not getattr(args, "workflow", None) and effective_phase == "revise" and revision_round > max_review_rounds:
        review_loop_warning = (
            f"Revision round {revision_round} exceeds the configured cap ({max_review_rounds}). "
            "Avoid infinite loops: escalate any remaining blocking issues to the user with clear options."
        )
    _, _, runs_dir = state_paths(workdir, state_dir)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    run_dir = runs_dir / f"{stamp}_{alias}_t{turn_num}"
    run_dir.mkdir(parents=True, exist_ok=True)

    prompt_log = run_dir / "prompt.md"
    events_log = run_dir / "events.jsonl"
    stderr_log = run_dir / "stderr.log"
    last_msg_file = run_dir / ("last_message.json" if schema_file else "last_message.txt")
    result_file = run_dir / "result.json"

    prompt_log.write_text(final_prompt, encoding="utf-8")

    forwarded_path = os.environ.get("PATH") if effective_inherit_path else None
    cmd = build_codex_command(
        codex_bin=codex_bin,
        mode=mode,
        workdir=workdir,
        model=effective_model,
        effort=effective_effort,
        sandbox=effective_sandbox,
        approval=effective_approval,
        output_file=last_msg_file,
        schema_file=schema_file,
        images=args.image or [],
        add_dirs=getattr(args, "add_dir", None) or [],
        worktree=bool(args.worktree),
        skip_git_repo_check=not bool(args.require_git),
        ephemeral=effective_ephemeral,
        inherit_path=forwarded_path,
        session_id=target_session_id,
        extra_configs=args.config or [],
    )

    env = build_codex_env(allow_api_key=effective_allow_api_key)
    telemetry = BridgeTelemetryStore(resolve_telemetry_dir(state_dir))
    call_id = f"{alias}-{uuid.uuid4().hex[:8]}"
    # The worker owns the result. A busy or read-only monitor must never abort
    # stdout consumption, erase an already completed turn, or cause a second dispatch.
    telemetry_drops = set()

    def publish(method, *args, **kwargs):
        try:
            getattr(telemetry, method)(*args, **kwargs)
            return True
        except (OSError, ValueError, TypeError, RuntimeError, KeyError):
            telemetry_drops.add(method)
            return False

    publish("start_call",
        call_id=call_id,
        mode=mode,
        phase=effective_phase,
        revision_round=revision_round if effective_phase == "revise" else None,
        alias=alias,
        workdir=str(workdir),
        model=effective_model,
        effort=effective_effort,
        sandbox=effective_sandbox,
        ephemeral=effective_ephemeral,
        prompt_preview=raw_prompt,
        prompt_summary=extract_prompt_summary(raw_prompt),
        workflow=getattr(args, "workflow", None),
    )

    collaboration = (getattr(args, "workflow", None) or {}).get("budget_version") == 5
    sources = getattr(args, "team_inputs", [])
    declared = getattr(args, "team_outputs", [])
    review_anchors = [*sources, *declared] if collaboration and is_review_phase else None
    priority_dirs = None
    if review_anchors is not None:
        from team_context import ArtifactScope
        priority_dirs = ArtifactScope(review_anchors).priority_dirs()
    snapshot_start = time.monotonic()
    before_snap = snapshot_workspace(workdir, priority_dirs=priority_dirs, review_anchors=review_anchors or ())
    snapshot_sec = round(time.monotonic() - snapshot_start, 3)

    retry_progress_at = 0.0

    def _on_live_event(evt: dict[str, Any]) -> None:
        nonlocal retry_progress_at
        if time.monotonic() < retry_progress_at:
            return
        try:
            upd = extract_live_event_update(evt, workdir=workdir)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            telemetry_drops.add("decode")
            return
        if upd and not publish("update_call", call_id, **upd):
            retry_progress_at = time.monotonic() + 2.0

    effective_idle_timeout = (
        int(args.idle_timeout) if getattr(args, "idle_timeout", None) is not None else int(defaults["idle_timeout"])
    )

    t0 = time.monotonic()
    launch_error: str | None = None
    try:
        exit_code, stdout_text, stderr_text, timeout_reason = _run_codex_streaming(
            cmd,
            prompt_text=final_prompt,
            workdir=workdir,
            env=env,
            timeout_sec=int(args.timeout or 0),
            idle_timeout_sec=effective_idle_timeout,
            on_event=_on_live_event,
        )
    except Exception as exc:
        exit_code = 127 if isinstance(exc, FileNotFoundError) else 126
        stdout_text = ""
        stderr_text = ""
        timeout_reason = None
        launch_error = f"Failed to launch Codex subprocess ({type(exc).__name__}): {exc}"
    timed_out = timeout_reason is not None
    duration_sec = round(time.monotonic() - t0, 2)
    workspace_audit = diff_workspace_snapshot(workdir, before_snap)

    events_log = write_event_log(events_log, stdout_text)
    stderr_log.write_text(stderr_text, encoding="utf-8")

    parsed = parse_jsonl_events(stdout_text)
    resolved_session_id = parsed["session_id"] or target_session_id

    raw_last_message = ""
    if last_msg_file.exists():
        raw_last_message = last_msg_file.read_text(encoding="utf-8", errors="replace").strip()
    elif parsed["last_agent_message"]:
        raw_last_message = parsed["last_agent_message"]

    report_obj: dict[str, Any] | None = None
    parse_warning: str | None = None
    if raw_last_message and schema_file is not None:
        try:
            loaded = json.loads(raw_last_message)
            if isinstance(loaded, dict):
                report_obj = loaded
            else:
                parse_warning = "Expected JSON object matching schema, got non-object JSON."
        except json.JSONDecodeError as exc:
            parse_warning = f"Could not parse last message as JSON: {exc}"

    # Normalize before writing conclusions, handoffs or the workspace board.
    # Normalization fills absent arrays. Preserve the distinction between
    # legacy silence and an explicit all-clear without changing the report schema.
    missing_important = collaboration and isinstance(report_obj, dict) and "important" not in report_obj
    report_blocked = False
    if collaboration and raw_last_message:
        from team import clean_report
        from team_context import PrivateMaterial
        try:
            report_obj = clean_report(report_obj)
        except ValueError as exc:
            report_blocked = isinstance(exc, PrivateMaterial)
            report_obj = None
            raw_last_message = ""
            parse_warning = "Feedback withheld. Check the local result." if report_blocked else "Invalid feedback."

    ok = (launch_error is None and exit_code == 0 and not timed_out and bool(raw_last_message)
          and parse_warning is None and not parsed["errors"])
    error_parts: list[str] = []
    if schema_file == DEFAULT_REVIEW_SCHEMA_PATH and report_obj is not None:
        verdict = report_obj.get("verdict")
        blocking = report_obj.get("blocking_issues")
        if (not isinstance(blocking, list) or verdict not in {"approve", "request_changes"}
                or (verdict == "approve") == bool(blocking) or not report_obj.get("checked_items")):
            ok = False
            error_parts.append("Incomplete or contradictory read-only review. Check evidence before retrying.")
    changed_entries = workspace_audit.get("changed_files") or []
    scope_failed = False
    if collaboration:
        # The legacy handoff, gate and telemetry are written before the team
        # record. Project only checked claims here. Keep the full audit local.
        from team import actual_changes
        from team_context import artifact_claims
        try:
            changes = actual_changes(workdir, workspace_audit, review_anchors=review_anchors,
                                     sandbox=effective_sandbox, touched=parsed["files_touched"])
            _, _, owned = artifact_claims(workdir, getattr(args, "add_dir", None) or [], sources, declared,
                                          (report_obj or {}).get("artifacts", []), changes, build=not is_review_phase)
            changed_entries = [{"path": n, "status": status} for n, status in owned.items()]
        except (ValueError, OSError):
            ok = False
            scope_failed = True
            changed_entries = []
            error_parts.append("Workspace changes failed the task scope or read-only check.")
    elif is_review_phase and (changed_entries or parsed["files_touched"]):
        ok = False
        error_parts.append("Workspace changed during read-only review. Reconcile changes and audit again.")
    if launch_error:
        error_parts.append(launch_error)
    changed_count = len(workspace_audit.get("changed_files") or [])
    if timed_out:
        if timeout_reason == "idle_stall":
            msg = f"Codex stalled with no activity for {effective_idle_timeout}s."
        else:
            msg = f"Codex hit wall-clock timeout after {args.timeout}s while still active."
        if changed_count > 0:
            msg += f" ({changed_count} file(s) already written to workspace; resumable if non-ephemeral.)"
        error_parts.append(msg)
    if exit_code != 0:
        error_parts.append(f"Codex exited with code {exit_code}.")
    if parsed["errors"]:
        error_parts.extend(parsed["errors"])
    if parse_warning:
        error_parts.append(parse_warning)
    if not ok and stderr_text.strip():
        tail = "\n".join(stderr_text.strip().splitlines()[-12:])
        error_parts.append(f"stderr tail:\n{tail}")

    pruned_images: dict[str, int] | None = None
    if ok and effective_prune_images and resolved_session_id:
        pruned_images = prune_session_generated_images(resolved_session_id)

    if timed_out:
        final_status = "timed_out"
        final_conclusion = raw_last_message[:240] if raw_last_message else ""
    elif isinstance(report_obj, dict):
        if is_review_phase:
            final_status = (report_obj.get("verdict") or "assessment") if ok else "failed"
            final_conclusion = report_obj.get("summary") or report_obj.get("proposal") or raw_last_message[:240]
        else:
            final_status = report_obj.get("status") or ("completed" if ok else "failed")
            final_conclusion = report_obj.get("core_conclusion") or raw_last_message[:240]
    else:
        final_status = "completed" if ok else "failed"
        final_conclusion = raw_last_message[:240]
    error_str = "\n".join(error_parts) if error_parts else None

    verification_payload = None
    key_metrics_payload = None
    review_summary_payload = None
    if isinstance(report_obj, dict):
        if is_review_phase:
            review_summary_payload = {
                "verdict": report_obj.get("verdict"),
                "blocking_count": len(report_obj.get("blocking_issues") or []),
                "advisory_count": len(report_obj.get("advisory_notes") or []),
                "checked_count": len(report_obj.get("checked_items") or []),
            }
        else:
            if isinstance(report_obj.get("verification"), dict):
                verification_payload = report_obj["verification"]
            if isinstance(report_obj.get("key_metrics"), list):
                key_metrics_payload = report_obj["key_metrics"][:6]

    changed_paths = [
        str(item.get("path") or "") for item in changed_entries if isinstance(item, dict) and item.get("path")
    ]
    human_facing_files = [
        p for p in changed_paths if Path(p).suffix.lower() in HUMAN_FACING_EXTS
    ]
    if collaboration and isinstance(report_obj, dict):
        final_status = ("reviewed" if is_review_phase else "completed") if ok else "failed"
        final_conclusion = report_obj.get("summary", "")
        review_summary_payload = None
    requires_gate = (not is_review_phase) and ok and not collaboration
    gate_checklist: list[str] = []
    if requires_gate:
        gate_checklist.append(
            "Stage 3 Inspect: Read handoff.md + actual changed files/visuals and audit both technical accuracy AND user-goal/stance/readability fit (never rubber-stamp regex checks)."
        )
        gate_checklist.append(
            f"Stage 4 Revise: If facts, completeness, or communicative goal/stance fail, bounce back via warm `codex_bridge.py resume` (max {max_review_rounds} rounds)."
        )
        if human_facing_files:
            gate_checklist.append(
                "Stage 5 Gemini Final Authoring (REQUIRED): Human-facing file(s) were touched by Codex — treat them as drafts only. Gemini must rewrite/regenerate the final reader-facing prose & layout end-to-end (no choppy GPT-ese, no superficial 2-sentence patches) and re-verify before replying."
            )
        else:
            gate_checklist.append(
                "Stage 5 Final Polish & Re-Check: Clean up boilerplate/UX copy if needed and re-run verification checks after any final Gemini edit."
            )

    orchestrator_gate: dict[str, Any] = {
        "requires_gemini_review": requires_gate,
        "requires_gemini_final_authoring": bool(requires_gate and human_facing_files),
        "changed_file_count": len(changed_paths),
        "human_facing_files": human_facing_files[:12],
        "required_next_steps": gate_checklist,
    }

    verdict_val = report_obj.get("verdict") if (is_review_phase and isinstance(report_obj, dict)) else None
    blocking_cnt = len(report_obj.get("blocking_issues") or []) if (is_review_phase and isinstance(report_obj, dict)) else 0
    next_action_summary, recommended_next_cmd = build_recommended_next_command(
        workdir=workdir,
        alias=alias,
        mode="review" if is_review_phase else mode,
        ok=ok,
        resumable=not effective_ephemeral,
        timed_out=timed_out,
        verdict=verdict_val,
        blocking_count=blocking_cnt,
        human_facing_files=human_facing_files,
    )

    if getattr(args, "workflow", None):
        next_action_summary = "Gemini 检查当前成果，自行取舍并交付。只有必要修改才继续。"
        recommended_next_cmd = None
    envelope: dict[str, Any] = {
        "ok": ok,
        "workflow": getattr(args, "workflow", None),
        "call_id": call_id,
        "mode": mode,
        "phase": effective_phase,
        "exit_code": exit_code,
        "timeout_reason": timeout_reason,
        "session_alias": alias,
        "session_id": resolved_session_id,
        "ephemeral": effective_ephemeral,
        "resumable": not effective_ephemeral,
        "auth_guard": "api_key_allowed" if effective_allow_api_key else "subscription_only",
        "turn": turn_num,
        "revision_round": revision_round,
        "max_review_rounds": max_review_rounds,
        "review_loop_warning": review_loop_warning,
        "context_sync": context_sync_meta,
        "handoff_path": str(run_dir / HANDOFF_MD_FILENAME),
        "board_path": str(state_paths(workdir, state_dir)[0] / BOARD_MD_FILENAME),
        "next_action": next_action_summary,
        "recommended_next_command": recommended_next_cmd,
        "orchestrator_gate": orchestrator_gate,
        "timestamp": now_iso(),
        "duration_sec": duration_sec,
        "workdir": str(workdir),
        "model": effective_model or "(codex config default)",
        "effort": effective_effort or "(codex config default)",
        "sandbox": effective_sandbox,
        "approval": effective_approval,
        "usage": parsed["usage"],
        "event_count": parsed["event_count"],
        "files_touched": parsed["files_touched"],
        "pruned_generated_images": pruned_images,
        "workspace_audit": workspace_audit,
        **({"scope_failed": True} if scope_failed else {}),
        "report": report_obj,
        **({"missing_important": True} if missing_important else {}),
        **({"report_blocked": True} if report_blocked else {}),
        "raw_last_message": raw_last_message if report_obj is None else None,
        "error": error_str,
        "events_file": events_log.name,
        "run_dir": str(run_dir),
    }

    with sessions_lock(workdir, state_dir):
        store = load_sessions(workdir, state_dir)
        sessions = store.setdefault("sessions", {})
        session_entry = sessions.get(alias) or {
            "alias": alias,
            "session_id": resolved_session_id,
            "created_at": now_iso(),
            "parent_session_id": target_session_id if mode == "fork" else None,
            "resumable": not effective_ephemeral,
            "turns": [],
        }
        if resolved_session_id:
            session_entry["session_id"] = resolved_session_id
        session_entry["updated_at"] = now_iso()
        session_entry["model"] = effective_model
        session_entry["effort"] = effective_effort
        session_entry["sandbox"] = effective_sandbox
        session_entry["ephemeral"] = effective_ephemeral
        session_entry["resumable"] = not effective_ephemeral
        session_entry["last_status"] = final_status
        session_entry["last_conclusion"] = final_conclusion
        if ctx_pack.get("fingerprint"):
            session_entry["last_context_fingerprint"] = ctx_pack["fingerprint"]
        session_entry["turns"].append(
            {
                "turn": turn_num,
                "mode": mode,
                "phase": effective_phase,
                "revision_round": revision_round,
                "timestamp": envelope["timestamp"],
                "ok": ok,
                "ephemeral": effective_ephemeral,
                "duration_sec": duration_sec,
                "run_dir": str(run_dir),
                "handoff_path": str(run_dir / HANDOFF_MD_FILENAME),
                "status": session_entry["last_status"],
            }
        )
        sessions[alias] = session_entry
        if not effective_ephemeral:
            store["last_alias"] = alias
        save_sessions(workdir, store, state_dir)

    try:
        handoff_data = envelope
        if collaboration:
            handoff_data = {**envelope, "workspace_audit": {"changed_files": changed_entries}}
        handoff_file, board_file = write_handoff_and_update_board(
            workdir=workdir,
            state_dir=state_dir,
            run_dir=run_dir,
            envelope=handoff_data,
            sessions_store=store,
            context_sync_meta=context_sync_meta,
            event_tail=parsed["event_tail"],
        )
        envelope["handoff_path"] = str(handoff_file)
        envelope["board_path"] = str(board_file)
    except (OSError, ValueError):
        if not collaboration:
            raise
        # Legacy board is a secondary projection. The v5 session and result are authoritative.
        telemetry_drops.add("legacy_board")
        envelope["handoff_path"] = envelope["board_path"] = None
    result_file.write_text(json.dumps(envelope, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    publish("finish_call",
        call_id,
        ok=ok,
        status=str(final_status or ("completed" if ok else "failed")),
        session_id=resolved_session_id,
        duration_sec=duration_sec,
        snapshot_sec=snapshot_sec,
        usage=parsed["usage"],
        changed_files=changed_entries,
        conclusion=final_conclusion,
        error=error_str,
        run_dir=str(run_dir),
        verification=verification_payload,
        key_metrics=key_metrics_payload,
        review_summary=review_summary_payload,
        timeout_reason=timeout_reason,
        context_sync=context_sync_meta,
        handoff_path=envelope["handoff_path"],
        board_path=envelope["board_path"],
    )

    if telemetry_drops:
        envelope["monitor_warnings"] = sorted(telemetry_drops)
        try:
            result_file.write_text(json.dumps(envelope, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        except OSError:
            pass  # The primary result has already been saved.

    return envelope


def cmd_run(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    alias = slugify(args.name) if args.name else slugify(f"task-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}")
    store = load_sessions(Path(args.workdir).resolve(), state_dir)
    if alias in store.get("sessions", {}) and not args.overwrite_alias:
        alias = f"{alias}-{dt.datetime.now().strftime('%H%M%S')}"
    res = execute_codex_turn(mode="run", args=args, alias=alias, target_session_id=None)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_review(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    alias = slugify(args.name) if args.name else slugify(f"review-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}")
    store = load_sessions(Path(args.workdir).resolve(), state_dir)
    if alias in store.get("sessions", {}) and not args.overwrite_alias:
        alias = f"{alias}-{dt.datetime.now().strftime('%H%M%S')}"
    res = execute_codex_turn(mode="review", args=args, alias=alias, target_session_id=None)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_resume(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    workdir = Path(args.workdir).resolve()
    alias, session_id = resolve_session(workdir, args.session, args.last, state_dir)
    effective_alias = alias or slugify(f"resumed-{session_id[:8]}")
    res = execute_codex_turn(mode="resume", args=args, alias=effective_alias, target_session_id=session_id)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_fork(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    workdir = Path(args.workdir).resolve()
    parent_alias, parent_id = resolve_session(workdir, args.session, args.last, state_dir)
    base_name = args.new_name or f"{parent_alias or 'fork'}-{dt.datetime.now().strftime('%H%M%S')}"
    alias = slugify(base_name)
    res = execute_codex_turn(mode="fork", args=args, alias=alias, target_session_id=parent_id)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_list(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    workdir = Path(args.workdir).resolve()
    store = load_sessions(workdir, state_dir)
    sessions = store.get("sessions", {})
    summary = []
    for alias, meta in sessions.items():
        summary.append(
            {
                "alias": alias,
                "session_id": meta.get("session_id"),
                "turns": len(meta.get("turns", [])),
                "model": meta.get("model") or "(codex config default)",
                "effort": meta.get("effort") or "(codex config default)",
                "sandbox": meta.get("sandbox"),
                "resumable": meta.get("resumable", True),
                "last_status": meta.get("last_status"),
                "updated_at": meta.get("updated_at"),
                "last_conclusion": meta.get("last_conclusion"),
                "is_last": alias == store.get("last_alias"),
            }
        )
    print(json.dumps({"workdir": str(workdir), "sessions": summary}, ensure_ascii=False, indent=2))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    workdir = Path(args.workdir).resolve()
    store = load_sessions(workdir, state_dir)
    alias = args.session or store.get("last_alias")
    if not alias or alias not in store.get("sessions", {}):
        print(json.dumps({"ok": False, "error": f"Session not found: {alias}"}, ensure_ascii=False, indent=2))
        return 1
    meta = store["sessions"][alias]
    turns = meta.get("turns", [])
    latest_result = None
    if turns:
        idx = (args.turn - 1) if args.turn else -1
        if -len(turns) <= idx < len(turns):
            rf = Path(turns[idx]["run_dir"]) / "result.json"
            if rf.exists():
                latest_result = json.loads(rf.read_text(encoding="utf-8"))
    print(json.dumps({"ok": True, "session": meta, "result": latest_result}, ensure_ascii=False, indent=2))
    return 0


def cmd_models(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    catalog = read_codex_models_catalog(codex_bin=args.codex_bin or defaults["codex_bin"], refresh=args.refresh)
    policy = defaults["model"]
    catalog["bridge_defaults"] = {
        "model": select_model(catalog, policy, None) if policy in FLAGSHIP_POLICIES else policy or "(codex config default)",
        "model_policy": policy,
        "team_selection": "Gemini selects review_model, review_effort and work_effort per task. Workers require at least high.",
        "effort": "Gemini selects high or above" if policy in FLAGSHIP_POLICIES else defaults["effort"] or "(codex config default)",
        "sandbox": defaults["sandbox"],
    }
    catalog["ok"] = True
    print(json.dumps(catalog, ensure_ascii=False, indent=2))
    return 0


def cmd_quota(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    allow_api = bool(args.allow_api_key) if args.allow_api_key is not None else bool(defaults["allow_api_key"])
    res = query_codex_quota(
        codex_bin=args.codex_bin or defaults["codex_bin"],
        allow_api_key=allow_api,
        timeout_sec=float(args.timeout or 15.0),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


def cmd_telemetry(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    store = BridgeTelemetryStore(resolve_telemetry_dir(state_dir))
    if args.clear:
        print(json.dumps(store.clear_history(), ensure_ascii=False, indent=2))
        return 0
    snap = store.read_snapshot(limit=args.limit)
    snap["ok"] = True
    print(json.dumps(snap, ensure_ascii=False, indent=2))
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    """Inspect or clean `$CODEX_HOME` caches (`generated_images` and optionally `sessions`) for bridge-tracked sessions."""
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    workdir = Path(args.workdir).resolve()
    store = load_sessions(workdir, state_dir)
    sessions = store.get("sessions", {})

    if args.session:
        if args.session not in sessions:
            print(json.dumps({"ok": False, "error": f"Session alias not found: {args.session}"}, ensure_ascii=False, indent=2))
            return 1
        target_entries = {args.session: sessions[args.session]}
    else:
        target_entries = sessions

    codex_home = get_codex_home()
    candidates: list[dict[str, Any]] = []
    total_bytes = 0

    for alias, meta in target_entries.items():
        sid = meta.get("session_id")
        if not sid or not _is_safe_session_segment(sid):
            continue

        gen_dir = codex_home / "generated_images" / sid
        if gen_dir.exists() and gen_dir.is_dir():
            sz = sum(p.stat().st_size for p in gen_dir.rglob("*") if p.is_file())
            candidates.append({"alias": alias, "session_id": sid, "kind": "generated_images", "path": str(gen_dir), "bytes": sz})
            total_bytes += sz

        if args.include_sessions:
            sess_root = codex_home / "sessions"
            if sess_root.exists():
                for p in sess_root.rglob(f"*{sid}*.jsonl"):
                    if p.is_file():
                        sz = p.stat().st_size
                        candidates.append({"alias": alias, "session_id": sid, "kind": "session_rollout", "path": str(p), "bytes": sz})
                        total_bytes += sz

    deleted = 0
    if args.apply:
        for item in candidates:
            target = Path(item["path"])
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
                deleted += 1
            elif target.is_file():
                target.unlink(missing_ok=True)
                deleted += 1

    sqlite_files = 0
    sqlite_bytes = 0
    if codex_home.is_dir():
        for p in codex_home.iterdir():
            if p.is_file() and p.name.lower().endswith((".sqlite", ".sqlite-wal", ".sqlite-shm")):
                sqlite_files += 1
                try:
                    sqlite_bytes += p.stat().st_size
                except OSError:
                    pass

    print(
        json.dumps(
            {
                "ok": True,
                "dry_run": not args.apply,
                "codex_home": str(codex_home),
                "matched_count": len(candidates),
                "deleted_count": deleted,
                "total_bytes": total_bytes,
                "sqlite_storage": {
                    "files": sqlite_files,
                    "bytes": sqlite_bytes,
                    "note": "Managed by Codex runtime (read-only audit; not auto-deleted by cleanup).",
                },
                "items": candidates,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_board(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    workdir = Path(args.workdir).resolve()
    if args.ack or args.ack_all:
        res = acknowledge_board_actions(
            workdir,
            alias=None if args.ack_all else args.ack,
            clear_all=bool(args.ack_all),
            state_dir=state_dir,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    info = read_workspace_board(workdir, state_dir=state_dir)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        if info["markdown"]:
            print(info["markdown"])
        else:
            print(f"No Codex Bridge board yet for workspace: {workdir}")
            if info["active_ledger"]:
                print(f"Active synced ledger ready: {info['active_ledger']} ({info['active_ledger_origin']})")
    return 0


def cmd_context(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    workdir = Path(args.workdir).resolve()
    pack = build_context_pack(
        workdir,
        state_dir=state_dir,
        explicit_ledger=args.ledger,
        extra_context_files=args.context_file or [],
        force_include=True,
    )
    if args.json:
        print(json.dumps(pack, ensure_ascii=False, indent=2))
    else:
        if pack["text"]:
            print(pack["text"])
        else:
            print(f"No auto-sync context sources found for workspace: {workdir}")
    return 0


def cmd_handoff(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    workdir = Path(args.workdir).resolve()
    store = load_sessions(workdir, state_dir)
    res = read_verified_handoff(
        workdir,
        state_dir=state_dir,
        sessions_store=store,
        session=args.session,
        turn=args.turn,
    )
    if not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 1
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(res["markdown"])
    return 0


def cmd_migrate_state(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    state_dir = args.state_dir if args.state_dir is not None else defaults["state_dir"]
    workdir = Path(args.workdir).resolve()
    res = migrate_workspace_state(workdir, state_dir=state_dir)
    print(json.dumps({"ok": True, **res}, ensure_ascii=False, indent=2))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    defaults = resolve_defaults()
    eff_model = args.model if args.model is not None else defaults["model"]
    eff_effort = args.effort if args.effort is not None else defaults["effort"]
    eff_sandbox = args.sandbox if args.sandbox is not None else defaults["sandbox"]
    eff_approval = args.approval if args.approval is not None else defaults["approval"]
    eff_allow_api = bool(defaults["allow_api_key"])
    if eff_model in FLAGSHIP_POLICIES:
        eff_model, eff_effort = flagship_worker(read_codex_models_catalog(codex_bin=defaults["codex_bin"]), eff_effort)

    report: dict[str, Any] = {
        "ok": True,
        "platform": sys.platform,
        "codex_home": str(get_codex_home()),
        "user_config_file": str(Path.home() / USER_CONFIG_FILENAME),
        "user_config_exists": (Path.home() / USER_CONFIG_FILENAME).exists(),
        "telemetry_dir": str(resolve_telemetry_dir(defaults["state_dir"])),
        "auth_guard": "api_key_allowed" if eff_allow_api else "subscription_only",
        "effective_defaults": {
            "model": eff_model or "(codex config default)",
            "effort": eff_effort or "Gemini selects per team task",
            "team_worker_minimum": "high",
            "review_model": defaults["review_model"] or "Gemini selects per team task",
            "review_effort": defaults["review_effort"] or "Gemini selects per team task",
            "max_review_rounds": defaults["max_review_rounds"],
            "idle_timeout": defaults["idle_timeout"],
            "sandbox": eff_sandbox,
            "approval": eff_approval,
            "ephemeral": defaults["ephemeral"],
            "prune_generated_images": defaults["prune_generated_images"],
            "state_dir": defaults["state_dir"] or f"<workdir>/{STATE_DIR_NAME}",
            "schema": str(DEFAULT_SCHEMA_PATH),
            "schema_exists": DEFAULT_SCHEMA_PATH.exists(),
            "review_schema": str(DEFAULT_REVIEW_SCHEMA_PATH),
            "review_schema_exists": DEFAULT_REVIEW_SCHEMA_PATH.exists(),
        },
        "checks": {},
    }
    try:
        codex_bin = find_codex_binary(args.codex_bin or defaults["codex_bin"])
        report["checks"]["codex_binary"] = codex_bin
    except FileNotFoundError as exc:
        report["ok"] = False
        report["checks"]["codex_binary"] = str(exc)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    env = build_codex_env(allow_api_key=eff_allow_api)

    def run_check(cmd: list[str]) -> dict[str, Any]:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        return {"exit_code": p.returncode, "stdout": p.stdout.strip(), "stderr": p.stderr.strip()}

    ver = run_check([codex_bin, "--version"])
    login = run_check([codex_bin, "login", "status"])

    strict_cmd = [
        codex_bin,
        "app-server",
        "--strict-config",
        "--print-startup-config",
        "-c",
        f'sandbox_mode="{eff_sandbox}"',
        "-c",
        f'approval_policy="{eff_approval}"',
    ]
    if eff_model:
        strict_cmd.extend(["-c", f'model="{eff_model}"'])
    if eff_effort:
        strict_cmd.extend(["-c", f'model_reasoning_effort="{eff_effort}"'])

    cfg = run_check(strict_cmd)
    report["checks"]["version"] = ver
    report["checks"]["login_status"] = login
    report["checks"]["strict_config"] = {"exit_code": cfg["exit_code"]}
    if (
        ver["exit_code"] != 0
        or login["exit_code"] != 0
        or cfg["exit_code"] != 0
        or not DEFAULT_SCHEMA_PATH.exists()
        or not DEFAULT_REVIEW_SCHEMA_PATH.exists()
    ):
        report["ok"] = False

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def add_common_exec_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--conversation", help="Bind automatic ledger lookup to this Antigravity conversation")
    parser.add_argument("--workdir", default=".", help="Workspace directory for Codex execution (default: .)")
    parser.add_argument(
        "--state-dir",
        default=None,
        help="Optional directory for bridge sessions/logs outside workdir (env: CODEX_BRIDGE_STATE_DIR)",
    )
    parser.add_argument("--prompt", default=None, help="Prompt string (for short prompts)")
    parser.add_argument("--prompt-file", default=None, help="UTF-8 file containing the prompt (recommended for long specs)")
    parser.add_argument("--stdin", action="store_true", help="Read prompt from stdin")
    parser.add_argument(
        "--model",
        default=None,
        help="Codex model slug (env: CODEX_BRIDGE_MODEL; default: inherit session or Codex config.toml)",
    )
    parser.add_argument(
        "--effort",
        default=None,
        choices=VALID_EFFORTS,
        help="Reasoning effort level (env: CODEX_BRIDGE_EFFORT; default: inherit session or Codex config.toml)",
    )
    parser.add_argument(
        "--sandbox",
        default=None,
        choices=VALID_SANDBOXES,
        help=f"Sandbox policy (env: CODEX_BRIDGE_SANDBOX; default: {DEFAULT_SANDBOX})",
    )
    parser.add_argument(
        "--approval",
        default=None,
        help=f"Approval policy (env: CODEX_BRIDGE_APPROVAL; default: {DEFAULT_APPROVAL})",
    )
    parser.add_argument("--image", action="append", default=[], help="Attach image path(s) for visual analysis")
    parser.add_argument("--schema", default=None, help="Custom JSON schema path (default: bundled codex_report.schema.json)")
    parser.add_argument("--no-schema", action="store_true", help="Disable --output-schema structured JSON constraint")
    parser.add_argument("--raw-prompt", action="store_true", help="Send prompt without orchestrator execution contract header")
    parser.add_argument("--worktree", action="store_true", help="Run Codex inside a managed Git worktree")
    parser.add_argument("--require-git", action="store_true", help="Do not pass --skip-git-repo-check")
    parser.add_argument(
        "--ephemeral",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Do not persist Codex session rollout to $CODEX_HOME/sessions/ (env: CODEX_BRIDGE_EPHEMERAL)",
    )
    parser.add_argument(
        "--prune-generated-images",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="After a successful turn, remove this session's intermediate cache under $CODEX_HOME/generated_images/ (env: CODEX_BRIDGE_PRUNE_GENERATED_IMAGES)",
    )
    parser.add_argument(
        "--inherit-path",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Forward host PATH (only PATH, no secret env vars) into Codex sandbox (default: enabled; disable via --no-inherit-path or CODEX_BRIDGE_NO_INHERIT_PATH=1)",
    )
    parser.add_argument(
        "--allow-api-key",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Allow OPENAI_API_KEY / CODEX_API_KEY passthrough (default: stripped to enforce ChatGPT subscription billing; env: CODEX_BRIDGE_ALLOW_API_KEY)",
    )
    parser.add_argument(
        "--phase",
        default=None,
        choices=VALID_PHASES,
        help="Workflow phase tag for telemetry & contract selection (implement/revise/review/explore)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=0,
        help="Optional hard wall-clock timeout in seconds (default: 0 = disabled; prefer --idle-timeout for long runs)",
    )
    parser.add_argument(
        "--idle-timeout",
        type=int,
        default=None,
        help=f"Stall watchdog: terminate only if Codex emits zero output for N seconds (default: {DEFAULT_IDLE_TIMEOUT_SEC}; 0 = disabled; env: CODEX_BRIDGE_IDLE_TIMEOUT)",
    )
    parser.add_argument(
        "--ledger",
        default=None,
        help="Optional path to Antigravity memory_ledger.md to sync into Codex context (auto-detected by default; env: CODEX_BRIDGE_LEDGER)",
    )
    parser.add_argument(
        "--context-file",
        action="append",
        default=[],
        help="Additional read-only context/spec file(s) to inject into Codex's Shared Project Context pack",
    )
    parser.add_argument(
        "--no-auto-context",
        action="store_true",
        help="Disable automatic shared project context pack injection (memory_ledger + bridge_board + AGENTS.md)",
    )
    parser.add_argument(
        "--force-timeout",
        action="store_true",
        help="Explicitly allow a short wall-clock --timeout (< 300s) for specialized quick probes",
    )
    parser.add_argument("-c", "--config", action="append", default=[], help="Extra Codex -c key=value overrides")
    parser.add_argument("--codex-bin", default=None, help="Explicit path to codex executable (env: CODEX_BRIDGE_CODEX_BIN)")


def cmd_team(args: argparse.Namespace) -> int:
    from team import run_team
    return run_team(args, sys.modules[__name__])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codex_bridge.py",
        description="Structured multi-turn bridge from Antigravity (Gemini) to local Codex CLI (GPT).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_team = sub.add_parser("team", help="Gemini-led, conversation-bound collaboration. Omit request for status.")
    p_team.add_argument("--conversation", required=True, help="Current Antigravity conversation ID from host hook")
    p_team.add_argument("--workdir", default=".")
    p_team.add_argument("--state-dir", default=None)
    p_team.add_argument("--request-file", help="Gemini-authored UTF-8 JSON exchange in the conversation scratch directory")
    p_team.set_defaults(func=cmd_team)

    p_run = sub.add_parser("run", help="Start a new Codex execution session")
    add_common_exec_args(p_run)
    p_run.add_argument("--name", default=None, help="Human-friendly alias for this Codex session")
    p_run.add_argument("--overwrite-alias", action="store_true", help="Reuse alias name if it already exists")
    p_run.add_argument("--add-dir", action="append", default=[], help="Additional writable directories")
    p_run.set_defaults(func=cmd_run)

    p_review = sub.add_parser(
        "review",
        help="Run a read-only two-tier Codex audit (blocking vs advisory) of a plan, diff, or deliverable",
    )
    add_common_exec_args(p_review)
    p_review.add_argument("--name", default=None, help="Human-friendly alias for this review session")
    p_review.add_argument("--overwrite-alias", action="store_true", help="Reuse alias name if it already exists")
    p_review.add_argument("--add-dir", action="append", default=[], help="Additional readable directories")
    p_review.set_defaults(func=cmd_review)

    p_resume = sub.add_parser("resume", help="Continue an existing Codex session with follow-up instructions")
    add_common_exec_args(p_resume)
    p_resume.add_argument("--add-dir", action="append", default=[], help="Additional writable directories")
    p_resume.add_argument("--session", default=None, help="Session alias or Codex UUID")
    p_resume.add_argument("--last", action="store_true", help="Resume the most recent resumable session in this workspace")
    p_resume.set_defaults(func=cmd_resume)

    p_fork = sub.add_parser("fork", help="Fork an existing Codex session into a parallel branch")
    add_common_exec_args(p_fork)
    p_fork.add_argument("--session", default=None, help="Parent session alias or Codex UUID")
    p_fork.add_argument("--last", action="store_true", help="Fork the most recent resumable session in this workspace")
    p_fork.add_argument("--new-name", default=None, help="Alias for the forked session")
    p_fork.set_defaults(func=cmd_fork)

    p_list = sub.add_parser("list", help="List saved Codex sessions in workspace")
    p_list.add_argument("--workdir", default=".", help="Workspace directory")
    p_list.add_argument("--state-dir", default=None, help="Optional centralized state directory")
    p_list.set_defaults(func=cmd_list)

    p_show = sub.add_parser("show", help="Inspect a saved Codex session and its structured result")
    p_show.add_argument("--workdir", default=".", help="Workspace directory")
    p_show.add_argument("--state-dir", default=None, help="Optional centralized state directory")
    p_show.add_argument("--session", default=None, help="Session alias (default: most recent)")
    p_show.add_argument("--turn", type=int, default=None, help="Specific 1-based turn index to inspect")
    p_show.set_defaults(func=cmd_show)

    p_models = sub.add_parser("models", help="List locally available Codex models and reasoning levels")
    p_models.add_argument("--refresh", action="store_true", help="Refresh the visible account catalog using codex debug models")
    p_models.add_argument("--codex-bin", default=None)
    p_models.set_defaults(func=cmd_models)

    p_quota = sub.add_parser("quota", help="Read official ChatGPT subscription rate-limit windows via Codex")
    p_quota.add_argument("--codex-bin", default=None)
    p_quota.add_argument("--allow-api-key", action=argparse.BooleanOptionalAction, default=None)
    p_quota.add_argument("--timeout", type=float, default=15.0)
    p_quota.set_defaults(func=cmd_quota)

    p_tel = sub.add_parser("telemetry", help="Show or clear local bridge telemetry history")
    p_tel.add_argument("--state-dir", default=None)
    p_tel.add_argument("--limit", type=int, default=50)
    p_tel.add_argument("--clear", action="store_true", help="Clear stored telemetry history")
    p_tel.set_defaults(func=cmd_telemetry)

    p_clean = sub.add_parser("cleanup", help="Inspect or clean $CODEX_HOME caches for bridge-tracked sessions")
    p_clean.add_argument("--workdir", default=".", help="Workspace directory")
    p_clean.add_argument("--state-dir", default=None, help="Optional centralized state directory")
    p_clean.add_argument("--session", default=None, help="Limit cleanup to a single session alias")
    p_clean.add_argument("--include-sessions", action="store_true", help="Also include $CODEX_HOME/sessions rollout JSONL files")
    p_clean.add_argument("--apply", action="store_true", help="Actually delete matched cache items (default is dry-run)")
    p_clean.set_defaults(func=cmd_cleanup)

    p_board = sub.add_parser("board", help="Show or acknowledge the workspace's live Codex Bridge orchestration board")
    p_board.add_argument("--workdir", default=".", help="Workspace directory")
    p_board.add_argument("--state-dir", default=None, help="Optional centralized state directory")
    p_board.add_argument("--json", action="store_true", help="Output structured JSON instead of Markdown")
    p_board.add_argument("--ack", default=None, help="Mark pending orchestrator actions for a specific alias as reviewed")
    p_board.add_argument("--ack-all", action="store_true", help="Clear all pending orchestrator actions for this workspace")
    p_board.set_defaults(func=cmd_board)

    p_ctx = sub.add_parser("context", help="Preview the auto-synced Shared Project Context pack that Codex will receive")
    p_ctx.add_argument("--workdir", default=".", help="Workspace directory")
    p_ctx.add_argument("--state-dir", default=None, help="Optional centralized state directory")
    p_ctx.add_argument("--ledger", default=None, help="Explicit memory_ledger.md path")
    p_ctx.add_argument("--context-file", action="append", default=[], help="Extra context file(s)")
    p_ctx.add_argument("--json", action="store_true", help="Output structured JSON metadata + text")
    p_ctx.set_defaults(func=cmd_context)

    p_ho = sub.add_parser("handoff", help="Show the compact Executive Handoff Brief (handoff.md) from the latest or named run")
    p_ho.add_argument("--workdir", default=".", help="Workspace directory")
    p_ho.add_argument("--state-dir", default=None, help="Optional centralized state directory")
    p_ho.add_argument("--session", default=None, help="Session alias (default: most recent)")
    p_ho.add_argument("--turn", type=int, default=None, help="Specific 1-based turn index")
    p_ho.add_argument("--json", action="store_true", help="Output structured JSON")
    p_ho.set_defaults(func=cmd_handoff)

    p_mig = sub.add_parser("migrate-state", help="Consolidate legacy fragmented workspace state folders into canonical deterministic dir")
    p_mig.add_argument("--workdir", default=".", help="Workspace directory")
    p_mig.add_argument("--state-dir", default=None, help="Optional centralized state directory")
    p_mig.set_defaults(func=cmd_migrate_state)

    p_doc = sub.add_parser("doctor", help="Verify local Codex CLI, login status, effective defaults, and strict config")
    p_doc.add_argument("--model", default=None)
    p_doc.add_argument("--effort", default=None, choices=VALID_EFFORTS)
    p_doc.add_argument("--sandbox", default=None, choices=VALID_SANDBOXES)
    p_doc.add_argument("--approval", default=None)
    p_doc.add_argument("--codex-bin", default=None)
    p_doc.set_defaults(func=cmd_doctor)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
