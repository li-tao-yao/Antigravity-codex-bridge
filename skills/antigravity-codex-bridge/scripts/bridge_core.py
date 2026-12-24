#!/usr/bin/env python3
"""Core runtime helpers for Antigravity Codex Bridge (zero third-party dependencies).

Provides:
- Cross-platform Codex binary discovery (CLI + Windows Store / macOS Desktop)
- Subscription-first subprocess environment guard (strips OPENAI_API_KEY / CODEX_API_KEY by default)
- Local Codex model catalog & config.toml default reader
- Short-lived official `account/rateLimits/read` subscription quota query
- Objective workspace file-change audit (Git SHA-1 + diff_stat, and non-Git filesystem snapshot)
- Live execution & history telemetry store (shared between CLI runs and optional MCP Apps UI)
"""

from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from collections import deque
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterator

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

USER_CONFIG_FILENAME = ".codex-bridge.json"
FLAGSHIP_POLICIES = {"latest-flagship", "latest-astra"}
WORKER_EFFORTS = ("high", "xhigh", "max", "ultra", "persistent")
_MAX_HASH_BYTES = 2 * 1024 * 1024
_MAX_NON_GIT_SCAN_FILES = 2500
_IGNORED_SCAN_DIRS = {".git", ".codex-bridge", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache"}
_WINDOWS_APPX_RE = re.compile(r"(C:\\Program Files\\WindowsApps\\OpenAI\.Codex_[^\\\"\'\s]+)", re.IGNORECASE)
_VERSION_RE = re.compile(r"OpenAI\.Codex_(\d+(?:\.\d+)*)", re.IGNORECASE)


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def get_codex_home() -> Path:
    env_home = os.environ.get("CODEX_HOME")
    if env_home and env_home.strip():
        return Path(env_home).expanduser().resolve()
    return (Path.home() / ".codex").resolve()


def build_codex_env(*, allow_api_key: bool = False, base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build subprocess env for Codex; strip API keys by default to prevent accidental API billing."""
    src = dict(os.environ if base_env is None else base_env)
    if not allow_api_key:
        for key in list(src.keys()):
            if key.upper() in {"OPENAI_API_KEY", "CODEX_API_KEY"}:
                src.pop(key, None)
    src.setdefault("PYTHONUTF8", "1")
    return src


def _parse_appx_version(path_str: str) -> tuple[int, ...]:
    m = _VERSION_RE.search(path_str)
    if not m:
        return (0,)
    try:
        return tuple(int(p) for p in m.group(1).split("."))
    except ValueError:
        return (0,)


def _extract_windowsapps_root(config_path: Path) -> str | None:
    if not config_path.is_file():
        return None
    try:
        raw = config_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    m = _WINDOWS_APPX_RE.search(raw)
    return os.path.normpath(m.group(1)) if m else None


def _registered_windows_codex() -> str | None:
    """Last resort when WindowsApps cannot be listed and config.toml has no usable path."""
    import ctypes

    # Do not search PATH or trust a caller-supplied shell, script, module or package name.
    command = (
        r"[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
        r"Import-Module ($PSHOME + '\Modules\Appx\Appx.psd1') -ErrorAction Stop; "
        r"Appx\Get-AppxPackage -Name OpenAI.Codex -ErrorAction Stop | "
        r"Where-Object { $_.SignatureKind -eq 'Store' -and !$_.IsDevelopmentMode } | "
        r"Select-Object Name,PublisherId,PackageFullName,InstallLocation | ConvertTo-Json -Compress"
    )
    try:
        directory = ctypes.create_unicode_buffer(32768)
        if not 0 < ctypes.windll.kernel32.GetSystemDirectoryW(directory, len(directory)) < len(directory):
            return None
        shell = Path(directory.value) / "WindowsPowerShell/v1.0/powershell.exe"
        env = build_codex_env()
        env["PSModulePath"] = str(shell.parent / "Modules")
        proc = subprocess.run(
            [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=True, cwd=shell.parent,
            env=env, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        package = json.loads(proc.stdout)
        if not isinstance(package, dict) or package.get("Name") != "OpenAI.Codex" or (
            package.get("PublisherId") != "2p2nqsd0c76g0"
        ):
            return None
        full = package.get("PackageFullName")
        root = package.get("InstallLocation")
        if not isinstance(full, str) or not re.fullmatch(
            r"OpenAI\.Codex_[0-9]{1,5}(?:\.[0-9]{1,5}){3}_(?:x64|arm64|x86|neutral)__2p2nqsd0c76g0", full
        ):
            return None
        if not isinstance(root, str) or not re.fullmatch(
            r"[A-Z]:\\(?:Program Files\\)?WindowsApps\\" + re.escape(full), root, re.IGNORECASE | re.ASCII
        ):
            return None
        binary = Path(root) / "app/resources/codex.exe"
        if binary.is_file() and binary.resolve(strict=True) == binary:
            return str(binary)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError):
        pass
    return None


def find_codex_binary(explicit: str | None = None, *, codex_home: Path | None = None) -> str:
    """Locate official OpenAI Codex CLI across Windows, macOS, and Linux (CLI + Desktop bundles)."""
    if explicit:
        p = Path(explicit).expanduser()
        if p.is_file():
            return str(p)
        raise FileNotFoundError(f"Specified codex binary not found: {explicit}")

    env_bin = (os.environ.get("CODEX_BRIDGE_CODEX_BIN") or os.environ.get("CODEX_BIN") or "").strip()
    if env_bin:
        p = Path(env_bin).expanduser()
        if p.is_file():
            return str(p)

    # Prefer PATH first so standalone CLI (`codex-cli`) wins over older bundled binaries when installed
    found = shutil.which("codex")
    if found and os.path.isfile(found):
        return os.path.normpath(found)

    home = Path.home()
    c_home = codex_home or get_codex_home()
    candidates: list[str] = []

    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            candidates.append(str(Path(local_app_data) / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe"))
        user_profile = os.environ.get("USERPROFILE")
        if user_profile:
            candidates.append(str(Path(user_profile) / ".local" / "bin" / "codex.exe"))

        cfg_root = _extract_windowsapps_root(c_home / "config.toml")
        if cfg_root:
            candidates.append(str(Path(cfg_root) / "app" / "resources" / "codex.exe"))

        glob_hits = glob.glob(r"C:\Program Files\WindowsApps\OpenAI.Codex_*\app\resources\codex.exe")
        candidates.extend(sorted(glob_hits, key=_parse_appx_version, reverse=True))
        runtime_hits = glob.glob(r"C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime*\**\codex.exe", recursive=True)
        candidates.extend(sorted(runtime_hits, reverse=True))
        candidates.append(str(c_home / ".sandbox-bin" / "codex.exe"))
    elif sys.platform == "darwin":
        candidates.extend(
            [
                "/opt/homebrew/bin/codex",
                "/usr/local/bin/codex",
                "/Applications/Codex.app/Contents/Resources/codex",
                str(home / ".local" / "bin" / "codex"),
                str(home / ".npm-global" / "bin" / "codex"),
            ]
        )
    else:
        candidates.extend(
            [
                str(home / ".local" / "bin" / "codex"),
                "/usr/local/bin/codex",
                str(home / ".npm-global" / "bin" / "codex"),
            ]
        )

    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return os.path.normpath(candidate)

    if os.name == "nt":
        registered = _registered_windows_codex()
        if registered:
            return registered

    raise FileNotFoundError(
        "Could not locate `codex` CLI in PATH or standard installation locations. "
        "Install OpenAI Codex CLI or pass --codex-bin / CODEX_BRIDGE_CODEX_BIN."
    )


def _read_config_toml_defaults(config_path: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"default_model": None, "default_reasoning_effort": None, "service_tier": None}
    if not config_path.is_file():
        return out
    try:
        raw = config_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out

    if tomllib is not None:
        try:
            parsed = tomllib.loads(raw)
            if isinstance(parsed, dict):
                out["default_model"] = parsed.get("model")
                out["default_reasoning_effort"] = parsed.get("model_reasoning_effort")
                out["service_tier"] = parsed.get("service_tier")
                return out
        except Exception:
            pass

    for key, out_key in (
        ("model", "default_model"),
        ("model_reasoning_effort", "default_reasoning_effort"),
        ("service_tier", "service_tier"),
    ):
        m = re.search(rf'^\s*{key}\s*=\s*"([^"]+)"', raw, flags=re.MULTILINE)
        if m:
            out[out_key] = m.group(1)
    return out


def _visible_models(raw_models):
    models: list[dict[str, Any]] = []
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        slug = item.get("slug")
        if not isinstance(slug, str) or not slug:
            continue
        visibility = item.get("visibility", "list")
        if visibility not in ("list", None, ""):
            continue
        efforts = [
            lvl.get("effort") if isinstance(lvl, dict) else lvl
            for lvl in (item.get("supported_reasoning_levels") or [])
            if (isinstance(lvl, dict) and lvl.get("effort")) or isinstance(lvl, str)
        ]
        models.append(
            {
                "slug": slug,
                "display_name": item.get("display_name") or slug,
                "description": item.get("description") or "",
                "is_flagship": item.get("is_flagship") is True,
                "default_reasoning_level": item.get("default_reasoning_level"),
                "supported_reasoning_levels": efforts,
                "priority": item.get("priority", 999),
            }
        )
    models.sort(key=lambda m: (m.get("priority", 999), m["slug"]))
    return models


class CatalogUnavailable(ValueError):
    """No verified default worker in the available local account catalog."""


def _usable_worker(models):
    try:
        cat = {"models": models}
        worker = latest_flagship(cat)
        return worker if worker_efforts(cat, worker) else None
    except CatalogUnavailable:
        return None


# Short-lived bridge between "list models" and dispatch. No credentials, user
# prompts, or persisted model overrides. A fallback never refreshes its own TTL.
_RECENT_CATALOGS = {}
_CATALOG_LOCK = threading.Lock()


def read_codex_models_catalog(
    codex_home: Path | None = None,
    *,
    codex_bin: str | None = None,
    allow_cli_fallback: bool = True,
    refresh: bool = False,
) -> dict[str, Any]:
    """Read the account catalog, optionally refreshing it through the installed CLI."""
    base = codex_home or get_codex_home()
    defaults = _read_config_toml_defaults(base / "config.toml")

    raw_models: list[dict[str, Any]] = []
    cache_path = base / "models_cache.json"
    source = "none"
    if cache_path.is_file():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("models"), list):
                raw_models = data["models"]
                source = str(cache_path)
        except (OSError, ValueError):
            pass

    stale = False
    if raw_models:
        try:
            stale = time.time() - cache_path.stat().st_mtime > 3600
        except OSError:
            stale = True
    recent = raw_models if not stale else []
    if (refresh or stale or not _usable_worker(_visible_models(raw_models))) and allow_cli_fallback:
        try:
            exe = find_codex_binary(codex_bin, codex_home=base)
            proc = subprocess.run(
                [exe, "debug", "models"],
                stdin=subprocess.DEVNULL,
                env=build_codex_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout)
                if isinstance(data, dict) and isinstance(data.get("models"), list) and data["models"]:
                    raw_models = data["models"]
                    source = "codex debug models"
                    stale = False
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    models = _visible_models(raw_models)
    recovered = False
    if refresh and source == "codex debug models" and not _usable_worker(models) and recent:
        # A temporary partial CLI response must not replace a usable, fresh local catalog.
        fallback = _visible_models(recent)
        if _usable_worker(fallback):
            models, source, recovered = fallback, str(cache_path), True
    elif refresh and source != "codex debug models" and recent and _usable_worker(models):
        recovered = True

    if allow_cli_fallback:
        key = (str(base.resolve()), codex_bin)
        now = time.monotonic()
        with _CATALOG_LOCK:
            for old in list(_RECENT_CATALOGS):
                if now >= _RECENT_CATALOGS[old][0]:
                    del _RECENT_CATALOGS[old]
            if not stale and _usable_worker(models) and not recovered:
                # Respect the original file's expiry even if the reader polls repeatedly.
                ttl = 300.0
                if source == str(cache_path):
                    try:
                        ttl = min(ttl, 3600.0 - (time.time() - cache_path.stat().st_mtime))
                    except OSError:
                        ttl = 0.0
                if ttl > 0:
                    _RECENT_CATALOGS[key] = (now + ttl, deepcopy(models))
            elif (stale or not models or not _usable_worker(models)) and key in _RECENT_CATALOGS:
                models = deepcopy(_RECENT_CATALOGS[key][1])
                source, recovered, stale = "recent verified catalog", True, False

    return {
        "codex_home": str(base),
        "source": source,
        "stale": stale or (refresh and source != "codex debug models" and not recovered),
        "used_recent_catalog": recovered,
        "configured_default_model": defaults["default_model"],
        "configured_default_effort": defaults["default_reasoning_effort"],
        "service_tier": defaults["service_tier"],
        "models": models,
    }


def latest_flagship(catalog: dict[str, Any]) -> str:
    """Numeric release order, not account sort order, cost, or the default chat model."""
    versions = {}
    for item in catalog["models"]:
        slug = item["slug"]
        match = re.fullmatch(r"gpt-(\d+)(?:\.(\d+))?(?:-([a-z]+))?", slug)
        if not match or match[3] in {"preview", "test", "beta", "mini", "nano", "luna", "sol", "terra"}:
            continue
        description = item.get("description", "").lower()
        if re.search(r"\b(previous|deprecated|legacy|retired|preview)\b", description):
            continue
        explicitly_flagship = item.get("is_flagship") or re.search(
            r"\b(?:our (?:latest |new )?flagship|our most capable|flagship model)\b", description)
        if match[3] == "astra" or explicitly_flagship:
            versions[(int(match[1]), int(match[2] or 0), int(bool(explicitly_flagship)))] = slug
    if not versions or max(versions)[:2] < (6, 3):
        raise CatalogUnavailable("当前目录未列出可确认的 GPT 旗舰，未启动 GPT。请读取 codex_bridge_models 核对可用模型。")
    return versions[max(versions)]


def select_model(catalog: dict[str, Any], name: str, effort: str | None) -> str:
    slug = latest_flagship(catalog) if name in FLAGSHIP_POLICIES else name
    model = next((m for m in catalog["models"] if m["slug"] == slug), None)
    if not model:
        raise ValueError(f"Model {slug!r} is unavailable. Select a visible model from models --refresh.")
    if effort and effort not in model["supported_reasoning_levels"]:
        raise ValueError(f"Unsupported effort for {slug}. Available: {model['supported_reasoning_levels']}")
    return slug


def worker_efforts(catalog: dict[str, Any], slug: str | None) -> list[str]:
    model = next((m for m in catalog["models"] if m["slug"] == slug), {})
    supported = model.get("supported_reasoning_levels") or []
    return [effort for effort in WORKER_EFFORTS if effort in supported]


def flagship_worker(catalog: dict[str, Any], effort: str | None) -> tuple[str, str]:
    """Apply the user's technical execution minimum without raising the price of reviews."""
    worker = latest_flagship(catalog)
    allowed = worker_efforts(catalog, worker)
    if not allowed:
        raise ValueError(f"{worker} has no confirmed worker effort at or above high. Do not downgrade.")
    if effort in (None, "low", "medium"):
        effort = allowed[0]
    if effort not in allowed:
        raise ValueError(f"Unsupported effort for {worker}. Choose a worker level from {allowed}.")
    return worker, effort


def format_window_label(window_minutes: int) -> str:
    if window_minutes <= 0:
        return "Usage window"
    if window_minutes % (60 * 24) == 0:
        days = window_minutes // (60 * 24)
        return "Weekly (7d)" if days == 7 else f"{days}d window"
    if window_minutes % 60 == 0:
        hours = window_minutes // 60
        return f"{hours}h window"
    return f"{window_minutes}m window"


def _format_quota_window(win: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(win, dict):
        return None
    used = max(0, min(100, int(win.get("usedPercent") or 0)))
    mins = int(win.get("windowDurationMins") or 0)
    resets_at = win.get("resetsAt")
    resets_iso = None
    if isinstance(resets_at, (int, float)) and resets_at > 0:
        try:
            resets_iso = dt.datetime.fromtimestamp(resets_at).astimezone().isoformat(timespec="seconds")
        except (OSError, OverflowError, ValueError):
            resets_iso = None
    return {
        "label": format_window_label(mins),
        "used_percent": used,
        "remaining_percent": 100 - used,
        "window_minutes": mins,
        "resets_at": resets_at,
        "resets_at_local": resets_iso,
    }


def query_codex_quota(
    *,
    codex_bin: str | None = None,
    allow_api_key: bool = False,
    timeout_sec: float = 15.0,
) -> dict[str, Any]:
    """Fetch official ChatGPT subscription rate limits via short-lived `codex app-server --stdio`."""
    if allow_api_key:
        return {
            "ok": True,
            "available": False,
            "mode": "api_key",
            "reason": "API key billing mode does not use ChatGPT subscription rate-limit windows.",
            "plan_type": None,
            "ordinary_usage_allowed": None,
            "windows": [],
            "primary": None,
            "secondary": None,
            "reset_credits_available": 0,
            "fetched_at": int(time.time()),
        }

    try:
        exe = find_codex_binary(codex_bin)
    except FileNotFoundError as exc:
        return {
            "ok": False,
            "available": False,
            "mode": "unavailable",
            "reason": str(exc),
            "plan_type": None,
            "windows": [],
            "primary": None,
            "secondary": None,
            "reset_credits_available": 0,
            "fetched_at": int(time.time()),
        }

    env = build_codex_env(allow_api_key=False)
    proc = subprocess.Popen(
        [exe, "app-server", "--stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )

    result_box: dict[str, Any] = {}
    err_box: list[str] = []

    def _worker() -> None:
        try:
            assert proc.stdin is not None and proc.stdout is not None

            def send(obj: dict[str, Any]) -> None:
                proc.stdin.write(json.dumps(obj, ensure_ascii=True) + "\n")
                proc.stdin.flush()

            def recv(target_id: int) -> dict[str, Any]:
                for line in proc.stdout:
                    s = line.strip()
                    if not s:
                        continue
                    try:
                        msg = json.loads(s)
                    except ValueError:
                        continue
                    if isinstance(msg, dict) and msg.get("id") == target_id:
                        return msg
                raise RuntimeError("Codex app-server closed stdout before responding.")

            send(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "clientInfo": {"name": "codex-bridge", "version": "6.0.1"},
                        "capabilities": {"experimentalApi": True},
                    },
                }
            )
            init_resp = recv(1)
            if "error" in init_resp:
                raise RuntimeError(str(init_resp["error"]))

            send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
            send({"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read", "params": {}})
            rl_resp = recv(2)
            if "error" in rl_resp:
                raise RuntimeError(str(rl_resp["error"]))
            result_box["data"] = rl_resp.get("result") or {}
        except Exception as exc:
            err_box.append(str(exc))

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    thread.join(timeout=timeout_sec)
    timed_out = thread.is_alive()

    try:
        proc.terminate()
        proc.wait(timeout=3)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass

    if timed_out:
        return {
            "ok": False,
            "available": False,
            "mode": "timeout",
            "reason": f"Timed out reading Codex rate limits after {timeout_sec}s.",
            "plan_type": None,
            "windows": [],
            "primary": None,
            "secondary": None,
            "reset_credits_available": 0,
            "fetched_at": int(time.time()),
        }

    if err_box or "data" not in result_box:
        return {
            "ok": False,
            "available": False,
            "mode": "unavailable",
            "reason": err_box[0] if err_box else "No response from account/rateLimits/read.",
            "plan_type": None,
            "windows": [],
            "primary": None,
            "secondary": None,
            "reset_credits_available": 0,
            "fetched_at": int(time.time()),
        }

    raw = result_box["data"]
    rl = raw.get("rateLimits") or {}
    primary = _format_quota_window(rl.get("primary"))
    secondary = _format_quota_window(rl.get("secondary"))
    windows = [w for w in (primary, secondary) if w is not None]
    reset_credits = raw.get("rateLimitResetCredits") or {}

    return {
        "ok": True,
        "available": bool(windows),
        "mode": "chatgpt_official",
        "plan_type": rl.get("planType"),
        "ordinary_usage_allowed": bool(raw.get("ordinaryUsageAllowed", True)),
        "spend_control_reached": bool(rl.get("spendControlReached", False)),
        "windows": windows,
        "primary": primary,
        "secondary": secondary,
        "reset_credits_available": int(reset_credits.get("availableCount") or 0),
        "fetched_at": int(time.time()),
        "fetched_at_local": now_iso(),
    }


# ---------------------------------------------------------------------------
# Workspace File-Change Audit (Git SHA-1 + diff_stat, and Non-Git Snapshot)
# ---------------------------------------------------------------------------

def _run_git(cwd: Path, args: list[str], timeout_sec: float = 10.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            # Never share the MCP reader's blocking pipe with Git for Windows.
            # Otherwise discovery can stall until the next JSON-RPC request.
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _file_fingerprint(path: Path) -> tuple[int, int, str | None] | None:
    try:
        info = path.lstat()
    except OSError:
        return None
    if stat.S_ISDIR(info.st_mode):
        return None
    digest = None
    if stat.S_ISREG(info.st_mode) and info.st_size <= _MAX_HASH_BYTES:
        try:
            with path.open("rb") as fh:
                blob = fh.read(_MAX_HASH_BYTES + 1)
            if len(blob) <= _MAX_HASH_BYTES:
                digest = hashlib.sha1(blob, usedforsecurity=False).hexdigest()
        except OSError:
            pass
    return info.st_mtime_ns, info.st_size, digest


def _git_root(cwd: Path) -> Path | None:
    # A regular checkout, submodule or linked worktree has a .git marker.
    # Avoid launching a Git helper for plain folders. Preserve Git discovery
    # for explicit layouts and when filesystem permissions are ambiguous.
    if not any(key in os.environ for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")):
        directory = cwd.resolve()
        for parent in (directory, *directory.parents):
            try:
                (parent / ".git").lstat()
            except FileNotFoundError:
                continue
            except OSError:
                pass
            break
        else:
            return None
    proc = _run_git(cwd, ["rev-parse", "--show-toplevel"])
    if proc and proc.returncode == 0 and proc.stdout.strip():
        return Path(proc.stdout.strip())
    return None


def _review_fingerprint(cwd: Path, path: Path, priority_dirs, info: os.stat_result):
    """Hash dirty task files as before, without opening private or sibling files."""
    from team_context import relative_file

    metadata = _metadata(info)
    if not stat.S_ISREG(info.st_mode) or _is_link(info) or not path.is_relative_to(cwd):
        return metadata
    local = path.relative_to(cwd)
    if len(local.parts) > 1 and not _protected_top(local.parts[0], priority_dirs):
        return metadata
    try:
        checked = relative_file(cwd, local.as_posix())
    except ValueError:
        return metadata
    return metadata, _file_fingerprint(checked)


def _snapshot_git(cwd: Path, *, priority_dirs=None) -> dict[str, Any] | None:
    root = _git_root(cwd)
    if root is None:
        return None
    review = priority_dirs is not None
    # A move out of the protected tree must keep its source-side deletion.
    args = ["status", "--porcelain", "-uall", "-z"]
    if review:
        priority_dirs = frozenset(map(Path, priority_dirs))
        args = ["--no-optional-locks", *args, "--no-renames"]
    proc = _run_git(root, args)
    if proc is None or proc.returncode != 0:
        if review:
            raise ValueError("Cannot audit the Git workspace.")
        return None
    status_map = {}
    links = set()
    entries = iter(proc.stdout.split("\0"))
    for line in entries:
        if len(line) < 4:
            continue
        code = line[:2]
        rel = line[3:]
        if "R" in code or "C" in code:
            next(entries, None)
        path = root / rel
        if review:
            try:
                info = path.lstat()
            except FileNotFoundError:
                info = None
            if info and _is_link(info):
                links.add(rel)
            status_map[rel] = (code, _review_fingerprint(cwd, path, priority_dirs, info) if info else None)
        else:
            status_map[rel] = (code, _file_fingerprint(path))
    result = {"mode": "git", "root": str(root), "entries": status_map}
    if review:
        # Porcelain omits ignored files and may collapse nested repositories.
        # Check the protected working tree independently of Git's index.
        protected = _snapshot_filesystem(cwd, priority_dirs=priority_dirs, protected_only=True)
        result.update(priority_dirs=priority_dirs, links=links, protected=protected["entries"],
                      scope_truncated=protected["scope_truncated"])
    return result


def _is_link(info: os.stat_result) -> bool:
    return (stat.S_ISLNK(info.st_mode)
            or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _metadata(info: os.stat_result):
    return info.st_mtime_ns, info.st_size, info.st_ctime_ns, info.st_ino, info.st_mode


def _protected_top(name, priority_dirs) -> bool:
    return (not priority_dirs or name.startswith(".") or Path(name) in priority_dirs
            or re.fullmatch(r"@[1-9]\d*", name) is not None)


def _snapshot_filesystem(cwd: Path, *, priority_dirs=None, protected_only=False) -> dict[str, Any]:
    """For reviews, exhaust the protected tree before spending any budget on siblings."""
    review = priority_dirs is not None
    if review:
        priority_dirs = frozenset(map(Path, priority_dirs))
    entries = {}
    links = set()
    truncated = False
    scope_truncated = False
    pending = [(cwd, True)]
    while pending:
        folder, protected = pending.pop()
        children = []
        try:
            if folder != cwd and _is_link(folder.lstat()):
                # Directory replaced after its parent was enumerated.
                scope_truncated = truncated = True
                break
            if not protected and (folder / ".codex-bridge-local-only").exists():
                # Do not enumerate a private sibling. In particular, an old
                # private tree must not become a list of additions on unmarking.
                truncated = True
                continue
            with os.scandir(folder) as items:
                for item in items:
                    try:
                        info = item.stat(follow_symlinks=False)
                    except OSError:
                        truncated = True
                        scope_truncated |= protected
                        continue
                    if stat.S_ISDIR(info.st_mode) and not _is_link(info):
                        # Skip only known infrastructure directories, never
                        # arbitrary dotted names, Git-ignored files or links.
                        if os.path.normcase(item.name) in _IGNORED_SCAN_DIRS:
                            continue
                        required = protected if folder != cwd else _protected_top(item.name, priority_dirs)
                        if required or not protected_only:
                            children.append((Path(item.path), required))
                        continue
                    # The supplemental Git walk has the same file budget.
                    # protected_only limits traversal, not the scan cost.
                    if len(entries) >= _MAX_NON_GIT_SCAN_FILES:
                        truncated = True
                        scope_truncated |= protected
                        break
                    rel = Path(item.path).relative_to(cwd).as_posix()
                    entries[rel] = _metadata(info)
                    if _is_link(info):
                        links.add(rel)
        except OSError:
            truncated = True
            scope_truncated |= protected
        if truncated and len(entries) >= _MAX_NON_GIT_SCAN_FILES:
            break
        if folder == cwd and review:
            children.sort(key=lambda child: not child[1])
        pending.extend(reversed(children))
    result = {"mode": "filesystem", "root": str(cwd), "entries": entries, "truncated": truncated}
    if review:
        result.update(priority_dirs=priority_dirs, scope_truncated=scope_truncated, links=links)
    return result


def _excluded_anchors(cwd: Path, names):
    """Pin only explicitly selected files inside directories omitted by the walk."""
    from team_context import file_digests

    digests = file_digests(cwd, list(names), allow_missing=True)
    return {name: (_metadata((cwd / name).lstat()), digest) if digest else None
            for name, digest in digests.items()}


def snapshot_workspace(cwd: Path, *, priority_dirs=None, review_anchors=()) -> dict[str, Any]:
    """Capture workspace fingerprint before Codex runs (Git-aware, with non-Git fallback)."""
    snapshot = _snapshot_git(cwd, priority_dirs=priority_dirs)
    if snapshot is None:
        snapshot = _snapshot_filesystem(cwd, priority_dirs=priority_dirs)
    if priority_dirs is not None:
        excluded = [n for n in review_anchors
                    if any(os.path.normcase(part) in _IGNORED_SCAN_DIRS for part in Path(n).parts[:-1])]
        if excluded:
            snapshot["excluded_anchors"] = _excluded_anchors(cwd, excluded)
    return snapshot


def diff_workspace_snapshot(cwd: Path, before: dict[str, Any] | None) -> dict[str, Any]:
    """Compute objective changed files and (if Git) `git diff --stat` after Codex finishes."""
    if not before:
        return {"mode": "none", "is_git_repo": False, "changed_files": [], "diff_stat": ""}

    priority_dirs = before.get("priority_dirs")
    pinned = before.get("excluded_anchors")
    try:
        pinned_changed = bool(pinned and _excluded_anchors(cwd, pinned) != pinned)
    except (OSError, ValueError):
        # An explicit input that became inaccessible or linked cannot be cleared.
        pinned_changed = True
    if before.get("mode") == "git":
        after = _snapshot_git(cwd, priority_dirs=priority_dirs)
        if after is None or Path(after["root"]) != Path(before["root"]):
            return {"mode": "none", "is_git_repo": False, "truncated": True, "changed_files": [], "diff_stat": ""}
        b_map = before["entries"]
        a_map = after["entries"]
        changed: list[dict[str, str]] = []
        for path, a_val in sorted(a_map.items()):
            if b_map.get(path) != a_val:
                code = a_val[0].strip() or a_val[0]
                changed.append({"path": path, "status": code})
        for path in sorted(b_map):
            if path not in a_map:
                changed.append({"path": path, "status": "reverted_or_committed"})

        if priority_dirs is not None:
            linked = before["links"] | after["links"]
            for entry in changed:
                if entry["path"] in linked:
                    entry["linked"] = True
            return {"mode": "git", "root": after["root"], "is_git_repo": True,
                    "changed_files": changed, "diff_stat": "",
                    "scope_truncated": before["scope_truncated"] or after["scope_truncated"],
                    "protected_changed": pinned_changed or before["protected"] != after["protected"]}

        tracked_paths = [c["path"] for c in changed if c["status"] != "??"]
        diff_stat = ""
        if tracked_paths:
            root = Path(after["root"])
            dp = _run_git(root, ["--literal-pathspecs", "diff", "--stat", "--", *tracked_paths])
            if dp and dp.returncode == 0:
                diff_stat = dp.stdout.strip()
        return {"mode": "git", "root": after["root"], "is_git_repo": True, "changed_files": changed, "diff_stat": diff_stat}

    # Non-Git filesystem diff
    after_fs = _snapshot_filesystem(cwd, priority_dirs=priority_dirs)
    b_entries: dict[str, tuple[int, int]] = before.get("entries") or {}
    a_entries: dict[str, tuple[int, int]] = after_fs.get("entries") or {}
    changed_fs: list[dict[str, str]] = []
    for path, meta in sorted(a_entries.items()):
        if path not in b_entries:
            changed_fs.append({"path": path, "status": "added"})
        elif b_entries[path] != meta:
            changed_fs.append({"path": path, "status": "modified"})
    for path in sorted(b_entries):
        if path not in a_entries:
            changed_fs.append({"path": path, "status": "deleted"})
    result = {
        "mode": "filesystem",
        "is_git_repo": False,
        "truncated": bool(before.get("truncated") or after_fs.get("truncated")),
        "changed_files": changed_fs,
        "diff_stat": "",
    }
    if priority_dirs is not None:
        result["scope_truncated"] = before["scope_truncated"] or after_fs["scope_truncated"]
        if pinned_changed:
            result["protected_changed"] = True
        linked = before["links"] | after_fs["links"]
        for entry in changed_fs:
            if entry["path"] in linked:
                entry["linked"] = True
    return result


# ---------------------------------------------------------------------------
# Live Telemetry Store (Shared Between CLI Runs & MCP Apps Monitor)
# ---------------------------------------------------------------------------

def resolve_telemetry_dir(state_dir: str | None = None) -> Path:
    if state_dir and str(state_dir).strip():
        return Path(state_dir).expanduser().resolve()
    env_dir = os.environ.get("CODEX_BRIDGE_STATE_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    cfg_path = Path.home() / USER_CONFIG_FILENAME
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(cfg, dict) and isinstance(cfg.get("state_dir"), str) and cfg["state_dir"].strip():
                return Path(cfg["state_dir"]).expanduser().resolve()
        except (OSError, ValueError):
            pass
    return (Path.home() / ".codex-bridge-state").resolve()


@contextmanager
def _file_lock(lock_path: Path, timeout_sec: float = 10.0) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0.0, float(timeout_sec))
    acquired = False
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            finally:
                os.close(fd)
            acquired = True
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - lock_path.stat().st_mtime > 30.0:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out after {timeout_sec}s waiting for lock: {lock_path}")
            time.sleep(0.03)
    try:
        yield
    finally:
        if acquired:
            # Windows may briefly hold a just-closed file during another process's open.
            for delay in (0.01, 0.03, 0.08, None):
                try:
                    lock_path.unlink(missing_ok=True)
                    break
                except PermissionError:
                    if delay is None:
                        raise
                    time.sleep(delay)


class BridgeTelemetryStore:
    """File-backed live status + JSONL call history store (safe across concurrent CLI processes)."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = (base_dir or resolve_telemetry_dir()).resolve()
        self.active_file = self.base_dir / "active_calls.json"
        self.history_file = self.base_dir / "telemetry.jsonl"
        self.lock_file = self.base_dir / "telemetry.lock"
        self._history_cache: tuple[tuple, list, dict] | None = None

    def _read_active_unlocked(self) -> dict[str, Any]:
        if not self.active_file.is_file():
            return {}
        try:
            data = json.loads(self.active_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_active_unlocked(self, data: dict[str, Any]) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.active_file.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        tmp.replace(self.active_file)

    def _prune_stale_active_unlocked(self, active: dict[str, Any], stale_sec: float = 3600.0) -> dict[str, Any]:
        now = time.time()
        cleaned: dict[str, Any] = {}
        for cid, entry in active.items():
            if not isinstance(entry, dict):
                continue
            updated = float(entry.get("updated_at_ts") or entry.get("started_at_ts") or 0)
            if updated > 0 and (now - updated) > stale_sec:
                continue
            cleaned[cid] = entry
        return cleaned

    def start_call(
        self,
        *,
        call_id: str,
        mode: str,
        alias: str,
        workdir: str,
        model: str | None,
        effort: str | None,
        sandbox: str,
        ephemeral: bool,
        prompt_preview: str,
        prompt_summary: str | None = None,
        phase: str | None = None,
        revision_round: int | None = None,
        workflow: dict[str, Any] | None = None,
    ) -> None:
        now = time.time()
        workdir_name = Path(workdir).name if workdir else ""
        summary_text = (prompt_summary or prompt_preview or "").strip()[:240]
        entry = {
            "call_id": call_id,
            "pid": os.getpid(),
            "mode": mode,
            "phase": phase or mode,
            "workflow": workflow,
            "revision_round": revision_round,
            "alias": alias,
            "workdir": workdir,
            "workdir_name": workdir_name,
            "model": model or "(codex config default)",
            "effort": effort or "(codex config default)",
            "sandbox": sandbox,
            "ephemeral": ephemeral,
            "status": "running",
            "activity": "starting",
            "started_at": now_iso(),
            "started_at_ts": now,
            "updated_at_ts": now,
            "session_id": None,
            "current_step": "Starting Codex...",
            "latest_thought": None,
            "current_command": None,
            "last_command": None,
            "changed_files": [],
            "metrics": {
                "reasoning_steps": 0,
                "commands_run": 0,
                "commands_failed": 0,
                "files_touched": 0,
                "tool_calls": 0,
                "web_searches": 0,
                "images_generated": 0,
            },
            "usage": None,
            "steps": [{"ts": now_iso(), "kind": "start", "label": "Dispatched to local Codex"}],
            "prompt_preview": prompt_preview[:240],
            "prompt_summary": summary_text,
        }
        with _file_lock(self.lock_file, timeout_sec=0.4):
            active = self._prune_stale_active_unlocked(self._read_active_unlocked())
            active[call_id] = entry
            self._write_active_unlocked(active)

    def update_call(
        self,
        call_id: str,
        *,
        session_id: str | None = None,
        step_kind: str | None = None,
        step_label: str | None = None,
        activity: str | None = None,
        latest_thought: str | None = None,
        current_command: str | None = None,
        clear_current_command: bool = False,
        last_command: dict[str, Any] | None = None,
        touched_files: list[dict[str, str]] | None = None,
        inc_metrics: dict[str, int] | None = None,
        usage: dict[str, Any] | None = None,
    ) -> None:
        with _file_lock(self.lock_file, timeout_sec=0.15):
            active = self._read_active_unlocked()
            entry = active.get(call_id)
            if not isinstance(entry, dict):
                return
            entry["updated_at_ts"] = time.time()
            if session_id:
                entry["session_id"] = session_id
            if activity:
                entry["activity"] = activity
            if latest_thought:
                entry["latest_thought"] = latest_thought[:220]
            if current_command is not None:
                entry["current_command"] = current_command[:180]
            elif clear_current_command:
                entry["current_command"] = None
            if last_command is not None:
                entry["last_command"] = last_command
            if isinstance(usage, dict):
                entry["usage"] = usage

            metrics = entry.setdefault(
                "metrics",
                {
                    "reasoning_steps": 0,
                    "commands_run": 0,
                    "commands_failed": 0,
                    "files_touched": 0,
                    "tool_calls": 0,
                    "web_searches": 0,
                    "images_generated": 0,
                },
            )
            if inc_metrics:
                for k, delta in inc_metrics.items():
                    metrics[k] = int(metrics.get(k) or 0) + int(delta)

            if touched_files:
                existing_files: list[dict[str, str]] = list(entry.get("changed_files") or [])
                by_path = {f.get("path"): f for f in existing_files if isinstance(f, dict) and f.get("path")}
                for item in touched_files:
                    p = item.get("path")
                    if not p:
                        continue
                    by_path[p] = {"path": p, "status": item.get("status") or "modified"}
                merged = list(by_path.values())[-50:]
                entry["changed_files"] = merged
                metrics["files_touched"] = len(by_path)

            if step_label:
                entry["current_step"] = step_label[:180]
                steps = entry.setdefault("steps", [])
                if not steps or steps[-1].get("label") != step_label[:180]:
                    steps.append({"ts": now_iso(), "kind": step_kind or "step", "label": step_label[:180]})
                    if len(steps) > 60:
                        del steps[:-60]
            self._write_active_unlocked(active)

    def finish_call(
        self,
        call_id: str,
        *,
        ok: bool,
        status: str,
        session_id: str | None,
        duration_sec: float,
        usage: dict[str, Any] | None,
        changed_files: list[dict[str, str]],
        conclusion: str | None,
        error: str | None,
        run_dir: str,
        verification: dict[str, Any] | None = None,
        key_metrics: list[dict[str, Any]] | None = None,
        review_summary: dict[str, Any] | None = None,
        timeout_reason: str | None = None,
        context_sync: dict[str, Any] | None = None,
        handoff_path: str | None = None,
        board_path: str | None = None,
        snapshot_sec: float | None = None,
    ) -> None:
        with _file_lock(self.lock_file, timeout_sec=0.6):
            active = self._read_active_unlocked()
            entry = active.pop(call_id, None) or {"call_id": call_id}
            self._write_active_unlocked(active)

            final_files = changed_files[:50] if changed_files else list(entry.get("changed_files") or [])[:50]
            metrics = dict(entry.get("metrics") or {})
            if final_files:
                metrics["files_touched"] = max(int(metrics.get("files_touched") or 0), len(final_files))

            finished = time.time()
            total = finished - entry.get("started_at_ts", finished)
            record = {
                "call_id": call_id,
                "mode": entry.get("mode"),
                "phase": entry.get("phase") or entry.get("mode"),
                "workflow": entry.get("workflow"),
                "revision_round": entry.get("revision_round"),
                "alias": entry.get("alias"),
                "workdir": entry.get("workdir"),
                "workdir_name": entry.get("workdir_name") or (Path(entry["workdir"]).name if entry.get("workdir") else ""),
                "model": entry.get("model"),
                "effort": entry.get("effort"),
                "sandbox": entry.get("sandbox"),
                "ephemeral": entry.get("ephemeral"),
                "session_id": session_id or entry.get("session_id"),
                "ok": ok,
                "status": status,
                "started_at": entry.get("started_at"),
                "finished_at": now_iso(),
                "finished_at_ts": finished,
                "total_sec": round(max(duration_sec, total), 2),
                "snapshot_sec": snapshot_sec,
                "duration_sec": duration_sec,
                "usage": usage or entry.get("usage"),
                "changed_files": final_files,
                "metrics": metrics,
                "prompt_summary": entry.get("prompt_summary") or entry.get("prompt_preview") or "",
                "latest_thought": entry.get("latest_thought"),
                "last_command": entry.get("last_command"),
                "verification": verification,
                "key_metrics": (key_metrics or [])[:6],
                "review_summary": review_summary,
                "timeout_reason": timeout_reason,
                "context_sync": context_sync,
                "handoff_path": handoff_path,
                "board_path": board_path,
                "steps": (entry.get("steps") or [])[-30:],
                "conclusion": (conclusion or "")[:500],
                "error": (error or "")[:500] if error else None,
                "run_dir": run_dir,
            }
            self.base_dir.mkdir(parents=True, exist_ok=True)
            self._history_cache = None
            with self.history_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")

    @staticmethod
    def _round_usage(record, previous):
        """Codex reports session totals on team resume. Never change the raw log."""
        usage = record.get("usage")
        workflow = record.get("workflow")
        if not isinstance(usage, dict) or not isinstance(workflow, dict) or workflow.get("budget_version") != 5:
            return record
        key = (workflow.get("owner_key"), workflow.get("id"), record.get("session_id"))
        number = workflow.get("round")
        if not all(isinstance(v, str) and v for v in key) or type(number) is not int or not 1 <= number <= 3:
            return record
        # Only compare adjacent, successful exchanges of the same bound task.
        fields = ("input_tokens", "cached_input_tokens", "output_tokens")
        if not record.get("ok") or not all(type(usage.get(k)) is int and usage[k] >= 0 for k in fields):
            return record
        prior = previous.pop(key, None)
        if number < 3 and number != workflow.get("limit"):
            # History is streamed. Bound the number of unfinished sessions retained.
            if len(previous) >= 256:
                previous.pop(next(iter(previous)))
            previous[key] = (number, usage)
        if record.get("mode") != "resume" or not prior or prior[0] != number - 1:
            return record
        before = prior[1]
        delta = dict(usage)
        for k in (*fields, "cache_write_input_tokens", "reasoning_output_tokens", "total_tokens"):
            if k in usage and k in before:
                if type(usage[k]) is not int or type(before[k]) is not int or usage[k] < before[k]:
                    return record
                delta[k] = usage[k] - before[k]
        if delta["cached_input_tokens"] > delta["input_tokens"]:
            return record
        return {**record, "usage": delta}

    @staticmethod
    def _summarize(history, limit: int) -> tuple[list, dict]:
        recent = deque(maxlen=limit)
        previous = {}
        total_calls = succeeded = 0
        total_input = 0
        total_cached = 0
        total_output = 0
        total_commands = 0
        total_files_changed = 0
        context_synced_calls = 0
        by_model: dict[str, int] = {}
        for r in history:
            r = BridgeTelemetryStore._round_usage(r, previous)
            recent.appendleft(r)
            total_calls += 1
            succeeded += int(bool(r.get("ok")))
            m = str(r.get("model") or "unknown")
            by_model[m] = by_model.get(m, 0) + 1
            cs = r.get("context_sync")
            if isinstance(cs, dict) and (cs.get("included") or cs.get("delta_skipped")):
                context_synced_calls += 1
            u = r.get("usage")
            if isinstance(u, dict):
                total_input += int(u.get("input_tokens") or 0)
                total_cached += int(u.get("cached_input_tokens") or 0)
                total_output += int(u.get("output_tokens") or 0)
            mt = r.get("metrics")
            if isinstance(mt, dict):
                total_commands += int(mt.get("commands_run") or 0)
            cf = r.get("changed_files")
            if isinstance(cf, list):
                total_files_changed += len(cf)

        return list(recent), {
            "total_calls": total_calls,
            "succeeded": succeeded,
            "failed": total_calls - succeeded,
            "total_input_tokens": total_input,
            "total_cached_input_tokens": total_cached,
            "total_output_tokens": total_output,
            "total_commands": total_commands,
            "total_files_changed": total_files_changed,
            "context_synced_calls": context_synced_calls,
            "by_model": by_model,
        }

    def _history_rows(self):
        with self.history_file.open("r", encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    yield record

    def _history_unlocked(self, limit: int) -> tuple[list, dict]:
        # Keep a bounded tail plus all-time counters. Active state, privacy
        # markers and review decisions must be checked on every request.
        capacity = 50
        try:
            stat = self.history_file.stat()
            key = (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
            cached = self._history_cache
            if cached and cached[0] == key and limit <= capacity:
                return deepcopy((cached[1][:limit], cached[2]))
            rows, summary = self._summarize(self._history_rows(), max(capacity, limit))
        except OSError:
            self._history_cache = None
            return self._summarize((), 1)
        # annotate_calls mutates nested records. Never expose cached rows.
        self._history_cache = (key, *deepcopy((rows[:capacity], summary)))
        return rows[:limit], summary

    def read_snapshot(self, limit: int = 50, *, active_only: bool = False) -> dict[str, Any]:
        # A status poll has already spent its wait budget. Do not queue behind
        # a longer dashboard read or walk the full JSONL history to report one step.
        missed = False
        try:
            with _file_lock(self.lock_file, timeout_sec=0.1 if active_only else 0.5):
                active_map = self._prune_stale_active_unlocked(self._read_active_unlocked())
                if active_only:
                    recent, summary = self._summarize((), 1)
                else:
                    recent, summary = self._history_unlocked(max(1, limit))
        except OSError:
            # active_calls.json is replaced atomically. Leave the append-only history
            # alone on a contended read. The team record remains authoritative.
            missed = True
            active_map = self._prune_stale_active_unlocked(self._read_active_unlocked())
            if not active_only and self._history_cache is not None:
                recent, summary = deepcopy(self._history_cache[1:])
                recent = recent[:max(1, limit)]
            else:
                recent, summary = self._summarize((), 1)

        now = time.time()
        active_list = []
        for entry in sorted(active_map.values(), key=lambda x: float(x.get("started_at_ts") or 0), reverse=True):
            item = dict(entry)
            item["elapsed_sec"] = round(max(0.0, now - float(item.get("started_at_ts") or now)), 1)
            active_list.append(item)

        return {
            "telemetry_dir": str(self.base_dir),
            "telemetry_delayed": missed,
            "active_calls": active_list,
            "recent_calls": recent,
            "summary": {**summary, "active_count": len(active_list)},
        }

    def clear_history(self) -> dict[str, Any]:
        with _file_lock(self.lock_file):
            existed = self.history_file.exists()
            self.history_file.unlink(missing_ok=True)
            self._history_cache = None
        return {"ok": True, "cleared": existed, "history_file": str(self.history_file)}
