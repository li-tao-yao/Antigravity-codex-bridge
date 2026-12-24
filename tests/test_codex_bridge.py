from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tests"))
from temp_workspace import RetryingTemporaryDirectory  # noqa: E402
SCRIPTS_DIR = REPO_ROOT / "skills" / "antigravity-codex-bridge" / "scripts"
SCHEMA_PATH = REPO_ROOT / "skills" / "antigravity-codex-bridge" / "schemas" / "codex_report.schema.json"
REVIEW_SCHEMA_PATH = REPO_ROOT / "skills" / "antigravity-codex-bridge" / "schemas" / "codex_review.schema.json"
PLUGIN_JSON_PATH = REPO_ROOT / "plugin.json"

sys.path.insert(0, str(SCRIPTS_DIR))
import bridge_core as bc  # noqa: E402
import codex_bridge as cb  # noqa: E402
import team  # noqa: E402
import team_context as tc  # noqa: E402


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


@unittest.skipUnless(os.name == "nt", "Windows Store lookup")
class WindowsStoreFallbackTests(unittest.TestCase):
    def setUp(self):
        full = "OpenAI.Codex_26.1215.4371.0_x64__2p2nqsd0c76g0"
        self.package = {"Name": "OpenAI.Codex", "PublisherId": "2p2nqsd0c76g0", "PackageFullName": full,
                        "InstallLocation": "C:\\Program Files\\WindowsApps\\" + full}
        self.binary = Path(self.package["InstallLocation"]) / "app/resources/codex.exe"
        run = mock.patch.object(bc.subprocess, "run")
        self.run = run.start()
        self.addCleanup(run.stop)
        self.run.return_value.stdout = json.dumps(self.package).encode()

    def test_system_host_and_registered_binary(self):
        with mock.patch.object(Path, "is_file", return_value=True), mock.patch.object(
                Path, "resolve", return_value=self.binary):
            self.assertEqual(bc._registered_windows_codex(), str(self.binary))
        args, kwargs = self.run.call_args
        host, *flags, command = args[0]
        self.assertEqual(Path(host), Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe")
        self.assertEqual(flags, ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command"])
        self.assertIn("Get-AppxPackage -Name OpenAI.Codex", command)
        self.assertNotIn("-AllUsers", command)
        self.assertEqual(kwargs["creationflags"], bc.subprocess.CREATE_NO_WINDOW)
        self.assertTrue(0 < kwargs["timeout"] <= 5)
        self.assertTrue(kwargs["check"])
        self.assertFalse(kwargs.get("shell"))
        self.assertNotIn("OPENAI_API_KEY", kwargs["env"])

    def test_failed_query_and_missing_binary(self):
        for error in (OSError(), bc.subprocess.TimeoutExpired("powershell", 5),
                      bc.subprocess.CalledProcessError(1, "powershell")):
            self.run.side_effect = error
            self.assertIsNone(bc._registered_windows_codex())
        self.run.side_effect = None
        with mock.patch.object(Path, "is_file", return_value=False):
            self.assertIsNone(bc._registered_windows_codex())
        with mock.patch.object(Path, "is_file", return_value=True), mock.patch.object(
                Path, "resolve", return_value=Path(r"C:\elsewhere\codex.exe")):
            self.assertIsNone(bc._registered_windows_codex())

    def test_bad_identity_and_noncanonical_location(self):
        root = self.package["InstallLocation"]
        for data in (b"", b"not JSON", b"[]", b"null", b"\xff"):
            self.run.return_value.stdout = data
            self.assertIsNone(bc._registered_windows_codex())
        for key, value in [("Name", "Other.Codex"), ("PublisherId", "untrusted"),
                           ("PackageFullName", "OpenAI.Codex_1.2.3.4_x64__untrusted"),
                           ("InstallLocation", None), ("InstallLocation", root[3:]),
                           ("InstallLocation", root.replace("C:", r"\\server\share")),
                           ("InstallLocation", root.replace("WindowsApps", r"temp\..\WindowsApps")),
                           ("InstallLocation", root.replace("26.", "27."))]:
            with self.subTest(field=key, value=value), mock.patch.object(Path, "is_file") as probe:
                self.run.return_value.stdout = json.dumps(dict(self.package, **{key: value})).encode()
                self.assertIsNone(bc._registered_windows_codex())
                probe.assert_not_called()

    def test_only_after_existing_candidates(self):
        with mock.patch.dict(os.environ, {"CODEX_BRIDGE_CODEX_BIN": "", "CODEX_BIN": ""}), \
                mock.patch.object(bc.shutil, "which", return_value=None), \
                mock.patch.object(bc, "_extract_windowsapps_root", return_value=None), \
                mock.patch.object(bc.glob, "glob", return_value=[]), \
                mock.patch.object(bc.os.path, "isfile", side_effect=lambda p: ".sandbox-bin" in str(p)) as exists, \
                mock.patch.object(bc, "_registered_windows_codex", return_value=str(self.binary)) as lookup:
            self.assertIn(".sandbox-bin", bc.find_codex_binary())
            lookup.assert_not_called()
            exists.side_effect = None
            exists.return_value = False
            self.assertEqual(bc.find_codex_binary(), str(self.binary))
            lookup.assert_called_once_with()
            lookup.return_value = None
            with self.assertRaises(FileNotFoundError):
                bc.find_codex_binary()


class TeamUsageTests(unittest.TestCase):
    @staticmethod
    def row(n, tokens, sid="session"):
        return {"mode": "review" if n == 1 else "resume", "ok": True, "session_id": sid,
                "workflow": {"budget_version": 5, "id": "test", "owner_key": "owner", "round": n, "limit": 3},
                "usage": dict(zip(("input_tokens", "cached_input_tokens", "output_tokens",
                                   "reasoning_output_tokens"), tokens))}

    def test_observed_resume_deltas_without_modifying_evidence(self):
        first = self.row(1, (57846, 37026, 2730, 1140))
        second = self.row(2, (133572, 107189, 4498, 1566))
        original = json.dumps([first, second])
        tail, stats = bc.BridgeTelemetryStore._summarize([first, second], 1)
        self.assertEqual(stats["total_input_tokens"], 133572)
        self.assertEqual(stats["total_cached_input_tokens"], 107189)
        self.assertEqual(stats["total_output_tokens"], 4498)
        self.assertEqual(stats["total_calls"], 2)
        self.assertEqual(tail[0]["usage"], self.row(2, (75726, 70163, 1768, 426))["usage"])
        self.assertEqual(json.dumps([first, second]), original)

    def test_interleaved_three_rounds_do_not_mix_sessions(self):
        rows = [self.row(1, (120, 30, 40)), self.row(1, (31, 20, 10), "other"),
                self.row(2, (220, 64, 52)), self.row(3, (350, 156, 76))]
        tail, stats = bc.BridgeTelemetryStore._summarize(iter(rows), 4)
        self.assertEqual([r["usage"]["input_tokens"] for r in tail], [130, 100, 31, 120])
        self.assertEqual(stats["total_input_tokens"], 381)
        self.assertEqual(stats["total_cached_input_tokens"], 176)

    def test_unknown_resets_standalone_and_different_owners_are_left_alone(self):
        first = self.row(1, (100, 40, 20))
        for second in [self.row(2, (20, 10, 5)), self.row(2, (180, 140, 40)),
                       self.row(3, (180, 80, 50)), self.row(2, (150, 80, 23), "different"),
                       self.row(2, (199,)), dict(self.row(2, (200, 50, 40)), mode="run"),
                       dict(self.row(2, (210, 60, 30)), workflow=None),
                       dict(self.row(2, (195, 70, 60)), ok=False)]:
            self.assertEqual(bc.BridgeTelemetryStore._summarize([first, second], 1)[0], [second])
        for k in ("id", "owner_key", "budget_version"):
            other = self.row(2, (180, 80, 45))
            other["workflow"][k] = "different"
            self.assertEqual(bc.BridgeTelemetryStore._summarize([first, other], 1)[0], [other])


class CodexBridgeUnitTests(unittest.TestCase):
    def test_bundled_schema_is_strict_mode_compliant(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        assert_strict_schema(self, schema)
        review_schema = json.loads(REVIEW_SCHEMA_PATH.read_text(encoding="utf-8"))
        assert_strict_schema(self, review_schema)
        collaboration = json.loads(SCHEMA_PATH.with_name("collaboration.schema.json").read_text(encoding="utf-8"))
        assert_strict_schema(self, collaboration)
        self.assertEqual(set(collaboration["properties"]), {
            "summary", "ready", "important", "improvements", "optional", "checks", "artifacts", "important_changes"})
        for name, spec in collaboration["properties"].items():
            self.assertTrue(spec["description"].strip(), name)
            self.assertEqual(spec["type"], {"summary": "string", "ready": "boolean"}.get(name, "array"))
            if spec["type"] == "array":
                self.assertEqual(spec["items"], {"type": "string"})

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

    def test_monitor_write_faults_do_not_interrupt_worker_or_erase_output(self):
        with RetryingTemporaryDirectory() as temp:
            root=Path(temp).resolve()
            wd=root/"work"
            wd.mkdir()
            def stream(cmd, **kwargs):
                Path(cmd[cmd.index("-o")+1]).write_text(json.dumps({"summary":"work completed","ready":True}),encoding="utf8")
                kwargs["on_event"]({"type":"thread.started","thread_id":"thread-safe"})
                kwargs["on_event"]({"type":"turn.completed","usage":{"input_tokens":4}})
                return (0,json.dumps({"type":"thread.started","thread_id":"thread-safe"})+"\n","",None)
            args=cb.build_parser().parse_args(["run","--workdir",str(wd),"--prompt","demo",
                         "--state-dir",str(root/"data"),"--no-auto-context","--raw-prompt",
                         "--schema",str(SCHEMA_PATH.with_name("collaboration.schema.json"))])
            args.workflow={"budget_version":5,"id":"0123456789ab","stage":"work","round":1,"limit":2,
                           "packet_sha256":"a"*64,"user_steps":["U1"]}
            with mock.patch.object(cb,"load_user_config",return_value={}),mock.patch.object(
                    cb,"find_codex_binary",return_value="codex"),mock.patch.object(
                    cb,"_run_codex_streaming",side_effect=stream) as launched,mock.patch.object(
                    bc.BridgeTelemetryStore,"start_call",side_effect=TimeoutError()),mock.patch.object(
                    bc.BridgeTelemetryStore,"update_call",side_effect=PermissionError(13,"telemetry.lock")),mock.patch.object(
                    bc.BridgeTelemetryStore,"finish_call",side_effect=PermissionError()),mock.patch.object(
                    cb,"write_handoff_and_update_board",side_effect=PermissionError()):
                result=cb.execute_codex_turn(mode="run",args=args,alias="team-0123456789ab-builder",target_session_id=None)
            self.assertTrue(result["ok"])
            self.assertEqual(result["session_id"],"thread-safe")
            self.assertEqual(result["report"]["summary"],"work completed")
            self.assertTrue(result["missing_important"])
            self.assertEqual(result["report"]["important"], [])
            self.assertEqual(set(result["monitor_warnings"]),{"start_call","update_call","finish_call","legacy_board"})
            self.assertEqual(launched.call_count,1)
            self.assertTrue(json.loads((Path(result["run_dir"])/"result.json").read_text("utf8"))["ok"])

    def test_team_cli_audit_is_not_a_handoff_or_a_worker_write(self):
        for mode, change, write_event, success in (
            ("run", "B/unrelated.txt", False, True),
            ("review", "B/unrelated.txt", False, True),
            ("review", "A/draft.txt", False, False),
            ("review", "B/unrelated.txt", True, False),
            ("review", None, True, False),
        ):
            with self.subTest(mode=mode, change=change, event=write_event), RetryingTemporaryDirectory() as temp:
                root = Path(temp).resolve()
                wd = root/"work"
                (wd/"A").mkdir(parents=True)
                (wd/"B").mkdir()
                (wd/"A/draft.txt").write_text("draft", "utf8")
                def stream(cmd, **kwargs):
                    events = [{"type":"thread.started", "thread_id":"thread-test"}]
                    if change:
                        (wd/change).write_text("concurrent change", "utf8")
                    if mode == "run":
                        for name in ("A/draft.txt", "A/helper.py", "A/extra.txt"):
                            (wd/name).write_text("new result", "utf8")
                    if write_event:
                        events.append({"type":"item.completed", "item":{"type":"file_change",
                                       "changes":[{"path":"A/reverted.txt","kind":"update"}]}})
                    events.append({"type":"turn.completed"})
                    Path(cmd[cmd.index("-o")+1]).write_text(json.dumps({
                        "summary":"checked", "ready":True, "artifacts":["A/helper.py"]}), "utf8")
                    return 0, "\n".join(map(json.dumps, events)), "", None
                args = cb.build_parser().parse_args([mode, "--workdir", str(wd), "--prompt", "test",
                        "--state-dir", str(root/"state"), "--no-auto-context", "--raw-prompt",
                        "--schema", str(SCHEMA_PATH.with_name("collaboration.schema.json"))])
                args.workflow = {"budget_version":5, "id":"0123456789ab", "stage":"work" if mode=="run" else "review",
                                 "round":1, "limit":2, "packet_sha256":"a"*64, "user_steps":["U1"]}
                args.team_outputs = ["A/draft.txt"]
                with mock.patch.object(cb,"load_user_config",return_value={"model":"gpt-6.2-astra"}), mock.patch.object(
                        cb,"find_codex_binary",return_value="codex"), mock.patch.object(cb,"_run_codex_streaming",side_effect=stream):
                    result = cb.execute_codex_turn(mode=mode,args=args,alias="team-0123456789ab-test",target_session_id=None)
                self.assertEqual(result["ok"], success, result.get("error"))
                self.assertEqual(result["files_touched"], int(write_event))
                if change:
                    self.assertIn(change, str(result["workspace_audit"]))
                handoff = Path(result["handoff_path"]).read_text("utf8")
                self.assertNotIn("B/unrelated", handoff)
                self.assertNotIn("A/extra", handoff)
                if mode == "run":
                    self.assertIn("A/helper.py", handoff)
                    self.assertIn("A/draft.txt", handoff)
                    self.assertEqual(result["orchestrator_gate"]["changed_file_count"], 2)

    def _review_with_edit(self, wd, state, edit, outputs=("A/draft.txt",)):
        def stream(cmd, **kwargs):
            edit()
            Path(cmd[cmd.index("-o")+1]).write_text(json.dumps({"summary":"reviewed", "ready":True}), "utf8")
            return 0, '{"type":"thread.started","thread_id":"fixture"}\n{"type":"turn.completed"}\n', "", None

        args = cb.build_parser().parse_args(["review", "--workdir", str(wd), "--prompt", "check",
            "--state-dir", str(state), "--no-auto-context", "--raw-prompt",
            "--schema", str(SCHEMA_PATH.with_name("collaboration.schema.json"))])
        args.workflow = {"budget_version":5, "id":"0123456789ab", "stage":"review", "round":1,
                         "limit":2, "packet_sha256":"a"*64, "user_steps":["U1"]}
        args.team_outputs = list(outputs)
        with (mock.patch.object(cb, "load_user_config", return_value={"model":"gpt-6.2-astra"}),
              mock.patch.object(cb, "find_codex_binary", return_value="offline"),
              mock.patch.object(cb, "_run_codex_streaming", side_effect=stream)):
            return cb.execute_codex_turn(mode="review", args=args, alias="team-0123456789ab-reviewer",
                                         target_session_id=None)

    def test_parent_git_siblings_are_isolated_but_root_and_ignored_changes_fail(self):
        with RetryingTemporaryDirectory() as temp:
            root = Path(temp).resolve()
            repo = root/"repo"
            wd = repo/"papers/work"
            (wd/"A").mkdir(parents=True)
            (wd/"A/draft.txt").write_text("draft", "utf8")
            subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
            (repo/".gitignore").write_text("*.cache\n", "utf8")
            sibling = repo/"private-project/.mplcache/notes"
            nearby = repo/"papers/another-project/result"
            locked = wd/"restricted-project"
            for folder in (sibling.parent, nearby.parent, locked):
                folder.mkdir(parents=True)
            (locked/".codex-bridge-local-only").touch()

            def concurrent():
                for path in (sibling, nearby, locked/"private.txt", wd/"B/.env"):
                    path.parent.mkdir(exist_ok=True)
                    path.write_text("fixture", "utf8")

            with mock.patch.object(bc, "_file_fingerprint", wraps=bc._file_fingerprint) as fingerprint:
                result = self._review_with_edit(wd, root/"state", concurrent)
            self.assertEqual({call.args[0] for call in fingerprint.call_args_list}, {wd/"A/draft.txt"})
            self.assertTrue(result["ok"], result["error"])
            audit = result["workspace_audit"]
            self.assertEqual(audit["mode"], "git")
            self.assertEqual(audit["isolated_changes"], 4)
            self.assertEqual(audit["changed_files"], [])
            self.assertFalse(audit["diff_stat"])
            for projection in (str(result), Path(result["handoff_path"]).read_text("utf8"),
                               (Path(result["run_dir"])/"result.json").read_text("utf8")):
                for name in ("private-project", "another-project", "restricted-project", "B/.env"):
                    self.assertNotIn(name, projection)
            for path in (repo/"top.txt", repo/"papers/.settings/file", wd/"A/.ignored.cache",
                         wd/".cache/cache.cache", wd/"A/nested/.hidden/state", wd/"root.txt"):
                with self.subTest(path=path):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    result = self._review_with_edit(wd, root/"state", path.touch)
                    self.assertFalse(result["ok"])
                    self.assertTrue(result["scope_failed"])
            with self.assertRaises(ValueError):
                team.actual_changes(wd, {"mode":"git", "root":str(repo),
                                        "changed_files":[{"path":"private-project/elsewhere.txt"}]})

    def test_review_git_excludes_infrastructure_but_checks_ignored_and_nested_worktrees(self):
        with RetryingTemporaryDirectory() as temp:
            root = Path(temp).resolve()
            wd = root/"repo"
            nested = wd/"A/nested"
            nested.mkdir(parents=True)
            for repo in (wd, nested):
                subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
            (wd/"A/draft.txt").write_text("draft", "utf8")
            (wd/".gitignore").write_text(
                "__pycache__/\n.codex-bridge/\nnode_modules/\n.venv/\nvenv/\n.pytest_cache/\n"
                "A/nested/\n*.cache\n.cache/\n", "utf8")
            noise = [".git/FETCH_HEAD", "A/__pycache__/mod.cpython-312.pyc", ".codex-bridge/run.json",
                     "A/node_modules/package/index.js", "node_modules/other.js", "A/.pytest_cache/state",
                     "A/venv/lib/module.py", "A/.venv/lib/module.py", "A/nested/.git/FETCH_HEAD"]
            for name in noise:
                (wd/name).parent.mkdir(parents=True, exist_ok=True)
                (wd/name).write_text("before", "utf8")
            for priority in ({"A"}, set()):
                with self.subTest(priority=priority):
                    before = bc.snapshot_workspace(wd, priority_dirs=priority)
                    self.assertEqual(before["mode"], "git")
                    self.assertEqual(set(before["protected"]), {".gitignore", "A/draft.txt"})
                    for name in noise:
                        (wd/name).write_text("updated" * (1 + len(priority)), "utf8")
                    audit = bc.diff_workspace_snapshot(wd, before)
                    self.assertFalse(audit["protected_changed"] or audit["scope_truncated"] or audit["changed_files"])
                    anchors = ["A/draft.txt"] if priority else [".gitignore"]
                    self.assertFalse(team.actual_changes(wd, audit, review_anchors=anchors, sandbox="read-only", touched=0))
            for name in ("A/.ignored.cache", ".cache/state", "A/nested/ordinary.txt", "A/nested/.hidden/state"):
                with self.subTest(protected=name):
                    path = wd/name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    result = self._review_with_edit(wd, root/"state", path.touch)
                    self.assertTrue(result["workspace_audit"]["protected_changed"])
                    self.assertTrue(result["scope_failed"])
            # A real coverage gap in the supplemental Git walk must fail closed.
            with mock.patch.object(bc, "_MAX_NON_GIT_SCAN_FILES", 2):
                before = bc.snapshot_workspace(wd, priority_dirs={"A"})
                self.assertEqual(len(before["protected"]), 2)
                self.assertTrue(before["scope_truncated"])
                result = self._review_with_edit(wd, root/"state", lambda:None)
                self.assertTrue(result["scope_failed"])

    def test_explicit_anchor_inside_excluded_directory_is_still_protected(self):
        with RetryingTemporaryDirectory() as temp:
            root = Path(temp).resolve()
            wd = root/"work"
            (wd/"A").mkdir(parents=True)
            (wd/"A/draft.txt").touch()
            hidden = "B/.pytest_cache/.reviewed"
            path = wd/hidden
            path.parent.mkdir(parents=True)
            for git in (False, True):
                with self.subTest(git=git):
                    if git:
                        subprocess.run(["git", "init", "-q", str(wd)], check=True, capture_output=True)
                        (wd/".gitignore").write_text(".pytest_cache/\n", "utf8")
                    path.write_text("before", "utf8")
                    anchors = ["A/draft.txt", hidden]
                    result = self._review_with_edit(wd, root/"state", lambda:(path.parent/"other").touch(), anchors)
                    self.assertTrue(result["ok"], result["error"])
                    result = self._review_with_edit(wd, root/"state", lambda:path.write_text("edited", "utf8"), anchors)
                    self.assertTrue(result["workspace_audit"]["protected_changed"])
                    self.assertTrue(result["scope_failed"])

    def test_review_large_virtual_environment_does_not_spend_scan_budget(self):
        with RetryingTemporaryDirectory() as temp:
            root = Path(temp).resolve()
            wd = root/"work"
            packages = wd/"A/.venv/lib"
            packages.mkdir(parents=True)
            for i in range(2601):
                (packages/str(i)).touch()
            (wd/"A/draft.txt").touch()
            (wd/"root.txt").touch()
            for anchor in ("A/draft.txt", "root.txt"):
                with self.subTest(anchor=anchor):
                    result = self._review_with_edit(wd, root/"state", lambda:None, [anchor])
                    self.assertTrue(result["ok"], result["error"])
                    audit = result["workspace_audit"]
                    self.assertEqual(audit["mode"], "filesystem")
                    self.assertFalse(audit["scope_truncated"] or audit["truncated"] or audit["changed_files"])

    def test_review_scan_budget_is_reserved_for_protected_files(self):
        with RetryingTemporaryDirectory() as temp:
            root = Path(temp).resolve()
            wd = root/"work"
            sibling = wd/"000-cache"
            sibling.mkdir(parents=True)
            for i in range(2501):
                (sibling/str(i)).touch()
            for name in ("A/draft.txt", ".hidden/state", "B/.check/input"):
                (wd/name).parent.mkdir(parents=True)
                (wd/name).write_text("start", "utf8")
            anchors = ["A/draft.txt", "B/.check/input"]
            result = self._review_with_edit(wd, root/"state", lambda:(sibling/"-new").touch(), anchors)
            self.assertTrue(result["ok"], result.get("error"))
            self.assertTrue(result["workspace_audit"]["truncated"])
            self.assertIs(result["workspace_audit"]["scope_truncated"], False)
            for name in ("A/.cache/file", "A/nested/.hidden/state", ".hidden/state", "top.txt", "B/.check/input"):
                with self.subTest(name=name):
                    path = wd/name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    result = self._review_with_edit(wd, root/"state", lambda:path.write_text("different", "utf8"), anchors)
                    self.assertTrue(result["scope_failed"])
            # The same incomplete coverage in a protected tree fails even without a diff.
            with mock.patch.object(bc, "_MAX_NON_GIT_SCAN_FILES", 1):
                result = self._review_with_edit(wd, root/"state", lambda:None, anchors)
                self.assertTrue(result["workspace_audit"]["scope_truncated"])
                self.assertTrue(result["scope_failed"])

    def test_review_git_root_preserves_dirty_file_fingerprint_and_rejects_lost_audit(self):
        with RetryingTemporaryDirectory() as temp:
            wd = Path(temp).resolve()
            subprocess.run(["git", "init", "-q", str(wd)], check=True, capture_output=True)
            (wd/"A").mkdir()
            path = wd/"A/draft.txt"
            path.write_text("before", "utf8")
            stamp = path.stat()
            before = bc.snapshot_workspace(wd, priority_dirs={"A"})
            (wd/"B/.cache").mkdir(parents=True)
            (wd/"B/.cache/font").touch()
            audit = bc.diff_workspace_snapshot(wd, before)
            self.assertEqual(audit["mode"], "git")
            self.assertFalse(team.actual_changes(wd, audit, review_anchors=["A/draft.txt"],
                                                 sandbox="read-only", touched=0))
            path.write_text("edited", "utf8")
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            audit = bc.diff_workspace_snapshot(wd, before)
            self.assertIn("A/draft.txt", [entry["path"] for entry in audit["changed_files"]])
            with self.assertRaises(ValueError):
                team.actual_changes(wd, audit, review_anchors=["A/draft.txt"], sandbox="read-only", touched=0)
            with mock.patch.object(bc, "_git_root", return_value=None):
                audit = bc.diff_workspace_snapshot(wd, before)
            with self.assertRaises(ValueError):
                team.actual_changes(wd, audit, review_anchors=["A/draft.txt"], sandbox="read-only", touched=0)

    def test_review_rename_both_sides_and_deleted_siblings(self):
        with RetryingTemporaryDirectory() as temp:
            root = Path(temp).resolve()
            wd = root/"work"
            (wd/"A").mkdir(parents=True)
            (wd/"A/draft.txt").touch()
            (wd/"other/.nested").mkdir(parents=True)
            (wd/"other/.nested/old.json").touch()
            result = self._review_with_edit(wd, root/"state", lambda:(wd/"other").rename(wd/"renamed"))
            self.assertTrue(result["ok"])
            self.assertEqual(result["workspace_audit"]["isolated_changes"], 2)
            result = self._review_with_edit(wd, root/"state", lambda:(wd/"renamed").rename(root/"archived"))
            self.assertTrue(result["ok"])
            self.assertNotIn("renamed/", str(result))
            result = self._review_with_edit(wd, root/"state", lambda:(wd/"A").rename(wd/"unrelated"))
            self.assertTrue(result["scope_failed"])

    def test_review_scandir_failure_is_local_to_the_affected_tree(self):
        with RetryingTemporaryDirectory() as temp:
            wd = Path(temp).resolve()
            for name in ("A", "B", ".hidden"):
                (wd/name).mkdir()
                (wd/name/"file").touch()
            scan = os.scandir
            for blocked in ("B", "A", ".hidden"):
                def deny(path):
                    if path == wd/blocked:
                        raise PermissionError("busy")
                    return scan(path)
                for before_only in (True, False):
                    with self.subTest(blocked=blocked, before=before_only):
                        with mock.patch.object(os, "scandir", side_effect=deny if before_only else scan):
                            before = bc._snapshot_filesystem(wd, priority_dirs={"A"})
                        with mock.patch.object(os, "scandir", side_effect=scan if before_only else deny):
                            audit = bc.diff_workspace_snapshot(wd, before)
                        self.assertTrue(audit["truncated"])
                        self.assertEqual(audit["scope_truncated"], blocked != "B")
                        if blocked == "B":
                            self.assertFalse(team.actual_changes(wd, audit, review_anchors=["A/file"],
                                                                 sandbox="read-only", touched=0))
                        else:
                            with self.assertRaises(ValueError):
                                team.actual_changes(wd, audit, review_anchors=["A/file"], sandbox="read-only", touched=0)

    def test_review_does_not_enumerate_a_private_sibling_or_publish_it_after_unmarking(self):
        with RetryingTemporaryDirectory() as temp:
            root = Path(temp).resolve()
            wd = root/"work"
            (wd/"A").mkdir(parents=True)
            (wd/"A/draft.txt").touch()
            locked = wd/"private-neighbor"
            locked.mkdir()
            marker = locked/".codex-bridge-local-only"
            marker.touch()
            (locked/"unrelated.txt").touch()
            scan = os.scandir
            def guard(path):
                if path == locked and marker.exists():
                    self.fail("Enumerated a local-only sibling")
                return scan(path)
            with mock.patch.object(os, "scandir", side_effect=guard):
                result = self._review_with_edit(wd, root/"state", lambda:marker.rename(root/"retired"))
            self.assertTrue(result["ok"])
            self.assertNotIn(locked.name, str(result))
            self.assertFalse(result["workspace_audit"]["changed_files"])

    def test_incomplete_or_ambiguous_reviews_fail_closed(self):
        with RetryingTemporaryDirectory() as temp:
            wd = Path(temp).resolve()
            def check(audit):
                return team.actual_changes(wd, audit, review_anchors=["A/draft"], sandbox="read-only", touched=0)
            for extra in ({"mode":"none"}, {"mode":"git", "is_git_repo":False},
                          {"truncated":True}, {"scope_truncated":True},
                          {"changed_files":[{"path":"B/removed", "linked":True}]},
                          {"changed_files":[{"path":str(wd/"B/file")}]},
                          {"changed_files":[{"path":"B/.hidden"}, {"path":"A/also-changed"}]}):
                with self.subTest(extra=extra), self.assertRaises(ValueError):
                    check({"mode":"filesystem", "changed_files":[], **extra})
            linked = wd/"B/.hidden"
            resolve = Path.resolve
            with mock.patch.object(Path, "resolve", lambda p: wd/"A" if p == linked else resolve(p)):
                with self.assertRaises(ValueError):
                    check({"mode":"filesystem", "changed_files":[{"path":"B/.hidden"}]})
            if os.name == "nt":
                with self.assertRaises(ValueError):
                    check({"mode":"filesystem", "changed_files":[{"path":"a/.hidden"}]})
                self.assertFalse(tc.ArtifactScope(["A/draft", "B/.Hidden"]).unrelated_sibling("b/.hidden"))

    def test_models_catalog_reads_cache_and_config(self) -> None:
        with RetryingTemporaryDirectory() as td:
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
        with RetryingTemporaryDirectory() as td:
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
        with RetryingTemporaryDirectory() as td:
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
            self.assertIn("features.prefer_mxc=true", cmd_win)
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
            self.assertNotIn("features.prefer_mxc=true", cmd_posix)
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
        with RetryingTemporaryDirectory() as td:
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

        with RetryingTemporaryDirectory() as td:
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
        with RetryingTemporaryDirectory() as td:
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
        with RetryingTemporaryDirectory() as td:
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
        with RetryingTemporaryDirectory() as td:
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
        with RetryingTemporaryDirectory() as td:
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

    def test_orchestrator_gate_flags_human_facing_files_and_skips_review(self) -> None:
        with RetryingTemporaryDirectory() as td:
            wd = Path(td) / "paper_ws"
            wd.mkdir()
            state_dir = Path(td) / "state"

            real_popen = cb.subprocess.Popen

            def fake_popen(cmd, *args, **kwargs):
                if not cmd or cmd[0] != "codex":
                    return real_popen(cmd, *args, **kwargs)
                out_file = Path(cmd[cmd.index("-o") + 1])
                is_rev = "review_schema" in str(cmd) or "codex_review.schema.json" in str(cmd)
                if not is_rev:
                    (wd / "rebuttal_draft.docx").write_bytes(b"PK\x03\x04fake")
                    payload = {
                        "status": "completed",
                        "core_conclusion": "Drafted docx.",
                        "actions_taken": ["generated docx"],
                        "key_metrics": [],
                        "artifacts": [{"path": "rebuttal_draft.docx", "kind": "report", "description": "draft"}],
                        "verification": {"verified": True, "method": "mock", "outcome": "ok"},
                        "assumptions_and_limits": [],
                        "blockers": [],
                        "next_options": [],
                    }
                else:
                    payload = {
                        "verdict": "approve",
                        "summary": "Audit passed.",
                        "blocking_issues": [],
                        "advisory_notes": [],
                        "checked_items": ["eq 1-6"],
                    }
                out_file.write_text(json.dumps(payload), encoding="utf-8")
                events = "\n".join(
                    [
                        json.dumps({"type": "thread.started", "thread_id": "sess-gate-1"}),
                        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}}),
                    ]
                )
                return FakePopen(events)

            with mock.patch.object(cb, "load_user_config", return_value={}), mock.patch.object(
                cb, "find_codex_binary", return_value="codex"
            ), mock.patch.object(cb.subprocess, "Popen", side_effect=fake_popen):
                # Capture stdout JSON for run vs review
                buf_run = io.StringIO()
                with mock.patch("sys.stdout", buf_run):
                    rc_run = cb.main(
                        ["run", "--workdir", str(wd), "--state-dir", str(state_dir), "--name", "doc-draft", "--prompt", "Draft"]
                    )
                self.assertEqual(rc_run, 0)
                env_run = json.loads(buf_run.getvalue())
                gate_run = env_run["orchestrator_gate"]
                self.assertTrue(gate_run["requires_gemini_review"])
                self.assertTrue(gate_run["requires_gemini_final_authoring"])
                self.assertEqual(gate_run["human_facing_files"], ["rebuttal_draft.docx"])

                buf_rev = io.StringIO()
                with mock.patch("sys.stdout", buf_rev):
                    rc_rev = cb.main(
                        ["review", "--workdir", str(wd), "--state-dir", str(state_dir), "--name", "audit-only", "--prompt", "Audit"]
                    )
                self.assertEqual(rc_rev, 0)
                env_rev = json.loads(buf_rev.getvalue())
                gate_rev = env_rev["orchestrator_gate"]
                self.assertFalse(gate_rev["requires_gemini_review"])
                self.assertFalse(gate_rev["requires_gemini_final_authoring"])

    def test_stop_quality_gate_hook_enforces_inspection_authoring_and_recheck(self) -> None:
        hooks_dir = REPO_ROOT / "hooks"
        sys.path.insert(0, str(hooks_dir))
        import quality_gate as qg  # noqa: E402

        def _make_codex_turn(extra_entries: list[dict], *, subcmd: str = "run", changed_file: str = "reply.docx") -> list[dict]:
            result_json = json.dumps(
                {
                    "ok": True,
                    "call_id": "c-1",
                    "orchestrator_gate": {
                        "requires_gemini_review": subcmd != "review",
                        "human_facing_files": [changed_file] if changed_file.endswith(".docx") else [],
                    },
                    "workspace_audit": {"changed_files": [{"path": changed_file, "status": "added"}]},
                }
            )
            return [
                {"step_index": 1, "source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "Do task"},
                {
                    "step_index": 2,
                    "source": "MODEL",
                    "type": "PLANNER_RESPONSE",
                    "tool_calls": [
                        {
                            "name": "run_command",
                            "args": {"CommandLine": f'"python codex_bridge.py {subcmd} --workdir . --prompt hi"'},
                        }
                    ],
                },
                {"step_index": 3, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "content": result_json},
            ] + extra_entries

        # 1. Read-only review never triggers gate
        self.assertFalse(qg.evaluate_transcript(_make_codex_turn([], subcmd="review"))["triggered"])

        # 2. Uninspected Codex run -> BLOCKED
        res_uninspected = qg.evaluate_transcript(_make_codex_turn([]))
        self.assertTrue(res_uninspected["triggered"])
        self.assertEqual(res_uninspected["decision"], "continue")
        self.assertIn("Independent Inspection", res_uninspected["reason"])
        self.assertIn("Final-Authoring Pass", res_uninspected["reason"])

        # 3. Inspected human-facing docx WITHOUT Gemini final rewrite -> BLOCKED
        res_no_rewrite = qg.evaluate_transcript(
            _make_codex_turn(
                [
                    {
                        "step_index": 4,
                        "source": "MODEL",
                        "type": "PLANNER_RESPONSE",
                        "tool_calls": [{"name": "read_file", "args": {"Path": '"reply.docx"'}}],
                    }
                ]
            )
        )
        self.assertTrue(res_no_rewrite["triggered"])
        self.assertIn("Final-Authoring Pass", res_no_rewrite["reason"])

        # 4. Inspected + edited WITHOUT regression re-check -> BLOCKED
        res_no_recheck = qg.evaluate_transcript(
            _make_codex_turn(
                [
                    {
                        "step_index": 4,
                        "source": "MODEL",
                        "type": "PLANNER_RESPONSE",
                        "tool_calls": [{"name": "read_file", "args": {"Path": '"reply.docx"'}}],
                    },
                    {
                        "step_index": 5,
                        "source": "MODEL",
                        "type": "PLANNER_RESPONSE",
                        "tool_calls": [{"name": "write_file", "args": {"Path": '"rebuild_reply.py"'}}],
                    },
                ]
            )
        )
        self.assertTrue(res_no_recheck["triggered"])
        self.assertIn("Regression Re-Check", res_no_recheck["reason"])

        # 5. Full Stage 3-5 (inspect + Gemini rewrite + post-edit verification) -> PASS
        res_pass = qg.evaluate_transcript(
            _make_codex_turn(
                [
                    {
                        "step_index": 4,
                        "source": "MODEL",
                        "type": "PLANNER_RESPONSE",
                        "tool_calls": [{"name": "read_file", "args": {"Path": '"reply.docx"'}}],
                    },
                    {
                        "step_index": 5,
                        "source": "MODEL",
                        "type": "PLANNER_RESPONSE",
                        "tool_calls": [
                            {"name": "write_file", "args": {"Path": '"rebuild_reply.py"'}},
                            {"name": "run_command", "args": {"CommandLine": '"python rebuild_reply.py"'}},
                        ],
                    },
                    {
                        "step_index": 6,
                        "source": "MODEL",
                        "type": "PLANNER_RESPONSE",
                        "tool_calls": [{"name": "read_file", "args": {"Path": '"preview.pdf"'}}],
                    },
                ]
            )
        )
        self.assertFalse(res_pass["triggered"])

        # 6. Pure backend code inspected & verified -> PASS without forced fake edit
        res_code_ok = qg.evaluate_transcript(
            _make_codex_turn(
                [
                    {
                        "step_index": 4,
                        "source": "MODEL",
                        "type": "PLANNER_RESPONSE",
                        "tool_calls": [
                            {"name": "read_file", "args": {"Path": '"solver.py"'}},
                            {"name": "run_command", "args": {"CommandLine": '"python -m unittest"'}},
                        ],
                    }
                ],
                changed_file="solver.py",
            )
        )
        self.assertFalse(res_code_ok["triggered"])

        # 7. Hook payload guards: continuationActive=True or fullyIdle=False ALWAYS return {}
        with RetryingTemporaryDirectory() as td:
            tp = Path(td) / "transcript.jsonl"
            tp.write_text("\n".join(json.dumps(e) for e in _make_codex_turn([])), encoding="utf-8")
            self.assertEqual(
                qg.handle_hook_payload(
                    {
                        "terminationReason": "NO_TOOL_CALL",
                        "fullyIdle": False,
                        "continuationActive": False,
                        "transcriptPath": str(tp),
                    }
                ),
                {},
            )
            self.assertEqual(
                qg.handle_hook_payload(
                    {
                        "terminationReason": "NO_TOOL_CALL",
                        "fullyIdle": True,
                        "continuationActive": True,
                        "transcriptPath": str(tp),
                    }
                ),
                {},
            )
            blocked = qg.handle_hook_payload(
                {
                    "terminationReason": "NO_TOOL_CALL",
                    "fullyIdle": True,
                    "continuationActive": False,
                    "transcriptPath": str(tp),
                }
            )
            self.assertEqual(blocked.get("decision"), "continue")

            # Layer 2 anti-loop: executionNum >= 2 ALWAYS returns {}
            self.assertEqual(
                qg.handle_hook_payload(
                    {
                        "terminationReason": "NO_TOOL_CALL",
                        "fullyIdle": True,
                        "continuationActive": False,
                        "executionNum": 2,
                        "transcriptPath": str(tp),
                    }
                ),
                {},
            )

    def test_quality_gate_regression_fixes_false_positives_bypasses_truncation_and_pretool(self) -> None:
        hooks_dir = REPO_ROOT / "hooks"
        if str(hooks_dir) not in sys.path:
            sys.path.insert(0, str(hooks_dir))
        import quality_gate as qg  # noqa: E402

        # 1. Strict first-positional subcommand parser: never false-trigger on read-only or inline scripts
        for benign_cmd in (
            'python codex_bridge.py review --workdir . --prompt "check why the previous run failed"',
            'python codex_bridge.py show --session fork-exp',
            'python codex_bridge.py list --workdir "D:\\my-run-dir"',
            'python codex_bridge.py cleanup --session test-resume',
            "python -c \"print('python codex_bridge.py run --prompt hi')\"",
            "@'\npython codex_bridge.py run --prompt hi\n'@ | python -",
        ):
            self.assertIsNone(
                qg._extract_codex_write_subcmd({"name": "run_command", "args": {"CommandLine": benign_cmd}}),
                f"Should not treat as write subcommand: {benign_cmd}",
            )

        self.assertEqual(
            qg._extract_codex_write_subcmd(
                {"name": "run_command", "args": {"CommandLine": 'python "C:\\p\\codex_bridge.py" resume --session s1 --prompt "ok"'}}
            )["subcmd"],
            "resume",
        )

        # 2. Layer 3 transcript-count anti-loop guard: never block twice for the same Codex call
        entries_already_blocked = [
            {"step_index": 1, "type": "USER_INPUT", "content": "task"},
            {
                "step_index": 2,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": "python codex_bridge.py run --prompt x"}}],
            },
            {
                "step_index": 3,
                "type": "GENERIC",
                "content": '{"ok": true, "call_id": "c1", "orchestrator_gate": {"human_facing_files": ["reply.docx"]}}',
            },
            {
                "step_index": 4,
                "type": "SYSTEM_MESSAGE",
                "content": "Stop hook blocked termination: [codex-bridge quality gate] missing stage 3",
            },
        ]
        loop_res = qg.evaluate_transcript(entries_already_blocked, allow_telemetry_fallback=False)
        self.assertFalse(loop_res["triggered"])
        self.assertTrue(loop_res.get("loop_guarded"))

        # 3. Unrelated scratch edit + trivial `echo ok` CANNOT bypass Stage 3 or Stage 5
        entries_bypass = [
            {"step_index": 1, "type": "USER_INPUT", "content": "rewrite"},
            {
                "step_index": 2,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": "python codex_bridge.py run --prompt x"}}],
            },
            {
                "step_index": 3,
                "type": "GENERIC",
                "content": '{"ok": true, "call_id": "c2", "orchestrator_gate": {"human_facing_files": ["rebuttal.docx"]}, "workspace_audit": {"changed_files": [{"path": "rebuttal.docx", "status": "modified"}]}}',
            },
            {
                "step_index": 4,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {"name": "write_file", "args": {"Path": "D:/work/scratch/note.txt"}},
                    {"name": "run_command", "args": {"CommandLine": "echo ok"}},
                ],
            },
        ]
        bypass_res = qg.evaluate_transcript(entries_bypass, allow_telemetry_fallback=False)
        self.assertTrue(bypass_res["triggered"])
        self.assertIn("Independent Inspection", bypass_res["reason"])
        self.assertIn("Final-Authoring Pass", bypass_res["reason"])

        # 4. Same-step build script cannot masquerade as post-edit regression re-check
        entries_same_step = [
            {"step_index": 1, "type": "USER_INPUT", "content": "rewrite"},
            {
                "step_index": 2,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": "python codex_bridge.py run --prompt x"}}],
            },
            {
                "step_index": 3,
                "type": "GENERIC",
                "content": '{"ok": true, "call_id": "c3", "orchestrator_gate": {"human_facing_files": ["rebuttal.docx"]}}',
            },
            {
                "step_index": 4,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "read_file", "args": {"Path": "rebuttal.docx"}}],
            },
            {
                "step_index": 5,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {"name": "write_file", "args": {"Path": "build_docx.py"}},
                    {"name": "run_command", "args": {"CommandLine": "python build_docx.py"}},
                ],
            },
        ]
        same_step_res = qg.evaluate_transcript(entries_same_step, allow_telemetry_fallback=False)
        self.assertTrue(same_step_res["triggered"])
        self.assertIn("Regression Re-Check", same_step_res["reason"])

        # 5. Direct CLI regeneration of binary .docx + later step verification PASSES cleanly
        entries_cli_rewrite = [
            {"step_index": 1, "type": "USER_INPUT", "content": "rewrite"},
            {
                "step_index": 2,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": "python codex_bridge.py run --prompt x"}}],
            },
            {
                "step_index": 3,
                "type": "GENERIC",
                "content": '{"ok": true, "call_id": "c4", "orchestrator_gate": {"human_facing_files": ["rebuttal.docx"]}}',
            },
            {
                "step_index": 4,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": "python rewrite_rebuttal.py"}}],
            },
            {
                "step_index": 5,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "read_file", "args": {"Path": "rebuttal_preview.png"}}],
            },
        ]
        self.assertFalse(qg.evaluate_transcript(entries_cli_rewrite, allow_telemetry_fallback=False)["triggered"])

        # 6. Truncated compact transcript resolves human_facing_files from sibling transcript_full.jsonl
        with RetryingTemporaryDirectory() as td:
            logs_dir = Path(td)
            compact_tp = logs_dir / "transcript.jsonl"
            full_tp = logs_dir / "transcript_full.jsonl"
            compact_entries = [
                {"step_index": 1, "type": "USER_INPUT", "content": "task"},
                {
                    "step_index": 2,
                    "type": "PLANNER_RESPONSE",
                    "tool_calls": [{"name": "run_command", "args": {"CommandLine": "python codex_bridge.py run --prompt x"}}],
                },
                {"step_index": 3, "type": "GENERIC", "truncated_fields": ["content"], "content": "truncated..."},
                {
                    "step_index": 4,
                    "type": "PLANNER_RESPONSE",
                    "tool_calls": [{"name": "read_file", "args": {"Path": "draft.md"}}],
                },
            ]
            full_entries = list(compact_entries)
            full_entries[2] = {
                "step_index": 3,
                "type": "GENERIC",
                "content": '{"ok": true, "call_id": "c5", "orchestrator_gate": {"human_facing_files": ["draft.md"]}}',
            }
            compact_tp.write_text("\n".join(json.dumps(e) for e in compact_entries), encoding="utf-8")
            full_tp.write_text("\n".join(json.dumps(e) for e in full_entries), encoding="utf-8")
            trunc_res = qg.handle_hook_payload(
                {
                    "hookEventName": "Stop",
                    "terminationReason": "NO_TOOL_CALL",
                    "fullyIdle": True,
                    "continuationActive": False,
                    "transcriptPath": str(compact_tp),
                }
            )
            self.assertEqual(trunc_res.get("decision"), "continue")
            self.assertIn("draft.md", trunc_res.get("reason", ""))

        # 7. PreToolUse guard MUST explicitly return {"decision": "allow"} on every pass-through
        # (Antigravity rejects {} with an empty-reason denial) and leave unbound prose work to the director
        allow_plain = qg.handle_hook_payload(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "python --version"},
                },
            }
        )
        self.assertEqual(allow_plain, {"decision": "allow"})

        prose_res = qg.handle_hook_payload(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "name": "run_command",
                    "args": {
                        "CommandLine": 'python codex_bridge.py run --workdir . --prompt "重写审稿回信 response_letter.docx 全文"'
                    },
                },
            }
        )
        self.assertEqual(prose_res, {"decision": "allow"})

        allow_review = qg.handle_hook_payload(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "name": "run_command",
                    "args": {
                        "CommandLine": 'python codex_bridge.py review --workdir . --prompt "只读审计审稿回信 response_letter.docx 中的技术数据"'
                    },
                },
            }
        )
        self.assertEqual(allow_review, {"decision": "allow"})

        allow_plot = qg.handle_hook_payload(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "name": "run_command",
                    "args": {
                        "CommandLine": 'python codex_bridge.py run --workdir . --prompt "为回复审稿人用 matplotlib 画图 Fig2.png 并导出 SVG"'
                    },
                },
            }
        )
        self.assertEqual(allow_plot, {"decision": "allow"})

        # Malformed PreToolUse stdin must still fail open with explicit {"decision": "allow"}
        buf_malformed = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("{not-valid-json")), mock.patch("sys.stdout", buf_malformed):
            rc_pre = qg.main(["--event", "pre-tool-use"])
        self.assertEqual(rc_pre, 0)
        self.assertEqual(json.loads(buf_malformed.getvalue()), {"decision": "allow"})

        buf_malformed_auto = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO('{"hookEventName":"PreToolUse", broken')), mock.patch(
            "sys.stdout", buf_malformed_auto
        ):
            rc_auto = qg.main([])
        self.assertEqual(rc_auto, 0)
        self.assertEqual(json.loads(buf_malformed_auto.getvalue()), {"decision": "allow"})

    def test_install_global_plugin_packages_rules_and_hooks(self) -> None:
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        import install_global as ig  # noqa: E402

        with RetryingTemporaryDirectory() as td:
            target = Path(td) / "codex-bridge"
            ig.install_plugin(target, force=True)
            self.assertTrue((target / "plugin.json").is_file())
            self.assertTrue((target / "rules" / "AGENTS.md").is_file())
            self.assertTrue((target / "hooks.json").is_file())
            self.assertTrue((target / "hooks" / "quality_gate.py").is_file())
            self.assertTrue((target / "skills" / "antigravity-codex-bridge" / "SKILL.md").is_file())
            self.assertTrue((target / "skills" / "antigravity-codex-bridge" / "scripts" / "context_sync.py").is_file())

    def test_install_plugin_cleans_legacy_skill_dir_without_sweeping_user_files(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "install_global_upgrade_check",
            REPO_ROOT / "scripts" / "install_global.py",
        )
        assert spec and spec.loader
        ig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ig)

        with RetryingTemporaryDirectory() as td:
            target = Path(td) / "codex-bridge"
            legacy_scripts = target / "skills" / "codex-bridge" / "scripts"
            (legacy_scripts / "__pycache__").mkdir(parents=True)
            (target / "hooks").mkdir(parents=True)
            (target / "plugin.json").write_text('{"name": "codex-bridge"}', encoding="utf-8")
            (target / "skills" / "codex-bridge" / "SKILL.md").write_text("---\nname: codex-bridge\n---\n", encoding="utf-8")
            (legacy_scripts / "codex_bridge.py").write_text("# legacy\n", encoding="utf-8")
            (legacy_scripts / "__pycache__" / "codex_bridge.cpython-312.pyc").write_bytes(b"pyc")
            user_hook_note = target / "hooks" / "keep.txt"
            user_hook_note.write_text("keep", encoding="utf-8")

            ig.install_plugin(target, force=True)
            self.assertTrue((target / "skills" / "antigravity-codex-bridge" / "SKILL.md").is_file())
            self.assertFalse((target / "skills" / "codex-bridge").exists())
            self.assertEqual(user_hook_note.read_text(encoding="utf-8"), "keep")

        with RetryingTemporaryDirectory() as td:
            target = Path(td) / "codex-bridge"
            legacy_root = target / "skills" / "codex-bridge"
            legacy_root.mkdir(parents=True)
            (target / "plugin.json").write_text('{"name": "codex-bridge"}', encoding="utf-8")
            (legacy_root / "SKILL.md").write_text("---\nname: codex-bridge\n---\n", encoding="utf-8")
            custom_file = legacy_root / "custom_note.txt"
            custom_file.write_text("do not delete", encoding="utf-8")

            ig.install_plugin(target, force=True)
            self.assertTrue((target / "skills" / "antigravity-codex-bridge" / "SKILL.md").is_file())
            self.assertFalse((legacy_root / "SKILL.md").exists())
            self.assertEqual(custom_file.read_text(encoding="utf-8"), "do not delete")


if __name__ == "__main__":
    unittest.main()
