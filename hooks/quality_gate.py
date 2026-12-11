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

import json
import os
import re
import shlex
import sys
import urllib.parse
from pathlib import Path
from typing import Any

GATE_MARKER = "[codex-bridge quality gate]"
MAX_STOP_BLOCKS_PER_CODEX_CALL = 1
PRE_TOOL_ALLOW: dict[str, str] = {"decision": "allow"}

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "codex-bridge" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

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


def _tokenize_segment(segment: str) -> list[str]:
    """Tokenize a single shell command segment safely on Windows and POSIX."""
    try:
        return shlex.split(segment, posix=(os.name != "nt"))
    except ValueError:
        return segment.split()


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
    segments = re.split(r"(?:&&|\|\||;|\r?\n)", sanitized)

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
            continue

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
            continue

        rest = tokens[subcmd_idx + 1 :]
        opts: dict[str, str] = {}
        k = 0
        while k < len(rest):
            tok = _strip_quotes(rest[k])
            if tok in ("--prompt", "--prompt-file", "--workdir", "--sandbox", "--name", "--session", "--state-dir"):
                if k + 1 < len(rest):
                    opts[tok] = _strip_quotes(rest[k + 1])
                    k += 2
                    continue
            elif tok.startswith(("--prompt=", "--prompt-file=", "--workdir=", "--sandbox=", "--name=", "--session=", "--state-dir=")):
                key, val = tok.split("=", 1)
                opts[key] = _strip_quotes(val)
            k += 1

        last_match = {"subcmd": subcmd, "options": opts, "tokens": tokens}

    return last_match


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


def evaluate_pre_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    """Upstream PreToolUse guard blocking direct delegation of final persuasive prose to Codex.

    Antigravity's PreToolUse contract requires an explicit `decision` field (`allow`/`deny`/`ask`/`force_ask`);
    omitting `decision` (`{}`) causes live Antigravity runtimes to deny the tool call with an empty reason.
    """
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return dict(PRE_TOOL_ALLOW)
    parsed = _extract_codex_write_subcmd(tool_call)
    if not parsed:
        return dict(PRE_TOOL_ALLOW)

    opts = parsed.get("options") or {}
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
        return {"triggered": False}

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

    # Route PreToolUse event (either explicit hookEventName or presence of toolCall without terminationReason)
    if event_name == "PreToolUse" or ("toolCall" in payload and "terminationReason" not in payload):
        return evaluate_pre_tool_use(payload)

    # Stop event guards
    if payload.get("terminationReason") != "NO_TOOL_CALL":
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
        elif forced_event == "stop" and "hookEventName" not in payload:
            payload["hookEventName"] = "Stop"
        out = handle_hook_payload(payload)
    except Exception:
        out = dict(PRE_TOOL_ALLOW) if is_pre_tool else {}
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
