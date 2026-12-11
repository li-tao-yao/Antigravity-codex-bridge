from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
MCP_DIR = REPO_ROOT / "mcp_server"
SCRIPTS_DIR = REPO_ROOT / "skills" / "codex-bridge" / "scripts"
sys.path.insert(0, str(MCP_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))

import bridge_core as bc  # noqa: E402
import server as srv  # noqa: E402


class McpServerUnitTests(unittest.TestCase):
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

                q = mcp.handle_request(
                    {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "codex_bridge_quota", "arguments": {"force": True}}}
                )
                self.assertIn("60% remaining", q["result"]["content"][0]["text"])
                self.assertEqual(q["result"]["structuredContent"]["plan_type"], "prolite")


if __name__ == "__main__":
    unittest.main()
