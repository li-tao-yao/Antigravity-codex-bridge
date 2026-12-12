"""Use only isolated destinations, even when checking the old --force behavior."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


INSTALLER = Path(__file__).resolve().parents[1] / "scripts" / "install_global.py"


class InstallerSafety(unittest.TestCase):
    def install(self, dest, mode="plugin", *, ok=True):
        proc = subprocess.run([sys.executable, "-I", "-B", str(INSTALLER), "--mode", mode,
                               "--target", str(dest), "--force"], capture_output=True)
        self.assertEqual(proc.returncode == 0, ok, proc.stderr.decode(errors="replace"))

    def test_unknown_directory_is_never_cleared(self):
        for mode in ("plugin", "skill"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                target = Path(td) / "custom target"
                target.mkdir()
                note = target / "notes.md"
                note.write_text("keep")
                self.install(target, mode, ok=False)
                self.assertEqual(list(target.iterdir()), [note])

    def test_update_only_touches_managed_paths_and_checks_mode(self):
        for mode, other in (("plugin", "skill"), ("skill", "plugin")):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                target = Path(td) / "custom target"
                self.install(target, mode)
                note = target / ("hooks" if mode == "plugin" else "scripts") / "notes.md"
                note.write_text("keep")
                self.install(target, mode)
                self.assertEqual(note.read_text(), "keep")
                self.install(target, other, ok=False)
                self.assertEqual(note.read_text(), "keep")

    def test_linked_destination_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            dst = base / "target"
            link = base / "link"
            dst.mkdir()
            if os.name == "nt" and shutil.which("pwsh"):
                # Directory junctions work without the Windows symlink privilege.
                subprocess.run(["pwsh", "-NoProfile", "-Command",
                                "New-Item -ItemType Junction -Path $env:TEST_LINK "
                                "-Target $env:TEST_DEST -ErrorAction Stop"],
                               check=True, capture_output=True,
                               env=dict(os.environ, TEST_LINK=str(link), TEST_DEST=str(dst)))
            else:
                try:
                    link.symlink_to(dst, target_is_directory=True)
                except OSError:
                    self.skipTest("Creating directory symlinks requires local permission")
            self.install(link, ok=False)
            self.assertEqual(list(dst.iterdir()), [])
