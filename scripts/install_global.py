#!/usr/bin/env python3
"""Install or update `codex-bridge` globally for Antigravity (as a Plugin or standalone Skill)."""

from __future__ import annotations

import argparse
import json
import shutil
import stat
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_SKILL_DIR = REPO_ROOT / "skills" / "codex-bridge"

DEFAULT_PLUGIN_TARGET = Path.home() / ".gemini" / "config" / "plugins" / "codex-bridge"
DEFAULT_SKILL_TARGET = Path.home() / ".gemini" / "config" / "skills" / "codex-bridge"

SKILL_FILES = (
    "SKILL.md", "references/prompt_contract.md",
    "schemas/collaboration.schema.json", "schemas/codex_discussion.schema.json", "schemas/codex_report.schema.json",
    "schemas/codex_review.schema.json", "scripts/bridge_core.py", "scripts/codex_bridge.py",
    "scripts/context_sync.py", "scripts/team_context.py", "scripts/team.py",
)
PLUGIN_FILES = (
    "plugin.json", "README.md", "README_EN.md", "LICENSE", "hooks.json", "mcp_config.json",
    "rules/AGENTS.md", "hooks/quality_gate.py", "assets/logo.svg", "mcp_server/server.py",
    "ui/dist/dashboard.html", "ui/dist/sidebar.html", "docs/dashboard.png", "docs/sidebar.png",
    *(f"skills/codex-bridge/{name}" for name in SKILL_FILES),
)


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


def _install(target_dir: Path, force: bool, *, plugin: bool) -> None:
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
    if target.exists():
        if not force:
            raise FileExistsError(f"Target exists: {target}. Use --force to update.")
        if any(target.iterdir()):
            if plugin:
                manifest = target / "plugin.json"
                owned = (manifest.is_file()
                         and json.loads(manifest.read_text(encoding="utf-8-sig")).get("name") == "codex-bridge"
                         and (target / "skills/codex-bridge/SKILL.md").is_file())
            else:
                skill = target / "SKILL.md"
                owned = (skill.is_file() and not (target / "plugin.json").exists()
                         and "name: codex-bridge" in skill.read_text(encoding="utf-8-sig").splitlines()[:8]
                         and (target / "scripts/codex_bridge.py").is_file())
            if not owned or (target / ".git").exists():
                raise ValueError(f"Refusing to update an unrelated directory: {target}")
    for name in names:
        dst = target / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(base / name, dst)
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
    args = parser.parse_args()

    if args.mode == "plugin":
        target = Path(args.target) if args.target is not None else DEFAULT_PLUGIN_TARGET
        install_plugin(target, force=args.force)
    else:
        target = Path(args.target) if args.target is not None else DEFAULT_SKILL_TARGET
        install_skill(target, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
