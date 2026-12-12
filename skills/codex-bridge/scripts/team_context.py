"""Conversation-bound, opt-in context for the desktop collaboration workflow."""

from __future__ import annotations

import ast
import hashlib
import json
import math
import re
import uuid
from datetime import datetime
from pathlib import Path

from bridge_core import resolve_telemetry_dir
from context_sync import redact_secrets

PROTECTED_DIRS = {"论文", "专利", "manuscripts", "patents"}
SENSITIVE = re.compile(
    r"保密|未公开|稿件原文|论文原文|专利交底|confidential|do not (?:share|upload)|"
    r"(?i:\b(?:password|passwd|cookie|secret|api[_ -]?key|token)\s*[:=]|\.env\b)|"
    r"密钥|密码|口令|私钥|令牌", re.I)
# Reports may discuss policies and technical terms. Bind credential field
# names to assignments, including quoted JSON, inline code and bold labels.
_CREDENTIAL = re.compile(
    r"""(?:(?<![A-Za-z0-9_])[A-Za-z0-9_]{0,64}(?:api[_ -]?key|password|passwd|cookie|secret|token|private[_ -]?key)"""
    r"""|密钥|密码|口令|私钥|令牌)["'*_\x60]*\s*[:=：]\s*\S"""
    r"""|\bBearer[ \t]+(?!(?:tokens?|token-based|authentication|authorization)(?=[\s,.:;(（]|$))[A-Za-z0-9._~+/=-]{8,}"""
    r"""|-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----""", re.I)


def digest(value) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def atomic_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError(f"Expected a JSON object in {path.name}")
    return obj


def private_workspace(root: Path) -> bool:
    return any(p.name.casefold() in PROTECTED_DIRS
               or re.search(r"(?:^|[_ -])patents?(?:$|[_ -])", p.name.casefold())
               or (p / ".codex-bridge-local-only").is_file()
               for p in (root, *root.parents))


class PrivateMaterial(ValueError):
    """Typed signal for the collaboration state; never attach raw content."""


# These exact policy examples are accepted only in reports, not arbitrary user material.
# An appended cookie, another assignment, or a value with a suffix does not match.
_PUBLIC_REPORT_TERM = re.compile(
    r"""(?<![\w-])(?:["']?max_tokens?["']?\s*[:=]\s*[1-9]\d{0,7}|"""
    r"""cookie\s*:\s*SameSite=(?:Lax|Strict|None)|密码\s*[:：]\s*无)"""
    r"""(?=$|[，。！\x60}\]]|[.](?:\s|$))""",re.I)


def mask_report_text(value: str) -> str:
    """Preserve independently safe sentences of a rejection. Never turn it into an approval."""
    hidden = "示例已隐去。"
    if re.search(r"-----BEGIN|-----END|[\r\n]|[\x00-\x08]", value, re.I):
        return hidden
    # Split only on sentence boundaries outside quotes; discard the whole affected sentence.
    # If mixed quoting or quoted data obscures boundaries, do not retain fragments.
    if any(ch in value for ch in "\"'{}[]“”‘’"):
        return hidden
    safe = []
    for piece in re.split(r"(?<=[。！？])|(?<=[.!?])\s+", value):
        if not piece:
            continue
        try:
            check_shareable(piece, model_report=True)
        except PrivateMaterial:
            match = _CREDENTIAL.search(piece)
            prefix = piece[:match.start()] if match else ""
            try:
                check_shareable(prefix, model_report=True)
            except PrivateMaterial:
                prefix = ""
            safe.append(prefix + hidden)
        else:
            safe.append(piece)
    return " ".join(safe) or hidden


def check_shareable(value, *, model_report: bool = False) -> None:
    # Scan individual strings as well: JSON escaping can hide a line-start assignment
    # or a quoted key embedded inside a report. Keep the object scan for JSON keys.
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if model_report:
        text = _PUBLIC_REPORT_TERM.sub("[technical setting]", text)
    if (not model_report and SENSITIVE.search(text)) or _CREDENTIAL.search(text) or redact_secrets(text)[1]:
        raise PrivateMaterial("Potential private material. Keep this task local. No dispatch.")
    if isinstance(value, (dict, list)):
        for part in value.values() if isinstance(value, dict) else value:
            check_shareable(part, model_report=model_report)


def check_exchange_packet(packet: dict) -> None:
    """Only bridge-owned report slots may quote policy examples. Never skip credential checks."""
    strict = dict(packet)
    if "repeat_checks" in strict:
        check_shareable(strict.pop("repeat_checks"), model_report=True)
    if "independent_proposal" in strict:
        check_shareable(strict.pop("independent_proposal"), model_report=True)
    for key in ("merged", "agreed"):
        if key not in strict:
            continue
        plan = strict[key] = dict(strict[key])
        feedback = plan.get("feedback")
        # A Gemini rejection is a fresh instruction, not a GPT review.
        if isinstance(feedback, dict) and "gemini" not in feedback:
            check_shareable(plan.pop("feedback"), model_report=True)
    check_shareable(strict)


def conversation_dir(conversation: str, state_dir: str | None = None) -> Path:
    if not isinstance(conversation, str) or not conversation.strip():
        raise ValueError("A concrete Antigravity conversation ID is required.")
    return resolve_telemetry_dir(state_dir) / "collaboration" / digest(conversation)[:24]


def bind_host(payload: dict, state_dir: str | None = None) -> dict:
    """Register pointers only. Never persist transcript contents, tool output or hidden reasoning."""
    cid = payload.get("conversationId")
    art = payload.get("artifactDirectoryPath")
    workspaces = payload.get("workspacePaths") or []
    if not (cid and art and workspaces) or payload.get("isSubagent") is True:
        return {}
    folder = Path(art).expanduser().resolve()
    # Some builds expose the full transcript or omit the field on the first
    # invocation. Derive the canonical sibling only from the host's artifact root.
    path = folder / ".system_generated" / "logs" / "transcript.jsonl"
    if folder.name != cid or not path.resolve().is_relative_to(folder):
        return {}
    roots = [str(Path(r).expanduser().resolve()) for r in workspaces if isinstance(r, str) and r.strip()]
    if not roots:
        return {}
    binding = {"conversation": cid, "artifact_dir": str(folder), "transcript": str(path), "roots": roots}
    target = conversation_dir(cid, state_dir) / "binding.json"
    if read_json(target) != binding:
        atomic_json(target, binding)
    return binding


def verified_binding(conversation: str, workdir: Path, state_dir: str | None) -> dict:
    data = read_json(conversation_dir(conversation, state_dir) / "binding.json")
    roots = data.get("roots") or []
    if data.get("conversation") != conversation or not roots:
        raise ValueError("No host binding for this conversation and workspace. Check PreInvocation and --workdir.")
    if not any(workdir.resolve().is_relative_to(Path(w)) for w in roots):
        raise ValueError("No host binding for this workdir. 在项目菜单 Project Settings → Folders → Add Folder 添加目标仓库，"
                         "然后新开对话核对目录。不要添加整个父目录。")
    if len(roots) > 1 and any(private_workspace(Path(w)) or private_workspace(Path(w).resolve()) for w in roots):
        raise PrivateMaterial("Local-only project. Reopen the public folder alone in a new conversation.")
    art = Path(data["artifact_dir"]).resolve()
    tr = Path(data["transcript"]).resolve()
    if art.name != conversation or tr != art / ".system_generated" / "logs" / "transcript.jsonl":
        raise ValueError("Conversation transcript no longer matches the active host binding.")
    return data


def transcript_context(binding: dict) -> tuple[dict[int, str], int]:
    result = {}
    checkpoint = -1
    incomplete = -1
    for obj in host_steps(binding):
        if obj.get("type") == "CHECKPOINT":
            checkpoint = max(checkpoint, obj["step_index"])
        if obj.get("type") != "USER_INPUT":
            continue
        raw = str(obj.get("content") or "")
        request = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", raw, re.I | re.S)
        if re.search(r"</?USER_REQUEST>", raw, re.I) and (not request or not request[1].strip()):
            incomplete = max(incomplete, obj["step_index"])
            continue
        text = request[1] if request else re.sub(
            r"<(ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|USER_CONTEXT)>.*?</\1>", "", raw, flags=re.I | re.S)
        text = text.strip()
        if text and text != "/compact":
            result[obj["step_index"]] = text
    if not result:
        raise ValueError("No complete USER_INPUT in this conversation. Wait for the host transcript.")
    if incomplete > max(result):
        raise ValueError("Incomplete USER_REQUEST. Wait for the full transcript.")
    return result, checkpoint


def user_turns(binding: dict) -> dict[int, str]:
    return transcript_context(binding)[0]


def visible_answers(binding: dict, before: int) -> dict[int, str]:
    """Only final, user-visible answers preceding this turn. Never inspect reasoning or tool payloads."""
    answers = {}
    for event in host_steps(binding):
        index = event["step_index"]
        if index >= before:
            continue
        if (event.get("type") == "PLANNER_RESPONSE" and event.get("status") == "DONE"
                and not event.get("tool_calls") and not event.get("error")):
            body = event.get("content")
            if isinstance(body, str) and body.strip():
                answers[index] = body
    return answers


def selected_findings(binding, turns, requested, has_source):
    current = max(turns)
    if not requested and not _DEICTIC.search(turns[current]):
        return []
    answers = visible_answers(binding, current)
    previous_user = max((i for i in turns if i < current), default=-1)
    if not requested and not has_source and any(i > previous_user for i in answers):
        raise ValueError("The user referred to a previous answer. Include exact, shareable findings [{step,quote}] or a verified source.")
    if not isinstance(requested, list):
        raise ValueError("findings must be a list of step and quote pairs.")
    result = []
    for item in requested:
        if not isinstance(item, dict):
            raise ValueError("Expected a visible answer excerpt.")
        index, quote = item.get("step"), item.get("quote")
        if (type(index) is not int or index not in answers or not isinstance(quote, str)
                or len(quote.strip()) < 4 or quote not in answers[index]
                or re.search(r"<truncated \d+ (?:bytes|chars|characters)>", quote, re.I)):
            raise ValueError("Use a verbatim finding from a visible prior answer in this conversation.")
        check_shareable(quote)
        result.append({"step": index, "quote": quote})
    return result


REFERENCE = re.compile(
    r"上次|上轮|上一(?:轮|次|版|个对话)|上面(?:的|提)|按.{0,12}(?:之前|先前|原来|刚才|说过|确定|约定)|"
    r"之前.{0,12}(?:确认|说过|敲定|方案|确定)|接着|^继续|沿用|照旧|同上|上回|刚才(?:提|说|的)|"
    r"as (?:agreed|before)|same as (?:last time|above)|previous (?:plan|version)|"
    r"earlier (?:decision|plan)|^continue\b|^proceed\b", re.I)


def requires_joint_review(text: str) -> bool:
    """Keep explicit reviewer requests out of the direct shortcut, respecting opt-outs."""
    requested = False
    for clause in re.split(r"[，。！？；,\n!?]", text):
        if re.search(r"双审|(?:双方|两个模型|双模型|你们俩)(?:共同|一起|都|交叉)?(?:审核|复核|检查|讨论|协作|互审)|"
                     r"(?:让|请|用|交给|由)\s*(?:GPT|Codex)\s*(?:来|再)?(?:审|复核|检查)|"
                     r"\b(?:dual review|cross-review|review by (?:GPT|Codex))\b", clause, re.I):
            requested = not re.search(r"不(?:想要|希望|要|必|用|需要)|无需|别让|取消|跳过|"
                                      r"\b(?:no|skip|without|do not)\b", clause, re.I)
    return requested


def available_notes(binding: dict, root: Path) -> dict[str, str]:
    """Enumerate safe sections of this conversation's ledger. None are sent by default."""
    pinned = root / ".agents" / "context-anchor" / "memory_ledger.md"
    session = Path(binding["artifact_dir"]) / "memory_ledger.md"
    path = pinned if pinned.is_file() else session
    if (not path.is_file() or path.is_symlink() or path.resolve() != path.absolute()
            or path.stat().st_size > 65536):
        return {}
    text = path.read_text("utf-8-sig")
    if re.search(r"<!--\s*context-anchor:\s*paused", text, re.I):
        return {}
    text = text.split("<!-- context-anchor: l2-index:start -->")[0]
    notes = {}
    for i, section in enumerate(re.split(r"(?m)(?=^##\s+)", text)[1:], 1):
        body = section.partition("\n")[2].strip()
        if not body or SENSITIVE.search(section) or _CREDENTIAL.search(section) or redact_secrets(section)[1]:
            continue
        if re.fullmatch(r"- \([^\n]*\)", body) or not re.sub(
                r"(?m)^- (Done \(with evidence\)|In Progress|Blocked|Remaining):\s*$", "", body).strip():
            continue
        notes[f"L{i}"] = section.strip()
    return notes


_CORRECTION = re.compile(r"更正|作废|改为|以.+为准|必须|不要再|instead|correction", re.I)
_DEICTIC = re.compile(r"(?:这些|上述|以上|前述|刚才的|前面的)(?:所有|全部)?(?:问题|缺陷|错误|建议|事项|要求|修改)"
                       r"|\b(?:these|above|those) (?:issues|problems|changes|bugs)\b", re.I)


def context_candidates(turns: dict, notes: dict) -> dict:
    latest = max(turns)
    earlier = [(n, text) for n, text in turns.items() if n < latest and not SENSITIVE.search(text)
               and not _CREDENTIAL.search(text) and not redact_secrets(text)[1]]
    corrections = [item for item in earlier if _CORRECTION.search(item[1])]
    selected = dict(earlier[:1] + corrections[-3:] + earlier[-3:])
    return {
        "earlier_user_steps": {str(n): t[:130] for n, t in sorted(selected.items())},
        "available_ledger_sections": {key: value.splitlines()[0][:90] for key, value in notes.items()},
    }


def selected_requests(turns: dict[int, str], requested: list, *, has_source: bool = False) -> dict[str, str]:
    latest = max(turns)
    if not isinstance(requested, list) or any(type(s) is not int or s not in turns for s in requested):
        raise ValueError("history must contain existing USER_INPUT step numbers from this conversation.")
    selected = set(requested) | {latest}
    prompt = re.sub(r"^/codex-bridge\s*", "", turns[latest], flags=re.I)
    if _DEICTIC.search(prompt):
        earlier = [step for step in turns if step < latest]
        correction = max((n for n in earlier if _CORRECTION.search(turns[n])), default=None)
        if (earlier and len(selected) == 1 or correction is not None and correction not in selected
                or not earlier and not has_source):
            raise ValueError("Continuation requires the referenced user steps and latest correction.")
    if len(selected) == 1 and not has_source and (
            REFERENCE.search(prompt) or re.fullmatch(r"(?:照做|可以|好|ok)[。.!！ ]*", prompt, re.I)):
        raise ValueError("Continuation requires the earlier user step(s), verified ledger sections or authoritative inputs.")
    result = {f"U{step}": turns[step] for step in sorted(selected)}
    if any(re.search(r"<truncated \d+ (?:bytes|characters|chars)>", text, re.I) for text in result.values()):
        raise ValueError("Selected user request is truncated. Wait for the full transcript or get a complete restatement.")
    if sum(map(len, result.values())) > 24000:
        raise ValueError("Selected requests exceed 24,000 characters. Narrow the scope, never silently cut an instruction.")
    check_shareable(result)
    return result


def relative_file(root: Path, raw: str) -> Path:
    if not isinstance(raw, str) or not raw.strip() or Path(raw).is_absolute() or ".." in Path(raw).parts:
        raise ValueError("Use a workspace-relative file path without '..'.")
    path = root / raw
    if path.is_symlink() or path.resolve() != path.absolute() or not path.resolve().is_relative_to(root):
        raise ValueError("Linked files and files outside this workspace cannot be shared.")
    if any(p.casefold() in {".git", ".aws", ".ssh", ".codex-bridge", ".gemini", ".codex", ".engramory-memory"}
           or p.casefold().startswith(".env") for p in Path(raw).parts):
        raise ValueError("This path is reserved for private state.")
    if private_workspace(path.parent) or re.search(r"\.(?:pem|pfx|key|p12)$|(?:auth|credentials)\.json$", raw, re.I):
        raise ValueError("Private inputs cannot be delegated.")
    return path


def file_digests(root: Path, names: list[str], *, allow_missing: bool = False) -> dict:
    result = {}
    for name in names:
        path = relative_file(root, name)
        if allow_missing and not path.exists():
            result[name] = None
            continue
        if not path.is_file():
            raise ValueError(f"Expected a real file: {name}")
        checksum = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
        result[name] = checksum.hexdigest()
    return result


def material_changed(root: Path, observed: dict) -> bool:
    return file_digests(root, list(observed), allow_missing=True) != observed


def host_steps(binding: dict):
    """The compact log can have newer user corrections while the full log is catching up."""
    short = Path(binding["transcript"])
    full = short.with_name("transcript_full.jsonl")
    newest = -1
    for path in (full, short):
        if not path.is_file() or path.is_symlink() or path.resolve() != path.absolute():
            continue
        covered = newest
        with path.open(encoding="utf-8-sig") as stream:
            for raw in stream:
                try:
                    step = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(step, dict) or not isinstance(step.get("step_index"), int):
                    continue
                index = step["step_index"]
                if index > covered:
                    newest = max(index, newest)
                    yield step


def last_step(binding: dict) -> int:
    return max((step["step_index"] for step in host_steps(binding)), default=-1)


def decode_arg(value: str) -> str:
    value = str(value or "").strip()
    if value.startswith('"') and value.endswith('"'):
        try:
            decoded = json.loads(value)
            if isinstance(decoded, str):
                return decoded.strip()
        except ValueError:
            pass
    return value


_LOCATION = re.compile(
    r"""^(?:cd|Set-Location|Push-Location)\s+(?:(?:-LiteralPath|-Path|/d)\s+)?"""
    r"""(?P<path>"[^"]+"|'[^']+'|[^\s;|&]+)\s*(?:&&|;|\r?\n)\s*(?P<check>.+)$""", re.I | re.S)
_ARG = re.compile(r"""(?:[^\s"']+|"[^"]*"|'[^']*')+""")


def _body(command: str) -> str:
    location = _LOCATION.fullmatch(command)
    body = location["check"] if location else command
    if location and command.lower().startswith("push-location"):
        body = re.sub(r"\s*(?:;|&&|\r?\n)\s*Pop-Location\s*$", "", body, flags=re.I)
    return body


def substantive_check(command: str) -> bool:
    """Reject obvious no-ops and commands whose final exit can mask a failed check."""
    body = _body(command.strip())
    tokens = _ARG.findall(body)
    if not tokens or "codex_bridge.py" in body.lower():
        return False
    program = Path(tokens[0].strip("'\"")).stem.lower()
    if program in {"echo", "write-output", "write-host", "pwd", "ls", "dir", "true", "exit",
                   "return", "cd", "set-location", "push-location", "pop-location", "get-location",
                   "get-childitem", "get-content", "cat", "type", "out-null", "rem", "ver"}:
        return False
    if len(tokens) == 2 and tokens[1] in {"-V", "--version", "--help", "-h", "/?"}:
        return False
    if re.fullmatch(r"py|python(?:\d+(?:\.\d+)?)?", program) and "-c" in tokens:
        pos = tokens.index("-c")
        code = tokens[-1]
        if pos != len(tokens) - 2 or code[0] not in "'\"" or code[-1] != code[0]:
            return False
        if re.search(r"[;&|#\r\n<>$\x60]", body[:body.rfind(code)]) or "-O" in tokens or "-OO" in tokens:
            return False
        try:
            tree = ast.parse(code[1:-1])
        except (ValueError, SyntaxError, RecursionError):
            return False
        # A constant truth value or printing a success message exercises no product behavior.
        return any(isinstance(node, ast.Assert) and
                   any(isinstance(x, (ast.Name, ast.Call, ast.Attribute)) for x in ast.walk(node.test))
                   for node in tree.body)
    shell = re.sub(r"'[^']*'|\"[^\"]*\"", "", body)
    if re.search(r"[;&|#\r\n<>$\x60]", shell):
        return False
    if program in {"cmd", "powershell", "pwsh", "sh", "bash", "zsh", "node", "perl", "ruby"}:
        return not any(token.lower() in ("-c", "-e", "-command", "-encodedcommand", "/c", "-ec", "-lc")
                       for token in tokens)
    return True


def _anchored_check(command: str, check: str, origin: Path, workdir: Path) -> bool:
    """Accept an agreed literal check or an exact, unambiguous directory wrapper."""
    location = _LOCATION.fullmatch(command)
    body = _body(command)
    if command != check and body != check:
        return False
    if location:
        target = location["path"].strip("'\"")
        if re.search(r"[$\x60*?\r\n]", target) or (origin / target).resolve() != workdir:
            return False
        origin = workdir
    if origin == workdir:
        return True
    # Only an explicit absolute target may address a secondary workspace.
    tokens = _ARG.findall(body)
    anchored = False
    for arg in tokens[1:]:
        if arg in ("-c", "-e"):
            return False
        arg = arg.split("=", 1)[-1].strip("'\"")
        if not arg or arg.startswith("-"):
            continue
        path = Path(arg)
        if ".." in path.parts or (path.drive and not path.is_absolute()):
            return False
        resolved = (origin / path).resolve()
        if resolved.is_relative_to(workdir):
            anchored = True
        elif path.is_absolute() or "/" in arg or "\\" in arg:
            return False
    return anchored


def _origin(args: dict, binding: dict) -> Path:
    root = Path(binding["roots"][0]).resolve()
    for key in ("Cwd", "cwd", "WorkingDirectory"):
        if key in args:
            cwd = decode_arg(args[key])
            if not cwd:
                raise ValueError("Missing command directory.")
            return (root / cwd).resolve()
    return root


def _check_matches(args: dict, check: str, binding: dict, workdir: Path) -> bool:
    command = decode_arg(args.get("CommandLine"))
    try:
        origin = _origin(args, binding)
        if any(key in args for key in ("Cwd", "cwd", "WorkingDirectory")) and origin != workdir:
            return False
        return substantive_check(command) and _anchored_check(command, check, origin, workdir)
    except (OSError, ValueError, RuntimeError):
        return False


def _call_id(item: dict, *, planner=False):
    keys = ("call_id", "tool_call_id", "callId", "toolCallId") + (("id",) if planner else ())
    return next((str(item[k]) for k in keys if item.get(k) is not None and item[k] != ""), None)


def _match_batch(plan: dict, steps: list[dict]) -> dict:
    """Reserve named results first. Anonymous fallback is confined to one planner batch."""
    calls = {plan["step_index"] + i: call for i, call in enumerate(plan.get("tool_calls") or [], 1)
             if isinstance(call, dict)}
    results = {s["step_index"]: s for s in steps if s.get("type") == "GENERIC"}
    matched = {}
    by_id = {}
    for idx, call in calls.items():
        cid = _call_id(call, planner=True)
        if cid:
            by_id[cid] = None if cid in by_id else idx
    named = False
    for idx, result in list(results.items()):
        cid = _call_id(result)
        if cid:
            named = True
            results.pop(idx)
            slot = by_id.pop(cid, None)
            if slot is not None:
                matched[idx] = calls.pop(slot)
    if named:
        # Mixed batches carry IDs for the named calls. Their missing receipts
        # cannot be inferred from an anonymous success, even at the old offset.
        calls = {i: c for i, c in calls.items() if not _call_id(c, planner=True)}
    for idx in calls.keys() & results.keys():
        matched[idx] = calls.pop(idx)
        results.pop(idx)
    if len(calls) == len(results) == 1:
        matched[next(iter(results))] = next(iter(calls.values()))
    return matched


def _receipt_steps(binding, floor):
    def emit(plan, batch):
        matches = _match_batch(plan, batch)
        for row in batch:
            yield row, matches.get(row["step_index"]), plan.get("created_at")

    plan, batch = {}, []
    for step in host_steps(binding):
        if step["step_index"] <= floor:
            continue
        if step.get("type") in {"PLANNER_RESPONSE", "USER_INPUT"}:
            yield from emit(plan, batch)
            plan, batch = step, []
        elif step.get("type") in {"GENERIC", "SYSTEM_MESSAGE"}:
            batch.append(step)
    yield from emit(plan, batch)


def _fresh(created, modified: float) -> bool:
    if created is None:
        return True  # Legacy logs without a clock rely on the step boundary and edit order.
    try:
        started = datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()
        precise = re.search(r"\d{2}:\d{2}:\d{2}[.,]\d", created)
        return started >= (modified if precise else math.floor(modified))
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        return False


def _zero_exit(content: str) -> bool:
    header, marker, output = content.partition("Command output:")
    if not marker:
        output = content
    if re.findall(r"(?m)^Command exited with code ([^\r\n]+?)\.\s*$", header) != ["0"]:
        return False
    # Discovery can exit zero even if the pattern selected no tests.
    return not re.search(r"(?im)^\s*(?:Ran 0 tests?\b|(?:[ℹ#]\s*)?tests\s*[: ]\s*0\b|"
                         r"no tests (?:ran|collected)\b|FAILED \((?:errors|failures)=|"
                         r"={2,}\s*(?:no tests ran|0 passed|[1-9]\d* failed)\b)", output)


def _covers(intervals: set, total: int) -> bool:
    """Intervals use the half-open convention, including host byte offsets."""
    through = 0
    for start, end in sorted(intervals):
        if start > through:
            return False
        through = max(through, end)
    return through == total


def _read_complete(args: dict, content: str, path: Path, ranges: dict) -> bool:
    """Merge fresh reads by version, then by exact line span and byte range."""
    if not content.strip() or re.search(r"(?i)<truncated \d+ (?:characters|bytes|chars)>|\[output truncated\]", content):
        return False
    header = next((line.strip() for line in content[:1024].splitlines() if line.strip()
                   and not re.match(r"^(?:Created|Completed) At:", line)), "")
    chunk = re.match(r"Partial read \(lines (\d+)-(\d+) of (\d+)\)\. Showing bytes "
                     r"(\d+)-(\d+) of (\d+) in this line range(?:\.|,)", header, re.I)
    line_range = re.fullmatch(r"Showing lines (\d+)-(\d+) of (\d+)", header, re.I)
    if not chunk and not line_range:
        if re.search(r"(?i)partial read|truncated at the|^showing (?:lines|bytes)", header):
            return False
        # Retain compatibility only for legacy unsliced reads with no truncation signal.
        return not any(k in args for k in ("StartLine","EndLine","ByteOffset","start_line","end_line","limit","offset"))
    start, end, total = map(int,(chunk or line_range).groups()[:3])
    if not (0 < start <= end <= total):
        return False
    stamp = (path.stat().st_mtime_ns, total)
    if path not in ranges or ranges[path][0] != stamp:
        ranges[path] = stamp, set(), {}
    _, spans, pieces = ranges[path]
    if chunk:
        low, high, length = map(int,chunk.groups()[3:])
        if not 0 <= low < high <= length:
            return False
        if "ByteOffset" in args and str(args["ByteOffset"]).strip('"') != str(low):
            return False
        partial = pieces.setdefault((start,end,length),set())
        partial.add((low,high))
        if not _covers(partial,length):
            return False
    spans.add((start-1,end))
    return _covers(spans,total)


def inspect_receipts(binding: dict, workdir: Path, task: dict) -> dict:
    """Match completed host tool results to the corresponding planner call, never GPT's own log."""
    files = {relative_file(workdir, n): n for n in task["outputs"]}
    read, authored, ranges = {}, {}, {}
    check = task.get("check", "")
    modified = {p: p.stat().st_mtime for p in files if p.is_file()}
    newest_change = max(modified.values(), default=0)
    verified = waiting_for = None
    for step, call, created in _receipt_steps(binding, task["inspect_after"]):
        index = step["step_index"]
        success = step.get("status") == "DONE" and not step.get("error")
        content = step.get("content") or ""
        if not isinstance(content, str):
            content = ""
        if waiting_for and step.get("type") == "SYSTEM_MESSAGE":
            marker = f'Task id "{waiting_for}" finished with result:'
            if marker in content.partition("Command output:")[0]:
                if success and _zero_exit(content.partition(marker)[2]):
                    verified = index
                waiting_for = None
            continue
        if not call:
            continue
        name, args = call.get("name"), call.get("args") or {}
        if not isinstance(args, dict):
            continue
        if name == "run_command" and check and _check_matches(args, check, binding, workdir):
            verified = waiting_for = None
            if not _fresh(created, newest_change):
                continue
            if success and _zero_exit(content):
                verified = index
            elif step.get("status") == "RUNNING" and not step.get("error"):
                candidate = f"{binding['conversation']}/task-{index}"
                if re.search(r"\btask id: " + re.escape(candidate) + r"(?=\s|$|[.,])", content):
                    waiting_for = candidate
        if name not in ("read_file", "write_file", "edit_file") or not success:
            continue
        try:
            path = Path(decode_arg(args.get("Path") or args.get("TargetFile")))
            path = (_origin(args, binding) / path).resolve()
        except (ValueError, OSError, RuntimeError):
            continue
        target = files.get(path)
        if not target:
            continue
        if name == "read_file":
            if path in modified and _fresh(created, modified[path]) and _read_complete(args, content, path, ranges):
                read[target] = index
        else:
            authored[target] = index
            read.pop(target, None)
            ranges.pop(path, None)
            verified = waiting_for = None
    # Whole-second clocks cannot disambiguate a subsequent rewrite within
    # the same second. Never reuse receipts for a known different snapshot.
    prior = task.get("receipts") or {}
    snapshot = task.get("snapshot") or {}
    if prior and snapshot:
        current = file_digests(workdir, list(snapshot), allow_missing=True)
        for name, checksum in snapshot.items():
            if current[name] != checksum:
                if read.get(name) == prior.get("reads", {}).get(name):
                    read.pop(name, None)
                if authored.get(name) == prior.get("edits", {}).get(name):
                    authored.pop(name, None)
                if verified == prior.get("check_step"):
                    verified = None
    return {"reads": read, "edits": authored, "check_step": verified}
