from __future__ import annotations

import io
import sys
import json
import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
MCP_DIR = REPO_ROOT / "mcp_server"
SCRIPTS_DIR = REPO_ROOT / "skills" / "antigravity-codex-bridge" / "scripts"
sys.path.insert(0, str(MCP_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))

import bridge_core as bc  # noqa: E402
import server as srv  # noqa: E402


class McpServerUnitTests(unittest.TestCase):
    def test_live_only_poll_does_not_open_historical_telemetry(self):
        with tempfile.TemporaryDirectory() as td:
            store = bc.BridgeTelemetryStore(Path(td))
            store.history_file.write_text('{"ok":true}\n', encoding="utf8")
            with mock.patch.object(Path, "read_text", side_effect=AssertionError("Full history scan")):
                snap = store.read_snapshot(active_only=True)
            self.assertEqual(snap["active_calls"], [])
            self.assertEqual(snap["recent_calls"], [])

    def test_dashboard_reuses_unchanged_history_but_refreshes_active_calls_and_new_rows(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            store = bc.BridgeTelemetryStore(root)
            rows = [dict(call_id=str(i), ok=i % 2, usage={"input_tokens": i}, steps=[{"label": str(i)}])
                    for i in range(65)]
            store.history_file.write_text("junk\n[]\n" + "".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
            first = store.read_snapshot(limit=12)
            first["recent_calls"][0]["steps"][0]["label"] = "mutated by UI"
            first["summary"]["by_model"].clear()
            store.active_file.write_text(json.dumps({"live": {"call_id": "live", "updated_at_ts": bc.time.time(),
                                                            "started_at_ts": bc.time.time() - 5}}), encoding="utf8")
            real_open = Path.open
            def check_path(path, *args, **kwargs):
                if path == store.history_file:
                    raise AssertionError("unchanged history must not be opened again")
                return real_open(path, *args, **kwargs)
            with mock.patch.object(Path, "open", check_path):
                hot = store.read_snapshot(40)
                self.assertEqual(hot["recent_calls"], rows[:-41:-1])
                self.assertEqual(hot["summary"]["by_model"], {"unknown": 65})
                self.assertEqual(hot["summary"]["active_count"], 1)
                self.assertGreaterEqual(hot["active_calls"][0]["elapsed_sec"], 5)
                self.assertEqual(store.read_snapshot(active_only=True)["summary"]["total_calls"], 0)
            self.assertEqual(store.read_snapshot(90)["recent_calls"], rows[::-1])
            with store.history_file.open("a", encoding="utf8") as stream:
                stream.write('{"call_id":"added","ok":true}\n')
            updated = store.read_snapshot(1)
            self.assertEqual(updated["recent_calls"][0]["call_id"], "added")
            self.assertEqual(updated["summary"]["total_calls"], 66)
            self.assertEqual(updated["summary"]["total_input_tokens"], sum(range(65)))
            store.clear_history()
            self.assertEqual(store.read_snapshot()["recent_calls"], [])

    def test_service_rechecks_privacy_after_cached_history_and_state_root_switch(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            other = root / "other"
            other.mkdir()
            store = bc.BridgeTelemetryStore(root)
            store.history_file.write_text(json.dumps(dict(call_id="test", workdir=str(root),
                                                        alias="demo", conclusion="example")), encoding="utf8")
            service = srv.BridgeMonitorService()
            with mock.patch.object(bc, "resolve_telemetry_dir", return_value=root) as location, \
                    mock.patch.object(bc, "get_codex_home", return_value=root), \
                    mock.patch.object(srv.cb, "resolve_defaults", return_value={}):
                self.assertIn("conclusion", service.get_snapshot()["recent_calls"][0])
                (root / ".codex-bridge-local-only").touch()
                self.assertNotIn("conclusion", service.get_snapshot()["recent_calls"][0])
                location.return_value = other
                self.assertEqual(service.get_snapshot()["recent_calls"], [])

    def test_shared_ui_renderers(self):
        proc = subprocess.run(["node", "ui/tests/render.test.mjs"], cwd=REPO_ROOT,
                              capture_output=True, text=True, encoding="utf8", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_quota_handshake_version_matches_manifest(self):
        proc = mock.Mock()
        proc.stdin = io.StringIO()
        proc.stdout = io.StringIO('{"id":1,"result":{}}\n{"id":2,"result":{}}\n')
        with mock.patch.object(bc, "find_codex_binary", return_value="fake"), mock.patch.object(
                bc.subprocess, "Popen", return_value=proc):
            bc.query_codex_quota()
        hello = json.loads(proc.stdin.getvalue().splitlines()[0])
        manifest = json.loads((REPO_ROOT / "plugin.json").read_text("utf8"))
        self.assertEqual(hello["params"]["clientInfo"]["version"], manifest["version"])

    def test_snapshot_limits_orders_and_scopes_workflows(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            base = root / "collaboration"
            def add(owner, stamp, **fields):
                folder = base / owner
                folder.mkdir(parents=True)
                data = dict(task_id=owner[:12], workdir=str(root), stage="agree", route="write",
                            contract={"goal": "g" * 200, "user_words": {"U0": "private-transcript"}},
                            models={"reviewer": "review", "reason": "rationale", "raw": "private-detail"},
                            discussions=2, audits=1, criteria={"one": 1, "two": 2},
                            outputs=[f"folder/test-{i}.md" for i in range(11)],
                            updated_at=f"2026-12-12T12:{stamp:02d}:00Z")
                (folder / "active.json").write_text(json.dumps(dict(data, **fields)), encoding="utf8")
            for i in (2, 5, 1, 4, 3, 6):
                add(str(i) * 24, i)
            add("a" * 24, 7, stage="complete", approval="approved")
            add("b" * 24, 8, route="direct", stage="direct", contract={}, models={}, reason="minor edit")
            add("c" * 24, 9, route="build", stage="audit", inflight={"phase": "audit"})
            add("d" * 24, 10, stage="paused", problem="p" * 280, last_result={
                "blocking_issues": [{"issue": "overflow"}], "advisory_notes": ["one", "two"]})
            locked = root / "locked"
            locked.mkdir()
            (locked / ".codex-bridge-local-only").touch()
            add("e" * 24, 11, workdir=str(locked), problem="private-content")
            add("invalid", 12)
            add("g" * 24, 13)
            broken = base / ("0" * 24)
            broken.mkdir()
            (broken / "active.json").write_text("{", encoding="utf8")
            with mock.patch.object(bc, "resolve_telemetry_dir", return_value=root), mock.patch.object(
                    bc, "get_codex_home", return_value=root), mock.patch.object(srv.cb, "resolve_defaults", return_value={}), \
                    mock.patch.object(srv, "read_json", wraps=srv.read_json) as reads:
                snap = srv.BridgeMonitorService().get_snapshot()
            tasks = snap["workflows"]
            self.assertEqual([w["task_id"] for w in tasks], [letter * 12 for letter in "dcba6"])
            self.assertNotIn("private-", json.dumps(tasks))
            self.assertTrue(all(c.args[0].parent.name not in ("invalid", "g"*24) for c in reads.call_args_list))
            paused, live, direct, approved, _ = tasks
            self.assertEqual((paused["blocking_count"], paused["advisory_count"]), (1, 2))
            self.assertEqual((len(paused["goal"]), len(paused["problem"])), (160, 240))
            self.assertEqual((len(paused["outputs"]), paused["outputs_count"]), (8, 11))
            self.assertEqual(paused["outputs"][0], "test-0.md")
            self.assertEqual(paused["criteria_count"], 2)
            self.assertEqual(paused["workdir_name"], root.name)
            self.assertTrue(paused["next"])
            self.assertEqual((paused["discussion_limit"], paused["audit_limit"]), (3, 2))
            self.assertEqual(paused["models"]["reason"], "rationale")
            self.assertTrue(live["running"])
            self.assertFalse(direct["dual_approved"])
            self.assertTrue(approved["dual_approved"])
            self.assertEqual(snap["config"]["audit_limit"], 2)

    def test_workflow_ignores_linked_or_malformed_records(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td).resolve()
            folder = base / "collaboration" / ("a" * 24)
            folder.mkdir(parents=True)
            record = folder / "active.json"
            record.write_text(json.dumps({"task_id": "b" * 12, "workdir": str(base),
                                         "stage": "work", "route": "build"}), encoding="utf8")
            original = Path.is_symlink
            for linked in (record, folder, folder.parent):
                with mock.patch.object(Path, "is_symlink", lambda p: p == linked or original(p)):
                    self.assertEqual(srv.recent_workflows(base), [])
            record.write_text('{"models":[]}', encoding="utf8")
            self.assertEqual(srv.recent_workflows(base), [])

    def test_audit_rounds_and_live_calls_include_task_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            owner, task_id = "a" * 24, "f" * 12
            folder = root / "collaboration" / owner
            folder.mkdir(parents=True)
            task = {"task_id": task_id, "workdir": str(root), "route": "build", "stage": "audit",
                    "inflight": {"phase": "audit"}, "criteria": {"C1": "test"}, "outputs": ["one", "two"],
                    "audits": 2, "events": [{"actor": "GPT", "stage": "audit", "call_id": "c1"}]}
            def get_snapshot():
                (folder / "active.json").write_text(json.dumps(task), encoding="utf8")
                rows = [dict(call_id=key, alias=f"team-{task_id}-auditor", workdir=str(root),
                             workflow={"owner_key": owner, "stage": "audit"}) for key in ("c1", "c2")]
                snap = {"recent_calls": rows[:1], "active_calls": rows[1:]}
                srv.annotate_calls(snap, root)
                return [row["workflow"] for row in rows]
            first, second = get_snapshot()
            self.assertEqual([first["audit_round"], second["audit_round"]], [1, 2])
            self.assertEqual((second["route"], second["audits"], second["audit_limit"]), ("build", 2, 2))
            self.assertEqual((second["criteria_count"], second["outputs_count"]), (1, 2))
            task.update(stage="paused", inflight=None, problem="missing evidence")
            task["events"].append({"actor": "GPT", "stage": "audit", "call_id": "c2"})
            first, second = get_snapshot()
            self.assertEqual(second["problem"], "missing evidence")
            self.assertEqual(second["recorded_stage"], "paused")
            self.assertFalse(second["dual_approved"])
            self.assertNotIn("recorded_stage", first)

    def test_plain_tool_result_lists_actual_efforts_for_each_model(self):
        mcp = srv.StdioMcpServer()
        self.addCleanup(mcp._pool.shutdown)
        catalog = {"source": "test", "models": [
            {"slug": "gpt-6.3-astra", "supported_reasoning_levels": ["medium", "xhigh"]},
            {"slug": "gpt-6.2-sol", "supported_reasoning_levels": ["low", "high"]}]}
        with mock.patch.object(bc, "read_codex_models_catalog", return_value=catalog), mock.patch.object(
                srv.cb, "resolve_defaults", return_value={"model": "latest-flagship"}):
            out = mcp._dispatch_tool("codex_bridge_models", {})
            message = out["content"][0]["text"]
            self.assertIn("minimum high", message)
            self.assertEqual(out["structuredContent"]["bridge_defaults"]["worker_efforts"], ["xhigh"])
            self.assertIn("gpt-6.3-astra [medium, xhigh]", message)
            self.assertIn("gpt-6.2-sol [low, high]", message)
            catalog["models"].pop(0)
            out = mcp._dispatch_tool("codex_bridge_models", {})
            self.assertIsNone(out["structuredContent"]["bridge_defaults"]["model"])
            self.assertIn("gpt-6.2-sol [low, high]", out["content"][0]["text"])

    def test_monitor_reads_only_matched_session_and_masks_private_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            base = root / "collaboration"
            key, owner = "f" * 12, "e" * 24
            folder = base / owner
            for name in ("a" * 24, "b" * 24, owner):
                (base / name).mkdir(parents=True)
                (base / name / "active.json").write_text("{}", encoding="utf8")
            task = {"task_id": key, "stage": "complete", "contract": {"goal": "Verify totals"},
                    "events": [{"actor": "GPT", "stage": "consult", "call_id": "c1"},
                               {"actor": "GPT", "stage": "plan", "call_id": "c2", "selection_reason": "Arithmetic"}]}
            (folder / f"{key}.json").write_text(json.dumps(task), encoding="utf8")
            row = {"call_id": "c2", "alias": f"team-{key}-planner",
                   "workdir": str(root), "workflow": {"owner_key": owner}}
            locked = root / "locked"
            locked.mkdir()
            (locked / ".codex-bridge-local-only").touch()
            research = root / "论文"
            research.mkdir()
            restricted = dict(row, workdir=str(locked), prompt_preview="never show this")
            research_row = dict(row, call_id="c3", workdir=str(research), prompt_preview="visible research")
            snapshot = {"active_calls": [], "recent_calls": [row, research_row, restricted]}
            with mock.patch.object(srv, "read_json", wraps=srv.read_json) as reads:
                srv.annotate_calls(snapshot, root)
            self.assertEqual({item.args[0].parent for item in reads.call_args_list}, {folder})
            self.assertEqual(row["workflow"]["round"], 2)
            self.assertEqual(row["workflow"]["selection_reason"], "Arithmetic")
            self.assertEqual(row["workflow"]["recorded_stage"], "complete")
            self.assertEqual(research_row["workdir"], str(research))
            self.assertEqual(research_row["prompt_preview"], "visible research")
            self.assertNotIn("workflow", restricted)
            self.assertNotIn("prompt_preview", restricted)
            self.assertNotIn("workdir", restricted)

    def test_initialize_tools_and_resources_list(self) -> None:
        mcp = srv.StdioMcpServer()
        init = mcp.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        self.assertIsNotNone(init)
        self.assertEqual(init["result"]["protocolVersion"], "2025-03-26")
        self.assertIn("tools", init["result"]["capabilities"])
        self.assertIn("resources", init["result"]["capabilities"])

        tools_resp = mcp.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
        self.assertIn("codex_bridge_status", tool_names)
        self.assertIn("codex_bridge_monitor", tool_names)
        self.assertIn("codex_bridge_quota", tool_names)
        self.assertIn("codex_bridge_models", tool_names)
        self.assertIn("codex_bridge_app_snapshot", tool_names)
        self.assertIn("codex_bridge_team_status", tool_names)
        manifest = json.loads((REPO_ROOT / "plugin.json").read_text("utf8"))
        servers = json.loads((REPO_ROOT / "mcp_config.json").read_text("utf8"))["mcpServers"]
        for server in servers:
            for tool in tool_names:
                self.assertLessEqual(len(f"mcp_{manifest['name']}_{server}_{tool}"), 64)

        res_resp = mcp.handle_request({"jsonrpc": "2.0", "id": 3, "method": "resources/list", "params": {}})
        uris = [r["uri"] for r in res_resp["result"]["resources"]]
        self.assertEqual(uris, [srv.SIDEBAR_URI, srv.DASHBOARD_URI])

    def test_read_built_ui_resources(self) -> None:
        mcp = srv.StdioMcpServer()
        for uri in (srv.SIDEBAR_URI, srv.DASHBOARD_URI):
            resp = mcp.handle_request({"jsonrpc": "2.0", "id": 10, "method": "resources/read", "params": {"uri": uri}})
            self.assertIn("result", resp)
            item = resp["result"]["contents"][0]
            self.assertEqual(item["mimeType"], srv.MIME_MCP_APP)
            self.assertIn("<!doctype html>", item["text"].lower())
            self.assertLess(len(item["text"]), 2 * 1024 * 1024)

    def test_app_snapshot_and_quota_tools(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = bc.BridgeTelemetryStore(root / "state")
            store.start_call(
                call_id="c1",
                mode="resume",
                phase="revise",
                revision_round=1,
                alias="demo",
                workdir=str(root),
                model="gpt-6.2-astra",
                effort="xhigh",
                sandbox="workspace-write",
                ephemeral=False,
                prompt_preview="apply review fixes",
            )
            store.finish_call(
                "c1",
                ok=True,
                status="completed",
                session_id="sid-1",
                duration_sec=12.5,
                usage={"input_tokens": 200, "cached_input_tokens": 100, "output_tokens": 50},
                changed_files=[{"path": "out.png", "status": "added"}],
                conclusion="Done",
                error=None,
                run_dir=str(root / "run1"),
            )

            fake_quota = {
                "ok": True,
                "available": True,
                "mode": "chatgpt_official",
                "plan_type": "prolite",
                "windows": [{"label": "Weekly (7d)", "used_percent": 40, "remaining_percent": 60, "window_minutes": 10080}],
                "reset_credits_available": 3,
            }
            codex_home = root / "codex_home"
            (codex_home / "sessions").mkdir(parents=True)
            (codex_home / "sessions" / "s1.jsonl").write_bytes(b"1234")
            (codex_home / "thread_history_1.sqlite").write_bytes(b"abcdefghij")
            (codex_home / "logs_2.sqlite-wal").write_bytes(b"12345")

            mcp = srv.StdioMcpServer()
            with mock.patch.object(bc, "resolve_telemetry_dir", return_value=root / "state"), mock.patch.object(
                bc, "get_codex_home", return_value=codex_home
            ), mock.patch.object(bc, "query_codex_quota", return_value=fake_quota):
                snap = mcp.handle_request(
                    {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "codex_bridge_app_snapshot", "arguments": {}}}
                )
                sc = snap["result"]["structuredContent"]
                self.assertEqual(sc["summary"]["total_calls"], 1)
                self.assertEqual(sc["recent_calls"][0]["phase"], "revise")
                self.assertEqual(sc["recent_calls"][0]["revision_round"], 1)
                self.assertIn("max_review_rounds", sc["config"])
                self.assertIn("review_model", sc["config"])
                self.assertEqual(sc["cache_footprint"]["sessions"]["bytes"], 4)
                self.assertEqual(sc["cache_footprint"]["sqlite"]["files"], 2)
                self.assertEqual(sc["cache_footprint"]["sqlite"]["bytes"], 15)
                self.assertEqual(sc["cache_footprint"]["total_bytes"], 19)
                with mock.patch.object(mcp.service, "_dir_size", side_effect=AssertionError("Repeated disk walk")):
                    refreshed = mcp.service.get_snapshot()
                self.assertEqual(refreshed["cache_footprint"]["total_bytes"], 19)
                self.assertEqual(refreshed["config"]["discussion_limit"], 3)

                q = mcp.handle_request(
                    {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "codex_bridge_quota", "arguments": {"force": True}}}
                )
                self.assertIn("60% remaining", q["result"]["content"][0]["text"])
                self.assertEqual(q["result"]["structuredContent"]["plan_type"], "prolite")


if __name__ == "__main__":
    unittest.main()
