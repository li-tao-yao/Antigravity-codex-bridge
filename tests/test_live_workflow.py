"""Offline integration tests for the live MCP transport and dashboard projections."""

import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from mcp_server import server
import team
import team_context


TIMEOUT = 10  # Deadlock guard only. Events and pipe replies establish ordering.


class LiveWorkflowTests(unittest.TestCase):
    def patch(self, obj, name, **kwargs):
        patcher = mock.patch.object(obj, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def pipe(self):
        read_fd, write_fd = os.pipe()
        reader = os.fdopen(read_fd, "r", encoding="utf-8")
        self.addCleanup(reader.close)
        writer = os.fdopen(write_fd, "w", encoding="utf-8")
        self.addCleanup(writer.close)
        return reader, writer

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        root = base / "sample"
        root.mkdir()
        state = str(base / "state")
        cid = "offline"
        binding = team_context.bind_host({
            "conversationId": cid, "workspacePaths": [str(root)],
            "artifactDirectoryPath": str(base / cid),
        }, state)
        log = Path(binding["transcript"])
        log.parent.mkdir(parents=True)
        log.write_text(json.dumps({"step_index": 0, "type": "USER_INPUT", "status": "DONE",
                                   "content": "/codex-bridge check addition"}) + "\n", encoding="utf-8")
        self.args = dict(conversation=cid, workdir=str(root), wait_seconds=45)
        model = "gpt-6.3-astra"
        self.request = {
            "action": "start", "route": "build", "sharing": "synthetic", "history": [],
            "goal": "check addition", "context": "integers", "audience": "students",
            "acceptance": ["correct sum"], "outputs": ["sum.py"], "check": "python -B sum.py",
            "plan": "add two integers",
            "models": {"review_model": model, "review_effort": "high",
                       "work_effort": "high", "reason": "small example"},
        }
        self.patch(team, "private_workspace", return_value=False)
        self.patch(team, "read_codex_models_catalog", return_value={
            "source": "fixture", "models": [{"slug": model, "supported_reasoning_levels": ["high"]}],
        })
        self.patch(server.cb, "resolve_defaults", return_value={"state_dir": state, "codex_bin": None})
        self.entered = threading.Event()
        self.release = threading.Event()
        self.execute = self.patch(server.cb, "execute_codex_turn", side_effect=self.consult)
        service = mock.Mock(spec=server.BridgeMonitorService)
        service.get_snapshot.return_value = {"summary": {"active_count": 1, "total_calls": 2}}
        self.mcp = server.StdioMcpServer(service)
        self.addCleanup(self.mcp._pool.shutdown)

        # Rendezvous on the actual job, so a delayed second submission cannot
        # pass as a cache hit after the first submission has already completed.
        self.waiting = threading.Barrier(3, timeout=TIMEOUT)
        submit = self.mcp._pool.submit

        def observe_submit(*args, **kwargs):
            job = submit(*args, **kwargs)
            result = job.result

            def wait(timeout=None):
                self.assertGreater(timeout, 0)
                self.waiting.wait()
                return result(timeout=timeout)

            job.result = wait
            return job

        self.submit = self.patch(self.mcp._pool, "submit", side_effect=observe_submit)
        stdin, self.client = self.pipe()
        self.responses, self.stdout = self.pipe()
        # Patch only the server's stream references, never the test runner's.
        self.patch(server, "sys", stdin=stdin, stdout=self.stdout)
        self.io = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(self.io.shutdown)
        self.replies = {}
        self.reader = self.io.submit(self.read_frames)
        self.loop = self.io.submit(self.mcp.serve_forever)
        self.addCleanup(self.stop_server)

    def consult(self, *, mode, args, alias, target_session_id):
        self.assertEqual(args.workflow["stage"], "consult")
        self.entered.set()
        self.assertTrue(self.release.wait(3 * TIMEOUT), "consult was never released")
        return {
            "ok": True, "session_id": "synthetic", "session_alias": alias, "call_id": "sample",
            "model": args.model, "effort": args.effort, "sandbox": args.sandbox,
            "report": {"understanding": "integer addition", "route": "build",
                       "proposal": "test sums", "risks": [], "questions": [],
                       "checked_items": ["C1 check integer sums"]},
        }

    def stop_server(self):
        self.release.set()
        self.waiting.abort()
        self.client.close()
        try:
            self.loop.result(timeout=TIMEOUT)
        finally:
            self.stdout.close()
        self.reader.result(timeout=TIMEOUT)

    def read_frames(self):
        # Drain continuously, including during failure cleanup on small pipes.
        for line in self.responses:
            self.assertTrue(line.endswith("\n"), "incomplete MCP frame")
            reply = json.loads(line)
            self.assertEqual(reply["jsonrpc"], "2.0")
            self.assertNotIn("error", reply)
            # An unknown or duplicate ID fails here, even after the last expected reply.
            self.replies[reply["id"]].set_result(reply["result"])

    def send(self, number, tool=None, **args):
        message = {"jsonrpc": "2.0", "id": number, "method": "ping"}
        if tool:
            message.update(method="tools/call", params={"name": "codex_bridge_" + tool, "arguments": args})
        self.replies[number] = Future()
        self.client.write(json.dumps(message) + "\n")
        self.client.flush()

    def receive(self, number):
        return self.replies[number].result(timeout=TIMEOUT)

    def start_pair(self, second):
        payload = json.dumps(self.request)
        self.send(1, "team", **self.args, request_json=payload)
        self.assertTrue(self.entered.wait(TIMEOUT), "first consult did not start")
        if second == "team":
            self.send(2, second, **self.args, request_json=payload)
        else:
            self.send(2, second, **self.args)
        self.waiting.wait()
        self.submit.assert_called_once()
        self.execute.assert_called_once()

    def finish_pair(self):
        for number in (1, 2):
            self.assertFalse(self.replies[number].done(), "long poll returned before release")
        self.release.set()
        views = [self.receive(i)["structuredContent"] for i in (1, 2)]
        self.assertEqual(views[0], views[1])
        self.assertEqual(views[0]["stage"], "agree")
        self.assertEqual((views[0]["assessments"], views[0]["discussions"]), (1, 0))
        self.assertFalse(views[0]["dual_approved"])
        self.execute.assert_called_once()
        self.submit.assert_called_once()
        self.assertEqual(self.mcp._jobs, {})

    def test_long_polls_leave_snapshot_status_and_ping_responsive(self):
        self.start_pair("team_status")
        self.send(3, "app_snapshot", limit=7)
        self.send(4, "status")
        self.send(5)
        for i in (3, 4):
            self.assertEqual(self.receive(i)["structuredContent"], self.mcp.service.get_snapshot.return_value)
        self.assertEqual(self.receive(5), {})
        self.finish_pair()

    def test_duplicate_joins_job_and_conflict_is_rejected_before_release(self):
        self.start_pair("team")
        conflict = dict(self.request, goal="check subtraction")
        self.send(3, "team", **self.args, request_json=json.dumps(conflict))
        result = self.receive(3)
        self.assertIs(result["isError"], True)
        self.assertIn("Previous action is running", result["content"][0]["text"])
        self.finish_pair()


class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.service = server.BridgeMonitorService()
        self.good = {"ok": True, "available": True, "windows": [{"remaining_percent": 73}]}
        # Only the monitor sees the logical clock. Do not alter threading's timeouts.
        self.clock = mock.Mock()
        self.clock.monotonic.side_effect = iter(range(100))
        for patcher in (mock.patch.object(server, "time", self.clock),
                        mock.patch.object(server.cb, "resolve_defaults", return_value={})):
            patcher.start()
            self.addCleanup(patcher.stop)
        probe = mock.patch.object(server.bc, "query_codex_quota")
        self.query = probe.start()
        self.addCleanup(probe.stop)

    def test_concurrent_forced_refresh_shares_one_probe(self):
        entered = threading.Event()
        requested = threading.Event()
        release = threading.Event()

        def probe(**kwargs):
            entered.set()
            self.assertTrue(release.wait(3 * TIMEOUT))
            return self.good

        ticks = iter((1, 2, 3))

        def now():
            tick = next(ticks)
            if tick == 2:
                requested.set()
            return tick

        self.clock.monotonic.side_effect = now
        self.query.side_effect = probe
        pool = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(pool.shutdown)
        self.addCleanup(release.set)
        first = pool.submit(self.service.get_quota, force=True)
        self.assertTrue(entered.wait(TIMEOUT))
        # Request 2 starts while the first probe holds the lock, before its
        # completion timestamp (3). A sequential forced refresh would probe again.
        second = pool.submit(self.service.get_quota, force=True)
        self.assertTrue(requested.wait(TIMEOUT))
        release.set()
        for future in (first, second):
            self.assertEqual(future.result(timeout=TIMEOUT), self.good)
        self.query.assert_called_once()

    def test_transient_failures_reuse_windows_until_auth_failure(self):
        detail = "internal probe detail"
        network = {"ok": False, "reason": "network " + detail}
        self.query.side_effect = [self.good, network, TimeoutError("timed out " + detail),
                                  {"ok": False, "reason": "unauthorized " + detail}, network]
        self.assertEqual(self.service.get_quota(force=True), self.good)
        for reason, stale in (("network", True), ("timeout", True), ("auth", False), ("network", False)):
            with self.subTest(reason=reason, stale=stale):
                result = self.service.get_quota(force=True)
                self.assertFalse(result["ok"])
                self.assertEqual(result["reason_code"], reason)
                self.assertEqual(result["available"], stale)
                self.assertEqual(result.get("stale", False), stale)
                self.assertEqual(result["windows"], self.good["windows"] if stale else [])
                self.assertNotIn(detail, json.dumps(result))
        self.assertEqual(self.query.call_count, 5)


class ProjectionTests(unittest.TestCase):
    def test_shortest_distinct_suffix_and_untrusted_prefixes(self):
        long_parent = "a" * 165
        names = [f"{long_parent}/x/common/mod.py", f"{long_parent}/y/common/MOD.py",
                 r"src\other\mod.py", "src/single.py"]
        self.assertEqual(server._distinct_labels(names),
                         ["x/common/mod.py", "y/common/MOD.py", "other/mod.py", "single.py"])
        for name in ("/outside/mod.py", r"D:\outside\mod.py", "../outside/mod.py", r"\\host\share\mod.py"):
            with self.subTest(name=name):
                self.assertEqual(server._distinct_labels([name, "src/mod.py"]), ["mod.py", "src/mod.py"])

    def test_budget_v2_counts_and_privacy_pause(self):
        task = dict(task_id="example", stage="agree", budget_version=2, independent=True,
                    events=[{"actor": "GPT", "stage": "consult"},
                            {"actor": "GPT", "stage": "plan"},
                            {"actor": "GPT", "stage": "plan"},
                            {"actor": "GPT", "stage": "plan", "repair_round": 1}],
                    repairing=True, repairs=1, audits=1,
                    feedback={"blocking_issues": [{"issue": "missing result", "evidence": "local evidence"}]})
        view = server._task_summary(task)
        self.assertEqual((view["budget_version"], view["assessments"], view["discussions"],
                          view["repairs"], view["audits"]), (2, 1, 2, 1, 1))
        self.assertTrue(view["repair_pending"])
        self.assertEqual((view["discussion_limit"], view["repair_limit"], view["audit_limit"]), (3, 2, 2))
        self.assertEqual(view["blockers"], ["missing result"])
        self.assertNotIn("local evidence", json.dumps(view))
        paused = server._task_summary(dict(task, stage="paused", pause_kind="privacy"))
        self.assertEqual(paused["pause_kind"], "privacy")
        self.assertEqual(paused["blocking_count"], 1)
        # A privacy pause must not reveal the same issue via a secondary preview field.
        self.assertNotIn("missing result", json.dumps(paused))
        self.assertFalse(paused["fix_hints"])
        self.assertEqual(paused["blockers"], [])
        self.assertFalse(paused["dual_approved"])
