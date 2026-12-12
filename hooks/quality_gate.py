#!/usr/bin/env python3
"""Antigravity PreToolUse + Stop lifecycle hook for Codex Bridge quality enforcement.

1. `PreToolUse` (`run_command`):
   Prevents delegating final human-facing persuasive prose (e.g., peer-review rebuttal
   letters, cover letters, manuscript prose rewrites into .docx/.md) directly to Codex
   write subcommands (`run` / `resume` / `fork`). Read-only `review`, plotting/figure
   tasks, numerical simulations, code modules, and evidence-extraction jobs pass freely.

2. `Stop` (normal turn completion with `fullyIdle=true`):
   Inspects the current turn in `transcript.jsonl` (with automatic `transcript_full.jsonl`
   and bridge `telemetry.jsonl` fallback so truncated or background outputs never cause
   blind spots) after the last real `codex_bridge.py run|resume|fork` invocation:
   - Gate 1 (Stage 3 Independent Inspection): Gemini must inspect actual artifacts or run
     a meaningful verification check (not a trivial `echo`/`ls`).
   - Gate 2 (Stage 5 Human-Facing Final Authoring): When Codex created/modified
     human-facing files, Gemini must actually edit/regenerate the target deliverable(s)
     (unrelated `scratch/` edits do not bypass this gate).
   - Gate 3 (Stage 5 Post-Edit Regression Re-Check): After Gemini's final edit step,
     verification must occur in a strictly subsequent step (`pos > last_edit_pos`).
   - Triple Anti-Loop Guard: Allows at most 1 Stop block per Codex write call via
     transcript block counting, plus `continuationActive` and `executionNum` checks.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

# Ensure clean UTF-8 stdio on Windows legacy codepages (CP936 / CP1252)
if hasattr(sys.stdin, "reconfigure"):
    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

GATE_MARKER = "[codex-bridge quality gate]"
MAX_STOP_BLOCKS_PER_CODEX_CALL = 1
PRE_TOOL_ALLOW: dict[str, str] = {"decision": "allow"}

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "codex-bridge" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from team import NEXT, pause_notice
from team_context import (atomic_json, bind_host, conversation_dir, digest, material_changed,
                          host_steps, private_workspace, read_json, requires_joint_review, transcript_context)

TEAM_REQUEST = re.compile(r"/codex-bridge\b|双模型(?:协作|讨论|互审|审核)|(?:让|交给|请)\s*(?:GPT|Codex)\s*(?:审|实现|执行|检查)", re.I)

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

BINARY_HUMAN_EXTS = {".docx", ".doc", ".pptx", ".pdf"}

HOUSEKEEPING_MARKERS = (
    "memory_ledger.md",
    ".codex_bridge_gate",
    ".hook_state.json",
    "/memories/",
    "\\memories\\",
    "/scratch/",
    "\\scratch\\",
    ".system_generated",
)

INSPECT_TOOLS = {"read_file", "view_file", "grep_search", "find_by_name", "list_dir"}
EDIT_TOOLS = {"write_file", "edit_file", "replace_file_content", "multi_replace_file_content"}

TRIVIAL_CMD_RE = re.compile(
    r"^\s*(?:echo|write-output|write-host|ls|dir|pwd|cd|set-location|get-location|true|clear|cls)\b",
    re.IGNORECASE,
)

# Upstream PreToolUse guard patterns for forbidden final persuasive prose delegation
FORBIDDEN_PROSE_SIGNALS = (
    "审稿回信",
    "回复审稿人",
    "审稿意见回复",
    "审稿人回复",
    "response letter",
    "rebuttal letter",
    "response to reviewer",
    "response to reviewers",
    "point-by-point response",
    "cover letter",
    "论文润色",
    "正文润色",
    "润色正文",
    "polish manuscript prose",
    "rewrite the response letter",
    "rewrite rebuttal",
)

PROSE_EXEMPT_SIGNALS = (
    "read-only",
    "audit only",
    "only extract",
    "evidence table",
    "evidence json",
    "evidence.json",
    "structured evidence",
    "仅提取证据",
    "仅提取数据",
    "只做技术审计",
    "只读审查",
    "画图",
    "绘图",
    "出图",
    "流程图",
    "matplotlib",
)

PROSE_DOC_TARGET_RE = re.compile(
    r"(?:\.(?:docx?|md|markdown|txt|tex|html)\b|word\s*(?:文档|文件|回信)|回信\s*(?:文档|文件|正文|草稿|全文)|撰写.*回信|重写.*回信|write.*rebuttal|draft.*response)",
    re.IGNORECASE,
)


def _unquote_arg(val: Any) -> str:
    if not isinstance(val, str):
        return ""
    s = val.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            decoded = json.loads(s)
            if isinstance(decoded, str):
                return decoded
        except ValueError:
            pass
    return s


def _is_housekeeping_path(path_str: str) -> bool:
    low = (path_str or "").lower()
    return any(marker in low for marker in HOUSEKEEPING_MARKERS)


def _is_human_facing_path(path_str: str) -> bool:
    if not path_str or _is_housekeeping_path(path_str):
        return False
    ext = Path(path_str.strip().strip("\"'")).suffix.lower()
    return ext in HUMAN_FACING_EXTS


def _strip_heredocs_and_inline_code(cmdline: str) -> str:
    """Remove PowerShell/bash heredoc bodies so embedded test strings never look like CLI calls."""
    cleaned = re.sub(r"@'[\s\S]*?'@", " '' ", cmdline)
    cleaned = re.sub(r'@\"[\s\S]*?\"@', ' "" ', cleaned)
    return cleaned


def _shell_units(text: str):
    """Yield raw text, value, quoted/escaped flag and a possible shell expression flag."""
    text = text.translate(str.maketrans("‘’‚‛“”„‟", "''''\"\"\"\""))
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote is None and (not i or text[i-1].isspace()) and ch in "*123456>":
            redirect = re.match(r"(?:[1-6*])?>>?(?:&[1-6]|\$null)(?=$|[\s|;&])", text[i:], re.I)
            if redirect:
                i += len(redirect[0])
                continue
        following = text[i+1:i+2]
        if quote != "'" and ch == "\x60" and following:
            if following in ("\n", "\r"):
                i += 3 if text.startswith("\r\n", i + 1) else 2
                continue
            # PowerShell escapes the following character, including a dollar
            # sign. The escaped dollar cannot introduce a subexpression.
            yield text[i:i+2], following, True, False
            i += 2
            continue
        expression = ((quote != "'" and ch == "$" and following == "(")
                      or (quote is None and ch == "("))
        if quote is not None:
            if ch == quote and following == quote:
                yield text[i:i+2], quote, True, False
                i += 2
                continue
            if ch == quote:
                quote = None
                yield ch, "", True, False
            else:
                yield ch, ch, True, expression
        elif ch in ("'", '"'):
            quote = ch
            yield ch, "", True, False
        else:
            yield ch, ch, False, expression
        i += 1


def _split_shell_segments(cmdline: str) -> list[str]:
    """Split pipelines and command chains, retaining raw quoted arguments for inspection."""
    segments, buf = [], []
    for raw, word, literal, _ in _shell_units(cmdline):
        if not literal and word in (";", "\n", "\r", "|", "&"):
            segment = "".join(buf).strip()
            if segment:
                segments.append(segment)
            buf.clear()
        else:
            buf.append(raw)
    tail = "".join(buf).strip()
    if tail:
        segments.append(tail)
    return segments


def _tokenize_segment(segment: str) -> list[str]:
    """Apply the same literal boundaries as the command splitter."""
    tokens, buf = [], []
    for _, word, literal, _ in _shell_units(segment):
        if not literal and word.isspace():
            if buf:
                tokens.append("".join(buf))
                buf.clear()
        else:
            buf.append(word)
    if buf:
        tokens.append("".join(buf))
    return tokens


def _strip_quotes(tok: str) -> str:
    s = tok.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return s[1:-1]
    return s


def _is_python_exe(tok: str) -> bool:
    base = Path(_strip_quotes(tok)).name.lower()
    return base in {"python", "python3", "py", "python.exe", "python3.exe", "py.exe"} or bool(
        re.fullmatch(r"python3\.\d+(?:\.exe)?", base)
    )


def _is_codex_bridge_script(tok: str) -> bool:
    base = Path(_strip_quotes(tok)).name.lower()
    return base == "codex_bridge.py"


def parse_codex_bridge_invocation(cmdline: str) -> dict[str, Any] | None:
    """Parse an actual `codex_bridge.py <subcommand>` invocation from a shell CommandLine.

    Strictly checks that `codex_bridge.py` is executed as a command (directly or via python)
    and inspects ONLY the immediate positional subcommand token right after `codex_bridge.py`.
    Returns None for non-codex commands, inline Python test snippets, or read-only subcommands
    when filtered by callers.
    """
    if not cmdline or "codex_bridge.py" not in cmdline.lower():
        return None

    sanitized = _strip_heredocs_and_inline_code(cmdline)
    segments = _split_shell_segments(sanitized)

    last_match: dict[str, Any] | None = None
    for seg in segments:
        seg = seg.strip()
        if not seg or "codex_bridge.py" not in seg.lower():
            continue
        # Strip PowerShell call operator `&`
        if seg.startswith("& "):
            seg = seg[2:].strip()
        tokens = _tokenize_segment(seg)
        if not tokens:
            continue

        match = _bridge_argv(tokens)
        if match:
            last_match = match
    return last_match


def _bridge_argv(tokens: list[str]) -> dict[str, Any] | None:
    """Consume the same decoded arguments from the native and portable parsers."""
    if not tokens:
        return None
    script_idx = -1
    if _is_codex_bridge_script(tokens[0]):
        script_idx = 0
    elif _is_python_exe(tokens[0]):
        # Skip python interpreter flags before the script path; reject `-c` / `-m` / `-`
        i = 1
        while i < len(tokens):
            t = _strip_quotes(tokens[i])
            if t in ("-c", "-m", "-"):
                break
            if t.startswith("-"):
                i += 2 if t in ("-W", "-X") else 1
                continue
            if _is_codex_bridge_script(t):
                script_idx = i
            break

    if script_idx < 0:
        return None

    # Strictly pick the first positional token immediately after `codex_bridge.py`
    subcmd: str | None = None
    subcmd_idx = -1
    for j in range(script_idx + 1, len(tokens)):
        t = _strip_quotes(tokens[j])
        if not t:
            continue
        if t.startswith("-"):
            continue
        subcmd = t.lower()
        subcmd_idx = j
        break

    if not subcmd:
        return None

    rest = tokens[subcmd_idx + 1 :]
    opts: dict[str, str] = {}
    k = 0
    while k < len(rest):
        tok = _strip_quotes(rest[k])
        if tok in ("--prompt", "--prompt-file", "--workdir", "--sandbox", "--name", "--session", "--state-dir", "--timeout", "--ledger", "--conversation", "--request-file"):
            if k + 1 < len(rest):
                opts[tok] = _strip_quotes(rest[k + 1])
                k += 2
                continue
        elif tok == "--force-timeout":
            opts["--force-timeout"] = "1"
        elif tok.startswith(("--prompt=", "--prompt-file=", "--workdir=", "--sandbox=", "--name=", "--session=", "--state-dir=", "--timeout=", "--ledger=", "--conversation=", "--request-file=")):
            key, val = tok.split("=", 1)
            opts[key] = _strip_quotes(val)
        k += 1

    return {"subcmd": subcmd, "options": opts, "tokens": tokens}

def _extract_codex_write_subcmd(tool_call: dict[str, Any]) -> dict[str, Any] | None:
    name = str(tool_call.get("name") or "").lower()
    if name != "run_command":
        return None
    args = tool_call.get("args") or {}
    if not isinstance(args, dict):
        return None
    cmdline = _unquote_arg(args.get("CommandLine") or args.get("command") or "")
    parsed = parse_codex_bridge_invocation(cmdline)
    if not parsed or parsed["subcmd"] not in ("run", "resume", "fork"):
        return None
    return parsed


def _is_trivial_command(cmdline: str) -> bool:
    s = (cmdline or "").strip()
    if not s:
        return True
    segments = [seg.strip() for seg in re.split(r"(?:&&|\|\||;|\r?\n)", s) if seg.strip()]
    if not segments:
        return True
    return all(bool(TRIVIAL_CMD_RE.match(seg)) for seg in segments)


def _extract_reported_files_and_ok(text: str) -> tuple[bool | None, str | None, str | None, list[str], list[str]]:
    """Extract (ok, call_id, run_dir, changed_files, human_facing_files) from Codex bridge output."""
    ok_val: bool | None = None
    call_id: str | None = None
    run_dir: str | None = None
    changed: list[str] = []
    human_facing: list[str] = []

    m_ok = re.search(r'"ok"\s*:\s*(true|false)', text)
    if m_ok:
        ok_val = m_ok.group(1) == "true"

    m_cid = re.search(r'"call_id"\s*:\s*"([^"]+)"', text)
    if m_cid:
        call_id = m_cid.group(1)

    m_rdir = re.search(r'"run_dir"\s*:\s*"([^"]+)"', text)
    if m_rdir:
        try:
            run_dir = json.loads(f'"{m_rdir.group(1)}"')
        except ValueError:
            run_dir = m_rdir.group(1)

    m_hf = re.search(r'"human_facing_files"\s*:\s*\[([^\]]*)\]', text, flags=re.DOTALL)
    if m_hf:
        for item in re.findall(r'"([^"]+)"', m_hf.group(1)):
            if item not in human_facing:
                human_facing.append(item)

    m_cf = re.search(r'"changed_files"\s*:\s*\[(.*?)\]', text, flags=re.DOTALL)
    if m_cf:
        for item in re.findall(r'"path"\s*:\s*"([^"]+)"', m_cf.group(1)):
            if item not in changed:
                changed.append(item)
            if _is_human_facing_path(item) and item not in human_facing:
                human_facing.append(item)

    return ok_val, call_id, run_dir, changed, human_facing


def _parse_iso_ts(raw: Any) -> float | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        import datetime as dt  # noqa: PLC0415

        return dt.datetime.fromisoformat(raw.strip().replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _load_telemetry_record(
    *,
    call_id: str | None = None,
    run_dir: str | None = None,
    state_dir: str | None = None,
    alias_hint: str | None = None,
    min_finished_ts: float | None = None,
) -> dict[str, Any] | None:
    """Fetch untruncated Codex result metadata from result.json or telemetry.jsonl."""
    if run_dir:
        rf = Path(run_dir) / "result.json"
        if rf.is_file():
            try:
                data = json.loads(rf.read_text(encoding="utf-8", errors="replace"))
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError):
                pass

    try:
        import bridge_core as bc  # noqa: PLC0415

        tel_dir = bc.resolve_telemetry_dir(state_dir)
        snap = bc.BridgeTelemetryStore(tel_dir).read_snapshot(limit=15)
        recent = snap.get("recent_calls") or []
        if call_id:
            for rec in recent:
                if isinstance(rec, dict) and rec.get("call_id") == call_id:
                    return rec
        if alias_hint:
            for rec in recent:
                if isinstance(rec, dict) and rec.get("alias") == alias_hint:
                    fin = rec.get("finished_at_ts")
                    if min_finished_ts is None or not isinstance(fin, (int, float)) or fin >= min_finished_ts:
                        return rec
        if min_finished_ts is not None and recent and isinstance(recent[0], dict):
            fin = recent[0].get("finished_at_ts")
            if isinstance(fin, (int, float)) and fin >= min_finished_ts:
                return recent[0]
    except Exception:
        pass
    return None


def _load_full_transcript_map(transcript_path: Path | None) -> dict[int, dict[str, Any]]:
    """Index sibling `transcript_full.jsonl` by step_index when compact transcript has truncated entries."""
    if transcript_path is None or transcript_path.name != "transcript.jsonl":
        return {}
    full_path = transcript_path.with_name("transcript_full.jsonl")
    if not full_path.is_file():
        return {}
    by_step: dict[int, dict[str, Any]] = {}
    try:
        for line in full_path.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except ValueError:
                continue
            if isinstance(obj, dict) and isinstance(obj.get("step_index"), int):
                by_step[obj["step_index"]] = obj
    except OSError:
        return {}
    return by_step


def _matches_target_files(path_str: str, targets: list[str]) -> bool:
    if not path_str or not targets:
        return False
    norm_p = path_str.replace("\\", "/").lower()
    base_p = Path(norm_p).name
    for t in targets:
        norm_t = t.replace("\\", "/").lower()
        base_t = Path(norm_t).name
        if norm_p.endswith(norm_t) or (base_t and base_p == base_t):
            return True
    return False


def _command_references_any(cmdline: str, targets: list[str]) -> bool:
    low = (cmdline or "").lower()
    for t in targets:
        base = Path(t.replace("\\", "/")).name.lower()
        stem = Path(t.replace("\\", "/")).stem.lower()
        if (base and base in low) or (len(stem) >= 4 and stem in low):
            return True
    return False


def _resolve_relative_path(raw: str | None, base_dir: str | None) -> str | None:
    if not raw or not str(raw).strip():
        return None
    p = Path(str(raw).strip()).expanduser()
    if not p.is_absolute() and base_dir and str(base_dir).strip():
        p = Path(str(base_dir).strip()).expanduser() / p
    try:
        return str(p.resolve())
    except OSError:
        return str(p)


def _sync_ledger_from_payload(
    payload: dict[str, Any],
    *,
    extra_workdir: str | None = None,
    explicit_state_dir: str | None = None,
) -> None:
    """Register Antigravity's active `memory_ledger.md` into shared `active_ledgers.json`."""
    try:
        import context_sync as cs  # noqa: PLC0415

        artifact_dir = payload.get("artifactDirectoryPath")
        if not isinstance(artifact_dir, str) or not artifact_dir.strip():
            return
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
        ws_list: list[str] = []
        for wp in payload.get("workspacePaths") or []:
            if isinstance(wp, str) and wp.strip():
                ws_list.append(wp.strip())
        if cwd and cwd.strip() and cwd.strip() not in ws_list:
            ws_list.append(cwd.strip())
        resolved_extra_wd = _resolve_relative_path(extra_workdir, cwd or (ws_list[0] if ws_list else None))
        if resolved_extra_wd and resolved_extra_wd not in ws_list:
            ws_list.append(resolved_extra_wd)
        if not ws_list or any(private_workspace(Path(w).expanduser().resolve()) for w in ws_list):
            return
        resolved_state_dir = _resolve_relative_path(explicit_state_dir, cwd or resolved_extra_wd or ws_list[0])
        cs.register_active_ledger(
            workspace_paths=ws_list,
            artifact_dir=artifact_dir,
            conversation_id=str(payload.get("conversationId") or ""),
            state_dir=resolved_state_dir,
            lock_timeout=1.0,
        )
    except Exception:
        pass


def _short_edit(text: str) -> bool:
    """A self-contained copy edit needs no bridge bookkeeping. Gemini still checks the intent."""
    text = re.sub(r"^/codex-bridge\b\s*", "", text.strip(), flags=re.I)
    return bool(len(text) <= 240 and not requires_joint_review(text)
                and not re.search(r"核[实查对]|验证|审|检查|双模型|双方|协作|讨论|GPT|Codex|代码|编程|"
                                  r"文件|运行|计算|测试|论文|专利|合同|回信|引用|数据|之前|上次|继续|"
                                  r"verify|review|fact.?check|file|script|test", text, re.I)
                and re.search(r"改(?:得|成|为)?.{0,8}(?:自然|简短|通顺|口语|委婉|正式|简洁)|"
                              r"润色.{0,8}(?:句|标题)|只改.{0,5}(?:标点|措辞|语气|错字)|"
                              r"reword (?:this|the) (?:sentence|title)", text, re.I))


def _pause_alert(binding, task, folder, stopping):
    """Notify once per pause. A silent final answer gets one Stop reminder."""
    note = pause_notice(task)
    marker = folder / ("pause-stop.json" if stopping else "pause-guide.json")
    signature = digest([task.get("turn"), task.get("revision"), task.get("task_id")])
    if read_json(marker).get("sig") == signature:
        return {}
    message = ("[codex-bridge] " + note["user_notice"]
               + " 立即向用户简要说明暂停发生在哪一步、实际影响和下一步。不得声称双审通过，"
                 "不得重开 Codex 或用外部脚本代替未完成的验收。")
    if stopping:
        last = ""
        for step in host_steps(binding):
            if step.get("type") == "USER_INPUT":
                last = ""
            if step.get("type") == "PLANNER_RESPONSE" and not step.get("tool_calls"):
                last = str(step.get("content") or "")
        disclosed = re.search(
            r"(?:协作|双审|复核|审核|验收|流程|任务).{0,20}(?:已暂停|中断|未(?:获|能|完成|通过))"
            r"|(?:尚未|没有|未)(?:通过|完成|获得)(?:双方|两方|共同|双审|双模型)"
            r"|(?:workflow|collaboration|review|task) (?:is |was )?paused|not (?:jointly )?approved", last, re.I)
        contradiction = re.search(r"暂停.{0,6}解除|(?:双审|双方|双方验收|双方复核|两方)(?:均|都|已|全部|已全部)*通过"
                                  r"|全部(?:已)?修复|jointly approved|pause lifted", last, re.I)
        if disclosed and not contradiction:
            return {}
        atomic_json(marker, {"sig": signature})
        return {"decision": "continue", "reason": message}
    atomic_json(marker, {"sig": signature})
    steps = [{"systemMessage": {"systemMessage": message}}]
    # The desktop displays errorMessage directly. Headless -p interprets it as a failed CLI run.
    desktop = Path.home() / ".gemini" / "antigravity" / "brain"
    if Path(binding["artifact_dir"]).parent == desktop and note["pause_kind"] in {"privacy", "interrupted"}:
        steps.insert(0, {"errorMessage": {"userMessage": note["user_notice"]}})
    return {"injectSteps": steps}


def _team_guide(payload: dict[str, Any], *, stopping: bool = False) -> dict | None:
    binding = bind_host(payload)
    if not binding:
        return None
    cid = binding["conversation"]
    folder = conversation_dir(cid)
    task = read_json(folder / "active.json")
    user_input = str(payload.get("lastUserInput") or "")
    if not user_input:
        user_input, _ = _turn_request(payload, task)
    explicit = TEAM_REQUEST.search(user_input) or requires_joint_review(user_input)
    active = bool(task and task["stage"] not in ("direct", "complete", "paused"))
    if not active and not explicit and task.get("stage") != "paused":
        # Keep another conversation's board, pending actions and thread aliases out of this chat.
        return {} if Path(binding["transcript"]).is_file() else None
    root = Path(task["workdir"] if task else binding["roots"][0])
    if private_workspace(root) or any(private_workspace(Path(w)) for w in binding["roots"]):
        if stopping or payload.get("invocationNum"):
            return {}
        note = "当前工作区仅限本地。禁止将材料、摘录、数据和改写交给云端模型。说明未做外部复核。"
        return {"injectSteps": [{"systemMessage": {"systemMessage": note}}]}
    if not active and task.get("stage") != "paused" and _short_edit(user_input):
        if stopping or payload.get("invocationNum"):
            return {}
        note = ("[codex-bridge] 若只改眼前的一句话，保留原意，直接给成稿。无需查状态、登记任务、"
                "读取工具说明、写账本或调用 GPT。若还需核查事实或双审则按协作流程继续。")
        return {"injectSteps": [{"systemMessage": {"systemMessage": note}}]}
    checkpoint = -1
    try:
        turns, checkpoint = transcript_context(binding)
        turn = digest([max(turns), turns[max(turns)]])
    except (OSError, ValueError):
        turn = digest([payload.get("lastUserInput"), payload.get("initialNumSteps")])
    current = task.get("turn") == turn
    if current and task.get("stage") == "paused":
        return _pause_alert(binding, task, folder, stopping)
    if not active and not explicit:
        return {}
    if current and task.get("stage") == "direct":
        return {}
    if current and task.get("stage") == "complete":
        changed = material_changed(root, task["snapshot"]) or material_changed(root, task["contract"]["inputs"])
        if not changed:
            return {}
        next_step = "Approved files changed. Reinspect and re-audit before presenting them."
    elif active and not current:
        next_step = "User changed the task. Use amend with the latest instructions and relevant earlier user steps."
    else:
        next_step = NEXT[task["stage"]] if active else NEXT["start"]
    revision = task.get("revision", "") if active or current else ""
    if task.get("inflight"):
        next_step = "A call is in flight. Wait for it or reconcile an interrupted run. Never submit it twice."
    marker = folder / ("stop.json" if stopping else "guide.json")
    sig = digest([turn, revision, next_step, checkpoint] if not stopping else [turn])
    previous = read_json(marker)
    if previous.get("sig") == sig:
        return {}
    same_window = previous.get("turn") == turn and previous.get("checkpoint") == checkpoint
    if not stopping and task.get("inflight") and same_window:
        return {}
    atomic_json(marker, {"sig": sig, "turn": turn, "checkpoint": checkpoint})
    if not active and not current and len(binding["roots"]) > 1:
        root = Path(binding["roots"][0])
    command = f'python "{SCRIPTS_DIR / "codex_bridge.py"}" team --workdir "{root}" --conversation "{cid}"'
    note = (f"[codex-bridge team] 当前任务由 Gemini 主控和最终表达。{next_step}\n"
            f"请读 {SCRIPTS_DIR.parent / 'SKILL.md'}。首选 MCP codex-bridge_monitor，"
            f"conversation={cid}，workdir={root}。codex_bridge_team 提交 request_json，"
            f"codex_bridge_team_status 等待结果（wait_seconds=45）。revision={revision or 'new'}。"
            f"CLI 兼容状态命令 {command}\n"
            "简单任务直接完成。需要合作时核对原话、选模型和深度、先独立讨论。"
            "只有 dual_approved=true 才能宣称共同通过，暂停立即告知。勿用旧 run/review、codex exec 或脚本绕过。")
    if len(binding["roots"]) > 1:
        note += " 当前多目录项目可用根目录：" + "、".join(binding["roots"]) + "。按目标仓库显式指定 workdir，逐仓验收。不要默认使用首个目录。"
    if stopping:
        return {"decision": "continue", "reason": f"{GATE_MARKER} {note}"}
    if same_window:
        note = f"[codex-bridge team] {next_step} revision={revision or 'new'}."
    elif active and checkpoint >= 0:
        note += " 压缩后先用当前会话的 team_status 核对需求、未决事项和阶段，勿重复派工。"
    return {"injectSteps": [{"systemMessage": {"systemMessage": note}}]}


def evaluate_pre_invocation(payload: dict[str, Any]) -> dict[str, Any]:
    """PreInvocation shared-brain hook:
    1. Always syncs Antigravity's active `memory_ledger.md` pointer into `active_ledgers.json`
       so Codex calls in this workspace automatically inherit live project context.
    2. On `invocationNum == 0` (debounced per turn/board state), injects a compact
       workspace orchestration digest whenever the workspace has active/pending Codex
       Bridge state or the user invokes `/codex-bridge`, keeping Gemini anchored as Lead Orchestrator.
    """
    roots = [w for w in [*(payload.get("workspacePaths") or []), payload.get("cwd")]
             if isinstance(w, str) and w.strip()]
    restricted = any(private_workspace(Path(w).expanduser().resolve()) for w in roots)
    if not restricted and not payload.get("isSubagent"):
        _sync_ledger_from_payload(payload)
    guide = _team_guide(payload)
    if guide is not None:
        return guide
    # Legacy board injection is only for hosts without a conversation transcript.
    if restricted or payload.get("isSubagent") or payload.get("transcriptPath"):
        return {}

    try:
        inv_num = int(payload.get("invocationNum") or 0)
    except (TypeError, ValueError):
        inv_num = 0
    if inv_num != 0:
        return {}

    try:
        import context_sync as cs  # noqa: PLC0415
    except Exception:
        return {}

    ws_candidates: list[str] = []
    for wp in payload.get("workspacePaths") or []:
        if isinstance(wp, str) and wp.strip():
            ws_candidates.append(wp.strip())
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip() and cwd.strip() not in ws_candidates:
        ws_candidates.append(cwd.strip())
    if not ws_candidates:
        return {}

    last_user = str(payload.get("lastUserInput") or "")
    explicit_codex = bool(re.search(r"(?:/codex-bridge|codex[-_ ]?bridge|\bcodex\b)", last_user, re.IGNORECASE))

    board_info: dict[str, Any] | None = None
    for wp in ws_candidates:
        try:
            info = cs.read_workspace_board(Path(wp))
        except Exception:
            continue
        if info.get("exists") and isinstance(info.get("board"), dict):
            board_info = info
            break

    if board_info is None:
        return {}

    board = board_info["board"]
    pending = board.get("pending_actions") or []
    open_bi = board.get("open_blocking_issues") or []
    warm_sessions = [s for s in (board.get("sessions") or []) if isinstance(s, dict) and s.get("resumable")]

    if not explicit_codex and not pending and not open_bi:
        return {}

    lines = [
        f"[codex-bridge | workspace-sync] Orchestrator Context for `{board.get('display_name') or board_info['workdir']}`:",
        f"- Board: `{board_info['board_path']}`"
        + (f" | Latest handoff: `{board.get('latest_handoff')}`" if board.get("latest_handoff") else ""),
    ]
    if board_info.get("active_ledger"):
        lines.append(
            f"- Auto-synced ledger ready for Codex: `{board_info['active_ledger']}` ({board_info.get('active_ledger_origin')})"
        )
    if pending:
        lines.append(f"- Pending orchestrator actions ({len(pending)}):")
        for item in pending[:3]:
            lines.append(f"  * [{item.get('kind')}] {item.get('summary')}")
    if open_bi:
        lines.append(f"- Open blocking review issues ({len(open_bi)}): address before final delivery.")
    if warm_sessions:
        aliases = ", ".join(f"`{s.get('alias')}` (t={s.get('turns')}, {s.get('last_status')})" for s in warm_sessions[:4])
        lines.append(f"- Warm resumable Codex sessions (prefer `resume` over cold `run`): {aliases}")
    lines.append(
        "- Orchestrator-First Rule: Lead from project truth (`memory_ledger.md` + authoritative active files), "
        "do not blindly inherit Codex framing, and author final reader-facing prose directly as Gemini."
    )
    rendered_msg = "\n".join(lines)

    # Debounce using the ACTUAL rendered systemMessage so rephrasing user input never re-injects verbatim duplicates
    import hashlib  # noqa: PLC0415

    conv_id = str(payload.get("conversationId") or "default")
    sig = hashlib.sha1(f"{conv_id}|{rendered_msg}".encode("utf-8", errors="ignore")).hexdigest()[:16]
    artifact_dir = payload.get("artifactDirectoryPath")
    state_file: Path | None = None
    if isinstance(artifact_dir, str) and artifact_dir.strip():
        state_file = Path(artifact_dir).expanduser().resolve() / "scratch" / ".codex_bridge_preinv_state.json"
        if state_file.is_file():
            try:
                prev = json.loads(state_file.read_text(encoding="utf-8", errors="replace"))
                if isinstance(prev, dict) and prev.get("last_sig") == sig:
                    return {}
            except (OSError, ValueError):
                pass

    if state_file is not None:
        try:
            state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp_sf = state_file.with_suffix(f".{os.getpid()}.tmp")
            tmp_sf.write_text(json.dumps({"last_sig": sig}, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp_sf.replace(state_file)
        except OSError:
            pass

    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": rendered_msg,
                }
            }
        ],
        "terminationBehavior": "",
    }


def _without_test_data(segment: str) -> str:
    """Inspect inline Python hook tests without treating their literal mock payload as a tool call."""
    if "evaluate_pre_tool_use" not in segment or "-c" not in segment or "$(" in segment:
        return segment
    tokens = _tokenize_segment(segment)
    if not tokens or not _is_python_exe(tokens[0]) or "-c" not in tokens:
        return segment
    index = tokens.index("-c") + 1
    if index != len(tokens) - 1 or len(tokens[index]) > 32768:
        return segment
    try:
        tree = ast.parse(tokens[index])
        # A parameterized dispatch fixture may build its payload in a loop.
        # Recognize only pure hook inspection with a short list of known calls.
        calls = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        imports = {alias.name for n in ast.walk(tree) if isinstance(n, ast.Import) for alias in n.names}
        fixture_calls = {"gate.evaluate_pre_tool_use", "quality_gate.evaluate_pre_tool_use"}
        if (calls & fixture_calls and imports <= {"sys", "json", "quality_gate"}
                and not any(isinstance(n, ast.ImportFrom) for n in ast.walk(tree))
                and calls <= fixture_calls | {"print", "sys.path.insert", "enumerate", "zip", "list", "str",
                                              "json.dumps", "gate._parse_powershell", "gate._powershell_commands",
                                              "gate._split_shell_segments", "gate._tokenize_segment",
                                              "gate._separate_dispatch", "gate._lookup_only"}):
            return "python -c hook_fixture"
        for call in ast.walk(tree):
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and call.func.attr == "evaluate_pre_tool_use" and isinstance(call.func.value, ast.Name)
                    and call.func.value.id in ("gate","quality_gate") and len(call.args) == 1
                    and isinstance(call.args[0], ast.Dict)):
                continue
            for node in ast.walk(call.args[0]):
                if not isinstance(node, ast.Dict):
                    continue
                for key, value in zip(node.keys, node.values):
                    if (isinstance(key, ast.Constant) and key.value == "CommandLine"
                            and isinstance(value, ast.Constant) and isinstance(value.value, str)):
                        value.value = "fixture"
        return ast.unparse(tree)
    except (ValueError, TypeError, SyntaxError, RecursionError, AttributeError):
        return segment


def _lookup_only(segment: str) -> bool:
    """Treat a literal query as data. A pipeline, substitution or shell invocation is not a query."""
    # Pipelines and chains have already been separated. A redirection (such
    # as 2>$null or 2>&1) does not turn a literal search into an invocation.
    return (not any(expression for _, _, _, expression in _shell_units(segment))
            and _lookup_argv(_tokenize_segment(segment)))


def _lookup_argv(parts: list[str]) -> bool:
    """Classify executable options separately from strings being searched."""
    if not parts:
        return False
    program = re.split(r"[\\/]", parts[0])[-1]
    tool = Path(program).stem.casefold()
    # After --, even option-shaped tokens are search terms or path arguments.
    options = parts[1:parts.index("--")] if "--" in parts else parts[1:]
    if tool == "git":
        i = 0
        while i < len(options):
            word = options[i]
            if word in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"):
                i += 2
            elif word.startswith("-"):
                i += 1
            else:
                break
        return i < len(options) and options[i].casefold() == "grep" and not any(
            word.startswith(("--open-files-in-pager", "--ext-diff", "-O")) for word in options[i + 1:])
    if tool in {"rg", "ripgrep"}:
        return not any(word == "--pre" or word.startswith("--pre=") for word in options)
    return tool in {"grep", "egrep", "fgrep", "findstr", "select-string", "sls", "get-content", "gc", "cat"}


def _turn_request(payload, task):
    text = str(payload.get("lastUserInput") or "").strip()
    fingerprint = None
    if not text or task.get("stage") == "paused":
        try:
            binding = bind_host(payload)
            if binding and not any(private_workspace(Path(root)) for root in binding["roots"]):
                turns, _ = transcript_context(binding)
                latest = turns[max(turns)]
                text = text or latest
                fingerprint = digest([max(turns), latest])
        except (ValueError, OSError, KeyError, TypeError):
            pass
    return text, fingerprint


# The only executable program is fixed. Proposed commands go to ParseInput
# as UTF-8 data. There is no script block evaluation, dot sourcing or expansion.
_PS_COMMANDS = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$texts = ConvertFrom-Json -InputObject ([Console]::In.ReadToEnd()) -NoEnumerate
function Read-BridgeLiteral($item) {
    if ($null -eq $item) { return }
    if ($item -is [System.Management.Automation.Language.StringConstantExpressionAst] -or
        ($item -is [System.Management.Automation.Language.ExpandableStringExpressionAst] -and
         !$item.NestedExpressions.Count)) { $item.Value; return }
    if ($item -is [System.Management.Automation.Language.ArrayLiteralAst] -or
        $item -is [System.Management.Automation.Language.ArrayExpressionAst] -or
        $item -is [System.Management.Automation.Language.ParenExpressionAst]) {
        foreach ($leaf in $item.FindAll({param($n)
            $n -is [System.Management.Automation.Language.StringConstantExpressionAst]
        }, $true)) { $leaf.Value }
        return
    }
    $item.Extent.Text
}

function Get-BridgeCommandNodes([string]$source) {
    $tokens = $errors = $null
    $tree = [System.Management.Automation.Language.Parser]::ParseInput($source, [ref]$tokens, [ref]$errors)
    if ($errors.Count) { throw 'Incomplete command' }
    $commands = $tree.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst]}, $true)
    foreach ($cmd in $commands) {
        $block = $false
        $launcher = $cmd.GetCommandName() -in @('Start-Process','start','saps','Microsoft.PowerShell.Management\Start-Process')
        if ($launcher) {
            # Let PowerShell bind positional, named, abbreviated and array arguments.
            $bound = [System.Management.Automation.Language.StaticParameterBinder]::BindCommand($cmd).BoundParameters
            $words = @(
                Read-BridgeLiteral $bound['FilePath'].Value
                Read-BridgeLiteral $bound['ArgumentList'].Value
            )
        } else {
            $words = @(foreach ($item in $cmd.CommandElements) {
                if ($item -is [System.Management.Automation.Language.ScriptBlockExpressionAst]) {
                    $block = $true
                    continue
                }
                Read-BridgeLiteral $item
            })
        }
        [pscustomobject]@{raw=$cmd.Extent.Text; words=$words; block=$block; launcher=$launcher}
    }
}

$result = @(foreach ($text in $texts) {
    try { $items = @(Get-BridgeCommandNodes $text) }
    catch { $items = $null }
    [pscustomobject]@{items=$items}
})
[Console]::Out.Write((ConvertTo-Json -InputObject $result -Depth 7 -Compress))
"""


def _parse_ps_layer(commands: list[str], timeout: float) -> list[list[dict] | None]:
    """Native command elements exclude redirections and include nested expressions."""
    unavailable = [None] * len(commands)
    if os.name != "nt":
        return unavailable
    exe = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PowerShell/7/pwsh.exe"
    if not exe.is_file():
        return unavailable
    try:
        result = subprocess.run([str(exe), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _PS_COMMANDS],
                                input=json.dumps(commands).encode("utf-8"), capture_output=True, timeout=timeout,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            return unavailable
        entries = json.loads(result.stdout)
        if not isinstance(entries, list) or len(entries) != len(commands):
            return unavailable
        for i, entry in enumerate(entries):
            items = entry.get("items") if isinstance(entry, dict) else None
            if isinstance(items, list) and all(
                isinstance(r, dict) and isinstance(r.get("raw"), str) and isinstance(r.get("words"), list)
                and all(isinstance(v, str) for v in r["words"]) for r in items
            ):
                unavailable[i] = items
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        pass
    return unavailable


def _parse_powershell(commands: list[str]) -> list[list[dict] | None]:
    """Resolve each interpreter boundary in its real order, within the hook timeout."""
    import time
    deadline = time.monotonic() + 5.0
    result = _parse_ps_layer(commands, 4)
    frontier = [(i, node) for i, nodes in enumerate(result) for node in nodes or []]
    for _ in range(4):
        inner = []
        for index, row in frontier:
            if row.get("block"):
                continue  # Native script blocks already have child CommandAst nodes.
            argv = _native_words(row["words"], row.get("launcher", False))
            if len(argv) < 2:
                continue
            program = Path(argv[0]).stem.casefold()
            pos = None
            if program in {"powershell", "pwsh"}:
                pos = next((i+1 for i, opt in enumerate(argv)
                            if re.fullmatch(r"-(?:c|co|com|comm|comma|comman|command|cwa|commandwithargs)",
                                            opt, re.I)), None)
            elif program in {"iex", "invoke-expression"}:
                pos = 2 if argv[1].casefold() == "-command" else 1
            if pos and pos < len(argv):
                inner.append((index, row, " ".join(argv[pos:])))
        remaining = deadline - time.monotonic()
        if not inner or remaining < .2:
            break
        # Parse the words the launched shell will actually see. A quoted
        # native argument is code only after Windows removes the outer quotes.
        batches = _parse_ps_layer([command for _, _, command in inner], remaining)
        frontier = []
        for (index, parent, _), nodes in zip(inner, batches):
            if nodes is None:
                continue
            parent["block"] = True
            result[index].extend(nodes)
            frontier.extend((index, node) for node in nodes)
    return result


def _powershell_commands(command: str) -> list[dict] | None:
    if len(command) > 65536 or "codex" not in command.casefold():
        return None
    return _parse_powershell([command])[0]


def _native_tail(source: str) -> list[str]:
    """After --% and Start-Process, Windows owns quoting. Apostrophes are literal."""
    if not source.strip():
        return []
    if os.name == "nt":
        import ctypes
        split = ctypes.windll.shell32.CommandLineToArgvW
        split.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]
        split.restype = ctypes.POINTER(ctypes.c_wchar_p)
        count = ctypes.c_int()
        words = split("program " + source, ctypes.byref(count))
        if words:
            try:
                return list(words[1:count.value])
            finally:
                free = ctypes.windll.kernel32.LocalFree
                free.argtypes = [ctypes.c_void_p]
                free.restype = ctypes.c_void_p
                free(words)
    return [w.strip('"') for w in re.findall(r'(?:[^\s"]|"[^"]*")+', source)]


def _native_words(argv: list[str], launcher: bool = False) -> list[str]:
    if not argv:
        return []
    if launcher:
        return argv[:1] + _native_tail(" ".join(argv[1:]))
    if "--%" in argv:
        pos = argv.index("--%")
        return argv[:pos] + _native_tail(" ".join(argv[pos + 1:]))
    return argv


def _dispatch_argv(argv: list[str]) -> bool:
    """Recognize the executable and its first positional verb after shell decoding."""
    if not argv or argv[-1] in ("--help", "-h"):
        return False
    program = re.split(r"[\\/]", argv[0])[-1].casefold()
    if program not in {"codex", "codex.exe", "codex.cmd", "codex.ps1", "codex.bat"}:
        return False
    with_value = {"-m", "--model", "-c", "--config", "-p", "--profile", "-s", "--sandbox",
                  "-a", "--ask-for-approval", "-C", "--cd", "--add-dir", "--enable", "--disable",
                  "--local-provider", "-i", "--image", "--remote", "--remote-auth-token-env"}
    i = 1
    while i < len(argv):
        word = argv[i]
        if word in with_value:
            i += 2
        elif word.startswith("-"):
            i += 1
        else:
            return word.casefold() in {"exec", "e", "resume", "fork", "review"}
    return False


def _separate_dispatch(command: str, payload: dict) -> bool:
    """Catch direct CLI launches and local scratch launchers used instead of the active team."""
    pattern = r"(?i)(?:^|[\\/ \t'\"&;|(])codex(?:\.exe|\.cmd|\.ps1|\.bat)?['\"]?\s+(?:(?:--?[\w-]+)(?:[= ]\S+)?\s+){0,8}['\"]?(?:exec|e|resume|fork|review)\b"
    parsed = _powershell_commands(command)
    inspected = []
    if parsed is not None:
        segments = []
        # Every nested command is a separate AST node. Do not reinterpret literal
        # search data as a second command, even if it contains shell punctuation.
        for row in parsed:
            argv = _native_words(row["words"], row.get("launcher", False))
            if _dispatch_argv(argv):
                return True
            bridge = _bridge_argv(argv)
            if (bridge and bridge["subcmd"] in {"run", "resume", "fork", "review"}
                    and argv[-1] not in ("-h", "--help")):
                return True
            if not argv or _lookup_argv(argv):
                continue
            inspected.append(argv)
            # Nodes such as ForEach-Object contain other commands' source text.
            # Those children were classified independently. Only inspect code
            # arguments of actual interpreter/launcher commands a second time.
            program = Path(argv[0]).stem.casefold()
            if row.get("block"):
                continue
            if program in {"pwsh", "powershell", "iex", "invoke-expression"}:
                start = next((n + 1 for n, v in enumerate(argv) if v.casefold() in ("-c", "-command")), 1)
                nested = " ".join(argv[start:])
                segments.extend(_without_test_data(part) for part in _split_shell_segments(nested)
                                if not _lookup_only(part))
            elif ((_is_python_exe(argv[0]) and "-c" in argv)
                    or program in {"cmd", "sh", "bash", "zsh", "node", "env", "wsl", "sudo", "xargs"}):
                segments.append(_without_test_data(row["raw"]))
    else:
        segments = [_without_test_data(part) for part in _split_shell_segments(command) if not _lookup_only(part)]
    if not segments and not inspected:
        return False
    for part in segments:
        if _dispatch_argv(_tokenize_segment(part)):
            return True
        invocation = parse_codex_bridge_invocation(part)
        if (invocation and invocation["subcmd"] in ("run", "resume", "fork", "review")
                and not re.search(r"(?:^|\s)(?:--help|-h)\s*$", part)):
            return True
    # Handle nested PowerShell command expressions after a query. Do not
    # use the query's decoded arguments as the outer command.
    nested_bridge = r"""(?i)\(\s*(?:(?:python[\d.]*|py)(?:\.exe)?\s+(?:-[\w-]+\s+)*)?['"]?(?:[^\s()]*[\\/])?codex_bridge\.py['"]?\s+['"]?(?:run|resume|fork|review)\b"""
    if any(re.search(nested_bridge, part) for part in segments):
        return True
    command = "; ".join(segments)
    if any(re.search(pattern, part) and not re.search(r"(?:^|\s)(?:--help|-h)\s*$", part) for part in segments):
        return True
    if (re.search(r"(?i)\b(?:subprocess|Popen|spawn|execFile|Start-Process)\b", command)
            and re.search(r"""(?i)['"]codex(?:\.exe)?['"]\s*,""", command)
            and re.search(r"""['"](?:exec|review|resume|fork)['"]""", command)):
        return True
    art = payload.get("artifactDirectoryPath")
    if not art or Path(art).name != payload.get("conversationId"):
        return False
    scratch = (Path(art) / "scratch").absolute()
    for parts in inspected or [_tokenize_segment(segment) for segment in _split_shell_segments(command)]:
        for word in parts:
            path = Path(word)
            if path.suffix.lower() not in {".py", ".ps1", ".cmd", ".bat", ".sh", ".js", ".mjs"}:
                continue
            if not path.is_absolute():
                path = Path(payload.get("cwd") or ".") / path
            try:
                if (not path.is_relative_to(scratch) or path.resolve() != path.absolute()
                        or not path.is_file() or path.stat().st_size > 262144):
                    continue
                body = path.read_text(encoding="utf-8-sig", errors="replace")
                if re.search(pattern, body) or (
                        re.search(r"(?i)\b(?:subprocess|Popen|spawn|execFile|Start-Process)\b", body)
                        and re.search(r"(?i)\bcodex(?:\.exe)?\b", body)
                        and re.search(r"""['"](?:exec|review|resume|fork)['"]""", body)):
                    return True
            except (OSError, ValueError):
                continue
    return False


def evaluate_pre_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    """Upstream PreToolUse guard blocking direct delegation of final persuasive prose to Codex
    and destructive short wall-clock timeouts, while syncing active ledger state.

    Antigravity's PreToolUse contract requires an explicit `decision` field (`allow`/`deny`/`ask`/`force_ask`);
    omitting `decision` (`{}`) causes live Antigravity runtimes to deny the tool call with an empty reason.
    """
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return dict(PRE_TOOL_ALLOW)

    name = str(tool_call.get("name") or "").lower()
    args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
    if name == "call_mcp_tool" or name.startswith("mcp_codex-bridge_monitor_codex_bridge_team"):
        if name == "call_mcp_tool":
            tool = _unquote_arg(args.get("ToolName"))
            if tool not in ("codex_bridge_team", "codex_bridge_team_status"):
                return dict(PRE_TOOL_ALLOW)
            params = args.get("Arguments")
            if isinstance(params, str):
                try:
                    params = json.loads(params)
                except ValueError:
                    params = {}
        else:
            params = args
        if not isinstance(params, dict) or _unquote_arg(params.get("conversation")) != payload.get("conversationId"):
            return {"decision": "deny", "reason": "Use the active Antigravity conversation ID for this exchange."}
        if not bind_host(payload):
            return {"decision": "deny", "reason": "Missing active host binding. Reopen the task in its original workspace."}
        return dict(PRE_TOOL_ALLOW)
    cmdline = _unquote_arg(args.get("CommandLine") or args.get("command") or "") if name == "run_command" else ""
    cid = payload.get("conversationId")
    if cmdline and cid:
        task = read_json(conversation_dir(cid) / "active.json")
        text, fingerprint = _turn_request(payload, task)
        requested = TEAM_REQUEST.search(text) or requires_joint_review(text)
        managed = task.get("stage") in ("agree", "work", "verify", "audit", "finish", "start")
        if task.get("stage") == "paused":
            managed = fingerprint is None or task.get("turn") == fingerprint
        if (requested or managed) and _separate_dispatch(cmdline, payload):
            return {"decision": "deny", "reason": "本次协作必须通过 team。暂停时先告知用户，勿另起 Codex 调用绕过验收。"}
    any_codex = parse_codex_bridge_invocation(cmdline) if cmdline else None
    if any_codex and payload.get("conversationId"):
        opts = any_codex["options"]
        cid = payload["conversationId"]
        if any_codex["subcmd"] == "team":
            if opts.get("--conversation") != cid:
                return {"decision": "deny", "reason": f"Use the current conversation only: --conversation {cid}"}
            bind_host(payload, opts.get("--state-dir"))
            return dict(PRE_TOOL_ALLOW)
        if any_codex["subcmd"] in ("run", "resume", "fork", "review"):
            task = read_json(conversation_dir(cid) / "active.json")
            if requested or managed:
                return {"decision": "deny", "reason": f"Use codex_bridge.py team --conversation {cid}. Follow its current next step."}
    if any_codex and any_codex["subcmd"] in ("run", "resume", "fork", "review"):
        c_opts = any_codex.get("options") or {}
        _sync_ledger_from_payload(
            payload,
            extra_workdir=c_opts.get("--workdir"),
            explicit_state_dir=c_opts.get("--state-dir"),
        )

    parsed = _extract_codex_write_subcmd(tool_call)
    if not parsed:
        return dict(PRE_TOOL_ALLOW)

    opts = parsed.get("options") or {}

    # Guard against accidental short wall-clock `--timeout` killing healthy active runs (e.g. 360s/420s)
    raw_timeout = opts.get("--timeout")
    if raw_timeout and not opts.get("--force-timeout"):
        try:
            t_val = int(raw_timeout)
        except ValueError:
            t_val = 0
        if 0 < t_val < 300:
            return {
                "decision": "deny",
                "reason": (
                    f"{GATE_MARKER} Blocked short wall-clock `--timeout {t_val}` on `codex_bridge.py {parsed['subcmd']}`. "
                    "Short wall-clock timeouts kill healthy active Codex runs mid-work. Omit `--timeout` (leave 0) and rely on "
                    "`--idle-timeout` (stall-only watchdog) + Antigravity's `NotificationTimeoutSeconds`, or pass `--force-timeout` if intentional."
                ),
            }

    if opts.get("--sandbox") == "read-only":
        return dict(PRE_TOOL_ALLOW)

    prompt_text = opts.get("--prompt") or ""
    prompt_file = opts.get("--prompt-file")
    if not prompt_text and prompt_file:
        pf = Path(prompt_file)
        if not pf.is_absolute():
            cwd = payload.get("cwd")
            if isinstance(cwd, str) and cwd.strip():
                pf = Path(cwd) / pf
        if pf.is_file():
            try:
                prompt_text = pf.read_text(encoding="utf-8", errors="replace")[:16000]
            except OSError:
                prompt_text = ""

    if not prompt_text:
        return dict(PRE_TOOL_ALLOW)

    low = prompt_text.lower()
    matched_prose = [sig for sig in FORBIDDEN_PROSE_SIGNALS if sig in low]
    if not matched_prose:
        return dict(PRE_TOOL_ALLOW)
    if any(ex in low for ex in PROSE_EXEMPT_SIGNALS):
        return dict(PRE_TOOL_ALLOW)
    if not PROSE_DOC_TARGET_RE.search(prompt_text):
        return dict(PRE_TOOL_ALLOW)

    return {
        "decision": "deny",
        "reason": (
            f"{GATE_MARKER} Blocked direct Codex write delegation for human-facing persuasive prose "
            f"(matched: {', '.join(matched_prose[:3])}). Per rules/AGENTS.md, NEVER delegate final "
            "peer-review response/rebuttal letters or reader-facing prose deliverables to `codex_bridge.py run`. "
            "Use `codex_bridge.py review` (read-only) for technical/fact auditing or structured evidence "
            "extraction only, and write/generate the final human-facing document directly as Gemini."
        ),
    }


def evaluate_transcript(
    entries: list[dict[str, Any]],
    *,
    transcript_path: Path | None = None,
    allow_telemetry_fallback: bool = True,
) -> dict[str, Any]:
    """Inspect current turn entries and return Stop quality-gate evaluation dict."""
    last_user_idx = -1
    for i, entry in enumerate(entries):
        if entry.get("type") == "USER_INPUT" or entry.get("source") == "USER_EXPLICIT":
            last_user_idx = i

    turn_entries = entries[last_user_idx + 1 :] if last_user_idx >= 0 else entries

    # Resolve any truncated turn entries from sibling transcript_full.jsonl
    has_truncated = any(bool(e.get("truncated_fields")) for e in turn_entries)
    full_map = _load_full_transcript_map(transcript_path) if has_truncated else {}
    if full_map:
        resolved_turn: list[dict[str, Any]] = []
        for e in turn_entries:
            sidx = e.get("step_index")
            if e.get("truncated_fields") and isinstance(sidx, int) and sidx in full_map:
                resolved_turn.append(full_map[sidx])
            else:
                resolved_turn.append(e)
        turn_entries = resolved_turn

    last_codex_pos = -1
    last_codex_call: dict[str, Any] | None = None
    codex_subcmds: list[str] = []
    for pos, entry in enumerate(turn_entries):
        if entry.get("type") != "PLANNER_RESPONSE":
            continue
        for tc in entry.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            parsed = _extract_codex_write_subcmd(tc)
            if parsed:
                last_codex_pos = pos
                last_codex_call = parsed
                codex_subcmds.append(parsed["subcmd"])

    if last_codex_pos < 0:
        return {"triggered": False}

    # Layer 3 anti-infinite-loop guard: count prior blocks since the last Codex write call
    prior_blocks = 0
    for pos in range(last_codex_pos + 1, len(turn_entries)):
        entry = turn_entries[pos]
        if entry.get("type") == "SYSTEM_MESSAGE" and GATE_MARKER in str(entry.get("content") or ""):
            prior_blocks += 1
    if prior_blocks >= MAX_STOP_BLOCKS_PER_CODEX_CALL:
        return {"triggered": False, "loop_guarded": True, "prior_blocks": prior_blocks}

    codex_ok: bool | None = None
    found_call_id: str | None = None
    found_run_dir: str | None = None
    changed_files: list[str] = []
    human_facing_files: list[str] = []

    inspected = False
    inspect_positions: list[int] = []
    gemini_edited_any = False
    gemini_edited_paths: list[str] = []
    substantive_cmds: list[tuple[int, str]] = []
    last_edit_pos = -1

    for pos in range(last_codex_pos + 1, len(turn_entries)):
        entry = turn_entries[pos]
        etype = entry.get("type")
        content = str(entry.get("content") or "")

        if etype in ("GENERIC", "SYSTEM_MESSAGE") and (
            '"call_id"' in content
            or '"workspace_audit"' in content
            or '"orchestrator_gate"' in content
            or "output.txt" in content
        ):
            scan_text = content
            # Handle Windows paths containing spaces or %20 URL-encoding
            m_trunc = re.search(r"file:///([^\r\n\"'<>]+?output\.txt)", content)
            if m_trunc and '"human_facing_files"' not in content:
                decoded_path = urllib.parse.unquote(m_trunc.group(1))
                trunc_path = Path(decoded_path)
                if trunc_path.is_file():
                    try:
                        scan_text = trunc_path.read_text(encoding="utf-8", errors="replace")[:65536]
                    except OSError:
                        pass
            ok_v, cid, rdir, cf, hf = _extract_reported_files_and_ok(scan_text)
            if ok_v is not None:
                codex_ok = ok_v
            if cid:
                found_call_id = cid
            if rdir:
                found_run_dir = rdir
            for p in cf:
                if p not in changed_files:
                    changed_files.append(p)
            for p in hf:
                if p not in human_facing_files:
                    human_facing_files.append(p)

        if etype != "PLANNER_RESPONSE":
            continue

        for tc in entry.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            tname = str(tc.get("name") or "").lower()
            args = tc.get("args") if isinstance(tc.get("args"), dict) else {}

            if tname in INSPECT_TOOLS:
                target_path = _unquote_arg(args.get("Path") or args.get("AbsolutePath") or args.get("TargetFile") or "")
                if target_path and not _is_housekeeping_path(target_path):
                    inspected = True
                    inspect_positions.append(pos)
            elif tname in EDIT_TOOLS:
                target_path = _unquote_arg(args.get("Path") or args.get("TargetFile") or "")
                if target_path and not _is_housekeeping_path(target_path):
                    gemini_edited_any = True
                    gemini_edited_paths.append(target_path)
                    last_edit_pos = pos
            elif tname == "run_command":
                cmdline = _unquote_arg(args.get("CommandLine") or args.get("command") or "")
                if parse_codex_bridge_invocation(cmdline) is not None:
                    continue
                if _is_trivial_command(cmdline):
                    continue
                inspected = True
                substantive_cmds.append((pos, cmdline))

    # Fallback to untruncated bridge telemetry/result.json when transcript was truncated (e.g. background run)
    if allow_telemetry_fallback and (codex_ok is None or (not changed_files and not human_facing_files)):
        opts = (last_codex_call or {}).get("options") or {}
        call_ts = _parse_iso_ts(turn_entries[last_codex_pos].get("created_at"))
        tel_rec = _load_telemetry_record(
            call_id=found_call_id,
            run_dir=found_run_dir,
            state_dir=opts.get("--state-dir"),
            alias_hint=opts.get("--name") or opts.get("--session"),
            min_finished_ts=(call_ts - 5.0) if call_ts is not None else None,
        )
        if isinstance(tel_rec, dict):
            if codex_ok is None and isinstance(tel_rec.get("ok"), bool):
                codex_ok = tel_rec["ok"]
            raw_cf = (
                (tel_rec.get("workspace_audit") or {}).get("changed_files")
                if isinstance(tel_rec.get("workspace_audit"), dict)
                else tel_rec.get("changed_files")
            )
            if isinstance(raw_cf, list):
                for item in raw_cf:
                    p = item.get("path") if isinstance(item, dict) else (item if isinstance(item, str) else "")
                    if p and p not in changed_files:
                        changed_files.append(p)
                    if p and _is_human_facing_path(p) and p not in human_facing_files:
                        human_facing_files.append(p)
            gate_hf = (
                (tel_rec.get("orchestrator_gate") or {}).get("human_facing_files")
                if isinstance(tel_rec.get("orchestrator_gate"), dict)
                else None
            )
            if isinstance(gate_hf, list):
                for p in gate_hf:
                    if isinstance(p, str) and p not in human_facing_files:
                        human_facing_files.append(p)

    # Check if Gemini regenerated a binary human-facing doc directly via CLI command (after telemetry resolved)
    gemini_ran_rewrite_cmd = False
    binary_hf_all = [f for f in human_facing_files if Path(f).suffix.lower() in BINARY_HUMAN_EXTS]
    if binary_hf_all and not gemini_edited_any:
        for cmd_pos, cmdline in substantive_cmds:
            if _command_references_any(cmdline, binary_hf_all):
                gemini_ran_rewrite_cmd = True
                last_edit_pos = max(last_edit_pos, cmd_pos)

    # Post-edit regression re-check MUST happen in a strictly later step (`pos > last_edit_pos`)
    reverified_after_edit = False
    if gemini_edited_any or gemini_ran_rewrite_cmd:
        reverified_after_edit = any(p > last_edit_pos for p in inspect_positions) or any(
            cmd_pos > last_edit_pos for cmd_pos, _ in substantive_cmds
        )

    # If Codex failed outright with no files written, let Gemini report the blocker cleanly
    if codex_ok is False and not changed_files:
        return {"triggered": False}

    # Evaluate whether Gemini genuinely edited/authored the target human-facing deliverable(s)
    text_hf = [f for f in human_facing_files if Path(f).suffix.lower() not in BINARY_HUMAN_EXTS]
    binary_hf = [f for f in human_facing_files if Path(f).suffix.lower() in BINARY_HUMAN_EXTS]

    human_authoring_satisfied = True
    if human_facing_files:
        text_ok = (not text_hf) or any(_matches_target_files(p, text_hf) for p in gemini_edited_paths)
        # Binary docs (.docx/.pptx/.pdf) are typically regenerated via a non-scratch script edit or target CLI command
        binary_ok = (not binary_hf) or gemini_ran_rewrite_cmd or any(
            Path(p).suffix.lower() in {".py", ".js", ".mjs", ".ts", ".sh", ".ps1"} or _matches_target_files(p, binary_hf)
            for p in gemini_edited_paths
        )
        human_authoring_satisfied = text_ok and binary_ok

    missing: list[str] = []
    if not inspected:
        missing.append(
            "Stage 3 Independent Inspection is missing: read/inspect the actual Codex-produced files or run a real verification check (never rely on Codex's summary alone or trivial `echo`/`ls`)."
        )
    if human_facing_files and not human_authoring_satisfied:
        files_preview = ", ".join(human_facing_files[:4])
        missing.append(
            f"Stage 5 Gemini Final-Authoring Pass is missing for human-facing file(s) ({files_preview}): "
            "Codex output is an intermediate engineering draft only. Audit goal/stance fit and readability first "
            "(bounce back via `codex_bridge.py resume` if substance/framing fails), then directly edit/regenerate "
            "the target reader-facing deliverable as Gemini (unrelated scratch edits do not satisfy this gate)."
        )
    if (gemini_edited_any or gemini_ran_rewrite_cmd) and not reverified_after_edit:
        missing.append(
            "Stage 5 Regression Re-Check is missing: in a step strictly AFTER your final edits/build, run tests/validation or visually re-inspect (`read_file`) to confirm zero regressions."
        )

    if not missing:
        opts = (last_codex_call or {}).get("options") or {}
        resolved_alias = opts.get("--name") or opts.get("--session")
        if not resolved_alias and found_call_id and "-" in found_call_id:
            # call_id format is `<alias>-<8hex>`
            m_al = re.match(r"^(.+)-[0-9a-f]{8}$", found_call_id)
            if m_al:
                resolved_alias = m_al.group(1)
        if not resolved_alias and found_run_dir:
            rf = Path(found_run_dir) / "result.json"
            if rf.is_file():
                try:
                    rd = json.loads(rf.read_text(encoding="utf-8", errors="replace"))
                    if isinstance(rd, dict) and isinstance(rd.get("session_alias"), str):
                        resolved_alias = rd["session_alias"]
                except (OSError, ValueError):
                    pass
        return {
            "triggered": False,
            "verified_codex_write": True,
            "codex_workdir": opts.get("--workdir"),
            "codex_alias": resolved_alias,
            "codex_state_dir": opts.get("--state-dir"),
        }

    reason = (
        f"{GATE_MARKER} Before delivering to the user, complete the required Stage 3-5 gate(s):\n"
        + "\n".join(f"- {item}" for item in missing)
    )
    return {
        "triggered": True,
        "decision": "continue",
        "reason": reason,
        "codex_subcmds": codex_subcmds,
        "human_facing_files": human_facing_files,
    }


def handle_hook_payload(payload: dict[str, Any]) -> dict[str, Any]:
    event_name = str(payload.get("hookEventName") or "")

    # Route PreInvocation event (explicit hookEventName or presence of invocationNum without toolCall/terminationReason)
    if event_name == "PreInvocation" or (
        "invocationNum" in payload and "toolCall" not in payload and "terminationReason" not in payload
    ):
        return evaluate_pre_invocation(payload)

    # Route PreToolUse event (either explicit hookEventName or presence of toolCall without terminationReason)
    if event_name == "PreToolUse" or ("toolCall" in payload and "terminationReason" not in payload):
        return evaluate_pre_tool_use(payload)

    # Stop event guards
    if payload.get("terminationReason") not in ("NO_TOOL_CALL", "model_stop"):
        return {}
    if payload.get("fullyIdle") is not True:
        return {}
    # Defense-in-depth anti-loop layers 1 & 2 (Layer 3 is transcript counting inside evaluate_transcript)
    if payload.get("continuationActive") is True:
        return {}
    try:
        if int(payload.get("executionNum") or 0) >= 2:
            return {}
    except (TypeError, ValueError):
        pass

    guide = _team_guide(payload, stopping=True)
    if guide:
        return guide
    transcript_path = payload.get("transcriptPath")
    if not isinstance(transcript_path, str) or not transcript_path.strip():
        return {}
    tp = Path(transcript_path)
    if not tp.is_file():
        return {}

    entries: list[dict[str, Any]] = []
    try:
        for line in tp.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    entries.append(obj)
            except ValueError:
                continue
    except OSError:
        return {}

    result = evaluate_transcript(entries, transcript_path=tp)
    if result.get("triggered"):
        return {
            "decision": "continue",
            "reason": str(result["reason"]),
        }
    if result.get("verified_codex_write") and result.get("codex_alias"):
        try:
            import context_sync as cs  # noqa: PLC0415

            cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
            wps = payload.get("workspacePaths") or []
            base_dir = cwd or (wps[0] if wps else None)
            wd = _resolve_relative_path(result.get("codex_workdir"), base_dir) or base_dir
            sd = _resolve_relative_path(result.get("codex_state_dir"), base_dir)
            if isinstance(wd, str) and wd.strip():
                cs.acknowledge_board_actions(
                    Path(wd),
                    alias=str(result["codex_alias"]),
                    clear_all=False,
                    state_dir=sd,
                    lock_timeout=1.0,
                )
        except Exception:
            pass
    return {}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    forced_event: str | None = None
    if "--event" in args:
        idx = args.index("--event")
        if idx + 1 < len(args):
            forced_event = args[idx + 1].strip().lower()

    is_pre_tool = forced_event in ("pre-tool-use", "pretooluse")
    try:
        raw = sys.stdin.read().strip()
        if not is_pre_tool and raw and ('"PreToolUse"' in raw or '"toolCall"' in raw) and '"terminationReason"' not in raw:
            is_pre_tool = True
        payload = json.loads(raw) if raw else {}
        if not isinstance(payload, dict):
            payload = {}
        if forced_event in ("pre-tool-use", "pretooluse") and "hookEventName" not in payload:
            payload["hookEventName"] = "PreToolUse"
        elif forced_event in ("pre-invocation", "preinvocation") and "hookEventName" not in payload:
            payload["hookEventName"] = "PreInvocation"
        elif forced_event == "stop" and "hookEventName" not in payload:
            payload["hookEventName"] = "Stop"
        out = handle_hook_payload(payload)
    except Exception as exc:
        # Make hook failures diagnosable without recording prompts or raw payloads.
        if os.environ.get("CODEX_BRIDGE_HOOK_DIAGNOSTICS") == "1":
            import traceback
            sys.stderr.write(f"Bridge {forced_event}: {type(exc).__name__} at "
                             f"{traceback.extract_tb(exc.__traceback__)[-1].name}\n")
        out = dict(PRE_TOOL_ALLOW) if is_pre_tool else {}

    fallback = dict(PRE_TOOL_ALLOW) if is_pre_tool else {}
    try:
        encoded = json.dumps(out, ensure_ascii=False)
        try:
            sys.stdout.write(encoded)
        except UnicodeEncodeError:
            sys.stdout.write(json.dumps(out, ensure_ascii=True))
    except Exception:
        sys.stdout.write(json.dumps(fallback, ensure_ascii=True))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
