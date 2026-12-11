from __future__ import annotations

import io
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
REVIEW_SCHEMA_PATH = REPO_ROOT / "skills" / "codex-bridge" / "schemas" / "codex_review.schema.json"
PLUGIN_JSON_PATH = REPO_ROOT / "plugin.json"

sys.path.insert(0, str(SCRIPTS_DIR))
import bridge_core as bc  # noqa: E402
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


class FakePopen:
    def __init__(self, stdout_text: str, stderr_text: str = "", returncode: int = 0) -> None:
        self.stdin = io.StringIO()
        self.stdout = io.StringIO(stdout_text)
        self.stderr = io.StringIO(stderr_text)
        self.returncode = returncode

    def wait(self, timeout: float | None = None) -> int:
        return self.returncode

    def terminate(self) -> None:
        self.returncode = 124


class CodexBridgeUnitTests(unittest.TestCase):
    def test_bundled_schema_is_strict_mode_compliant(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        assert_strict_schema(self, schema)
        review_schema = json.loads(REVIEW_SCHEMA_PATH.read_text(encoding="utf-8"))
        assert_strict_schema(self, review_schema)

    def test_plugin_manifest_has_expected_fields(self) -> None:
        manifest = json.loads(PLUGIN_JSON_PATH.read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "codex-bridge")
        self.assertTrue(manifest["repository"].startswith("https://github.com/"))
        self.assertEqual(len(manifest["suggestedPrompts"]), 3)

    def test_api_key_guard_strips_keys_by_default(self) -> None:
        base = {"PATH": "/usr/bin", "OPENAI_API_KEY": "sk-secret", "CODEX_API_KEY": "ck-secret", "OTHER": "1"}
        safe_env = bc.build_codex_env(allow_api_key=False, base_env=base)
        self.assertNotIn("OPENAI_API_KEY", safe_env)
        self.assertNotIn("CODEX_API_KEY", safe_env)
        self.assertEqual(safe_env["OTHER"], "1")
        self.assertEqual(safe_env["PYTHONUTF8"], "1")

        allowed_env = bc.build_codex_env(allow_api_key=True, base_env=base)
        self.assertEqual(allowed_env["OPENAI_API_KEY"], "sk-secret")
        self.assertEqual(allowed_env["CODEX_API_KEY"], "ck-secret")

    def test_format_window_label_handles_5h_and_weekly(self) -> None:
        self.assertEqual(bc.format_window_label(300), "5h window")
        self.assertEqual(bc.format_window_label(10080), "Weekly (7d)")
        self.assertEqual(bc.format_window_label(1440), "1d window")
        self.assertEqual(bc.format_window_label(45), "45m window")

    def test_models_catalog_reads_cache_and_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ch = Path(td)
            (ch / "config.toml").write_text('model = "gpt-6.2-astra"\nmodel_reasoning_effort = "xhigh"\n', encoding="utf-8")
            (ch / "models_cache.json").write_text(
                json.dumps(
                    {
                        "models": [
                            {
                                "slug": "gpt-6.2-astra",
                                "display_name": "GPT-6.2-Astra",
                                "default_reasoning_level": "low",
                                "supported_reasoning_levels": [{"effort": "low"}, {"effort": "xhigh"}],
                                "visibility": "list",
                                "priority": 1,
                            },
                            {
                                "slug": "hidden-model",
                                "visibility": "hidden",
                                "priority": 2,
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            cat = bc.read_codex_models_catalog(codex_home=ch, allow_cli_fallback=False)
            self.assertEqual(cat["configured_default_model"], "gpt-6.2-astra")
            self.assertEqual(cat["configured_default_effort"], "xhigh")
            self.assertEqual(len(cat["models"]), 1)
            self.assertEqual(cat["models"][0]["slug"], "gpt-6.2-astra")
            self.assertEqual(cat["models"][0]["supported_reasoning_levels"], ["low", "xhigh"])

    def test_filesystem_workspace_audit_detects_added_modified_deleted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            (wd / "keep.txt").write_text("v1", encoding="utf-8")
            (wd / "remove.txt").write_text("bye", encoding="utf-8")
            before = bc._snapshot_filesystem(wd)

            (wd / "new_plot.png").write_bytes(b"pngdata")
            (wd / "keep.txt").write_text("version-2-longer", encoding="utf-8")
            (wd / "remove.txt").unlink()

            audit = bc.diff_workspace_snapshot(wd, before)
            self.assertEqual(audit["mode"], "filesystem")
            self.assertFalse(audit["is_git_repo"])
            by_path = {c["path"]: c["status"] for c in audit["changed_files"]}
            self.assertEqual(by_path, {"keep.txt": "modified", "new_plot.png": "added", "remove.txt": "deleted"})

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
            self.assertIn('shell_environment_policy.set.PYTHONUTF8="1"', cmd_win)
            self.assertIn('shell_environment_policy.set.PYTHONIOENCODING="utf-8"', cmd_win)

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

            cmd_persistent = cb.build_codex_command(
                codex_bin="codex",
                mode="run",
                workdir=wd,
                model="gpt-6.2-astra",
                effort="persistent",
                sandbox="workspace-write",
                approval="never",
                output_file=out_file,
                schema_file=SCHEMA_PATH,
                images=[],
                add_dirs=[],
                worktree=False,
                skip_git_repo_check=True,
            )
            self.assertIn('model_reasoning_effort="persistent"', cmd_persistent)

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
            "CODEX_BRIDGE_REVIEW_MODEL": "gpt-6.2-astra",
            "CODEX_BRIDGE_REVIEW_EFFORT": "medium",
            "CODEX_BRIDGE_MAX_REVIEW_ROUNDS": "3",
            "CODEX_BRIDGE_IDLE_TIMEOUT": "450",
            "CODEX_BRIDGE_SANDBOX": "read-only",
            "CODEX_BRIDGE_EPHEMERAL": "true",
            "CODEX_BRIDGE_PRUNE_GENERATED_IMAGES": "1",
            "CODEX_BRIDGE_ALLOW_API_KEY": "true",
        }
        with mock.patch.dict(os.environ, fake_env, clear=False), mock.patch.object(
            cb,
            "load_user_config",
            return_value={
                "model": "gpt-6.2-astra",
                "effort": "xhigh",
                "review_model": "gpt-6.2-sol",
                "max_review_rounds": 2,
                "ephemeral": False,
            },
        ):
            d = cb.resolve_defaults()
        self.assertEqual(d["model"], "gpt-6.2-sol")
        self.assertEqual(d["effort"], "high")
        self.assertEqual(d["review_model"], "gpt-6.2-astra")
        self.assertEqual(d["review_effort"], "medium")
        self.assertEqual(d["max_review_rounds"], 3)
        self.assertEqual(d["idle_timeout"], 450)
        self.assertEqual(d["sandbox"], "read-only")
        self.assertTrue(d["ephemeral"])
        self.assertTrue(d["prune_generated_images"])
        self.assertTrue(d["allow_api_key"])

    def test_wrap_prompt_selects_phase_specific_contracts(self) -> None:
        self.assertIn("[EXECUTION CONTRACT", cb.wrap_prompt("x", raw_mode=False, phase="implement"))
        self.assertIn("[REVISION CONTRACT", cb.wrap_prompt("x", raw_mode=False, phase="revise"))
        self.assertIn("[READ-ONLY AUDIT CONTRACT", cb.wrap_prompt("x", raw_mode=False, phase="review"))
        self.assertEqual(cb.wrap_prompt("raw text", raw_mode=True, phase="review"), "raw text")

    def test_live_telemetry_extracts_reasoning_clean_commands_and_files(self) -> None:
        self.assertEqual(
            cb.clean_shell_command('"C:\\Program Files\\PowerShell\\7\\pwsh.exe" -Command "python sim.py --steps 50"'),
            "python sim.py --steps 50",
        )
        self.assertEqual(cb.clean_shell_command("/bin/bash -lc 'pytest -q tests/'"), "pytest -q tests/")
        self.assertEqual(
            cb.clean_shell_command(
                "\"C:\\Program Files\\PowerShell\\7\\pwsh.exe\" -Command '$OutputEncoding = [Text.UTF8Encoding]::new($false); python run.py"
            ),
            "python run.py",
        )
        self.assertEqual(
            cb.summarize_command_for_user('@"\nimport json\nfrom pathlib import Path\n"@ | python -'),
            "Run inline Python script",
        )
        self.assertEqual(cb.summarize_command_for_user("pytest -q tests/"), "Run test suite")
        self.assertEqual(
            cb.clean_reasoning_text("**Checking FFT boundary padding**\nMore details below"),
            "Checking FFT boundary padding",
        )
        self.assertEqual(
            cb.extract_prompt_summary("## Objective\nFit decay curve and verify residuals.\n\n## Inputs\n- data.csv"),
            "Fit decay curve and verify residuals.",
        )

        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            state = wd / "state"
            store = bc.BridgeTelemetryStore(state)
            store.start_call(
                call_id="live-1",
                mode="run",
                phase="implement",
                alias="sim-check",
                workdir=str(wd),
                model="gpt-6.2-astra",
                effort="xhigh",
                sandbox="workspace-write",
                ephemeral=False,
                prompt_preview="## Objective\nVerify solver",
                prompt_summary="Verify solver",
            )
            events = [
                {"type": "item.completed", "item": {"type": "reasoning", "text": "**Inspecting solver mesh**"}},
                {
                    "type": "item.started",
                    "item": {"type": "command_execution", "command": '"C:\\Program Files\\PowerShell\\7\\pwsh.exe" -Command "pytest -q"'},
                },
                {
                    "type": "item.completed",
                    "item": {"type": "command_execution", "command": '"C:\\Program Files\\PowerShell\\7\\pwsh.exe" -Command "pytest -q"', "exit_code": 1},
                },
                {
                    "type": "item.completed",
                    "item": {"type": "file_change", "changes": [{"kind": "update", "path": str(wd / "src" / "solver.py")}]},
                },
                {
                    "type": "item.completed",
                    "item": {"type": "web_search", "query": "scipy solve_ivp stiff tolerances", "results": [{}, {}]},
                },
                {
                    "type": "item.completed",
                    "item": {"type": "mcp_tool_call", "server": "context7", "tool": "query-docs", "status": "completed"},
                },
            ]
            for ev in events:
                upd = cb.extract_live_event_update(ev, workdir=wd)
                self.assertIsNotNone(upd)
                store.update_call("live-1", **upd)

            snap = store.read_snapshot(limit=5)
            act = snap["active_calls"][0]
            self.assertEqual(act["latest_thought"], "Inspecting solver mesh")
            self.assertIsNone(act["current_command"])
            self.assertEqual(act["last_command"], {"command": "Run test suite", "exit_code": 1})
            self.assertEqual(act["changed_files"], [{"path": "src/solver.py", "status": "modified"}])
            self.assertEqual(act["metrics"]["reasoning_steps"], 1)
            self.assertEqual(act["metrics"]["commands_run"], 1)
            self.assertEqual(act["metrics"]["commands_failed"], 1)
            self.assertEqual(act["metrics"]["files_touched"], 1)
            self.assertEqual(act["metrics"]["web_searches"], 1)
            self.assertEqual(act["metrics"]["tool_calls"], 1)

    def test_idle_timeout_watchdog_triggers_on_stalled_process(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            code, _, _, reason = cb._run_codex_streaming(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                prompt_text="hi",
                workdir=wd,
                env=dict(os.environ),
                timeout_sec=0,
                idle_timeout_sec=1,
            )
            self.assertEqual(code, 124)
            self.assertEqual(reason, "idle_stall")

    def test_review_subcommand_and_revision_loop_cap_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            wd = root / "workspace"
            state_dir = root / "state"
            wd.mkdir()

            captured_cmds: list[list[str]] = []
            real_popen = cb.subprocess.Popen

            def fake_popen(cmd, *args, **kwargs):
                if not cmd or cmd[0] != "codex":
                    return real_popen(cmd, *args, **kwargs)
                captured_cmds.append(cmd)
                out_path = Path(cmd[cmd.index("-o") + 1])
                schema_path = Path(cmd[cmd.index("--output-schema") + 1])
                if schema_path.name == "codex_review.schema.json":
                    payload = {
                        "verdict": "approve",
                        "summary": "No blocking defects found.",
                        "blocking_issues": [],
                        "advisory_notes": [{"location": "app.py:10", "note": "Minor naming polish"}],
                        "checked_items": ["app.py"],
                    }
                    sid = "sess-review-001"
                else:
                    payload = {
                        "status": "completed",
                        "core_conclusion": f"Turn #{len(captured_cmds)} ok",
                        "actions_taken": ["edited code"],
                        "key_metrics": [],
                        "artifacts": [],
                        "verification": {"verified": True, "method": "unit", "outcome": "pass"},
                        "assumptions_and_limits": [],
                        "blockers": [],
                        "next_options": [],
                    }
                    sid = "sess-impl-001"
                out_path.write_text(json.dumps(payload), encoding="utf-8")
                events = "\n".join(
                    [
                        json.dumps({"type": "thread.started", "thread_id": sid}),
                        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 50, "output_tokens": 10}}),
                    ]
                ) + "\n"
                return FakePopen(events, "", 0)

            user_cfg = {
                "model": "gpt-6.2-astra",
                "effort": "xhigh",
                "review_model": "gpt-6.2-sol",
                "review_effort": "high",
                "max_review_rounds": 2,
                "ephemeral": True,
            }

            with mock.patch.object(cb, "load_user_config", return_value=user_cfg), mock.patch.object(
                cb, "find_codex_binary", return_value="codex"
            ), mock.patch.object(cb.subprocess, "Popen", side_effect=fake_popen):
                # 1. Read-only review uses review_model/effort + read-only sandbox + codex_review.schema.json
                buf = io.StringIO()
                with mock.patch.object(sys, "stdout", buf):
                    rc_rev = cb.main(
                        ["review", "--workdir", str(wd), "--state-dir", str(state_dir), "--name", "audit-1", "--prompt", "Audit diff"]
                    )
                self.assertEqual(rc_rev, 0)
                rev_env = json.loads(buf.getvalue())
                self.assertEqual(rev_env["phase"], "review")
                self.assertEqual(rev_env["sandbox"], "read-only")
                self.assertEqual(rev_env["model"], "gpt-6.2-sol")
                self.assertEqual(rev_env["effort"], "high")
                self.assertEqual(rev_env["report"]["verdict"], "approve")
                self.assertIn(str(REVIEW_SCHEMA_PATH.resolve()), captured_cmds[0])

                # 2. Resumable run + 3 revision rounds: verify resume NEVER becomes ephemeral by config default
                #    and triggers review_loop_warning on round 3 (> max_review_rounds=2)
                with mock.patch.object(sys, "stdout", io.StringIO()):
                    rc_run = cb.main(
                        [
                            "run",
                            "--workdir",
                            str(wd),
                            "--state-dir",
                            str(state_dir),
                            "--name",
                            "feature-x",
                            "--no-ephemeral",
                            "--prompt",
                            "Implement feature X",
                        ]
                    )
                self.assertEqual(rc_run, 0)

                warnings = []
                for idx in (1, 2, 3):
                    out_buf = io.StringIO()
                    with mock.patch.object(sys, "stdout", out_buf):
                        rc = cb.main(
                            [
                                "resume",
                                "--workdir",
                                str(wd),
                                "--state-dir",
                                str(state_dir),
                                "--session",
                                "feature-x",
                                "--prompt",
                                f"Fix blocking issue #{idx}",
                            ]
                        )
                    self.assertEqual(rc, 0)
                    env = json.loads(out_buf.getvalue())
                    self.assertFalse(env["ephemeral"])
                    self.assertEqual(env["phase"], "revise")
                    self.assertEqual(env["revision_round"], idx)
                    warnings.append(env["review_loop_warning"])

                self.assertIsNone(warnings[0])
                self.assertIsNone(warnings[1])
                self.assertIsNotNone(warnings[2])
                self.assertIn("Revision round 3 exceeds", warnings[2])
                # Confirm none of the resume commands accidentally passed --ephemeral
                for cmd in captured_cmds[2:]:
                    self.assertNotIn("--ephemeral", cmd)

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

            bad = cb.prune_session_generated_images("../generated_images", codex_home=fake_codex_home)
            self.assertEqual(bad, {"files": 0, "bytes": 0})

    def test_streaming_run_resume_ephemeral_telemetry_and_cleanup(self) -> None:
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
            captured_envs: list[dict[str, str]] = []
            sids = iter(["sess-uuid-keep", "sess-uuid-keep", "sess-uuid-ephem"])
            real_popen = cb.subprocess.Popen

            def fake_popen(cmd, *args, **kwargs):
                if not cmd or cmd[0] != "codex":
                    return real_popen(cmd, *args, **kwargs)
                cwd = kwargs["cwd"]
                env = kwargs["env"]
                captured_cmds.append(cmd)
                captured_envs.append(dict(env))
                sid = next(sids)
                out_idx = cmd.index("-o") + 1
                out_path = Path(cmd[out_idx])
                if len(captured_cmds) == 1:
                    (Path(cwd) / "result_plot.png").write_bytes(b"fake-png")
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
                events = "\n".join(
                    [
                        json.dumps({"type": "thread.started", "thread_id": sid}),
                        json.dumps({"type": "item.started", "item": {"type": "command_execution", "command": "python sim.py"}}),
                        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 50, "output_tokens": 20}}),
                    ]
                ) + "\n"
                return FakePopen(events, "", 0)

            with mock.patch.dict(
                os.environ,
                {"CODEX_HOME": str(fake_codex_home), "OPENAI_API_KEY": "sk-should-be-stripped"},
                clear=False,
            ), mock.patch.object(cb, "load_user_config", return_value={}), mock.patch.object(
                cb, "find_codex_binary", return_value="codex"
            ), mock.patch.object(cb.subprocess, "Popen", side_effect=fake_popen):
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
                self.assertFalse((wd / ".codex-bridge").exists())
                # Verify API key stripped by default
                self.assertNotIn("OPENAI_API_KEY", captured_envs[0])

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

                # Verify telemetry persisted all 3 calls into external state_dir (not C drive!)
                tel = bc.BridgeTelemetryStore(state_dir).read_snapshot(limit=10)
                self.assertEqual(tel["summary"]["total_calls"], 3)
                self.assertEqual(tel["summary"]["succeeded"], 3)
                self.assertEqual(tel["summary"]["total_input_tokens"], 300)
                # First call captured workspace file audit
                first_call = tel["recent_calls"][-1]
                self.assertEqual(first_call["changed_files"], [{"path": "result_plot.png", "status": "added"}])

                rc4 = cb.main(["cleanup", "--workdir", str(wd), "--state-dir", str(state_dir), "--include-sessions"])
                self.assertEqual(rc4, 0)
                self.assertTrue(rollout.exists())

                rc5 = cb.main(
                    ["cleanup", "--workdir", str(wd), "--state-dir", str(state_dir), "--include-sessions", "--apply"]
                )
                self.assertEqual(rc5, 0)
                self.assertFalse(rollout.exists())
                self.assertFalse((fake_codex_home / "generated_images" / "sess-uuid-keep").exists())


if __name__ == "__main__":
    unittest.main()
