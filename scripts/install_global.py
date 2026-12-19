#!/usr/bin/env python3
"""Install or update `codex-bridge` globally for Antigravity (as a Plugin or standalone Skill)."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import stat
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "antigravity-codex-bridge"
LEGACY_SKILL_NAME = "codex-bridge"
SOURCE_SKILL_DIR = REPO_ROOT / "skills" / SKILL_NAME

DEFAULT_PLUGIN_TARGET = Path.home() / ".gemini" / "config" / "plugins" / "codex-bridge"
DEFAULT_SKILL_TARGET = Path.home() / ".gemini" / "config" / "skills" / SKILL_NAME

SKILL_FILES = (
    "SKILL.md", "references/prompt_contract.md",
    "schemas/collaboration.schema.json", "schemas/codex_discussion.schema.json", "schemas/codex_report.schema.json",
    "schemas/codex_review.schema.json", "scripts/bridge_core.py", "scripts/codex_bridge.py",
    "scripts/context_sync.py", "scripts/team_context.py", "scripts/team.py",
)
PLUGIN_FILES = (
    "plugin.json", "README.md", "README_EN.md", "LICENSE", "hooks.json", "mcp_config.json",
    "rules/AGENTS.md", "hooks/quality_gate.py", "assets/logo.svg", "mcp_server/server.py",
    "ui/dist/dashboard.html", "ui/dist/sidebar.html",
    "docs/bridge-zh.png", "docs/bridge-en.png", "docs/dashboard.png", "docs/dashboard-en.png",
    "docs/sidebar.png", "docs/sidebar-en.png", "docs/windows.svg", "docs/macos.svg", "docs/linux.svg",
    "docs/guide.zh-CN.md", "docs/guide.en.md",
    *(f"skills/{SKILL_NAME}/{name}" for name in SKILL_FILES),
)


def render_launchers(python: str) -> dict[str, bytes]:
    """Hooks take a shell command. MCP takes an executable and separate arguments."""
    hooks = json.loads((REPO_ROOT / "hooks.json").read_text("utf-8"))
    mcp = json.loads((REPO_ROOT / "mcp_config.json").read_text("utf-8"))
    for events in hooks.values():
        for entries in events.values():
            for entry in entries:
                for handler in entry.get("hooks", [entry]):
                    command = handler.get("command", "")
                    if not command.startswith("python ./hooks/"):
                        raise ValueError("Unexpected hook launcher in hooks.json")
                    handler["command"] = shlex.quote(python) + command[len("python"):]
    mcp["mcpServers"]["monitor"]["command"] = python
    return {name: (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            for name, data in (("hooks.json", hooks), ("mcp_config.json", mcp))}


def _validate_entry(path: Path, *, directory: bool) -> None:
    """Reject symlinks, Windows junctions and hard-linked managed files."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (directory and not stat.S_ISDIR(info.st_mode))
            or (not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink > 1))):
        raise ValueError(f"Unsafe installation path: {path}")


def _legacy_cleanup_plan(target: Path) -> tuple[list[Path], list[Path]]:
    """Validate and collect only managed files/empty dirs from the pre-rename skills/codex-bridge layout."""
    legacy_root = target / "skills" / LEGACY_SKILL_NAME
    try:
        legacy_root.lstat()
    except FileNotFoundError:
        return [], []
    _validate_entry(target / "skills", directory=True)
    _validate_entry(legacy_root, directory=True)
    files: list[Path] = []
    for name in SKILL_FILES:
        rel = Path(name)
        for parent in reversed(rel.parents):
            if str(parent) != ".":
                _validate_entry(legacy_root / parent, directory=True)
        path = legacy_root / rel
        _validate_entry(path, directory=False)
        if path.exists():
            files.append(path)
    for pycache in (legacy_root / "scripts" / "__pycache__", legacy_root / "__pycache__"):
        try:
            pycache.lstat()
        except FileNotFoundError:
            continue
        _validate_entry(pycache, directory=True)
        for pyc in pycache.iterdir():
            if pyc.suffix == ".pyc":
                _validate_entry(pyc, directory=False)
                files.append(pyc)
    dirs = [
        legacy_root / "scripts" / "__pycache__",
        legacy_root / "__pycache__",
        legacy_root / "scripts",
        legacy_root / "schemas",
        legacy_root / "references",
        legacy_root,
    ]
    return files, dirs


def _install(target_dir: Path, force: bool, *, plugin: bool, portable_python3: bool = False) -> None:
    target = target_dir.expanduser().absolute()
    for directory in (*reversed(target.parents), target):
        _validate_entry(directory, directory=True)
    target = target.resolve()
    if (target in {Path(target.anchor), Path.home().resolve(), REPO_ROOT}
            or target in REPO_ROOT.parents or REPO_ROOT in target.parents):
        raise ValueError(f"Choose an installation folder outside the source tree: {target}")
    base = REPO_ROOT if plugin else SOURCE_SKILL_DIR
    names = PLUGIN_FILES if plugin else SKILL_FILES
    # Complete all checks before the first write. Never sweep other files on upgrade.
    for name in names:
        src, dst = base / name, target / name
        if not src.is_file() or src.resolve() != src:
            raise ValueError(f"Missing or unsafe package file: {src}")
        for parent in Path(name).parents:
            _validate_entry(target / parent, directory=True)
        _validate_entry(dst, directory=False)
    legacy_files, legacy_dirs = _legacy_cleanup_plan(target) if plugin else ([], [])
    if target.exists():
        if not force:
            raise FileExistsError(f"Target exists: {target}. Use --force to update.")
        if any(target.iterdir()):
            if plugin:
                manifest = target / "plugin.json"
                try:
                    manifest_name = json.loads(manifest.read_text(encoding="utf-8-sig")).get("name") if manifest.is_file() else None
                except (OSError, ValueError):
                    manifest_name = None
                owned = (manifest_name == "codex-bridge"
                         and any((target / "skills" / name / "SKILL.md").is_file()
                                 for name in (SKILL_NAME, LEGACY_SKILL_NAME)))
            else:
                skill = target / "SKILL.md"
                header = skill.read_text(encoding="utf-8-sig").splitlines()[:8] if skill.is_file() else []
                owned = (skill.is_file() and not (target / "plugin.json").exists()
                         and any(f"name: {name}" in header for name in (SKILL_NAME, LEGACY_SKILL_NAME))
                         and (target / "scripts/codex_bridge.py").is_file())
            if not owned or (target / ".git").exists():
                raise ValueError(f"Refusing to update an unrelated directory: {target}")
    generated = {}
    if plugin and (os.name == "posix" or portable_python3):
        # GUI apps may not inherit a terminal PATH. Portable exports must not carry a local path.
        generated = render_launchers("python3" if portable_python3 else os.path.abspath(sys.executable))
    for name in names:
        dst = target / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if name in generated:
            dst.write_bytes(generated[name])
        else:
            shutil.copy2(base / name, dst)
    for old_file in legacy_files:
        try:
            old_file.unlink()
        except FileNotFoundError:
            pass
    for old_dir in legacy_dirs:
        try:
            old_dir.rmdir()
        except OSError:
            pass
    print(f"Installed codex-bridge {'plugin' if plugin else 'skill'} to: {target}")


def install_skill(target_dir: Path, force: bool) -> None:
    _install(target_dir, force, plugin=False)


def install_plugin(target_dir: Path, force: bool) -> None:
    _install(target_dir, force, plugin=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Install codex-bridge globally for Antigravity.")
    parser.add_argument(
        "--mode",
        choices=("plugin", "skill"),
        default="plugin",
        help="Install as a global Antigravity plugin (default) or standalone skill",
    )
    parser.add_argument("--target", default=None, help="Custom destination directory")
    parser.add_argument("--force", action="store_true", help="Overwrite existing installation")
    parser.add_argument("--portable-python3", action="store_true",
                        help="Export a macOS/Linux plugin with python3 launchers to an explicit --target")
    args = parser.parse_args()
    if args.portable_python3:
        if args.mode != "plugin" or not args.target:
            parser.error("--portable-python3 requires --mode plugin and --target")
        _install(Path(args.target), args.force, plugin=True, portable_python3=True)
    elif args.mode == "plugin":
        target = Path(args.target) if args.target is not None else DEFAULT_PLUGIN_TARGET
        install_plugin(target, force=args.force)
    else:
        target = Path(args.target) if args.target is not None else DEFAULT_SKILL_TARGET
        install_skill(target, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
