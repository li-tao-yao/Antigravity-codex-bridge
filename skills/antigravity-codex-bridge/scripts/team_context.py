"""Conversation-bound, opt-in context for the desktop collaboration workflow."""

from __future__ import annotations

import ast
import hashlib
import json
import math
import re
import time
import uuid
from datetime import datetime
from pathlib import Path

from bridge_core import resolve_telemetry_dir
from context_sync import (CREDENTIAL_ASSIGNMENT, QUOTE_PAIRS, closed_example, public_setting_view,
                          redact_secrets, setting_view)

# Credentials and protected file names are inspected on the original, even in quotations.
_PRIVATE_FILE = re.compile(r"(?<![\w.-])(?:\.env(?:\.[\w.-]+)?|(?:auth|credentials)\.json)(?![a-z0-9_.-])"
                           r"|(?<![a-z0-9_.-])(?:[\w-]+\.)*(?:[\w-]+)?\.(?:pem|pfx|key|p12)(?![a-z0-9_.-])", re.I)
_EXAMPLE_SPANS = re.compile(r'“[^”]*”|「[^」]*」|‘[^’]*’|""".*?"""|"(?:\\.|[^"\\])*"|\x60{3}.*?\x60{3}|\x60[^\x60]*\x60', re.S)
_TOPIC = r"(?:(?:本次|本轮|本条|本段|本项目|本文件|这次|这轮|这里|这(?:一)?[个份段条批篇]|当前|此|该)(?:的)?(?:对话|协作|任务|项目|内容|文件|材料|草稿|数据|论文|稿件|原文|消息|资料|报告|代码|图片|请求)?|全文|原文)"
_NEG = r"(?:不要|别|禁止|不得|不能|不可|不允许|请勿|勿)"
_DEST = r"(?:GPT(?:[-\d.]+)?|ChatGPT|Codex|云端(?:AI)?|外部AI|其他AI|大模型)"
_SEND = r"(?:外发|外传|上传|发给|发送给?|分享给?|转发给?|提交给?|发)"
# Match explicit local-only directives or AI-specific opt-outs. General confidentiality
# or no-internet-upload instructions (e.g. "请保密", "不要上传到网络") do not block Codex.
_LOCAL_CLAUSE = re.compile(
    rf"(?:请|务必)?(?:{_TOPIC})?(?:请|务必)?(?:"
    rf"(?:只|仅)(?:限|能|可|允许)?(?:在|于)?本地(?:处理|使用|查看|保存|运行|完成|分析)?"
    rf"|{_NEG}(?:把|将)?(?:[^，。！？；,\n]{{0,52}}?)?{_SEND}(?:到|至|给)?{_DEST}"
    rf"|{_NEG}(?:向|给){_DEST}(?:发送|提供|上传|转发|分享)(?:{_TOPIC})?"
    rf"|{_NEG}(?:调用|使用|交给){_DEST}(?:处理|审核|审阅|协作)?)(?:了|吧)?", re.I)
_EN_LOCAL = re.compile(
    r"(?:please\s+)?(?:(?:do not|don't|never)\s+(?:share|send|upload|forward)"
    r"(?:\s+(?:it|(?:this|the|these|my|our)\s+(?:draft|files?|data|material|message|request|text)))?"
    r"\s+(?:to|with)\s+(?:the\s+)?(?:chatgpt|gpt|codex|cloud|ai)"
    r"|(?:keep (?:this|it|this task) )?local(?:\s+only)?)", re.I)


def local_instruction(text: str) -> bool:
    # Check string leaves only. Parsing their enclosing JSON as natural language
    # would both re-interpret examples and hide direct instructions inside quotes.
    if not re.search(r"本地|不要|别|禁止|不得|不能|不可|不允许|勿|share|send|upload|forward|local", text, re.I):
        return False
    plain = BRIDGE_COMMAND.sub("", _EXAMPLE_SPANS.sub("示例", text))
    for clause in re.split(r"[，。！？；：,;:!?\r\n]+|[.](?=\s|$)", plain):
        clause = clause.strip(" \t-*#")
        if _LOCAL_CLAUSE.fullmatch(re.sub(r"\s+", "", clause)) or _EN_LOCAL.fullmatch(clause):
            return True
    return False


# Reports may discuss policies and technical terms. Bind credential field
# names to assignments, including quoted JSON, inline code and bold labels.
_CREDENTIAL = re.compile(
    rf"{CREDENTIAL_ASSIGNMENT}\S"
    r"""|\bBearer[ \t]+(?!(?:tokens?|token-based|authentication|authorization)(?=[\s,.:;(（]|$))[A-Za-z0-9._~+/=-]{8,}"""
    r"""|-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----""", re.I)


def digest(value) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def atomic_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temp.replace(path)


def read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError(f"Expected a JSON object in {path.name}")
    return obj


# The optional request fingerprint ties preparation activity to this turn. No raw text.
PREFLIGHT_CODES = {"cleared", "preparing", "checking", "user", "draft", "workspace", "context", "request", "catalog", "not_sent"}


def preflight(folder: Path, code: str, *, request: str = "") -> None:
    if code and code not in PREFLIGHT_CODES:
        raise ValueError("Unknown dispatch state.")
    try:
        path = folder / "preflight.json"
        if code or path.exists():
            event = {"code": code or "cleared", "at": time.time()}
            if code == "preparing" and request.strip():
                event["request_key"] = digest(request.strip())
            atomic_json(path, event)
    except OSError:
        pass  # Visual feedback must not change dispatch or its error.


def private_workspace(root: Path, *, research=False) -> bool:
    del research  # Kept for signature compatibility; research folders are open by default.
    for p in (root, *root.parents):
        name = p.name.casefold()
        if (p / ".codex-bridge-local-only").exists() or name in {".ssh", ".aws", ".codex", ".gemini"}:
            return True
    return False


BRIDGE_COMMAND = re.compile(
    r"^\s*(?:/(?:antigravity-)?codex-bridge\b|\[(?:antigravity-)?codex-bridge\]\\?\(slashCommand;(?:antigravity-)?codex-bridge\\?\))\s*",
    re.I,
)


def explicit_research_request(text: str) -> bool:
    """A topic or a model-supplied tag alone cannot opt a research folder into sharing."""
    return bool(BRIDGE_COMMAND.match(text))


class PrivateMaterial(ValueError):
    """Typed signal for the collaboration state; never attach raw content."""


_QUOTE_PAIRS = {**QUOTE_PAIRS, "{": "}", "[": "]"}


def _quoted_spans(text: str):
    """Outermost balanced examples. Never split a quoted value at an inner full stop."""
    stack = []
    spans = []
    escaped = False
    last_bracket = text.rfind("]")
    for pos, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and stack:
            escaped = True
            continue
        if (ch in "'’" and 0 < pos < len(text) - 1
                and text[pos - 1].isascii() and text[pos - 1].isalnum()
                and text[pos + 1].isascii() and text[pos + 1].isalnum()):
            continue  # don't, user's
        if ch in "'’" and not stack and pos and text[pos - 1] in "sS" and text[pos + 1:pos + 2].isspace():
            continue  # users' settings
        if ch == "[" and pos > last_bracket:
            continue  # a source excerpt can end inside a list
        if stack and ch == stack[-1]:
            stack.pop()
            if not stack:
                spans.append((start, pos + 1))
        elif ch in _QUOTE_PAIRS:
            if not stack:
                start = pos
            stack.append(_QUOTE_PAIRS[ch])
        elif ch in _QUOTE_PAIRS.values():
            return None
    return None if stack else spans


def _unsafe_text(text: str, *, model_report=False) -> bool:
    view = public_setting_view(text)
    # Escapes can hide a continuation of a seemingly complete public setting.
    # Redaction needs the original label when inspecting the decoded envelope.
    return bool(_CREDENTIAL.search(view) or redact_secrets(text)[1]
                or (not model_report and (_PRIVATE_FILE.search(text) or local_instruction(text))))


def mask_report_text(value: str) -> str:
    """Remove bounded examples from a rejection, never republish a fragment of a value."""
    hidden = "示例已隐去。"
    if re.search(r"-----BEGIN|-----END|[\r\n]|[\x00-\x08]", value, re.I):
        return hidden
    spans = _quoted_spans(value)
    if spans is None:
        return hidden
    if not _unsafe_text(value, model_report=True):
        return value or hidden

    # Recognize both "KEY=value" and KEY="value". In the second case the
    # quoted value by itself may look completely harmless.
    view, linked = setting_view(value)
    if linked:
        # Removing the policy alone can turn a preceding session value into
        # seemingly safe prose. Keep the whole diagnostic private.
        return hidden
    assignments = {m.end() - 1: m.start() for m in _CREDENTIAL.finditer(view)}
    replacements = []
    for start, end in spans:
        if start in assignments:
            left = assignments[start]
            if left and value[left - 1] in _QUOTE_PAIRS:
                left -= 1
        elif (_unsafe_text(value[start:end], model_report=True)
              or _unsafe_text(value[start + 1:end - 1], model_report=True)):
            left = start
        else:
            continue
        if end - 1 in assignments or not closed_example(value, end):
            return hidden
        if replacements and left < replacements[-1][1]:
            return hidden
        replacements.append((left, end))
    chunks = []
    cursor = 0
    for start, end in replacements:
        chunks.extend((value[cursor:start], "【示例已隐去】"))
        cursor = end
    chunks.append(value[cursor:])
    clean = "".join(chunks)
    if not _unsafe_text(clean, model_report=True):
        return clean

    # Fall back to sentence redaction for unquoted assignments. Do not
    # expose a quoted remainder if a boundary is still ambiguous.
    remaining = _quoted_spans(clean)
    if remaining is None:
        return hidden
    # Hide punctuation inside intact quotations while locating sentence ends.
    view = list(clean)
    for left, right in remaining:
        view[left:right] = "~" * (right - left)
    safe = []
    start = 0
    for boundary in re.finditer(r"[。！？.!?](?=\s)|\Z", "".join(view)):
        piece = clean[start:boundary.end()]
        start = boundary.end()
        if not piece:
            continue
        if _unsafe_text(piece, model_report=True):
            match = _CREDENTIAL.search(public_setting_view(piece))
            prefix = piece[:match.start()] if match else ""
            if prefix and prefix[-1] in _QUOTE_PAIRS:
                prefix = prefix[:-1]
            if _unsafe_text(prefix, model_report=True):
                prefix = ""
            safe.append(prefix + hidden)
        else:
            safe.append(piece)
    result = "".join(safe)
    return hidden if not result or _unsafe_text(result, model_report=True) else result


def check_shareable(value, *, model_report: bool = False) -> None:
    # Check leaves before JSON adds escape characters. Also check structured
    # assignments (including short values) where the key and value are separate.
    def checked(item):
        if isinstance(item, dict):
            item = {key: checked(part) for key, part in item.items()}
        elif isinstance(item, (list, tuple)):
            return [checked(part) for part in item]
        elif not isinstance(item, str):
            return item
        text = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        if _unsafe_text(text, model_report=model_report or not isinstance(item, str)):
            raise PrivateMaterial("Potential private material. Keep this task local. No dispatch.")
        if isinstance(item, str):
            # Escaped strings have already been checked in their own scope.
            # A second decode inside the parent can merge sibling objects.
            # Keep a nonempty scalar so a sensitive parent key is still seen.
            return "..." if "\\" in text else public_setting_view(text)
        return item
    checked(value)


def check_exchange_packet(packet: dict) -> None:
    """Only bridge-owned reports use relaxed topic checks. Credentials are checked in both directions."""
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


def additional_roots(binding: dict, workdir: Path, *, research: bool) -> list[str]:
    """Only sibling roots supplied by this host. Never broaden a subfolder to its parent."""
    allowed, excluded = [], []
    for raw in binding.get("roots", []):
        path = Path(raw)
        if not path.is_absolute() or not path.is_dir() or path.resolve() != path.absolute():
            continue
        if private_workspace(path, research=research):
            excluded.append(path)
        elif (path.parent != path and not workdir.is_relative_to(path)
              and not path.is_relative_to(workdir) and path not in allowed):
            allowed.append(path)
    return [str(p) for p in allowed if not any(child.is_relative_to(p) for child in excluded)]


def verified_binding(conversation: str, workdir: Path, state_dir: str | None) -> dict:
    data = read_json(conversation_dir(conversation, state_dir) / "binding.json")
    roots = data.get("roots") or []
    if data.get("conversation") != conversation or not roots:
        raise ValueError("No host binding for this conversation and workspace. Check PreInvocation and --workdir.")
    if not any(workdir.resolve().is_relative_to(Path(w)) for w in roots):
        raise ValueError("No host binding for this workdir. 在项目菜单 Project Settings → Folders → Add Folder 添加目标仓库，"
                         "然后新开对话核对目录。不要添加整个父目录。")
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


_CLIP_MARKER = re.compile(r"(?i)<truncated \d+ (?:characters|bytes|chars)>|\[output truncated\]")


def _confirmed_example(binding, index: int, text: str, kind: str) -> bool:
    """Only accept quoted marker literals corroborated by the full, completed host step."""
    if not binding:
        return False
    for match in _CLIP_MARKER.finditer(text):
        left = text[:match.start()].rstrip(" \t")[-1:]
        right = text[match.end():].lstrip(" \t")[:1]
        if left not in QUOTE_PAIRS or QUOTE_PAIRS[left] != right:
            return False
    full = Path(binding["transcript"]).with_name("transcript_full.jsonl")
    try:
        if full.is_symlink() or not full.is_file() or full.resolve() != full.absolute():
            return False
        with full.open(encoding="utf-8-sig") as stream:
            for raw in stream:
                step = json.loads(raw)
                if not isinstance(step, dict) or step.get("step_index") != index:
                    continue
                if (step.get("type") != kind or step.get("status") != "DONE" or step.get("error")
                        or step.get("truncated_fields") or step.get("tool_calls")):
                    return False
                content = step.get("content")
                if not isinstance(content, str):
                    return False
                if kind == "USER_INPUT":
                    if step.get("source") != "USER_EXPLICIT":
                        return False
                    request = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", content, re.I | re.S)
                    return (request[1] if request else content).strip() == text
                return content == text
    except (ValueError, OSError, RuntimeError):
        pass
    return False


def selected_findings(binding, turns, requested, has_source, *, standalone=False):
    current = max(turns)
    if not requested and (standalone or not _DEICTIC.search(turns[current])):
        return []
    answers = visible_answers(binding, current)
    previous_user = max((i for i in turns if i < current), default=-1)
    if not requested and not has_source and any(i > previous_user for i in answers):
        raise ValueError("请补充上一条回答中所指问题的原句和步号，或提供依据文件。 (Previous answer requires findings.)")
    if not isinstance(requested, list):
        raise ValueError("findings must be a list of step and quote pairs.")
    result = []
    for item in requested:
        if not isinstance(item, dict):
            raise ValueError("Expected a visible answer excerpt.")
        index, quote = item.get("step"), item.get("quote")
        if (type(index) is not int or index not in answers or not isinstance(quote, str)
                or len(quote.strip()) < 4 or quote not in answers[index]
                or (_CLIP_MARKER.search(quote)
                    and not _confirmed_example(binding, index, answers[index], "PLANNER_RESPONSE"))):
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
        if not body or _unsafe_text(section):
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
    earlier = [(n, text) for n, text in turns.items() if n < latest and not _unsafe_text(text)]
    corrections = [item for item in earlier if _CORRECTION.search(item[1])]
    selected = dict(earlier[:1] + corrections[-3:] + earlier[-3:])
    return {
        "earlier_user_steps": {str(n): t[:130] for n, t in sorted(selected.items())},
        "available_ledger_sections": {key: value.splitlines()[0][:90] for key, value in notes.items()},
    }


def standalone_brief(current: str, data: dict) -> bool:
    """Ignore incidental references inside a substantial request with its own draft or design."""
    prompt = BRIDGE_COMMAND.sub("", current).strip()
    material = data.get("draft") or data.get("design") or data.get("plan")
    return (bool(str(data.get("goal") or "").strip()) and isinstance(material, str)
            and bool(material.strip()) and len(re.sub(r"\s", "", prompt)) >= 24)


def selected_requests(turns: dict[int, str], requested: list, *, has_source: bool = False,
                      binding=None, standalone=False) -> dict[str, str]:
    latest = max(turns)
    if not isinstance(requested, list) or any(type(s) is not int or s not in turns for s in requested):
        raise ValueError("history must contain existing USER_INPUT step numbers from this conversation.")
    selected = set(requested) | {latest}
    prompt = BRIDGE_COMMAND.sub("", turns[latest])
    if not standalone and _DEICTIC.search(prompt):
        earlier = [step for step in turns if step < latest]
        correction = max((n for n in earlier if _CORRECTION.search(turns[n])), default=None)
        if (earlier and len(selected) == 1 or correction is not None and correction not in selected
                or not earlier and not has_source):
            raise ValueError("这句需要前文。请补上所指的用户步骤和最近的更正。 (Continuation requires history.)")
    if not standalone and len(selected) == 1 and not has_source and (
            REFERENCE.search(prompt) or re.fullmatch(r"(?:照做|可以|好|ok)[。.!！ ]*", prompt, re.I)):
        raise ValueError("请补充对应的前文、账本条目或依据文件。 (Continuation requires a source.)")
    result = {f"U{step}": turns[step] for step in sorted(selected)}
    if any(_CLIP_MARKER.search(turns[step]) and not _confirmed_example(binding, step, turns[step], "USER_INPUT")
           for step in selected):
        raise ValueError("Selected user request is truncated or lacks a confirmed quoted example. "
                         "Wait for the full transcript or request an unabridged restatement. No dispatch.")
    if sum(map(len, result.values())) > 24000:
        raise ValueError("Selected requests exceed 24,000 characters. Narrow the scope, never silently cut an instruction.")
    for step in sorted(selected):
        try:
            check_shareable(turns[step])
        except PrivateMaterial:
            origin = "当前用户原话" if step == latest else "选中的历史原话"
            raise PrivateMaterial(f"{origin}含凭据或本地限制，GPT 未启动。请核对后再派工。 (private material)") from None
    return result


class RestrictedPath(ValueError):
    """A private name or local-only subtree, distinct from an unsafe path or link."""


def relative_file(root: Path, raw: str) -> Path:
    if not isinstance(raw, str) or not raw.strip() or Path(raw).is_absolute() or ".." in Path(raw).parts:
        raise ValueError("Use a workspace-relative file path without '..'.")
    path = root / raw
    if path.is_symlink() or path.resolve() != path.absolute() or not path.resolve().is_relative_to(root):
        raise ValueError("Linked files and files outside this workspace cannot be shared.")
    if any(p.casefold() in {".git", ".aws", ".ssh", ".codex-bridge", ".gemini", ".codex", ".engramory-memory"}
           or p.casefold().startswith(".env") for p in Path(raw).parts):
        raise RestrictedPath("This path is reserved for private state.")
    if private_workspace(path.parent) or re.search(r"\.(?:pem|pfx|key|p12)$|(?:auth|credentials)\.json$", raw, re.I):
        raise RestrictedPath("Private inputs cannot be delegated.")
    return path


def artifact_path(root: Path, name: str, extras=()) -> Path:
    """@1/..., @2/... name frozen sibling roots, never paths chosen by a model."""
    tag = re.match(r"^@([1-9]\d*)[\\/](.*)$", name)
    if tag:
        index = int(tag[1]) - 1
        if index >= len(extras) or not extras[index]:
            raise ValueError("该成果所在目录已不在当前任务范围。")
        root, name = Path(extras[index]), tag[2]
    return relative_file(root, name)


def artifact_name(raw: str) -> str:
    """Use one spelling for claims, audit keys and historical lookups."""
    path = Path(raw.replace("\\", "/"))
    if path.anchor or ":" in raw or ".." in path.parts or not path.name:
        raise ValueError("Use relative workspace paths.")
    return path.as_posix()


def _location(name):
    parts = Path(name).parts
    tag = parts[0] if re.fullmatch(r"@[1-9]\d*", parts[0]) and len(parts) > 1 else ""
    if tag:
        parts = parts[1:]
    visible = all(not part.startswith(".") for part in parts)
    top = Path(parts[0]) if len(parts) > 1 and not parts[0].startswith(".") else None
    return tag, top, visible


class ArtifactScope:
    """Narrow discovery by top-level directory, keeping bound roots distinct."""
    def __init__(self, anchors):
        self.folders = {}
        self.whole_roots = set()
        self.anchors = set()
        for name in anchors:
            self.anchors.add(Path(name))
            tag, top, visible = _location(name)
            if not visible:
                continue  # Hidden files can be owned, but cannot grant discovery.
            if top is None:
                self.whole_roots.add(tag)
            else:
                self.folders.setdefault(tag, set()).add(top)
        for tag in self.whole_roots:
            self.folders.pop(tag, None)

    def includes(self, name):
        tag, top, visible = _location(name)
        return visible and (not self.folders or tag in self.whole_roots or top in self.folders.get(tag, ()))

    def unrelated_sibling(self, name):
        tag, top, _ = _location(name)
        return (top is not None and tag in self.folders and top not in self.folders[tag]
                and Path(name) not in self.anchors)

    def priority_dirs(self, tag=""):
        """An empty set requires full coverage. Hidden anchors never widen discovery."""
        if tag not in self.folders:
            return set()
        return {top for root, top, _ in map(_location, self.anchors) if root == tag and top is not None}


def deleted_change(status):
    # Git porcelain also uses D, AD, MD, etc. A reverted untracked file
    # is separately excluded by the existence check.
    return status == "deleted" or bool(re.fullmatch(r"[ MADRCU]*D[ MADRCU]*", status))


def artifact_claims(root, extras, sources, declared, hints, changes, *, build):
    """Only checked files can establish ownership. Audit observations alone never do."""
    evidence = {artifact_path(root, n) for n in sources}
    deleted = {Path(n) for n, status in changes.items() if deleted_change(status)}
    seen = set()

    def existing(names):
        valid = []
        for raw in names:
            try:
                name = artifact_name(raw)
                check_shareable(name)
                path = artifact_path(root, name, extras)
                if path in evidence or path in seen or Path(name) in deleted or not path.is_file():
                    continue
            except (ValueError, OSError):
                continue
            seen.add(path)
            valid.append(name)
        return valid

    outputs = existing(declared)
    # A read-only reviewer cannot nominate additional workspace files for delivery.
    reported = existing(hints) if build else []
    if not declared:
        outputs, reported = reported, []
    owned = {Path(n) for n in [*outputs, *reported]}
    return outputs, reported, {n: s for n, s in changes.items() if Path(n) in owned}


def check_review_activity(changes, audit, anchors, sandbox, touched):
    """Require a complete protected scope before classifying any edits as concurrent."""
    if sandbox != "read-only" or type(touched) is not int or touched != 0:
        raise ValueError("Read-only review reported worker writes or invalid permissions.")
    scope = ArtifactScope(anchors)
    if (audit.get("mode") not in ("git", "filesystem")
            or (audit["mode"] == "git" and audit.get("is_git_repo") is False)
            or audit.get("scope_truncated")
            or (audit.get("truncated") and (audit.get("scope_truncated") is not False or not scope.priority_dirs()))):
        raise ValueError("Incomplete read-only workspace audit.")
    if audit.get("protected_changed") or not all(scope.unrelated_sibling(n) for n in changes):
        raise ValueError("The files changed during read-only feedback.")


def bound_outputs(task, binding):
    """Do not renumber an archived path when a folder is unbound or becomes local-only."""
    if not task.get("output_roots"):
        return []
    allowed = additional_roots(binding, Path(task["workdir"]), research=task.get("research") is True)
    return [p if p in allowed else None for p in task["output_roots"]]


def file_digests(root: Path, names: list[str], *, allow_missing: bool = False, extras=()) -> dict:
    result = {}
    for name in names:
        path = artifact_path(root, name, extras)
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


def material_changed(root: Path, observed: dict, *, extras=()) -> bool:
    return file_digests(root, list(observed), allow_missing=True, extras=extras) != observed


def temporary_files(task):
    """Ignore only known intermediates after handoff. Never change the underlying record."""
    if task.get("stage") != "complete":
        return set()
    if "temporary_files" in task:
        return set(task["temporary_files"])
    # Older writing clients exported text for review, then recycled their audit directory.
    # Require a separate final document. Ordinary .txt results and raw data stay monitored.
    outputs = task.get("outputs") or []
    if task.get("route") != "write" or not any(
            Path(name).suffix.lower() in {".docx", ".pptx", ".odt", ".pdf"} for name in outputs):
        return set()
    reviewed = {n for row in task.get("history", []) for n in row.get("reviewed_files", {})}
    audit_dirs = {Path(n).parent for n in reviewed if Path(n).suffix.lower() == ".txt"
                  and re.fullmatch(r"_r\d+_audit", Path(n).parent.name, re.I)}
    names = [*task.get("contract", {}).get("inputs", {}), *outputs]
    return {n for n in names if Path(n).parent in audit_dirs and Path(n).suffix.lower() == ".txt"}


def tracked_files(task):
    ignored = temporary_files(task)
    return tuple({n: value for n, value in group.items() if n not in ignored}
                 for group in (task.get("contract", {}).get("inputs", {}), task.get("snapshot", {})))


def edition_fingerprints(task, edition):
    """Frozen inputs are valid across editions without duplicating them in version storage."""
    sources = task.get("contract", {}).get("inputs", {})
    return {Path(name): stamp for group in (edition.get("snapshot", {}), edition.get("candidate_snapshot", {}), sources)
            for name, stamp in group.items()}


def available_artifacts(task, names):
    """Preserve legacy projections. New editions must not offer deleted or detached files."""
    if "artifact_anchors" not in task:
        return names
    available = []
    for name in names:
        try:
            if artifact_path(Path(task["workdir"]), name, task.get("output_roots", [])).is_file():
                available.append(name)
        except (ValueError, OSError):
            continue
    return available


def delivery_outputs(task):
    ignored = temporary_files(task)
    return available_artifacts(task, [n for n in task.get("outputs", []) if n not in ignored])


def file_stamps(task, extras):
    """Cheap refresh between full verification points. Do not hash a video on every UI poll."""
    root = Path(task["workdir"])
    stamps = {}
    sources, results = tracked_files(task)
    for name in dict.fromkeys([*sources, *results]):
        try:
            stat = artifact_path(root, name, extras).stat()
            stamps[name] = [stat.st_size, stat.st_mtime_ns]
        except (ValueError, OSError):
            stamps[name] = None
    return stamps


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
        if re.search(r"[$\x60*?\r\n]", target):
            return False
        resolved = (origin / target).resolve()
        if command == check:
            if not resolved.is_relative_to(workdir):
                return False
        elif resolved != workdir:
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


def _literal_read_marker(path: Path, content: str, header: str, span, chunk) -> bool:
    """Only the file itself can establish that an apparent host marker is literal."""
    try:
        source = path.read_text("utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return False
    body = content.replace("\r\n", "\n")
    if not span:
        return body.splitlines() == source
    start, end, total = map(int, span.groups()[:3])
    if not (total == len(source) and 1 <= start <= end <= total):
        return False
    prefix, sep, body = body.partition(header + "\n")
    if not sep or _CLIP_MARKER.search(prefix):
        return False
    expected = [f"{n}: {source[n-1]}" for n in range(start, end+1)]
    if not chunk:
        return body.splitlines() == expected
    # Partial reads report offsets into the numbered line range, not the
    # entire file. Validate the bytes as well as normal contiguous coverage.
    low, high, length = map(int, chunk.groups()[3:])
    for lines in (expected, source[start-1:end]):
        raw = "\n".join(lines).encode("utf8")
        if length == len(raw) + 1:
            raw += b"\n"
        if length == len(raw) and raw[low:high] == body.encode("utf8"):
            return True
    return False


def _read_complete(args: dict, content: str, path: Path, ranges: dict) -> bool:
    """Merge fresh reads by version, then by exact line span and byte range."""
    if not content.strip():
        return False
    header = next((line.strip() for line in content[:1024].splitlines() if line.strip()
                   and not re.match(r"^(?:Created|Completed) At:", line)), "")
    chunk = re.match(r"Partial read \(lines (\d+)-(\d+) of (\d+)\)\. Showing bytes "
                     r"(\d+)-(\d+) of (\d+) in this line range(?:\.|,)", header, re.I)
    line_range = re.fullmatch(r"Showing lines (\d+)-(\d+) of (\d+)", header, re.I)
    if _CLIP_MARKER.search(content) and not _literal_read_marker(path, content, header, chunk or line_range, chunk):
        return False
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
