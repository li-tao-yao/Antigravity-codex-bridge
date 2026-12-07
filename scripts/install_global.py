#!/usr/bin/env python3
"""Install or update `codex-bridge` globally for Antigravity (as a Plugin or standalone Skill)."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_SKILL_DIR = REPO_ROOT / "skills" / "codex-bridge"
PLUGIN_MANIFEST = REPO_ROOT / "plugin.json"

DEFAULT_PLUGIN_TARGET = Path.home() / ".gemini" / "config" / "plugins" / "codex-bridge"
DEFAULT_SKILL_TARGET = Path.home() / ".gemini" / "config" / "skills" / "codex-bridge"

IGNORE_PATTERNS = shutil.ignore_patterns("__pycache__", "*.pyc", ".codex-bridge", ".pytest_cache")


def _clear_dir_contents(target_dir: Path) -> None:
    """Remove children inside target_dir without deleting target_dir itself (avoids WinError 32 when cwd-locked)."""
    for child in list(target_dir.iterdir()):
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            try:
                child.unlink()
            except OSError:
                pass


def install_skill(target_dir: Path, force: bool) -> None:
    if not SOURCE_SKILL_DIR.exists():
        raise FileNotFoundError(f"Source skill directory not found: {SOURCE_SKILL_DIR}")
    if target_dir.exists():
        if not force:
            raise FileExistsError(f"Target already exists: {target_dir}. Re-run with --force to update.")
        _clear_dir_contents(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SOURCE_SKILL_DIR, target_dir, ignore=IGNORE_PATTERNS, dirs_exist_ok=True)
    print(f"Installed codex-bridge standalone skill to: {target_dir}")


def install_plugin(target_dir: Path, force: bool) -> None:
    if not PLUGIN_MANIFEST.exists() or not SOURCE_SKILL_DIR.exists():
        raise FileNotFoundError(f"Plugin manifest or skills directory missing under: {REPO_ROOT}")
    if target_dir.exists():
        if not force:
            raise FileExistsError(f"Target already exists: {target_dir}. Re-run with --force to update.")
        _clear_dir_contents(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PLUGIN_MANIFEST, target_dir / "plugin.json")
    for doc_name in ("README.md", "README_CN.md", "LICENSE"):
        doc_src = REPO_ROOT / doc_name
        if doc_src.exists():
            shutil.copy2(doc_src, target_dir / doc_name)
    shutil.copytree(SOURCE_SKILL_DIR, target_dir / "skills" / "codex-bridge", ignore=IGNORE_PATTERNS, dirs_exist_ok=True)
    assets_src = REPO_ROOT / "assets"
    if assets_src.exists():
        shutil.copytree(assets_src, target_dir / "assets", ignore=IGNORE_PATTERNS, dirs_exist_ok=True)
    mcp_cfg = REPO_ROOT / "mcp_config.json"
    if mcp_cfg.exists():
        shutil.copy2(mcp_cfg, target_dir / "mcp_config.json")
    mcp_srv = REPO_ROOT / "mcp_server"
    if mcp_srv.exists():
        shutil.copytree(mcp_srv, target_dir / "mcp_server", ignore=IGNORE_PATTERNS, dirs_exist_ok=True)
    ui_dist = REPO_ROOT / "ui" / "dist"
    if ui_dist.exists():
        shutil.copytree(ui_dist, target_dir / "ui" / "dist", ignore=IGNORE_PATTERNS, dirs_exist_ok=True)
    print(f"Installed codex-bridge Antigravity plugin to: {target_dir}")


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
        target = Path(args.target).expanduser().resolve() if args.target else DEFAULT_PLUGIN_TARGET
        install_plugin(target, force=args.force)
    else:
        target = Path(args.target).expanduser().resolve() if args.target else DEFAULT_SKILL_TARGET
        install_skill(target, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
