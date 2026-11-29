from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "codex-bridge" / "scripts"
SCHEMA_PATH = REPO_ROOT / "skills" / "codex-bridge" / "schemas" / "codex_report.schema.json"
PLUGIN_JSON_PATH = REPO_ROOT / "plugin.json"

sys.path.insert(0, str(SCRIPTS_DIR))
import codex_bridge as cb  # noqa: E402


def assert_strict_schema(testcase: unittest.TestCase, node: dict, path: str = "$") -> None:
    if node.get("type") == "object":
        testcase.assertIs(
            node.get("additionalProperties"),
            False,
            f"Object at {path} must set additionalProperties=false for OpenAI strict schema.",
        )
        props = node.get("properties", {})
        req = set(node.get("required", []))
        testcase.assertEqual(
            set(props.keys()),
            req,
            f"Object at {path} must require every declared property.",
        )
        for key, child in props.items():
            assert_strict_schema(testcase, child, f"{path}.{key}")
    elif node.get("type") == "array" and isinstance(node.get("items"), dict):
        assert_strict_schema(testcase, node["items"], f"{path}[]")


class CodexBridgeUnitTests(unittest.TestCase):
    def test_bundled_schema_is_strict_mode_compliant(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        assert_strict_schema(self, schema)

    def test_plugin_manifest_has_expected_fields(self) -> None:
        manifest = json.loads(PLUGIN_JSON_PATH.read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "codex-bridge")
        self.assertTrue(manifest["repository"].startswith("https://github.com/"))
        self.assertEqual(len(manifest["suggestedPrompts"]), 3)

    def test_build_run_command_windows_and_posix_path_keys(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            out_file = wd / "last.json"

            cmd_win = cb.build_codex_command(
                codex_bin="codex.exe",
                mode="run",
                workdir=wd,
                model="gpt-6.2-astra",
                effort="xhigh",
                sandbox="workspace-write",
                approval="never",
                output_file=out_file,
                schema_file=SCHEMA_PATH,
                images=[],
                add_dirs=[],
                worktree=False,
                skip_git_repo_check=True,
                ephemeral=True,
                inherit_path=r"C:\Python314;C:\Windows\System32",
                platform_name="nt",
            )
            self.assertIn("-m", cmd_win)
            self.assertIn("gpt-6.2-astra", cmd_win)
            self.assertIn('model_reasoning_effort="xhigh"', cmd_win)
            self.assertIn("--ephemeral", cmd_win)
            self.assertIn(r'shell_environment_policy.set.Path="C:\\Python314;C:\\Windows\\System32"', cmd_win)

            cmd_posix = cb.build_codex_command(
                codex_bin="codex",
                mode="run",
                workdir=wd,
                model=None,
                effort=None,
                sandbox="workspace-write",
                approval="never",
                output_file=out_file,
                schema_file=SCHEMA_PATH,
                images=[],
                add_dirs=[],
                worktree=False,
                skip_git_repo_check=True,
                ephemeral=False,
                inherit_path="/opt/homebrew/bin:/usr/bin",
                platform_name="posix",
            )
            self.assertNotIn("-m", cmd_posix)
            self.assertFalse(any("model_reasoning_effort" in a for a in cmd_posix))
            self.assertNotIn("--ephemeral", cmd_posix)
            self.assertIn('shell_environment_policy.set.PATH="/opt/homebrew/bin:/usr/bin"', cmd_posix)

    def test_build_resume_command_places_session_before_stdin_dash(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            out_file = wd / "last.json"
            cmd = cb.build_codex_command(
                codex_bin="codex",
                mode="resume",
                workdir=wd,
                model="gpt-6.2-astra",
                effort="xhigh",
                sandbox="read-only",
                approval="never",
                output_file=out_file,
                schema_file=SCHEMA_PATH,
                images=[],
                add_dirs=[],
                worktree=False,
                skip_git_repo_check=True,
                session_id="11111111-2222-3333-4444-555555555555",
            )
            self.assertEqual(cmd[:3], ["codex", "exec", "resume"])
            self.assertNotIn("-C", cmd)
            self.assertNotIn("-s", cmd)
            self.assertIn('sandbox_mode="read-only"', cmd)
            self.assertEqual(cmd[-2:], ["11111111-2222-3333-4444-555555555555", "-"])

    def test_resolve_defaults_env_overrides_user_config(self) -> None:
        fake_env = {
            "CODEX_BRIDGE_MODEL": "gpt-6.2-sol",
            "CODEX_BRIDGE_EFFORT": "high",
            "CODEX_BRIDGE_SANDBOX": "read-only",
            "CODEX_BRIDGE_EPHEMERAL": "true",
            "CODEX_BRIDGE_PRUNE_GENERATED_IMAGES": "1",
        }
        with mock.patch.dict(os.environ, fake_env, clear=False), mock.patch.object(
            cb, "load_user_config", return_value={"model": "gpt-6.2-astra", "effort": "xhigh", "ephemeral": False}
        ):
            d = cb.resolve_defaults()
        self.assertEqual(d["model"], "gpt-6.2-sol")
        self.assertEqual(d["effort"], "high")
        self.assertEqual(d["sandbox"], "read-only")
        self.assertTrue(d["ephemeral"])
        self.assertTrue(d["prune_generated_images"])

    def test_parse_jsonl_events_extracts_thread_usage_and_errors(self) -> None:
        raw = "\n".join(
            [
                json.dumps({"type": "thread.started", "thread_id": "abc-123"}),
                json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": '{"status":"completed"}'}}),
                json.dumps({"type": "turn.completed", "usage": {"input_tokens": 120, "output_tokens": 45}}),
            ]
        )
        parsed = cb.parse_jsonl_events(raw)
        self.assertEqual(parsed["session_id"], "abc-123")
        self.assertEqual(parsed["usage"], {"input_tokens": 120, "output_tokens": 45})
        self.assertEqual(parsed["last_agent_message"], '{"status":"completed"}')
        self.assertEqual(parsed["errors"], [])
        self.assertEqual(parsed["event_count"], 3)

    def test_prune_generated_images_only_deletes_matching_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_codex_home = Path(td)
            target_dir = fake_codex_home / "generated_images" / "sess-abc-123"
            other_dir = fake_codex_home / "generated_images" / "sess-other-999"
            target_dir.mkdir(parents=True)
            other_dir.mkdir(parents=True)
            (target_dir / "img1.png").write_bytes(b"1234567890")
            (other_dir / "keep.png").write_bytes(b"keep")

            pruned = cb.prune_session_generated_images("sess-abc-123", codex_home=fake_codex_home)
            self.assertEqual(pruned, {"files": 1, "bytes": 10})
            self.assertFalse(target_dir.exists())
            self.assertTrue((other_dir / "keep.png").exists())

            # Path traversal attempts are ignored safely
            bad = cb.prune_session_generated_images("../generated_images", codex_home=fake_codex_home)
            self.assertEqual(bad, {"files": 0, "bytes": 0})

    def test_ephemeral_and_state_dir_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            wd = root / "deliverables"
            state_dir = root / "bridge-state"
            fake_codex_home = root / "codex-home"
            wd.mkdir()
            (fake_codex_home / "generated_images" / "sess-uuid-ephem").mkdir(parents=True)
            (fake_codex_home / "generated_images" / "sess-uuid-ephem" / "tmp.png").write_bytes(b"abcdef")
            (fake_codex_home / "generated_images" / "sess-uuid-keep").mkdir(parents=True)
            (fake_codex_home / "generated_images" / "sess-uuid-keep" / "raw.png").write_bytes(b"12345")
            (fake_codex_home / "sessions" / "2026" / "11" / "29").mkdir(parents=True)
            rollout = fake_codex_home / "sessions" / "2026" / "11" / "29" / "rollout-sess-uuid-keep.jsonl"
            rollout.write_text("{}\n", encoding="utf-8")

            captured_cmds: list[list[str]] = []
            sids = iter(["sess-uuid-keep", "sess-uuid-keep", "sess-uuid-ephem"])

            def fake_run(cmd, input, capture_output, text, encoding, errors, cwd, env, timeout):
                captured_cmds.append(cmd)
                sid = next(sids)
                out_idx = cmd.index("-o") + 1
                out_path = Path(cmd[out_idx])
                report = {
                    "status": "completed",
                    "core_conclusion": f"Executed call #{len(captured_cmds)}",
                    "actions_taken": ["ran synthetic test"],
                    "key_metrics": [],
                    "artifacts": [],
                    "verification": {"verified": True, "method": "mock", "outcome": "ok"},
                    "assumptions_and_limits": [],
                    "blockers": [],
                    "next_options": [],
                }
                out_path.write_text(json.dumps(report), encoding="utf-8")
                stdout = json.dumps({"type": "thread.started", "thread_id": sid}) + "\n"
                return mock.Mock(returncode=0, stdout=stdout, stderr="")

            with mock.patch.dict(os.environ, {"CODEX_HOME": str(fake_codex_home)}, clear=False), mock.patch.object(
                cb, "load_user_config", return_value={}
            ), mock.patch.object(cb, "find_codex_binary", return_value="codex"), mock.patch.object(
                cb.subprocess, "run", side_effect=fake_run
            ):
                # 1. Persistent run with external --state-dir
                rc1 = cb.main(
                    [
                        "run",
                        "--workdir",
                        str(wd),
                        "--state-dir",
                        str(state_dir),
                        "--name",
                        "thermal-sim",
                        "--sandbox",
                        "read-only",
                        "--prompt",
                        "Analyze mesh convergence.",
                    ]
                )
                self.assertEqual(rc1, 0)
                # Deliverable folder stays spotless (no .codex-bridge inside wd)
                self.assertFalse((wd / ".codex-bridge").exists())

                # 2. Resume inherits read-only sandbox
                rc2 = cb.main(
                    [
                        "resume",
                        "--workdir",
                        str(wd),
                        "--state-dir",
                        str(state_dir),
                        "--session",
                        "thermal-sim",
                        "--prompt",
                        "Refine boundary condition check.",
                    ]
                )
                self.assertEqual(rc2, 0)
                self.assertIn('sandbox_mode="read-only"', captured_cmds[1])
                self.assertEqual(captured_cmds[1][-2:], ["sess-uuid-keep", "-"])

                # 3. Ephemeral run with --prune-generated-images
                rc3 = cb.main(
                    [
                        "run",
                        "--workdir",
                        str(wd),
                        "--state-dir",
                        str(state_dir),
                        "--name",
                        "one-off-fig",
                        "--ephemeral",
                        "--prune-generated-images",
                        "--prompt",
                        "Draw quick diagram.",
                    ]
                )
                self.assertEqual(rc3, 0)
                self.assertIn("--ephemeral", captured_cmds[2])
                self.assertFalse((fake_codex_home / "generated_images" / "sess-uuid-ephem").exists())

                # last_alias still points to resumable session, not ephemeral one
                store = cb.load_sessions(wd, str(state_dir))
                self.assertEqual(store["last_alias"], "thermal-sim")
                self.assertFalse(store["sessions"]["one-off-fig"]["resumable"])

                # 4. Cleanup dry-run leaves files intact, --apply deletes them
                rc4 = cb.main(
                    [
                        "cleanup",
                        "--workdir",
                        str(wd),
                        "--state-dir",
                        str(state_dir),
                        "--include-sessions",
                    ]
                )
                self.assertEqual(rc4, 0)
                self.assertTrue(rollout.exists())

                rc5 = cb.main(
                    [
                        "cleanup",
                        "--workdir",
                        str(wd),
                        "--state-dir",
                        str(state_dir),
                        "--include-sessions",
                        "--apply",
                    ]
                )
                self.assertEqual(rc5, 0)
                self.assertFalse(rollout.exists())
                self.assertFalse((fake_codex_home / "generated_images" / "sess-uuid-keep").exists())


if __name__ == "__main__":
    unittest.main()
