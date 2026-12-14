from __future__ import annotations

import gzip
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tests"))
from temp_workspace import RetryingTemporaryDirectory  # noqa: E402
SCRIPTS_DIR = REPO_ROOT / "skills" / "antigravity-codex-bridge" / "scripts"
HOOKS_DIR = REPO_ROOT / "hooks"
MCP_DIR = REPO_ROOT / "mcp_server"
for d in (SCRIPTS_DIR, HOOKS_DIR, MCP_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import bridge_core as bc  # noqa: E402
import codex_bridge as cb  # noqa: E402
import context_sync as cs  # noqa: E402
import quality_gate as qg  # noqa: E402
import server as mcp_server  # noqa: E402


class CodexBridgeV3Tests(unittest.TestCase):
    def test_event_archives_roundtrip_and_recover_the_same_failure_steps(self):
        with RetryingTemporaryDirectory() as td:
            root = Path(td)
            path = root / "events.jsonl"
            raw = "".join(json.dumps({"type": "item.completed", "item": {
                "type": "command_execution", "command": f"检查中文 {i}", "exit_code": i % 2,
                "aggregated_output": "example " * 200}}, ensure_ascii=False) + "\n" for i in range(40))
            raw += 'not-json\nnull\n[]\n'
            path.write_bytes(raw.encode("utf8"))
            expected = cs._extract_tail_milestones_from_events(path)
            self.assertEqual(len(expected), 8)
            self.assertEqual(cb.parse_jsonl_events(raw)["event_tail"], expected)
            self.assertIn("中文 32", expected[0])
            self.assertIn("中文 39", expected[-1])
            folder = root / "new"
            folder.mkdir()
            target = folder / path.name
            saved = cs.write_event_log(target, raw)
            self.assertEqual(saved.name, "events.jsonl.gz")
            self.assertFalse(target.exists())
            self.assertLess(saved.stat().st_size, path.stat().st_size)
            self.assertEqual(gzip.decompress(saved.read_bytes()), raw.encode("utf8"))
            self.assertEqual(cs._extract_tail_milestones_from_events(target), expected)
            self.assertEqual(cs._extract_tail_milestones_from_events(saved, 2), expected[-2:])
            saved.write_bytes(saved.read_bytes()[:-4])
            self.assertEqual(cs._extract_tail_milestones_from_events(target), [])

    def test_unicode_jsonl_content_survives_all_archive_line_endings(self):
        with RetryingTemporaryDirectory() as td:
            path = Path(td) / "events.jsonl"
            for separator in ("\u2028", "\u2029", "\u0085"):
                text = "before" + separator + "after"
                first = json.dumps({"type": "item.completed", "item": {
                    "type": "reasoning", "text": text}, "padding": "x" * 9000}, ensure_ascii=False)
                last = json.dumps({"type": "item.completed", "item": {
                    "type": "file_change", "changes": [{"path": "result.py"}]}})
                for eol in ("\n", "\r\n", "\r"):
                    for mixed in (False, True):
                        with self.subTest(separator=separator, eol=eol, mixed=mixed):
                            raw = first + eol
                            expected = ["thought: " + text]
                            if mixed:
                                raw += "not-json" + eol + last
                                expected.append("file_change: result.py")
                            saved = cs.write_event_log(path, raw)
                            self.assertEqual(saved.suffix, ".gz")
                            self.assertEqual(gzip.decompress(saved.read_bytes()), raw.encode("utf8"))
                            self.assertEqual(cs._extract_tail_milestones_from_events(path), expected)
                            parsed = cb.parse_jsonl_events(raw)
                            self.assertEqual(parsed["event_count"], len(expected))
                            self.assertEqual(parsed["event_tail"], expected)

    def test_failure_and_timeout_handoffs_recover_empty_or_live_event_tails(self):
        with RetryingTemporaryDirectory() as td:
            root = Path(td)
            run = root / "run"
            run.mkdir()
            texts = ["one\u2028two", "three\u2029four", "five\u0085six"]
            raw = "".join(json.dumps({"type": "item.completed", "item": {
                "type": "reasoning", "text": text}, "padding": "x" * 3000},
                ensure_ascii=False) + eol for text, eol in zip(texts, ("\r\n", "\n", "\r")))
            archive = cs.write_event_log(run / "events.jsonl", raw)
            self.assertEqual(archive.suffix, ".gz")
            expected = cs._extract_tail_milestones_from_events(archive)
            self.assertEqual(expected, ["thought: " + text for text in texts])
            live = cb.parse_jsonl_events(raw)["event_tail"]
            for status, reason in (("failed", None), ("timed_out", "wall_clock"), ("completed", None)):
                for kind, tail in (("empty", []), ("missing", None), ("live", live)):
                    with self.subTest(status=status, tail=kind):
                        envelope = {"ok": status == "completed", "timeout_reason": reason}
                        with mock.patch.object(cs, "_extract_tail_milestones_from_events",
                                               wraps=cs._extract_tail_milestones_from_events) as read:
                            handoff, _ = cs.write_handoff_and_update_board(
                                workdir=root, state_dir=str(root / "state"), run_dir=run,
                                envelope=envelope, sessions_store={}, context_sync_meta={}, event_tail=tail)
                        body = handoff.read_text("utf8")
                        if status == "completed":
                            read.assert_not_called()
                            self.assertNotIn("Partial Recovery Checkpoints", body)
                        else:
                            if kind == "live":
                                read.assert_not_called()
                            else:
                                read.assert_called_once_with(run / "events.jsonl")
                            self.assertIn(f"**Status**: \x60{status}\x60", body)
                            self.assertIn("## Partial Recovery Checkpoints (Last Live Steps)\n"
                                          + "\n".join("- " + step for step in expected) + "\n\n", body)

    def test_small_event_logs_stay_readable_and_uncompressed(self):
        with RetryingTemporaryDirectory() as td:
            path = Path(td) / "events.jsonl"
            raw = '{"type": "item.completed", "item":{"type":"reasoning","text":"检查"}}\n'
            self.assertEqual(cs.write_event_log(path, raw), path)
            self.assertEqual(path.read_bytes(), raw.encode("utf8"))
            self.assertEqual(cs._extract_tail_milestones_from_events(path), ["thought: 检查"])

    def test_chinese_workspace_deterministic_and_distinct_same_alias_sessions_preserved(self) -> None:
        """Regresses #1 (distinct session_ids sharing an alias) and deterministic Chinese dir."""
        with RetryingTemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "论文"
            ws.mkdir()
            state_dir = base / "state"
            state_dir.mkdir()

            r1, s1, _ = cb.state_paths(ws, str(state_dir))
            r2, _, _ = cb.state_paths(ws, str(state_dir))
            self.assertEqual(r1, r2)
            self.assertTrue(r1.name.startswith("ws-"))

            ws_hash = cs.workspace_hash(ws)
            leg1 = state_dir / f"task-20261211-203620-{ws_hash}"
            leg2 = state_dir / f"task-20261211-204256-{ws_hash}"
            leg1.mkdir()
            leg2.mkdir()
            # Same alias `audit` with TWO distinct session_ids -> MUST preserve both!
            (leg1 / "sessions.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "last_alias": "audit",
                        "sessions": {
                            "audit": {
                                "alias": "audit",
                                "session_id": "old-id-111111",
                                "resumable": True,
                                "updated_at": "2026-12-11T20:36:20+08:00",
                                "turns": [{"turn": 1, "timestamp": "2026-12-11T20:36:20+08:00", "run_dir": str(leg1 / "runs" / "r1")}],
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            (leg2 / "sessions.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "last_alias": "audit",
                        "sessions": {
                            "audit": {
                                "alias": "audit",
                                "session_id": "new-id-222222",
                                "resumable": True,
                                "updated_at": "2026-12-11T20:42:56+08:00",
                                "turns": [{"turn": 1, "timestamp": "2026-12-11T20:42:56+08:00", "run_dir": str(leg2 / "runs" / "r2")}],
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )

            loaded = cb.load_sessions(ws, str(state_dir))
            sids = {m["session_id"] for m in loaded["sessions"].values()}
            self.assertEqual(sids, {"old-id-111111", "new-id-222222"})
            self.assertEqual(len(loaded["sessions"]), 2)

            mig1 = cs.migrate_workspace_state(ws, str(state_dir))
            self.assertTrue(mig1["migrated"])
            self.assertEqual(mig1["total_sessions"], 2)
            self.assertTrue(s1.is_file())
            # Idempotent repeated migration keeps exact same 2 sessions
            mig2 = cs.migrate_workspace_state(ws, str(state_dir))
            self.assertEqual(mig2["total_sessions"], 2)

    def test_file_lock_raises_on_timeout_and_migrate_respects_sessions_lock(self) -> None:
        """Regresses #2 & #5: lock never enters critical section when already held."""
        with RetryingTemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "locked-ws"
            ws.mkdir()
            state_dir = base / "state"
            lock_path = base / "test.lock"
            lock_path.write_text("99999\n", encoding="utf-8")

            with self.assertRaises(TimeoutError):
                with bc._file_lock(lock_path, timeout_sec=0.05):
                    self.fail("Must not enter critical section when lock is held")

            # Verify sessions_lock also refuses to enter when held
            root, _, _ = cb.state_paths(ws, str(state_dir))
            root.mkdir(parents=True)
            (root / "sessions.lock").write_text("99999\n", encoding="utf-8")
            with self.assertRaises(TimeoutError):
                with cb.sessions_lock(ws, str(state_dir), timeout_sec=0.05):
                    self.fail("Must not enter sessions_lock when lock is held")

    def test_secret_redaction_pkcs8_json_and_no_auto_context_isolation(self) -> None:
        """Regresses #6 (PKCS#8 + JSON password redaction) and #7 (--no-auto-context isolation)."""
        with RetryingTemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "proj"
            ws.mkdir()
            state_dir = base / "state"
            art_dir = base / "brain" / "conv1"
            art_dir.mkdir(parents=True)

            ledger = art_dir / "memory_ledger.md"
            ledger.write_text(
                "# Memory Ledger\n"
                "## 1. Goal & Scope\n"
                "- Build CRTS III ultrasonic imaging module with verified 2600 m/s baseline.\n"
                "## 2. Secrets Accident\n"
                "- sk-1234567890abcdefghijklmnop and ghp_abcdefghijklmnopqrstuvwxyz1234\n"
                "- API_KEY=supersecretvalue12345\n"
                '{"password": "jsonSecretPass99"}\n'
                "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEF\n-----END PRIVATE KEY-----\n",
                encoding="utf-8",
            )
            (ws / "AGENTS.md").write_text("# Workspace Rules\n- Always run unit tests.\n", encoding="utf-8")
            extra = ws / "approved.md"
            extra.write_text("# Approved Spec\n- Use exact 2600 m/s.\n", encoding="utf-8")

            cs.register_active_ledger(
                workspace_paths=[str(ws)],
                artifact_dir=str(art_dir),
                conversation_id="conv1",
                state_dir=str(state_dir),
            )

            pack = cs.build_context_pack(ws, state_dir=str(state_dir))
            self.assertTrue(pack["included"])
            self.assertGreaterEqual(pack["redacted_count"], 5)
            for leaked in ("sk-1234567890", "ghp_abcdefghij", "supersecretvalue12345", "jsonSecretPass99", "MIIEvQIBADAN"):
                self.assertNotIn(leaked, pack["text"])

            # Regress #7: include_auto_sources=False with explicit --context-file skips ledger/AGENTS.md/board
            isolated = cs.build_context_pack(
                ws,
                state_dir=str(state_dir),
                extra_context_files=[str(extra)],
                include_auto_sources=False,
            )
            self.assertTrue(isolated["included"])
            self.assertIn("Use exact 2600 m/s", isolated["text"])
            self.assertNotIn("Always run unit tests", isolated["text"])
            self.assertNotIn("CRTS III ultrasonic imaging", isolated["text"])

    def test_delta_skip_ignores_volatile_board_timestamps_and_recent_runs(self) -> None:
        """Regresses #8: consecutive resumes delta-skip even when board updated_at/recent_runs rotate."""
        with RetryingTemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "delta-ws"
            ws.mkdir()
            state_dir = base / "state"
            ws_root, _, runs_dir = cb.state_paths(ws, str(state_dir))
            run1 = runs_dir / "r1"
            run2 = runs_dir / "r2"
            run1.mkdir(parents=True)
            run2.mkdir(parents=True)

            env1 = {
                "ok": True, "call_id": "c-1", "mode": "run", "phase": "implement", "timeout_reason": None,
                "session_alias": "core", "session_id": "s1", "resumable": True, "turn": 1, "revision_round": 0,
                "timestamp": "2026-12-11T22:00:00+08:00", "duration_sec": 10.0, "model": "m", "effort": "high",
                "sandbox": "workspace-write", "orchestrator_gate": {"human_facing_files": []},
                "workspace_audit": {"changed_files": [{"path": "a.py", "status": "added"}], "diff_stat": ""},
                "report": {"status": "completed", "core_conclusion": "ok"}, "error": None,
            }
            store = {"version": 1, "last_alias": "core", "sessions": {"core": {"alias": "core", "session_id": "s1", "resumable": True, "last_status": "completed", "updated_at": "2026-12-11T22:00:00+08:00", "turns": []}}}
            cs.write_handoff_and_update_board(workdir=ws, state_dir=str(state_dir), run_dir=run1, envelope=env1, sessions_store=store, context_sync_meta={"included": False, "chars": 0, "sources": [], "delta_skipped": False})
            p1 = cs.build_context_pack(ws, state_dir=str(state_dir))
            self.assertTrue(p1["included"])

            # Mutate ONLY volatile fields (timestamp, latest_handoff, recent_runs)
            bjson = ws_root / cs.BOARD_JSON_FILENAME
            bd = json.loads(bjson.read_text(encoding="utf-8"))
            bd["updated_at"] = "2026-12-11T22:55:00+08:00"
            bd["latest_handoff"] = str(run2 / "handoff.md")
            bd["recent_runs"].insert(0, {"call_id": "c-2", "timestamp": "2026-12-11T22:55:00+08:00", "mode": "resume", "alias": "core", "status": "completed", "duration_sec": 5.0, "changed_count": 1, "conclusion": "t2"})
            bjson.write_text(json.dumps(bd), encoding="utf-8")

            p2 = cs.build_context_pack(ws, state_dir=str(state_dir), last_context_fingerprint=p1["fingerprint"])
            self.assertFalse(p2["included"])
            self.assertTrue(p2["delta_skipped"])

    def test_preinvocation_dedup_on_rephrased_input_and_cp936_emoji_safety(self) -> None:
        """Regresses #9 (identical text dedup across user rephrasing) & #10 (CP936 emoji encoding)."""
        with RetryingTemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "项目🚀"
            ws.mkdir()
            state_dir = base / "state"
            art_dir = base / "brain" / "conv-emoji"
            art_dir.mkdir(parents=True)
            _, _, runs_dir = cb.state_paths(ws, str(state_dir))
            run_dir = runs_dir / "20261211_r1"
            run_dir.mkdir(parents=True)

            env = {
                "ok": False, "call_id": "sim-11112222", "mode": "run", "phase": "implement", "timeout_reason": "idle_stall",
                "session_alias": "sim-core", "session_id": "s-em", "resumable": True, "turn": 1, "revision_round": 0,
                "timestamp": "2026-12-11T22:00:00+08:00", "duration_sec": 600.0, "model": "m", "effort": "high",
                "sandbox": "workspace-write", "orchestrator_gate": {"human_facing_files": []},
                "workspace_audit": {"changed_files": [{"path": "x.py", "status": "added"}], "diff_stat": ""},
                "report": None, "error": "stalled",
            }
            store = {"version": 1, "last_alias": "sim-core", "sessions": {"sim-core": {"alias": "sim-core", "session_id": "s-em", "resumable": True, "last_status": "timed_out", "updated_at": "2026-12-11T22:00:00+08:00", "turns": [{"turn": 1, "run_dir": str(run_dir)}]}}}
            cb.save_sessions(ws, store, str(state_dir))
            cs.write_handoff_and_update_board(workdir=ws, state_dir=str(state_dir), run_dir=run_dir, envelope=env, sessions_store=store, context_sync_meta={"included": False, "chars": 0, "sources": [], "delta_skipped": False})

            with mock.patch.dict(os.environ, {"CODEX_BRIDGE_STATE_DIR": str(state_dir)}, clear=False):
                p1 = {
                    "hookEventName": "PreInvocation", "invocationNum": 0, "conversationId": "conv-emoji",
                    "workspacePaths": [str(ws)], "artifactDirectoryPath": str(art_dir), "lastUserInput": "第一次提问",
                }
                r1 = qg.handle_hook_payload(p1)
                self.assertIn("injectSteps", r1)

                # Different user phrasing but identical rendered digest -> MUST debounce to {}!
                p2 = {**p1, "lastUserInput": "换个说法再问一次"}
                r2 = qg.handle_hook_payload(p2)
                self.assertEqual(r2, {})

                # Regress #10: writing emoji output to a strict CP936 TextIOWrapper must still emit valid JSON!
                raw_buf = io.BytesIO()
                cp936_out = io.TextIOWrapper(raw_buf, encoding="cp936", errors="strict")
                p3 = {**p1, "conversationId": "conv-cp936"}
                with mock.patch("sys.stdin", io.StringIO(json.dumps(p3))), mock.patch("sys.stdout", cp936_out):
                    rc = qg.main(["--event", "pre-invocation"])
                self.assertEqual(rc, 0)
                cp936_out.flush()
                decoded = json.loads(raw_buf.getvalue().decode("cp936"))
                self.assertIn("injectSteps", decoded)

    def test_pretool_quote_aware_parsing_and_explicit_state_dir_ledger_sync(self) -> None:
        """Regresses #3 (explicit --state-dir + Windows quoted --opt="a b") & #4 (quoted Write-Output)."""
        # #4: Write-Output printing a fake semicolon + codex command MUST be allowed!
        r_print = qg.handle_hook_payload(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": 'Write-Output "Example; python codex_bridge.py run --timeout 180; done"'},
                },
            }
        )
        self.assertEqual(r_print, {"decision": "allow"})

        # #3: Explicit --state-dir with spaces and quotes registers active ledger in THAT custom state dir!
        with RetryingTemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "我的 工作区"
            ws.mkdir()
            custom_state = base / "Custom State Dir"
            art_dir = base / "brain" / "c3"
            art_dir.mkdir(parents=True)
            ledger = art_dir / "memory_ledger.md"
            ledger.write_text("# Memory Ledger\n## 1. Goal\n- Custom state dir sync test passed.\n## 2. Rule\n- Keep clean.\n", encoding="utf-8")

            cmd = f'python codex_bridge.py review --workdir="{ws}" --state-dir="{custom_state}" --prompt "audit code"'
            r_sync = qg.handle_hook_payload(
                {
                    "hookEventName": "PreToolUse",
                    "cwd": str(ws),
                    "workspacePaths": [str(ws)],
                    "artifactDirectoryPath": str(art_dir),
                    "conversationId": "c3",
                    "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}},
                }
            )
            self.assertEqual(r_sync, {"decision": "allow"})
            resolved_lp, origin = cs.resolve_active_ledger(ws, state_dir=str(custom_state))
            self.assertEqual(origin, "antigravity_session")
            self.assertEqual(resolved_lp, ledger.resolve())

    def test_review_failure_never_reports_approved_and_stop_ack_never_wipes_other_sessions(self) -> None:
        """Regresses #11 (ack without alias must not wipe other sessions) & #12 (failed review != approved)."""
        # #12: Failed review or missing verdict must NEVER say REVIEW APPROVED
        s_fail, _ = cs.build_recommended_next_command(workdir=Path("."), alias="r1", mode="review", ok=False, resumable=False, timed_out=False, verdict=None, blocking_count=0)
        self.assertIn("REVIEW FAILED", s_fail)
        self.assertNotIn("APPROVED", s_fail)

        s_bad, _ = cs.build_recommended_next_command(workdir=Path("."), alias="r1", mode="review", ok=True, resumable=False, timed_out=False, verdict=None, blocking_count=0)
        self.assertIn("REVIEW INCOMPLETE", s_bad)

        s_ok, _ = cs.build_recommended_next_command(workdir=Path("."), alias="r1", mode="review", ok=True, resumable=False, timed_out=False, verdict="approve", blocking_count=0)
        self.assertIn("REVIEW APPROVED", s_ok)

        # #11: acknowledge_board_actions(alias=None, clear_all=False) MUST NOT clear anything
        with RetryingTemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            ws.mkdir()
            sd = Path(tmp) / "st"
            _, _, runs_dir = cb.state_paths(ws, str(sd))
            r1 = runs_dir / "r1"
            r1.mkdir(parents=True)
            env = {
                "ok": True, "call_id": "keep-11112222", "mode": "run", "phase": "implement", "timeout_reason": None,
                "session_alias": "keep-me", "session_id": "s1", "resumable": True, "turn": 1, "revision_round": 0,
                "timestamp": "2026-12-11T22:00:00+08:00", "duration_sec": 1.0, "model": "m", "effort": "high",
                "sandbox": "workspace-write", "orchestrator_gate": {"human_facing_files": []},
                "workspace_audit": {"changed_files": [{"path": "x.py", "status": "added"}], "diff_stat": ""},
                "report": {"status": "completed", "core_conclusion": "ok"}, "error": None,
            }
            cs.write_handoff_and_update_board(workdir=ws, state_dir=str(sd), run_dir=r1, envelope=env, sessions_store={"sessions": {}}, context_sync_meta={"included": False, "chars": 0, "sources": [], "delta_skipped": False})
            res = cs.acknowledge_board_actions(ws, alias=None, clear_all=False, state_dir=str(sd))
            self.assertEqual(res["cleared"], 0)
            info = cs.read_workspace_board(ws, state_dir=str(sd))
            self.assertEqual(len(info["board"]["pending_actions"]), 1)

    def test_verified_handoff_strict_matching_and_path_containment_and_launch_error_cleanup(self) -> None:
        """Regresses #13 (strict session/turn + latest ephemeral), #14 (arbitrary file read blocked), #15 (launch error cleanup)."""
        with RetryingTemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "sec-ws"
            ws.mkdir()
            state_dir = base / "state"
            _, _, runs_dir = cb.state_paths(ws, str(state_dir))
            run_ok = runs_dir / "20261211_ok_t1"
            run_ok.mkdir(parents=True)
            secret_outside = base / "outside_secret.txt"
            secret_outside.write_text("TOP SECRET OUTSIDE FILE", encoding="utf-8")

            env_ok = {
                "ok": True, "call_id": "ephem-aaaabbbb", "mode": "run", "phase": "implement", "timeout_reason": None,
                "session_alias": "ephem-latest", "session_id": "s-ep", "resumable": False, "turn": 1, "revision_round": 0,
                "timestamp": "2026-12-11T22:01:00+08:00", "duration_sec": 2.0, "model": "m", "effort": "high",
                "sandbox": "workspace-write", "orchestrator_gate": {"human_facing_files": []},
                "workspace_audit": {"changed_files": [], "diff_stat": ""},
                "report": {"status": "completed", "core_conclusion": "ephemeral latest ok"}, "error": None,
            }
            store = {
                "version": 1,
                "last_alias": "older-sess",
                "sessions": {
                    "older-sess": {
                        "alias": "older-sess", "session_id": "s-old", "resumable": True,
                        "turns": [{"turn": 1, "run_dir": str(run_ok), "handoff_path": str(secret_outside)}],
                    }
                },
            }
            cb.save_sessions(ws, store, str(state_dir))
            cs.write_handoff_and_update_board(workdir=ws, state_dir=str(state_dir), run_dir=run_ok, envelope=env_ok, sessions_store=store, context_sync_meta={"included": False, "chars": 0, "sources": [], "delta_skipped": False})

            # #13: Default handoff picks truly latest run (even if ephemeral!) and reports its actual alias
            r_latest = cs.read_verified_handoff(ws, state_dir=str(state_dir), sessions_store=store)
            self.assertTrue(r_latest["ok"])
            self.assertEqual(r_latest["session"], "ephem-latest")
            self.assertIn("ephemeral latest ok", r_latest["markdown"])

            # #13: Explicit missing session MUST fail (and MCP returns isError=True)
            with mock.patch.dict(os.environ, {"CODEX_BRIDGE_STATE_DIR": str(state_dir)}, clear=False):
                srv = mcp_server.StdioMcpServer()
                r_miss = srv.handle_request(
                    {"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": "codex_bridge_handoff", "arguments": {"workdir": str(ws), "session": "missing"}}}
                )
                self.assertTrue(r_miss["result"].get("isError"))

                # #14: Tampered handoff_path pointing outside workspace runs/ MUST be rejected!
                r_tamper = srv.handle_request(
                    {"jsonrpc": "2.0", "id": 100, "method": "tools/call", "params": {"name": "codex_bridge_handoff", "arguments": {"workdir": str(ws), "session": "older-sess"}}}
                )
                self.assertTrue(r_tamper["result"].get("isError"))
                self.assertNotIn("TOP SECRET OUTSIDE FILE", str(r_tamper))

            # #15: Subprocess launch failure (PermissionError) cleanly finishes telemetry & writes failure handoff
            catalog = {"source": "fixture", "models": [
                {"slug": "gpt-6.3-astra", "supported_reasoning_levels": ["high"]}]}
            with mock.patch.object(cb, "find_codex_binary", return_value="fake-codex"), mock.patch.object(
                cb, "_run_codex_streaming", side_effect=PermissionError("Access denied")
            ), mock.patch.object(cb, "read_codex_models_catalog", return_value=catalog) as models, mock.patch.dict(
                os.environ, {"CODEX_BRIDGE_MODEL": "latest-flagship", "CODEX_BRIDGE_EFFORT": "high"}
            ):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = cb.main(
                        ["run", "--workdir", str(ws), "--state-dir", str(state_dir), "--name", "launch-fail", "--no-auto-context", "--prompt", "hi"]
                    )
                self.assertEqual(rc, 1)
                models.assert_called_once_with(codex_bin="fake-codex", refresh=True)
                out = json.loads(buf.getvalue())
                self.assertFalse(out["ok"])
                self.assertIn("PermissionError", out["error"])
                self.assertTrue(Path(out["handoff_path"]).is_file())
                # Active telemetry must be empty (cleanly finished!)
                snap = bc.BridgeTelemetryStore(state_dir).read_snapshot(limit=5)
                self.assertEqual(snap["summary"]["active_count"], 0)


if __name__ == "__main__":
    unittest.main()
