from __future__ import annotations

import json
import os
import sys
import threading
import tempfile
import unittest
from concurrent.futures import Future
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/codex-bridge/scripts"), str(ROOT / "hooks"), str(ROOT / "mcp_server")]
import bridge_core as bc
import codex_bridge as cb
import context_sync as cs
import quality_gate as gate
import team
import team_context as tc
import server


def catalog(*names):
    return {"source": "fixture", "models": [
        {"slug": name, "supported_reasoning_levels": ["low", "medium", "high", "xhigh"]} for name in names
    ]}


def review(approved=True):
    issues = [] if approved else [{"location": "code", "issue": "off by one", "evidence": "4 returned instead of 3",
                                  "suggested_fix": "remove +1", "guardrail_hint": "check 1 + 2"}]
    return {"summary": "checked the example", "checked_items": ["C1 evaluated 1 + 2", "C2 ran boundary cases"],
            "verdict": "approve" if approved else "request_changes", "blocking_issues": issues,
            "advisory_notes": []}


class TeamTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "实验 空间"
        self.root.mkdir()
        self.cid = "conv-main"
        self.art = self.base / "brain" / self.cid
        self.log = self.art / ".system_generated/logs/transcript.jsonl"
        self.log.parent.mkdir(parents=True)
        self.state = str(self.base / "state")
        self.payload = {"conversationId": self.cid, "artifactDirectoryPath": str(self.art),
                        "workspacePaths": [str(self.root)], "transcriptPath": str(self.log),
                        "lastUserInput": "/codex-bridge 请检查加法", "invocationNum": 0}
        self.append("USER_INPUT", "<USER_REQUEST>给初学者讲清楚</USER_REQUEST><ADDITIONAL_METADATA>EXCLUDED</ADDITIONAL_METADATA>")
        self.append("PLANNER_RESPONSE", "UNTRUSTED_PROPOSAL")
        self.append("USER_INPUT", "<USER_REQUEST>/codex-bridge 请检查加法</USER_REQUEST>")
        self.patch(patch.dict(os.environ, {"CODEX_BRIDGE_STATE_DIR": self.state}))
        self.patch(patch.object(team, "read_codex_models_catalog", return_value=catalog(
            "gpt-6.2-astra", "gpt-6.3-astra", "gpt-6.2-sol")))
        self.patch(patch.object(cb, "resolve_defaults", return_value={"state_dir": self.state, "codex_bin": None}))
        self.calls = []
        self.fail_review = False
        self.bad_report = None
        self.patch(patch.object(cb, "execute_codex_turn", side_effect=self.fake_codex))
        self.args = SimpleNamespace(workdir=str(self.root), state_dir=self.state, conversation=self.cid)
        tc.bind_host(self.payload)
        self.team = team.Collaboration(self.args, cb)

    def patch(self, item):
        item.start()
        self.addCleanup(item.stop)

    def append(self, kind, content="", **data):
        n = len(self.log.read_text("utf8").splitlines()) if self.log.exists() else 0
        with self.log.open("a", encoding="utf8") as stream:
            stream.write(json.dumps({"step_index": n, "type": kind, "content": content,
                                     "status": "DONE", **data}) + "\n")

    def tool(self, name, args, code=0):
        self.append("PLANNER_RESPONSE", tool_calls=[{"name": name, "args": args}])
        self.append("GENERIC", f"Command exited with code {code}.\nCommand output:\nchecked")

    def receipts(self, code=0):
        self.tool("read_file", {"Path": json.dumps(str(self.root / "sum.py"))})
        self.tool("run_command", {"CommandLine": '"python -B sum.py"'}, code)

    def brief(self, route="build"):
        return {"action": "start", "route": route, "sharing": "synthetic", "history": [0],
                "goal": "check addition", "audience": "beginner", "context": "work in integers",
                "constraints": ["do not use external packages"], "acceptance": ["correct sum", "boundary cases"],
                "plan": "GEMINI_INDEPENDENT_DRAFT", "check": "python -B sum.py",
                "outputs": ["sum.py"] if route == "build" else [],
                "models": {"review_model": "gpt-6.2-sol", "work_effort": "xhigh",
                           "review_effort": "high", "reason": "bounded arithmetic review"}}

    def fake_codex(self, mode, args, alias, target_session_id):
        self.calls.append((mode, args, alias, target_session_id))
        stage = args.workflow["stage"]
        changed = []
        if stage == "consult":
            report = {"understanding": "addition for beginners", "route": "build",
                      "proposal": "use integer addition", "risks": ["types"], "questions": [],
                      "checked_items": ["C1 arithmetic", "C2 boundaries"]}
        elif stage == "work":
            (self.root / "sum.py").write_text("assert 1 + 2 == 3\n", encoding="utf8")
            changed = [{"path": "sum.py"}]
            report = {"status": "completed", "verification": {"verified": True}, "blockers": []}
        else:
            report = review(not self.fail_review)
            if stage == "audit":
                report["checked_items"].extend(f"{key} reran the rejected case and its boundary"
                                               for key in tc.read_json(self.team.path).get("regressions", {}))
        return {"ok": True, "session_id": target_session_id or "sess-" + alias,
                "report": self.bad_report if self.bad_report is not None else report,
                "call_id": "id-" + str(len(self.calls)), "session_alias": alias, "model": args.model,
                "sandbox": args.sandbox, "effort": args.effort, "handoff_path": "handoff.md",
                "workspace_audit": {"mode": "filesystem", "changed_files": changed}}

    def send(self, action, **kwargs):
        current = tc.read_json(self.team.path)
        return self.team.handle({"action": action, "revision": current["revision"], **kwargs})

    def agree(self, plan="test integers and edge cases"):
        return self.send("agree", plan=plan, resolution="keep exact scope and verify integer boundaries")

    def audit(self, **kwargs):
        followup = {k: "reproduced and retested the failure and sibling cases" for k in
                    tc.read_json(self.team.path).get("regressions", {})}
        return self.send("audit", evidence={"C1": "1+2=3", "C2": "0+2=2", **followup}, **kwargs)

    def test_previous_answer_needs_a_verified_excerpt_not_just_user_turn_numbers(self):
        self.append("PLANNER_RESPONSE", "实测有两处错位。第二页图例遮挡坐标。私有示例不进入任务。")
        self.append("USER_INPUT", "/codex-bridge 修复这些问题")
        req = dict(self.brief(), history=[0, 2])
        with self.assertRaisesRegex(ValueError, "answer"):
            self.team.handle(req)
        for row in ({"step": 3, "quote": "结论已经没有问题。"}, {"step": 2, "quote": "请检查加法"}):
            with self.assertRaises(ValueError):
                self.team.handle(dict(req, findings=[row]))
        self.team.handle(dict(req, findings=[{"step":3, "quote":"第二页图例遮挡坐标。"}]))
        sent = self.calls[-1][1].prompt
        self.assertIn("第二页图例遮挡坐标", sent)
        self.assertNotIn("私有示例", sent)
        self.assertNotIn("UNTRUSTED_PROPOSAL", sent)

    def test_real_blocker_needs_new_evidence_from_both_models(self):
        self.team.handle(self.brief())
        self.agree()
        self.send("work")
        self.receipts()
        self.fail_review = True
        verdict = self.audit()
        self.assertIn("off by one", verdict["regressions"]["R1"])
        self.fail_review = False
        self.agree("correct bounds")
        self.send("work")
        self.receipts()
        with self.assertRaisesRegex(ValueError, "R1"):
            self.send("audit", evidence={"C1": "1+2=3", "C2": "0+2=2"})
        self.bad_report = review()
        result = self.audit()
        self.assertFalse(result["dual_approved"])
        self.assertIn("R1", result["problem"])

    def test_paused_user_notification_once_only_even_on_normal_stop(self):
        self.team.handle(self.brief())
        self.send("pause", reason="Awaiting sample")
        self.append("PLANNER_RESPONSE","已完成，所有问题解决。")
        stop = dict(self.payload, hookEventName="Stop", fullyIdle=True, terminationReason="NO_TOOL_CALL")
        self.assertIn("暂停", gate.handle_hook_payload(stop)["reason"])
        self.assertEqual(gate.handle_hook_payload(stop), {})
        self.assertEqual(gate.handle_hook_payload(dict(stop, continuationActive=True)), {})

    def test_merely_mentioning_pause_or_claiming_success_never_silences_alert(self):
        self.team.handle(self.brief())
        self.send("pause", reason="Waiting")
        self.append("PLANNER_RESPONSE","暂停已解除，双审通过。")
        stop = dict(self.payload, hookEventName="Stop", fullyIdle=True, terminationReason="NO_TOOL_CALL")
        self.assertEqual(gate.handle_hook_payload(stop).get("decision"), "continue")

    def test_clear_pause_notice_does_not_generate_duplicate_reply(self):
        self.team.handle(self.brief())
        self.send("pause", reason="Waiting")
        self.append("PLANNER_RESPONSE","双模型协作已暂停，尚未通过双方验收。等待核对。")
        stop = dict(self.payload, hookEventName="Stop", fullyIdle=True, terminationReason="NO_TOOL_CALL")
        self.assertEqual(gate.handle_hook_payload(stop), {})

    def test_mixed_receipt_and_implementation_defects_do_not_qualify(self):
        for message in ("调度回执已提供，但输出文件未完成", "缺少调度回执，仍缺两项实现",
                        "缺少调度回执，测试失败", "Missing dispatch receipt and failing checks"):
            self.assertFalse(team.only_missing_receipt({"status": "partial", "verification": {"verified": True},
                                                        "blockers": [message]}))
        self.assertTrue(team.only_missing_receipt({"status": "partial", "verification": {"verified": True},
            "blockers": ["审查材料缺少实际执行调度回执，须由调度器补充 worker alias、实际 model 和 effort，核验 gpt-6.3-astra 且档位为 xhigh 或 max 后方可通过该项验收。"]}))

    def finish(self):
        return self.send("finish", approve=True, presentation="给两个数求和时直接相加即可。", reason="all checks passed")

    def test_explicit_turn_effort_survives_reselection_and_does_not_leak(self):
        self.append("USER_INPUT", "/codex-bridge 本轮我指定执行模型为6.3Astra-xhigh或max，进行实现")
        data = self.brief()
        data["models"].update(work_effort="high", review_effort="medium")
        self.assertEqual(self.team.handle(data)["models"]["work_effort"], "xhigh")
        self.agree()
        self.send("work", models={"work_effort": "high", "reason": "small"})
        self.assertEqual(self.calls[-1][1].effort, "xhigh")
        self.assertEqual(self.calls[0][1].effort, "medium")
        self.receipts()
        self.audit()
        self.finish()
        self.append("USER_INPUT", "另一个新练习")
        self.assertEqual(self.team.handle(data)["models"]["work_effort"], "high")

    def test_plan_sees_dispatch_policy_audit_gets_confirmed_worker_record(self):
        self.team.handle(self.brief())
        self.agree()
        self.assertIn("planned_worker", self.calls[-1][1].prompt)
        self.assertIn("user impact", self.calls[-1][1].prompt)
        self.assertIn('"completed_roots": 0', self.calls[-1][1].prompt)
        self.assertNotIn('"worker_receipt":', self.calls[-1][1].prompt)
        self.send("work")
        self.receipts()
        self.audit()
        payload = self.calls[-1][1].prompt
        for text in ("worker_receipt", "id-3", "gpt-6.3-astra", "xhigh", "workspace-write"):
            self.assertIn(text, payload)
        self.assertNotIn("sess-team", payload)
        self.assertNotIn("handoff.md", payload)

    def test_worker_reporting_wrong_dispatch_cannot_advance(self):
        self.team.handle(self.brief())
        self.agree()
        def changed(**kwargs):
            return dict(self.fake_codex(**kwargs),effort="medium")
        with patch.object(cb, "execute_codex_turn", side_effect=changed):
            result=self.send("work")
        self.assertEqual(result["stage"],"paused")
        self.assertFalse(result["dual_approved"])
        self.assertIn("dispatch", result["problem"])

    def test_scoped_runtime_receipt_releases_only_verified_dispatch_blocker(self):
        self.team.handle(self.brief())
        self.agree()
        self.bad_report = {"status":"partial", "verification":{"verified":True},
                           "blockers":["缺少实际执行调度回执，须补充 worker alias、实际 model 和 effort。"]}
        proof = {"model":"gpt-6.3-astra","effort":"xhigh","sandbox":"workspace-write"}
        with patch.object(team, "runtime_metadata", return_value=proof):
            view = self.send("work")
        self.assertEqual(view["stage"],"audit")
        self.assertFalse(view["dual_approved"])
        self.assertEqual(view["worker_receipt"]["source"],"codex.turn_context")
        self.bad_report = None
        self.receipts()
        self.audit()
        self.assertIn("codex.turn_context",self.calls[-1][1].prompt)
        self.assertTrue(self.finish()["dual_approved"])

    def test_actual_runtime_mismatch_overrides_launch_claim(self):
        self.team.handle(self.brief())
        self.agree()
        with patch.object(team, "runtime_metadata", return_value={
                "model":"gpt-6.3-astra","effort":"medium","sandbox":"workspace-write"}):
            view = self.send("work")
        self.assertEqual(view["stage"], "paused")
        self.assertFalse(view["dual_approved"])

    def test_runtime_metadata_scopes_session_time_and_workspace(self):
        home = self.base / "runtime"
        folder = home / "sessions/2026/12/12"
        folder.mkdir(parents=True)
        sid = "00000000-0000-4000-8000-000000000123"
        path = folder / f"rollout-2026-12-12T09-48-00-{sid}.jsonl"
        row = {"timestamp":"2026-12-12T09:48:44Z","type":"turn_context",
               "payload":{"cwd":str(self.root),"model":"gpt-6.3-astra","effort":"xhigh",
                          "sandbox_policy":{"type":"workspace-write"},"other":"do not include"}}
        path.write_text(json.dumps(row)+"\n", encoding="utf8")
        with patch.object(team,"get_codex_home",return_value=home):
            stamp = "2026-12-12T17:48:33+08:00"
            meta = team.runtime_metadata(sid, self.root, stamp)
            self.assertEqual(set(meta), {"model","effort","sandbox"})
            self.assertIsNone(team.runtime_metadata(sid,self.base,stamp))
            self.assertIsNone(team.runtime_metadata(sid,self.root,"2026-12-12T09:50:00Z"))
            self.assertIsNone(team.runtime_metadata("*",self.root,stamp))

    def test_git_bash_host_validation_preserves_discussion_budget_and_scope(self):
        self.team.handle(self.brief())
        self.agree()
        self.bad_report = {"status": "partial", "verification": {"verified": False},
                           "blockers": ["Windows 沙箱阻止 Git Bash，0xC0000022，未完成测试"]}
        pending = self.send("work")
        self.assertEqual((pending["stage"], pending["discussions"]), ("verify", 1))
        with self.assertRaisesRegex(ValueError, "read"):
            self.audit()
        self.receipts(1)
        with self.assertRaisesRegex(ValueError, "zero"):
            self.audit()
        self.receipts()
        self.bad_report = review(False)
        self.bad_report["blocking_issues"][0]["evidence"] = "synthetic password=example_data"
        verdict = self.audit()
        self.assertNotIn("example_data", json.dumps(verdict))
        self.assertEqual((verdict["stage"], verdict["discussions"]), ("agree", 1))
        self.assertIn("0xC0000022", self.calls[-1][1].prompt)
        self.assertFalse(verdict["dual_approved"])
        self.bad_report = None
        self.agree("apply real feedback")
        self.assertNotIn("example_data", self.calls[-1][1].prompt)
        self.send("work")
        self.receipts()
        self.audit()
        self.assertTrue(self.finish()["dual_approved"])

    def test_incomplete_work_does_not_become_an_environment_exception(self):
        self.team.handle(self.brief())
        self.agree()
        self.bad_report = {"status": "partial", "verification": {"verified": False},
                           "blockers": ["Windows sandbox Git Bash 0xC0000022", "wrong total"]}
        self.assertEqual(self.send("work")["stage"], "agree")

    def test_team_guards_native_dispatch_and_scratch_after_pause(self):
        self.team.handle(self.brief())
        self.send("pause", reason="awaiting input")
        scratch = self.art / "scratch"
        scratch.mkdir()
        wrapper = scratch / "run.py"
        wrapper.write_text('import subprocess\nsubprocess.run(["codex", "exec", "resume", "demo"])', encoding="utf8")
        def decision(cmd):
            return gate.evaluate_pre_tool_use(dict(self.payload, toolCall={
                "name":"run_command","args":{"CommandLine":cmd}}))["decision"]
        for cmd in ("codex exec resume demo", 'codex.exe exec -m gpt-6.3-astra "do it"',
                    'codex -m gpt-6.3-astra exec "task"', "python -c \"subprocess.run(['codex','exec','task'])\"",
                    f'python -B "{wrapper}"', 'python codex_bridge.py run --prompt hello'):
            self.assertEqual(decision(cmd), "deny", cmd)
        for cmd in ("codex exec resume --help", "codex debug models", "python -B -m unittest",
                    "git diff --check", "python codex_bridge.py models"):
            self.assertEqual(decision(cmd), "allow", cmd)
        marker = gate.evaluate_pre_invocation(self.payload)
        self.assertIn("暂停", str(marker))
        self.assertEqual(gate.evaluate_pre_invocation(self.payload), {})

    def test_dashboard_and_status_agree_on_invalidated_delivery(self):
        self.team.handle(self.brief())
        self.agree()
        self.send("work")
        self.receipts()
        self.audit()
        self.finish()
        view = server.recent_workflows(Path(self.state))[0]
        self.assertTrue(view["dual_approved"])
        (self.root / "sum.py").write_text("no longer passing", encoding="utf8")
        view = server.recent_workflows(Path(self.state))[0]
        self.assertFalse(view["dual_approved"])
        self.assertEqual(view["stage"], "audit")
        self.assertTrue(view["problem"])
        self.assertEqual(view["user_steps"], ["U0", "U2"])
        self.assertEqual(view["reads_count"], 1)

    def test_sibling_task_can_start_after_user_moves_to_another_workdir(self):
        left = self.root / "module_a"
        left.mkdir()
        self.args.workdir = str(left)
        first = team.Collaboration(self.args, cb)
        first.handle(self.brief())
        with self.assertRaises(ValueError):
            self.team.status()
        first.handle({"action":"pause","reason":"intent changed","revision":first.status()["revision"]})
        with self.assertRaises(ValueError):
            self.team.handle(self.brief())
        self.append("USER_INPUT", "新任务，在项目根目录编写")
        self.assertEqual(self.team.status()["stage"], "start")
        self.assertEqual(self.team.handle(self.brief())["stage"], "agree")

    def test_consult_terms_do_not_lock_plan_work_or_audit(self):
        self.bad_report = {"understanding": "addition", "route": "build", "proposal": "use integers",
                           "questions": [], "risks": [], "checked_items": [
                               "C1 public fixture contains confidential", "C2 boundary cases"]}
        self.assertEqual(self.team.handle(self.brief())["stage"], "agree")
        self.bad_report = dict(review(False), summary="confidential test case needs boundary coverage")
        self.assertEqual(self.agree()["stage"], "agree")
        self.bad_report = None
        self.assertEqual(self.agree("test all boundaries")["stage"], "work")
        self.assertIn("confidential test case", self.calls[-1][1].prompt)
        self.assertEqual(self.send("work")["stage"], "audit")
        self.receipts()
        self.assertEqual(self.audit()["stage"], "finish")
        self.assertTrue(self.finish()["dual_approved"])

    def test_model_hard_credentials_pause_instead_of_permanent_agree(self):
        self.team.handle(self.brief())
        # Replay a previously persisted report without passing credentials to any model.
        state = tc.read_json(self.team.path)
        state["independent"]["checked_items"].append("Bearer " + "a" * 24)
        state["last_result"] = state["independent"]
        state["feedback"] = state["independent"]
        tc.atomic_json(self.team.path, state)
        result = self.agree()
        self.assertEqual(result["stage"], "paused")
        self.assertFalse(result["running"])
        self.assertFalse(result["dual_approved"])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result["discussions"], 0)
        self.assertNotIn("a" * 24, json.dumps(result))
        self.assertNotIn("last_result", result)
        self.assertEqual(result["pause_kind"], "privacy")

    def test_only_recorded_gpt_fields_get_the_narrower_word_filter(self):
        for word in ("未公开", "confidential", "do not upload", "do not share", ".env",
                     "密码", "口令", "私钥", "令牌", "密钥", "保密", "稿件原文", "论文原文", "专利交底",
                     "token=abc", "sk-" + "s" * 26, "Bearer " + "A" * 30):
            for field in ("context", "goal", "plan", "feedback", "independent_proposal"):
                with self.subTest(field=field, word=word), self.assertRaises(ValueError):
                    self.team.handle(dict(self.brief(), **{field: word}))
        self.assertEqual(self.calls, [])
        self.team.handle(self.brief("write"))
        with self.assertRaises(ValueError):
            self.agree("未公开")
        self.agree()
        with self.assertRaises(ValueError):
            self.audit(draft="confidential")
        with self.assertRaises(ValueError):
            self.send("audit", draft="text", evidence={"C1": "do not share", "C2": "ok"})
        self.assertEqual(len(self.calls), 2)
        self.append("USER_INPUT", "未公开")
        with self.assertRaises(ValueError):
            self.send("amend", **{k: v for k, v in self.brief().items() if k != "action"})

    def test_command_receipts_in_nested_workdir_without_cwd(self):
        wd = self.root / "子 项目"
        wd.mkdir()
        def check(command, expected, **args):
            task = {"outputs": [], "inspect_after": tc.last_step(self.team.binding), "check": command}
            self.tool("run_command", dict(CommandLine=command, WaitMsBeforeAsync=6000, **args))
            receipt = tc.inspect_receipts(self.team.binding, wd, task)
            self.assertEqual(receipt["check_step"] is not None, expected, command)
        for command in (f'cd "{wd}" && python -m unittest',
                        "Set-Location -LiteralPath '子 项目'; python -B -m unittest",
                        "Push-Location '.\\子 项目'\npython tests.py",
                        "Push-Location -Path '子 项目'; python -m unittest; Pop-Location",
                        'git -C "子 项目" diff --check',
                        'python -m unittest discover -s "子 项目/tests"',
                        f'python -B "{wd / "tests.py"}"', 'pytest --rootdir="子 项目"'):
            check(command, True)
        for command in ("python -m unittest", 'python "子 项目-2/tests.py"',
                        'python "子 项目/../other/test.py"', 'cd "子 项目"; cd ..; python tests.py',
                        'python root.py # 子 项目', 'python "子 项目/test.py"; python other.py',
                        f'python "{wd}/test.py" "{self.base}/other.py"'):
            check(command, False)
        check(f'python "{wd / "tests.py"}"', False, WorkingDirectory=str(self.root))
        check("python tests.py", True, cwd=str(wd))

    def test_directory_wrapper_cannot_substitute_an_unagreed_check(self):
        wd = self.root / "module"
        wd.mkdir()
        for cmd, expected in (("cd module; python test.py", True), ("cd module; python other.py", False),
                              ("cd module; python test.py; echo ok", False), ("cd module-two; python test.py", False),
                              ("python test.py", False), ("Set-Location module && python test.py", True)):
            task = {"outputs": [], "inspect_after": tc.last_step(self.team.binding), "check": "python test.py"}
            self.tool("run_command", {"CommandLine": cmd})
            receipt = tc.inspect_receipts(self.team.binding, wd, task)
            self.assertEqual(receipt["check_step"] is not None, expected, cmd)

    def test_stored_feedback_is_scanned_for_all_redaction_patterns(self):
        for value in ("sk-" + "x" * 24, "ghp_" + "x" * 24, "github_pat_" + "x" * 24,
                      "AIza" + "x" * 26, "Bearer " + "y" * 28, "EXAMPLE_TOKEN=mock_fixture",
                      '{"password": "synthetic_value"}', "-----BEGIN PRIVATE KEY-----\nfixture\n-----END PRIVATE KEY-----"):
            for key in ("agreed", "merged"):
                with self.assertRaisesRegex(ValueError, "private"):
                    tc.check_exchange_packet({key: {"feedback": {"checked_items": [value]}}})
        with self.assertRaisesRegex(ValueError, "private"):
            tc.check_exchange_packet({"merged": {"feedback": {"gemini": "未公开"}}})

    def test_receipt_timestamp_preserves_fractional_precision_and_write_order(self):
        path = self.root / "sum.py"
        path.write_text("assert True", encoding="utf8")
        stamp = datetime(2026, 12, 12, 7, 41, 31, tzinfo=timezone.utc).timestamp() + 0.75
        os.utime(path, (stamp, stamp))
        for second, accept in (("30", False), ("31", True), ("31.250", False), ("31.800", True)):
            task = {"outputs": [path.name], "check": "python sum.py", "inspect_after": tc.last_step(self.team.binding)}
            self.append("PLANNER_RESPONSE", created_at=f"2026-12-12T07:41:{second}Z", tool_calls=[
                {"name": "read_file", "args": {"Path": str(path)}},
                {"name": "run_command", "args": {"CommandLine": task["check"]}}])
            self.append("GENERIC", "read")
            self.append("GENERIC", "Command exited with code 0.")
            result = tc.inspect_receipts(self.team.binding, self.root, task)
            self.assertEqual((bool(result["reads"]), result["check_step"] is not None), (accept, accept))
            self.tool("edit_file", {"Path": str(path)})
            after = tc.inspect_receipts(self.team.binding, self.root, task)
            self.assertFalse(after["reads"])
            self.assertIsNone(after["check_step"])

    def test_preinvocation_registers_per_chat_without_injecting_foreign_board(self):
        ledger = self.art / "memory_ledger.md"
        ledger.write_text("# Goal\n- Current decision", encoding="utf8")
        payload = dict(self.payload, lastUserInput="日常提问")
        with patch.object(cs, "read_workspace_board") as board:
            self.assertEqual(gate.evaluate_pre_invocation(payload), {})
            board.assert_not_called()
        self.assertEqual(cs.resolve_active_ledger(self.root, state_dir=self.state,
                                                  conversation_id=self.cid), (ledger, "antigravity_session"))
        (self.root / ".codex-bridge-local-only").touch()
        with patch.object(cs, "register_active_ledger") as register:
            gate.evaluate_pre_invocation(payload)
            register.assert_not_called()

    def test_workspace_context_does_not_reuse_another_sessions_pointer(self):
        for cid in ("a", "b"):
            path = self.art.parent / cid / "memory_ledger.md"
            path.parent.mkdir()
            path.write_text(f"# Ledger\n- Session {cid}", encoding="utf8")
            cs.register_active_ledger(workspace_paths=[str(self.root)], ledger_path=str(path),
                                      conversation_id=cid, state_dir=self.state)
        ws, _, _ = cb.state_paths(self.root, self.state)
        ws.mkdir(parents=True, exist_ok=True)
        tc.atomic_json(ws / cs.BOARD_JSON_FILENAME, {"active_ledger": str(path), "pending_actions": []})
        (ws / cs.BOARD_MD_FILENAME).write_text(f"old ledger {path}", encoding="utf8")
        mcp = server.StdioMcpServer()
        self.addCleanup(mcp._pool.shutdown)
        for cid, origin in ((None, "ambiguous"), ("a", "antigravity_session"), ("missing", "none")):
            params = {"workdir": str(self.root)}
            if cid:
                params["conversation"] = cid
            with patch.dict(os.environ, {"CODEX_BRIDGE_LEDGER": str(path)}):
                response = mcp._dispatch_tool("codex_bridge_workspace_context", params)
            info = response["structuredContent"]
            self.assertEqual(info["active_ledger_origin"], origin)
            self.assertEqual(info["active_ledger"], str(self.art.parent / "a/memory_ledger.md") if cid == "a" else None)
            self.assertNotIn(str(path), str(response["content"]))
            self.assertNotIn(str(path), info["markdown"])
            self.assertNotEqual((info["board"] or {}).get("active_ledger"), str(path))
        schema = next(t for t in server.TOOLS if t["name"] == "codex_bridge_workspace_context")["inputSchema"]
        self.assertIn("conversation", schema["properties"])
        self.assertNotIn("conversation", schema["required"])

    def test_subfolder_registration_cannot_hide_a_second_chat_at_parent(self):
        child = self.root / "module"
        child.mkdir()
        for cid, roots in (("a", [child, self.root]), ("b", [self.root])):
            path = self.art.parent / cid / "memory_ledger.md"
            path.parent.mkdir()
            path.write_text("# Goal\n- Synthetic choices", encoding="utf8")
            cs.register_active_ledger(workspace_paths=[str(p) for p in roots], ledger_path=str(path),
                                      conversation_id=cid, state_dir=self.state)
        self.assertEqual(cs.resolve_active_ledger(child, state_dir=self.state), (None, "ambiguous"))
        self.assertEqual(cs.resolve_active_ledger(child, state_dir=self.state, conversation_id="b")[0], path)

    def test_team_timeout_selects_current_team_only_and_keeps_compatibility(self):
        view = self.team.handle(self.brief())
        identity = {"conversation": self.cid, "workdir": str(self.root)}
        active = tc.read_json(self.team.path)
        active["inflight"] = {"phase": "plan"}
        tc.atomic_json(self.team.path, active)
        mcp = server.StdioMcpServer()
        self.addCleanup(mcp._pool.shutdown)
        job = Future()
        self.addCleanup(job.cancel)
        mcp._jobs[self.cid] = ("test", job)
        alias = f"team-{view['task_id']}-planner"
        expected = dict(alias=alias, model="m", effort="high", current_step="testing",
                        activity="command", elapsed_sec=3)
        row = dict(expected, workdir=str(self.root), prompt_preview="hidden")
        other = dict(row, alias="team-abcd12345678-planner")
        private = dict(row, workdir=str(self.root / "论文"))
        with patch.object(bc.BridgeTelemetryStore, "read_snapshot") as snap:
            snap.return_value = {"active_calls": [other, private, row]}
            live = mcp._team_call(identity, False)
            self.assertTrue(live["running"])
            self.assertFalse(live["dual_approved"])
            self.assertIn("next", live)
            self.assertEqual(live.get("live_progress"), expected)
            snap.return_value = {"active_calls": [other, private]}
            self.assertNotIn("live_progress", mcp._team_call(identity, False))
            snap.side_effect = PermissionError("locked")
            self.assertTrue(mcp._team_call(identity, False)["running"])

    def test_numeric_latest_model_and_incompatible_effort_are_not_silently_switched(self):
        cat = catalog("gpt-6.9-astra", "gpt-6.10-astra", "gpt-7-astra-preview", "gpt-8-sol")
        self.assertEqual(bc.latest_flagship(cat), "gpt-6.10-astra")
        cat["models"].append({"slug": "gpt-7", "description": "Our latest flagship model."})
        self.assertEqual(bc.latest_flagship(cat), "gpt-7")
        cat["models"].pop()
        with self.assertRaises(ValueError):
            bc.latest_flagship(catalog("gpt-6.2-astra"))
        with self.assertRaises(ValueError):
            bc.select_model(cat, "latest-astra", "ultra")
        with self.assertRaises(ValueError):
            bc.select_model(cat, "bad", "high")

    def test_direct_and_private_tasks_do_not_dispatch(self):
        direct = self.team.handle({"action": "start", "route": "direct", "reason": "只调整字号"})
        self.assertFalse(direct["dual_approved"])
        (self.root / ".codex-bridge-local-only").touch()
        with self.assertRaisesRegex(ValueError, "Local-only"):
            self.team.handle(self.brief())
        self.assertEqual(self.calls, [])

    def test_local_only_and_sensitive_direct_do_not_record_content(self):
        with self.assertRaisesRegex(ValueError, "private"):
            self.team.handle({"action": "start", "route": "direct", "reason": "未公开的虚构示例"})
        (self.root / ".codex-bridge-local-only").touch()
        with self.assertRaisesRegex(ValueError, "Local-only"):
            self.team.handle({"action": "start", "route": "direct", "reason": "personal"})
        self.assertFalse(self.team.path.exists())
        self.assertFalse(self.calls)

    def test_direct_cannot_silently_downgrade_an_explicit_dual_review(self):
        self.append("USER_INPUT", "请你们双方审核这句话。")
        direct = {"action": "start", "route": "direct", "reason": "short wording"}
        with self.assertRaisesRegex(ValueError, "explicit"):
            self.team.handle(direct)
        self.append("USER_INPUT", "只改标点，不需要双方审核。")
        self.assertEqual(self.team.handle(direct)["stage"], "direct")
        self.assertFalse(self.calls)

    def test_one_line_copy_edit_can_finish_without_mcp_or_extra_stop_turn(self):
        sentence = "/codex-bridge 仅把“活动将于下周举行”改得自然些，只给一句成稿。"
        self.append("USER_INPUT", sentence)
        payload = dict(self.payload, lastUserInput=sentence)
        note = gate.evaluate_pre_invocation(payload)["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("直接给成稿", note)
        self.assertNotIn("team --workdir", note)
        self.assertEqual(gate.handle_hook_payload(dict(payload, hookEventName="Stop", fullyIdle=True,
                                                       terminationReason="NO_TOOL_CALL")), {})
        self.assertFalse(self.team.path.exists())
        for suffix in ("还请双方审核。", "并核实时间。", "回信给审稿人。", "并测试代码。"):
            self.append("USER_INPUT", sentence + suffix)
            p = dict(self.payload, lastUserInput=sentence + suffix)
            guide = gate.evaluate_pre_invocation(p)["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("team --workdir", guide)
        self.team.handle(self.brief())
        self.append("USER_INPUT", sentence)
        guide = gate.evaluate_pre_invocation(payload)["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("amend", guide)

    def test_new_task_in_same_chat_cannot_inherit_model_or_effort(self):
        self.team.handle(self.brief("write"))
        self.agree()
        self.audit(draft="合成练习的一加二等于三。")
        self.send("finish", approve=True, reason="核对了算式")
        self.append("USER_INPUT", "新任务是实现一个模块")
        view = self.team.status()
        self.assertNotIn("models", view)
        self.assertNotIn("history", view)
        request = self.brief("build")
        request.pop("models")
        before = len(self.calls)
        with self.assertRaisesRegex(ValueError, "Gemini must select"):
            self.team.handle(request)
        self.assertEqual(len(self.calls), before)
        request["models"] = {"review_model": "gpt-6.3-astra", "review_effort": "xhigh",
                             "work_effort": "low", "reason": "small change with difficult proof"}
        self.team.handle(request)
        self.assertEqual((self.calls[-1][1].model, self.calls[-1][1].effort), ("gpt-6.3-astra", "xhigh"))
        self.agree()
        self.send("work")
        self.assertEqual((self.calls[-1][1].model, self.calls[-1][1].effort), ("gpt-6.3-astra", "high"))

    def test_worker_effort_floor_covers_legacy_tasks_but_never_forces_the_reviewer(self):
        request = self.brief()
        request["models"].update(work_effort="medium", review_effort="low")
        view = self.team.handle(request)
        self.assertEqual(view["models"]["work_effort"], "high")
        self.assertEqual(view["models"]["requested_work_effort"], "medium")
        self.assertEqual(self.calls[0][1].effort, "low")
        self.agree()
        legacy = tc.read_json(self.team.path)
        legacy["models"]["work_effort"] = "low"
        tc.atomic_json(self.team.path, legacy)
        self.send("work")
        self.assertEqual(self.calls[-1][1].effort, "high")
        self.assertIn("high", self.calls[-1][1].workflow["selection_reason"])
        self.receipts()
        self.audit()
        self.assertEqual(self.calls[-1][1].effort, "low")

    def test_worker_no_compatible_high_level_cannot_run_or_downgrade(self):
        cat = catalog("gpt-6.3-astra")
        cat["models"][0]["supported_reasoning_levels"] = ["low", "medium"]
        with self.assertRaisesRegex(ValueError, "high"):
            bc.flagship_worker(cat, "medium")
        cat["models"][0]["supported_reasoning_levels"] += ["high", "xhigh", "max", "ultra", "persistent"]
        for level in ("high", "xhigh", "max", "ultra", "persistent"):
            self.assertEqual(bc.flagship_worker(cat, level), ("gpt-6.3-astra", level))
        for level in (None, "low", "medium"):
            self.assertEqual(bc.flagship_worker(cat, level), ("gpt-6.3-astra", "high"))

    def test_phase_specific_reselection_is_validated_and_recorded(self):
        self.team.handle(self.brief())
        self.agree()
        with self.assertRaisesRegex(ValueError, "Unsupported effort"):
            self.send("work", models={"work_effort": "invalid", "reason": "bad effort"})
        self.send("work", models={"work_effort": "low", "reason": "trivial mechanical patch"})
        self.assertEqual(self.calls[-1][1].effort, "high")
        self.receipts()
        self.audit(models={"review_model": "gpt-6.3-astra", "review_effort": "xhigh",
                           "reason": "adversarial final verification"})
        options = self.calls[-1][1]
        self.assertEqual((options.model, options.effort, options.sandbox), ("gpt-6.3-astra", "xhigh", "read-only"))
        recorded = tc.read_json(self.team.path)["events"][-1]
        self.assertEqual(recorded["selection_reason"], "adversarial final verification")

    def test_full_discussion_reject_revise_and_verify(self):
        a = self.team.handle(self.brief())
        self.assertEqual(a["stage"], "agree")
        self.assertEqual(self.team.handle(self.brief())["revision"], a["revision"])
        self.assertEqual(len(self.calls), 1)
        first = self.calls[0][1]
        self.assertIn("给初学者讲清楚", first.prompt)
        self.assertIn("请检查加法", first.prompt)
        for excluded in ("GEMINI_INDEPENDENT_DRAFT", "EXCLUDED", "UNTRUSTED_PROPOSAL"):
            self.assertNotIn(excluded, first.prompt)
        self.assertTrue(first.no_auto_context)
        with self.assertRaises(ValueError):
            self.send("work")
        self.fail_review = True
        self.assertEqual(self.agree()["stage"], "agree")
        self.fail_review = False
        self.assertEqual(self.agree("include zero case")["stage"], "work")
        self.assertIn("off by one", self.calls[-1][1].prompt)
        self.assertEqual(self.calls[-1][0], "resume")
        self.assertEqual(self.calls[-1][1].sandbox, "read-only")
        self.assertEqual(self.send("work")["stage"], "audit")
        worker = self.calls[-1]
        self.assertEqual((worker[1].model, worker[1].effort), ("gpt-6.3-astra", "xhigh"))
        self.receipts()
        self.assertEqual(self.audit()["stage"], "finish")
        self.assertTrue(self.finish()["dual_approved"])

    def test_gemini_rejection_reuses_worker_and_checks_after_revision(self):
        self.team.handle(self.brief())
        self.agree()
        self.send("work")
        worker = self.calls[-1]
        self.assertEqual(self.send("reject", reason="coverage", fix="negative cases")["stage"], "agree")
        self.agree("add negative input")
        self.assertIn("negative cases", self.calls[-1][1].prompt)
        self.send("work")
        self.assertEqual(self.calls[-1][-1], "sess-" + worker[2])
        with self.assertRaisesRegex(ValueError, "read these"):
            self.audit()
        self.receipts(1)
        with self.assertRaisesRegex(ValueError, "zero exit"):
            self.audit()
        self.receipts()
        self.assertEqual(self.audit()["stage"], "finish")
        self.assertTrue(self.finish()["dual_approved"])

    def test_gpt_rejection_reopens_negotiation_before_rework(self):
        self.team.handle(self.brief())
        self.agree()
        self.send("work")
        self.receipts()
        self.fail_review = True
        self.assertEqual(self.audit()["stage"], "agree")
        with self.assertRaises(ValueError):
            self.finish()
        self.fail_review = False
        self.agree("remove extra increment and add regression test")
        self.send("work")
        self.receipts()
        self.assertEqual(self.audit()["stage"], "finish")
        self.assertTrue(self.finish()["dual_approved"])
        self.assertEqual(self.calls[-1][1].model, "gpt-6.2-sol")
        self.assertEqual(self.calls[-1][1].effort, "high")
        (self.root / "sum.py").write_text("changed", encoding="utf8")
        stale = self.team.status()
        self.assertFalse(stale["dual_approved"])
        self.assertNotIn("presentation", stale)
        self.assertNotIn("approved_draft", stale)
        self.assertEqual(stale["stage"], "audit")


    def test_second_bound_repository_only_after_real_acceptance(self):
        other = self.base / "other"
        other.mkdir()
        tc.bind_host(dict(self.payload, workspacePaths=[str(self.root), str(other)]))
        second = team.Collaboration(SimpleNamespace(conversation=self.cid,workdir=str(other),state_dir=self.state),cb)
        self.team.handle(self.brief("write"))
        with self.assertRaises(ValueError):
            second.handle(self.brief("write"))
        self.agree()
        self.audit(draft="First output for acceptance")
        self.send("finish",approve=True,reason="Reviewed the final result")
        self.assertEqual(second.status()["stage"],"start")
        start=second.handle(self.brief("write"))
        self.assertEqual(start["stage"],"agree")
        self.assertFalse(start["dual_approved"])
        self.assertEqual(start["discussions"],0)
        self.assertNotIn("First output for acceptance", self.calls[-1][1].prompt)
        current=tc.read_json(second.path)
        self.assertEqual(current["finished_roots"],[str(self.root)])
        packet = self.calls[-1][1].prompt
        self.assertIn('"completed_roots": 1',packet)
        self.assertIn('"bound_roots": 2',packet)
        self.assertNotIn(str(self.root),packet)
        self.assertIn("current workdir",packet)
        self.assertIn("Each other folder needs",packet)
        self.assertIn("already evidenced",packet)

    def test_separate_assessment_plan_and_bounded_repair(self):
        start = self.team.handle(self.brief())
        self.assertEqual((start["assessments"],start["discussions"]),(1,0))
        self.fail_review=True
        self.assertEqual(self.agree()["discussions"],1)
        self.assertEqual(self.agree("include zero")["discussions"],2)
        self.fail_review=False
        self.assertEqual(self.agree("add negative cases")["discussions"],3)
        self.assertEqual(self.send("work")["stage"],"audit")
        self.receipts()
        self.fail_review=True
        a = self.audit()
        self.assertEqual((a["stage"],a["discussions"],a["audits"]),("agree",3,1))
        self.fail_review=False
        repaired = self.agree("verify every boundary again")
        self.assertEqual((repaired["repairs"], repaired["discussions"]),(1,3))
        self.assertEqual(self.calls[-1][1].workflow["repair_round"],1)
        self.send("work")
        self.receipts()
        self.assertEqual(self.audit()["audits"],2)
        self.assertTrue(self.finish()["dual_approved"])

    def test_repair_and_audit_limits_cannot_loop(self):
        self.team.handle(self.brief("write"))
        self.agree()
        self.fail_review=True
        self.assertEqual(self.audit(draft="first version")["stage"], "agree")
        self.fail_review=False
        self.agree("change the conclusion")
        self.fail_review=True
        end=self.audit(draft="new version")
        self.assertEqual((end["stage"], end["paused_phase"], end["audits"]),("paused","audit",2))
        self.assertIn("复核",end["problem_zh"])
        self.assertFalse(end["dual_approved"])

    def test_public_terms_only_and_localized_negative_evidence(self):
        for sample in ("max_token: 4096","Cookie: SameSite=Lax","密码：无",'{"max_token":4096}'):
            tc.check_shareable(sample,model_report=True)
        for sample in ("Cookie: SameSite=Lax; sid=fixture","密码：无其他值","max_token: 10a",
                       "Cookie: SameSite=Lax; another=denied", "token=123", "myToken='demo'"):
            with self.assertRaises(ValueError,msg=sample):
                tc.check_shareable(sample,model_report=True)
        r = review(False)
        r["blocking_issues"][0]["evidence"]="line 18 reproduced API_KEY=sample-only. Rerun case 8"
        answer = team.checked_report(r,"audit")
        evidence = answer["blocking_issues"][0]["evidence"]
        self.assertNotIn("sample-only",evidence)
        self.assertIn("line 18",evidence)
        self.assertIn("Rerun case 8",evidence)
        self.assertEqual(answer["verdict"],"request_changes")
        tc.check_shareable(answer,model_report=True)
        with self.assertRaises(ValueError):
            team.checked_report(dict(review(),summary="token=fixture"),"audit")

    def test_preflight_preserves_privacy_and_new_notice(self):
        self.team.handle(self.brief())
        self.bad_report = dict(review(),summary="token=fixture")
        r = self.agree()
        task=tc.read_json(self.team.path)
        self.assertEqual(task["pause_kind"],"privacy")
        self.assertEqual(r["pause_kind"],"privacy")
        self.assertNotIn("fixture",json.dumps(r))
        notice=team.pause_notice(dict(task,discussions=3))
        self.assertNotIn("讨论次数",notice["next_zh"])

    def test_pretool_read_only_queries_and_missing_live_input(self):
        def decision(cmd):
            return gate.evaluate_pre_tool_use(dict(self.payload,lastUserInput="",toolCall={
                "name":"run_command","args":{"CommandLine":cmd}}))["decision"]
        for query in ('git grep "codex exec"', "rg 'codex review' .", 'Select-String -Pattern "codex exec" -Path a.md'):
            self.assertEqual(decision(query),"allow")
        self.assertEqual(decision("codex exec run"),"deny")
        self.assertEqual(decision('git grep "codex exec"; codex exec run'),"deny")
        self.assertEqual(decision('rg "codex review" | codex exec run'),"deny")
        tc.atomic_json(self.team.path,{"stage":"paused","turn":"before"})
        with patch.object(gate,"transcript_context",side_effect=ValueError("missing request")):
            self.assertEqual(decision("git status"),"allow")
            self.assertEqual(decision("codex exec run"),"deny")

    def test_workspace_roots_only_and_private_siblings(self):
        root=self.base/"second"
        root.mkdir()
        with self.assertRaisesRegex(ValueError, "Add Folder"):
            tc.verified_binding(self.cid,root,self.state)
        payload=dict(self.payload,workspacePaths=[str(self.root),str(root)])
        tc.bind_host(payload)
        self.assertEqual(len(tc.verified_binding(self.cid,root,self.state)["roots"]),2)
        (root/".codex-bridge-local-only").touch()
        with self.assertRaisesRegex(ValueError,"local-only|Local-only"):
            tc.verified_binding(self.cid,self.root,self.state)

    def test_task_projection_labels_disambiguation_and_blocker_privacy(self):
        issue = {"issue":"Missing a catch-up event","location":"callback test","evidence":"NOT_DISPLAYED"}
        task = dict(task_id="new",workdir=str(self.root), route="build", stage="paused",limit_reached=True,
                    paused_phase="plan",discussions=3,feedback={"blocking_issues":[issue,dict(issue,issue="token=test-private")]},
                    outputs=["one/module.py","two/module.py"]+[f"f{i}.py" for i in range(9)])
        v=server._task_summary(task)
        self.assertEqual(len(set(v["outputs"])),8)
        self.assertEqual(v["outputs_count"],11)
        self.assertIn("Missing a catch-up",str(v["blockers"]))
        self.assertNotIn("NOT_DISPLAYED",str(v))
        self.assertNotIn("test-private",str(v))
        self.assertIn("方案",v["problem_zh"])
        self.assertNotIn("复核次数",v["problem_zh"])
        self.assertIn("方案",v["next_zh"])

    def test_quota_reuses_recent_success_without_raw_transport_errors(self):
        service=server.BridgeMonitorService()
        good={"ok":True,"available":True,"mode":"chatgpt_official","windows":[{"remaining_percent":75,"resets_at":4102444800}]}
        bad={"ok":False,"available":False,"mode":"unavailable","reason":"-32603 error sending request for url (internal.example)"}
        with patch.object(bc,"query_codex_quota",side_effect=[bad,good,bad,good]):
            outage=service.get_quota(force=True)
            self.assertFalse(outage["available"])
            self.assertNotIn("internal.example",str(outage))
            self.assertFalse(service.get_quota(force=True).get("stale"))
            cached=service.get_quota(force=True)
            self.assertTrue(cached["stale"])
            self.assertEqual(cached["windows"],good["windows"])
            self.assertNotIn("internal.example",str(cached))
            self.assertFalse(service.get_quota(force=True).get("stale"))

    def test_mcp_supports_long_wait_with_bounded_submit(self):
        mcp=server.StdioMcpServer()
        self.addCleanup(mcp._pool.shutdown)
        fake = Future()
        self.addCleanup(fake.cancel)
        args = dict(conversation=self.cid,workdir=str(self.root),request_json=json.dumps(self.brief()))
        with patch.object(mcp._pool,"submit",return_value=fake),patch.object(fake,"result",side_effect=TimeoutError()) as wait:
            self.assertTrue(mcp._team_call(args,True)["running"])
            self.assertGreater(wait.call_args.kwargs["timeout"],2)
            self.assertTrue(mcp._team_call(dict(args,wait_seconds=45),False)["running"])
            self.assertEqual(wait.call_args.kwargs["timeout"],45)




    def test_active_task_and_older_pauses_remain_distinguishable(self):
        self.team.handle(self.brief())
        self.send("pause",reason="need a fresh decision")
        old=tc.read_json(self.team.path)
        self.append("USER_INPUT","请以新版要求开始新的验收。")
        fresh=self.team.handle(self.brief())
        tc.atomic_json(self.team.folder/"ffffffffffff.json",dict(old,task_id="wrong-owner",stage="start"))
        listed=server.recent_workflows(Path(self.state))
        self.assertEqual([t["task_id"] for t in listed],[fresh["task_id"],old["task_id"]])
        self.assertTrue(listed[1]["archived"])
        self.assertFalse(listed[0].get("archived"))
        self.assertNotIn("context",json.dumps(listed[1]))

    def test_old_plan_pause_and_fix_hints_have_no_raw_data_echo(self):
        item={"issue":"Missing negative case","suggested_fix":"Add empty input","evidence":"RAW_EXAMPLE"}
        task={"stage":"paused","task_id":"a","paused_phase":"plan","route":"build","discussions":3,
              "feedback":{"blocking_issues":[item,dict(item,suggested_fix="password=test-sample")]},
              "limit_reached":True,"contract":{"goal":"x"*260}}
        view=server._task_summary(task)
        self.assertEqual(view["budget_version"],1)
        self.assertEqual(view["goal_detail"],task["contract"]["goal"])
        self.assertIn("Add empty input",str(view["fix_hints"]))
        self.assertNotIn("test-sample",str(view))
        self.assertNotIn("RAW_EXAMPLE",str(view))
        task["pause_kind"]="privacy"
        view=server._task_summary(task)
        self.assertFalse(view["fix_hints"])
        self.assertFalse(view["blockers"])

    def test_rejection_numbering_survives_more_than_one_review_stage(self):
        self.team.handle(self.brief())
        self.agree()
        self.send("work")
        self.send("reject",reason="missing input case",fix="add a boundary example")
        self.agree("include the boundary")
        self.send("work")
        self.receipts()
        self.fail_review=True
        self.audit()
        stored=tc.read_json(self.team.path)
        self.assertIn("missing input case",stored["regressions"]["R1"])
        self.assertIn("off by one",stored["regressions"]["R2"])
        self.fail_review=False
        self.agree("also remove the offset")
        self.send("work")
        self.receipts()
        self.audit()
        self.assertIn("missing input case",self.calls[-1][1].prompt)
        self.assertTrue(self.finish()["dual_approved"])

    def test_quota_stale_deadline_auth_and_expired_cache(self):
        service=server.BridgeMonitorService()
        good={"ok":True,"available":True,"windows":[{"remaining_percent":80,"resets_at":20000}]}
        bad={"ok":False,"available":False,"reason":"error sending request"}
        auth={"ok":False,"available":False,"reason":"401 Unauthorized"}
        with patch.object(bc,'query_codex_quota',side_effect=[good,bad,bad,good,auth,bad]), \
             patch.object(server.time,'time',return_value=50),patch.object(server.time,'monotonic') as mono:
            mono.return_value=100
            self.assertTrue(service.get_quota()["available"])
            mono.return_value=399
            self.assertTrue(service.get_quota()["stale"])
            mono.return_value=401
            self.assertFalse(service.get_quota()["available"])
            self.assertTrue(service.get_quota(force=True)["available"])
            self.assertEqual(service.get_quota(force=True)["reason_code"],"auth")
            self.assertFalse(service.get_quota(force=True)["available"])

    def test_successful_test_delivery_does_not_erase_worker_product_blockers(self):
        self.team.handle(self.brief())
        self.agree()
        self.bad_report = {"status":"completed", "verification":{"verified":True},
                           "blockers":["actual product fails for zero", "negative case is wrong"]}
        r=self.send("work")
        self.assertEqual(r["stage"],"agree")
        self.assertEqual(set(r["regressions"]), {"R1","R2"})
        self.bad_report=None
        self.agree("fix the reported boundaries")
        self.assertIn("actual product fails for zero",self.calls[-1][1].prompt)
        self.send("work")
        self.receipts()
        with self.assertRaisesRegex(ValueError, "evidence"):
            self.send("audit", evidence={"C1":"test 2+2", "C2":"sample"})
        self.assertEqual(self.audit()["stage"],"finish")
        self.assertTrue(self.finish()["dual_approved"])


    def test_read_only_punctuation_and_backslash_terminated_quoted_path(self):
        for command, expected in [
                ("rg 'codex exec|Start-Process' .","allow"),
                ("rg 'codex exec|x > y' .","allow"),
                (r"""rg 'codex exec|codex review' ".\" | codex exec demo""","deny"),
                (r"""rg 'codex exec|codex review' ".\" | python codex_bridge.py run --prompt demo""","deny"),
                ('rg "$(codex exec demo)" .',"deny")]:
            decision=gate.evaluate_pre_tool_use(dict(self.payload,toolCall={"name":"run_command","args":{"CommandLine":command}}))
            self.assertEqual(decision["decision"],expected,command)

    def test_quota_timeout_without_exception_detail(self):
        service=server.BridgeMonitorService()
        good={"ok":True,"available":True,"mode":"chatgpt_official","windows":[{"remaining_percent":60}]}
        with patch.object(bc,"query_codex_quota",side_effect=[good,TimeoutError()]):
            service.get_quota(force=True)
            last=service.get_quota(force=True)
            self.assertTrue(last.get("stale"))
            self.assertEqual(last["reason_code"],"timeout")


    def assert_shell_decisions(self, cases, *, portable=True):
        """Feed actual Parser.ParseInput output in a batch to avoid one shell launch per fixture."""
        commands = [cmd for cmd,_ in cases]
        native = gate._parse_powershell(commands)
        if os.name == "nt" and (Path(os.environ["ProgramFiles"]) / "PowerShell/7/pwsh.exe").exists():
            self.assertTrue(all(row is not None for row in native), "Native parser failed for a fixture")
        for mode,parsed in (("PowerShell",native),("fallback",[None]*len(native))):
            if mode=="fallback" and not portable:
                continue
            if mode=="PowerShell" and all(row is None for row in native):
                continue
            responses=dict(zip(commands,parsed))
            with patch.object(gate,"_powershell_commands",side_effect=lambda cmd:responses[cmd]):
                for line,expected in cases:
                    with self.subTest(line=line,mode=mode):
                        decision=gate.evaluate_pre_tool_use(dict(self.payload,toolCall={
                            "name":"run_command","args":{"CommandLine":line}}))["decision"]
                        self.assertEqual(decision,expected)

    def test_native_nested_readers_ignore_their_own_search_text(self):
        self.assert_shell_decisions([
            ("'x' | ForEach-Object { rg 'codex exec|codex review' . }","allow"),
            ("'x' | ForEach-Object { rg 'codex exec|version' . | codex exec demo }","deny"),
            ("'x' | ForEach-Object { Select-String -Pattern 'codex exec|review' *.py }","allow"),
            ("Write-Output 'codex exec demo'","allow"),
            ("Write-Output $(codex 'exec' demo)","deny"),
        ],portable=False)

    def test_search_and_dispatch_matrix(self):
        cases=[]
        for base in ("rg", "git grep", "git -C . grep", "Select-String -Pattern"):
            for quote in ("'", '"'):
                for pattern in ("codex exec|codex review", "codex exec|Start-Process", "codex exec > x"):
                    query = f"{base} {quote}{pattern}{quote}"
                    cases.append((query,"allow"))
                    for chain in (" | ","; "," && "):
                        for launch in ("codex exec demo","python codex_bridge.py run --prompt demo"):
                            command = query + chain + launch
                            cases.append((command,"deny"))
        self.assert_shell_decisions(cases)

    def test_powershell_quoted_windows_directory_in_any_argument_position(self):
        cases=[]
        # In PowerShell a trailing backslash is part of the path, never a quote escape.
        paths = (r'".\"',r'"C:\demo folder\"',r'".\\"',r"'.\'",r'"D:\data folder\\\"',r'"A|B\"')
        for path in paths:
            for flag in (""," -n"," --hidden --color never"," -g '*.py'"):
                for base in (f"""rg 'codex exec|codex review' {path}{flag}""",
                             f"""rg {path}{flag} 'codex exec|Start-Process'"""):
                    self.assertEqual(gate._split_shell_segments(base),[base])
                    cases.append((base,"allow"))
                    for joiner in (" | ", " && ", "; "):
                        for cmd in ("codex exec demo","python codex_bridge.py run --prompt demo"):
                            line=base+joiner+cmd
                            self.assertEqual(gate._split_shell_segments(line),[base,cmd])
                            cases.append((line,"deny"))
        self.assertEqual(gate._tokenize_segment(r'rg ".\" -n'),["rg",".\\","-n"])
        self.assertEqual(gate._tokenize_segment('rg "a'+"`"+'"b|c" -n'),["rg",'a"b|c',"-n"])
        self.assertEqual(gate._tokenize_segment("rg 'can''t|process' -n"),["rg","can't|process","-n"])
        self.assert_shell_decisions(cases)

    def test_literal_escaped_quotes_are_search_data_not_dispatch(self):
        cases=[]
        tick=chr(96)
        for tool in ("rg", "git grep", "Select-String -Pattern"):
            for term in ('"codex exec|'+tick+'""', '"'+tick+'"codex exec|x'+tick+'""',
                         '"codex exec|""word"""', """'codex exec|"'""", "'codex exec|$(x)'",
                         '"codex exec|a'+tick+'">b;Start-Process"', '"codex exec|a\'b"'):
                query=tool+' '+term
                cases.append((query,"allow"))
                for suffix in (" | codex exec demo","; python codex_bridge.py run --prompt demo"):
                    cases.append((query+suffix,"deny"))
            for term in ('"$(codex exec demo)"', '"x'+tick+'"$(codex exec demo)"', '$(codex exec demo)'):
                cases.append((tool+' '+term,"deny"))
        self.assert_shell_decisions(cases)

    def test_powershell_literal_metacharacters_and_quoted_subcommands(self):
        cases=[]
        tick=chr(96)
        for tool in ("rg","git grep","Select-String -Pattern"):
            for literal in (tick+"$(x)",tick+"$(codex exec fake)",tick+"|",tick+";",tick+"n",
                            "@(demo)",tick+tick, '""',tick+'"',tick+"$",tick+"("):
                line=tool+' "codex exec|'+literal+'"'
                cases.append((line,"allow"))
                cases.append((line+' | codex "exec" demo',"deny"))
            for cmd in ('$(codex "exec" demo)',"$(codex 'exec' demo)",'"$(codex exec demo)"',
                        "(codex exec demo)",'$(python codex_bridge.py "run" demo)'):
                line=tool+" "+cmd
                cases.append((line,"deny"))
        self.assert_shell_decisions(cases)

    def test_quoted_commands_use_decoded_argv(self):
        cases=[]
        for name in ("codex","codex.exe","codex.cmd","codex.ps1",r'& "C:\Tools Space\codex.exe"'):
            for options in (""," --full-auto"," -m example"," --model 'some example'"):
                for verb in ("exec","resume","review","fork","e"):
                    for arg in (verb,'"'+verb+'"',"'"+verb+"'"):
                        command=f"rg x | {name}{options} {arg} demo"
                        cases.append((command,"deny"))
        for command in ('codex "exec" --help','git grep "codex exec"','codex debug models',
                        'codex "execution"','codex "reviewed"','codex "help" exec'):
            cases.append((command,"allow"))
        self.assert_shell_decisions(cases)

    def test_plain_directory_avoids_unnecessary_git_launch(self):
        folder=self.base / "non_repo"
        folder.mkdir()
        with patch.dict(os.environ, {},clear=True), patch.object(bc,"_run_git",return_value=None) as run:
            before=bc.snapshot_workspace(folder)
            (folder/"sample.md").write_text("content",encoding="utf8")
            audit=bc.diff_workspace_snapshot(folder,before)
            self.assertEqual(audit["changed_files"],[{"path":"sample.md","status":"added"}])
            run.assert_not_called()
            (folder/".git").write_text("gitdir: example",encoding="utf8")
            sub=folder/"nested"
            sub.mkdir()
            bc.snapshot_workspace(sub)
            run.assert_called_once_with(sub,["rev-parse","--show-toplevel"])
            run.reset_mock()
            os.environ["GIT_DIR"]="custom"
            bc.snapshot_workspace(self.base)
            run.assert_called_once()

    def test_timing_preserves_command_and_end_to_end_cost(self):
        store=bc.BridgeTelemetryStore(self.base/"cost")
        with patch.object(bc.time,"time",return_value=10):
            store.start_call(call_id="cost",mode="review",alias="audit",workdir=str(self.base),
                             model="m",effort="high",sandbox="read-only",ephemeral=False,prompt_preview="inspect")
        with patch.object(bc.time,"time",return_value=91.5):
            store.finish_call("cost",ok=True,status="complete",session_id="local",duration_sec=30.9,
                              usage=None,changed_files=[],conclusion=None,error=None,run_dir=str(self.base),
                              snapshot_sec=50.2)
        item=store.read_snapshot()["recent_calls"][0]
        self.assertEqual((item["duration_sec"],item["total_sec"],item["snapshot_sec"]),(30.9,81.5,50.2))


    def test_quoted_user_addressee_survives_every_exchange(self):
        self.append("USER_INPUT","你读这个说明，自己写一句提示，交给 GPT 核查。")
        self.team.handle(self.brief("write"))
        self.agree()
        self.audit(draft="请按说明办理。")
        for _,options,_,_ in self.calls:
            if options.workflow["stage"] not in ("consult","plan","audit"):
                continue
            text=options.prompt
            self.assertIn("你读这个说明，自己写一句提示，交给 GPT 核查。",text)
            self.assertIn('"addressed_to": "Gemini"',text)
            self.assertIn('"prose_author": "Gemini"',text)
            self.assertIn('"failure_policy":',text)
            self.assertIn('"recipient_role": "read-only reviewer"',text)
            self.assertIn("你",text)
            self.assertIn("you",text)
            self.assertEqual(options.sandbox,"read-only")

    def test_worker_gets_scoped_role_without_reassigning_the_user_voice(self):
        self.team.handle(self.brief())
        self.agree()
        self.send("work")
        text=self.calls[-1][1].prompt
        self.assertIn('"recipient_role": "technical implementer"',text)
        self.assertIn('"prose_author": "Gemini"',text)
        self.assertIn('"addressed_to": "Gemini"',text)


    def test_mcp_does_not_lend_its_input_pipe_to_git_or_model_discovery(self):
        done=SimpleNamespace(returncode=0,stdout='{"models":[]}')
        with patch.object(bc.subprocess,"run",return_value=done) as run:
            bc._run_git(self.root,["rev-parse","--show-toplevel"])
            self.assertEqual(run.call_args.kwargs.get("stdin"),bc.subprocess.DEVNULL)
            with patch.object(bc,"find_codex_binary",return_value="codex"),patch.object(bc,"get_codex_home",return_value=self.root):
                bc.read_codex_models_catalog(codex_home=self.root,refresh=True)
            self.assertEqual(run.call_count,2)
            self.assertEqual(run.call_args.kwargs.get("stdin"),bc.subprocess.DEVNULL)

    def test_powershell_markdown_continuation_and_command_subexpressions(self):
        tick=chr(96)
        fixtures=[
            ("rg 'codex exec|"+tick+"codex review"+tick+"' .","allow"),
            ("Select-String -Pattern 'codex exec|"+tick+"codex review"+tick+"' a.md","allow"),
            ('rg x | codex '+tick+'\n"exec" demo',"deny"),
            ('codex '+tick+'\r\n  "exec" demo',"deny"),
            ('rg $(codex.ps1 "exec" demo)',"deny"),
            ('rg $(codex e demo)',"deny"),
            ('rg x | Select-String -Pattern $(codex.bat "review" demo)',"deny"),
            ('rg $(python.exe -B codex_bridge.py "run" demo)',"deny"),
            ("""rg '$(codex.ps1 "exec" demo)'""","allow"),
        ]
        for line,expected in fixtures:
            with self.subTest(line=line):
                decision=gate.evaluate_pre_tool_use(dict(self.payload,toolCall={
                    "name":"run_command","args":{"CommandLine":line}}))["decision"]
                self.assertEqual(decision,expected)


    def test_search_flags_and_redirection_keep_queries_as_data(self):
        cases=[]
        term="'codex exec|codex review'"
        for tool in ("rg --pretty", "rg --pre-glob '*.txt'", "rg --heading --color never", "rg --",
                     "git grep", "git -c color.ui=never --no-pager grep -n", "git -C . --literal-pathspecs grep",
                     "Select-String -Pattern","sls -Pattern", "findstr.exe /R", "grep --color=always"):
            for redirection in ("", " 2>$null"," 2>&1"," *> $null"):
                query=f"{tool} {term} plugin.json{redirection}"
                for more in (""," | codex exec demo",' | codex "review" demo',
                             " | python -B codex_bridge.py run --prompt demo"):
                    line=query+more
                    cases.append((line,"deny" if more else "allow"))
        self.assert_shell_decisions(cases)
        for query in ("rg --pre=convert x", "rg --pre tool x","git grep --open-files-in-pager=tool x"):
            self.assertFalse(gate._lookup_only(query))
        self.assertTrue(gate._lookup_only("rg -- '--pre' ."))


    def test_word_boundaries_use_powershell_smart_quotes_and_redirects(self):
        for left,right in (("“","”"),("‘","’"),('"','"'),("'","'")):
            query=f"rg {left}codex exec|codex review{right} plugin.json"
            self.assertFalse(gate._separate_dispatch(query,self.payload),query)
            launch=f"rg x | codex {left}exec{right} demo"
            self.assertTrue(gate._separate_dispatch(launch,self.payload),launch)
        for prefix,verb in (("codex","exec"),("python -B skills/codex-bridge/scripts/codex_bridge.py","run")):
            for op in ("2>&1", "2>$null"):
                line=f"rg x | {prefix} {op} {verb} demo"
                self.assertTrue(gate._separate_dispatch(line,self.payload),line)


    def test_powershell_static_launchers_and_nested_searches(self):
        query="rg --count 'codex exec|codex review' tests/test_team.py 2>&1"
        cases=[("pwsh -NoProfile -Command { 'x' | ForEach-Object { "+query+" } }","allow"),
               ('pwsh -NoProfile -Command "'+query+'"',"allow"),
               ("pwsh -NoProfile -Command { "+query+" | codex e task }","deny"),
               ("rg x | codex.exe --% exec demo","deny"),
               ("rg x | codex.exe --% review demo","deny"),
               ("rg x | codex.exe --% debug models","allow"),
               ("Start-Process -FilePath codex.exe -ArgumentList @('debug','models')","allow")]
        for exe in ("codex.exe","codex","codex.cmd"):
            for arg in ("@('exec','demo')","‘exec’,‘demo’","'exec','demo'","'exec demo'"):
                for command in ("Start-Process -FilePath "+exe+" -ArgumentList "+arg+" -Wait",
                                "Start-Process -Wait -ArgumentList "+arg+" -FilePath "+exe,
                                "Start-Process -FilePath:"+exe+" -ArgumentList:"+arg):
                    cases.append((query+" | ForEach-Object { "+command+" }","deny"))
        self.assert_shell_decisions(cases,portable=False)

    def test_inline_hook_regression_loop_is_data(self):
        text = """import sys
sys.path.insert(0,'hooks')
import quality_gate as gate
for command in ['codex exec demo','codex review','rg codex']:
    print(gate._parse_powershell([command]))
    print(gate.evaluate_pre_tool_use({'toolCall':{'name':'run_command','args':{'CommandLine':command}}}))
"""
        check='python -B -c "'+text+'"'
        self.assertFalse(gate._separate_dispatch(check,self.payload))
        self.assertTrue(gate._separate_dispatch(check+" | codex review",self.payload))
        real='python -B -c "'+text+"import subprocess; subprocess.run(['codex','exec','demo'])"+'"'
        self.assertTrue(gate._separate_dispatch(real,self.payload))


    def test_bound_launcher_parameters_nested_code_and_windows_native_tail(self):
        prefix="rg 'version|codex exec' plugin.json | "
        commands=[
            "Start-Process -ArgumentList @('exec','demo') codex.exe -Wait",
            "Start-Process -ArgumentList @('exec','demo') -FileP codex.exe -Wait",
            "saps -Args @('review','demo') -Wait codex",
            "Start-Process codex -ArgumentList @('-C',\"C:\\O'Brien\",'exec','demo')",
            "codex.exe --% -C C:\\O'Brien exec demo",
            "codex.exe --% -C \"C:\\O'Brien work\" review demo",
            "pwsh -NoProfile -Command 'rg ''version|codex exec'' plugin.json | codex.exe 2> $null exec demo'",
            "pwsh -c 'rg ''version|codex exec'' plugin.json | codex.exe 2>err.txt exec demo'",
            "pwsh -c 'pwsh -c ''codex.exe 2> $null exec demo'''",
        ]
        cases=[(prefix+cmd,"deny") for cmd in commands]
        cases.extend((prefix+"ForEach-Object { "+cmd+" }","deny") for cmd in commands[:4])
        cases.extend([(prefix+"Start-Process -Args @('debug','models') -FileP codex -Wait","allow"),
                      ("pwsh -NoProfile -Command 'rg ''version|codex exec'' plugin.json 2> $null'","allow"),
                      ("pwsh -c 'rg ''codex exec|codex review'' plugin.json 2>err.txt'","allow")])
        self.assert_shell_decisions(cases,portable=False)


    def test_windows_native_arguments_are_bound_before_decoding_shell_commands(self):
        cases=[]
        for inner,result in (("codex.exe exec demo","deny"),("codex.exe 2>$null review demo","deny"),
                             ("codex.exe 2> err.txt exec demo","deny"),("codex debug models","allow"),
                             ("rg 'codex exec|version' plugin.json","allow")):
            escaped=inner.replace("'","''")
            launch="Start-Process -FilePath pwsh.exe -ArgumentList @('-NoProfile','-Command','\""+escaped+"\"') -Wait"
            cases.append(("rg 'version|codex exec' plugin.json | ForEach-Object { "+launch+" }",result))
            cases.append(('pwsh.exe --% -NoProfile -Command "'+inner+'"',result))
        self.assert_shell_decisions(cases,portable=False)

    def test_hook_self_test_data_is_not_dispatch(self):
        # A nested mock payload used in a hook unit test is data, not a launch.
        source = """import quality_gate as gate
print(gate.evaluate_pre_tool_use({'toolCall':{'name':'run_command','args':{'CommandLine':'codex exec example'}}}))
"""
        for extra,deny in [("",False),("import subprocess; subprocess.run(['codex','exec','trial'])",True)]:
            command = 'python -B -c "' + source + extra + '"'
            self.assertEqual(gate._separate_dispatch(command,self.payload),deny)

    def test_public_search_is_not_dispatch_but_piped_execution_is(self):
        for command, expected in [
            ("rg 'codex exec|codex review' .","allow"),
            ('git grep "codex exec|codex fork" -- "*.py"',"allow"),
            ("rg x . | python skills/codex-bridge/scripts/codex_bridge.py run --prompt demo","deny"),
            ("rg x . | python codex_bridge.py run --prompt demo; python codex_bridge.py status","deny"),
            ("rg 'codex exec|codex review' . | codex exec run","deny")]:
            result=gate.evaluate_pre_tool_use(dict(self.payload,toolCall={"name":"run_command","args":{"CommandLine":command}}))
            self.assertEqual(result["decision"],expected,command)

    def test_no_second_unfiltered_issue_channel_and_long_disambiguation(self):
        issue={"issue":"confidential demo"}
        p = "public/"+"a"*164
        task=dict(task_id="test",stage="agree",route="build",feedback={"blocking_issues":[issue]},
                  outputs=[p+"left/stats.py",p+"right/stats.py"])
        for limited in (True, False):
            data=server._task_summary(dict(task,limit_reached=limited,stage="paused" if limited else "agree"))
            self.assertNotIn("confidential demo",json.dumps(data))
            self.assertEqual(len(set(data["outputs"])),2)
            self.assertTrue(all(path.endswith("/stats.py") and len(path)<=160 for path in data["outputs"]))

    def test_quota_reading_cannot_be_reused_beyond_actual_window(self):
        service=server.BridgeMonitorService()
        good={"ok":True, "available":True, "windows":[{"remaining_percent":80,"resets_at":205}]}
        bad={"ok":False, "available":False, "reason":"error sending request"}
        with patch.object(bc,"query_codex_quota",side_effect=[good,bad]), patch.object(server.time,"time",return_value=210):
            service.get_quota(force=True)
            self.assertFalse(service.get_quota(force=True).get("available"))

    def test_discussion_has_hard_three_call_limit_no_self_restart(self):
        self.assertEqual(self.team.handle(self.brief())["discussions"], 0)
        self.fail_review = True
        self.assertEqual(self.agree()["discussions"], 1)
        self.assertEqual(self.agree("first repair")["discussions"], 2)
        result = self.agree("reconcile evidence")
        self.assertEqual((result["stage"], result["discussions"]), ("paused", 3))
        self.assertTrue(result["last_result"]["blocking_issues"])
        self.assertFalse(result["dual_approved"])
        for action in ("agree", "work", "finish", "amend", "start"):
            with self.assertRaisesRegex(ValueError, "limit reached"):
                self.send(action)
        self.assertEqual(len(self.calls), 4)
        self.append("USER_INPUT", "我决定调整边界，请按新要求开始。")
        self.assertEqual(self.team.handle(self.brief())["discussions"], 0)

    def test_approved_round_three_cannot_mask_later_audit_failure(self):
        self.team.handle(self.brief("write"))
        self.fail_review = True
        self.agree()
        self.agree("incorporate first counterexample")
        self.fail_review = False
        self.agree("resolve")
        self.fail_review = True
        result = self.audit(draft="draft with an error")
        self.assertEqual(result["stage"], "agree")
        self.assertTrue(result["repair_pending"])
        self.assertFalse(result["dual_approved"])
        self.assertEqual((result["discussions"], result["audits"]), (3, 1))

    def test_worker_rechecks_catalog_for_new_flagship_at_dispatch(self):
        self.team.handle(self.brief())
        self.agree()
        with patch.object(team, "read_codex_models_catalog", return_value=catalog("gpt-6.4-astra", "gpt-6.3-astra")) as lookup:
            self.send("work")
            self.assertTrue(lookup.call_args.kwargs["refresh"])
        self.assertEqual(self.calls[-1][1].model, "gpt-6.4-astra")

    def test_worker_does_not_fall_back_to_stale_flagship(self):
        self.team.handle(self.brief())
        self.agree()
        stale = dict(catalog("gpt-6.3-astra"), stale=True)
        with patch.object(team, "read_codex_models_catalog", return_value=stale):
            with self.assertRaisesRegex(ValueError, "flagship"):
                self.send("work")
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.team.status()["stage"], "work")

    def test_gemini_must_write_every_declared_text_delivery(self):
        names = ["invite.md", "notes.md"]
        self.team.handle(dict(self.brief("write"), outputs=names))
        self.agree()
        for name in names:
            path = self.root / name
            path.write_text("Example", encoding="utf8")
            if name == names[0]:
                self.tool("write_file", {"Path": str(path)})
            self.tool("read_file", {"Path": str(path)})
        with self.assertRaisesRegex(ValueError, "notes.md"):
            self.audit(draft="Example")
        self.tool("edit_file", {"Path": str(path)})
        self.tool("read_file", {"Path": str(path)})
        self.assertEqual(self.audit(draft="Example")["stage"], "finish")

    def test_gemini_authors_text_and_cannot_copy_the_audit_as_final(self):
        self.team.handle(self.brief("write"))
        self.assertEqual(self.agree()["stage"], "audit")
        with self.assertRaises(ValueError):
            self.send("work")
        with self.assertRaises(ValueError):
            self.audit()
        self.assertEqual(self.audit(draft="举个例子，两个苹果加一个苹果是三个。")["stage"], "finish")
        with self.assertRaises(ValueError):
            self.send("finish", approve=True, reason="all checked", presentation="checked the example")
        with self.assertRaisesRegex(ValueError, "exact approved draft"):
            self.finish()
        accepted = self.send("finish", approve=True, reason="各项核对通过")
        self.assertTrue(accepted["dual_approved"])
        self.assertEqual(accepted["presentation"], accepted["approved_draft"])
        self.assertTrue(all(call[1].sandbox == "read-only" for call in self.calls))
        self.append("USER_INPUT", "这次我要给老师做一道新习题。")
        fresh = self.team.status()
        self.assertEqual(fresh["stage"], "start")
        self.assertNotIn("approved_draft", fresh)
        self.assertFalse(fresh["dual_approved"])
        self.team.handle({"action": "start", "route": "direct", "reason": "simple"})
        self.assertTrue((self.team.folder / (accepted["task_id"] + ".json")).is_file())

    def test_user_steering_and_inputs_invalidate_prior_approval(self):
        (self.root / "facts.txt").write_text("4", encoding="utf8")
        self.team.handle(dict(self.brief(), inputs=["facts.txt"]))
        self.agree()
        (self.root / "facts.txt").write_text("7", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "authoritative input"):
            self.send("work")
        self.append("USER_INPUT", "目标改了，请重新讨论。")
        with self.assertRaisesRegex(ValueError, "User instruction"):
            self.send("work")
        self.assertEqual(self.send("amend", **{k: v for k, v in self.brief().items() if k != "action"})["stage"], "agree")
        self.assertIn("目标改了", self.calls[-1][1].prompt)

    def test_malformed_review_and_unverified_execution_fail_closed(self):
        self.team.handle(self.brief())
        self.bad_report = dict(review(), checked_items=["C1 only"])
        result = self.agree()
        self.assertEqual(result["stage"], "paused")
        self.assertFalse(result["dual_approved"])
        self.bad_report = None
        self.append("USER_INPUT", "开始新的独立任务。")
        self.team.handle(self.brief())
        self.agree()
        self.bad_report = {"status": "completed", "verification": {"verified": False}, "blockers": []}
        self.assertEqual(self.send("work")["stage"], "agree")
        with self.assertRaises(ValueError):
            self.finish()

    def test_stale_revision_scope_escape_and_secret_checks(self):
        with self.assertRaises(ValueError):
            self.team.handle(dict(self.brief(), outputs=["../outside.md"]))
        with self.assertRaises(ValueError):
            self.team.handle(dict(self.brief(), inputs=[".env"]))
        with self.assertRaises(ValueError):
            self.team.handle(dict(self.brief(), context="password=example"))
        with self.assertRaises(ValueError):
            self.team.handle(dict(self.brief(), history=[1]))
        with self.assertRaises(ValueError):
            self.team.handle(dict(self.brief(), sharing="private"))
        self.assertFalse(self.calls)
        self.team.handle(self.brief())
        with self.assertRaisesRegex(ValueError, "stale"):
            self.team.handle({"action": "agree", "revision": "old"})
        with self.assertRaisesRegex(RuntimeError, "running"):
            with team.workflow_lock(self.team.folder):
                self.agree()

    def test_registration_cannot_mix_two_chats_or_bind_an_unrelated_folder(self):
        for cid in ("a", "b"):
            path = self.art.parent / cid / "memory_ledger.md"
            path.parent.mkdir()
            path.write_text(f"Only in session {cid}", encoding="utf8")
            cs.register_active_ledger(workspace_paths=[str(self.root)], ledger_path=str(path),
                                      conversation_id=cid, state_dir=self.state)
        self.assertEqual(cs.resolve_active_ledger(self.root, state_dir=self.state), (None, "ambiguous"))
        pack = cs.build_context_pack(self.root, state_dir=self.state, conversation_id="a")
        self.assertIn("Only in session a", pack["text"])
        self.assertNotIn("Only in session b", pack["text"])
        with self.assertRaises(ValueError):
            tc.verified_binding(self.cid, self.root.parent, self.state)
        self.assertEqual(tc.bind_host(dict(self.payload, conversationId="wrong")), {})

    def test_new_workspace_hook_notifies_before_board_exists_and_stop_is_bounded(self):
        result = gate.evaluate_pre_invocation(self.payload)
        note = result["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("team --workdir", note)
        self.assertIn(self.cid, note)
        self.assertEqual(gate.evaluate_pre_invocation(self.payload), {})
        self.team.handle(self.brief())
        note = gate.evaluate_pre_invocation(self.payload)["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertLess(len(note), 300)
        self.append("CHECKPOINT")
        refreshed = gate.evaluate_pre_invocation(self.payload)["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("压缩后", refreshed)
        self.assertIn(self.cid, refreshed)
        self.assertEqual(gate.evaluate_pre_invocation(self.payload), {})
        call = {"name": "run_command", "args": {"CommandLine": "python codex_bridge.py run --prompt x"}}
        self.assertEqual(gate.evaluate_pre_tool_use(dict(self.payload, toolCall=call))["decision"], "deny")
        call["args"]["CommandLine"] = "python codex_bridge.py team --conversation another"
        self.assertEqual(gate.evaluate_pre_tool_use(dict(self.payload, toolCall=call))["decision"], "deny")
        stopping = dict(self.payload, hookEventName="Stop", fullyIdle=True, terminationReason="NO_TOOL_CALL")
        self.assertEqual(gate.handle_hook_payload(stopping)["decision"], "continue")
        self.assertEqual(gate.handle_hook_payload(stopping), {})
        self.assertEqual(gate.handle_hook_payload(dict(stopping, continuationActive=True)), {})

    def test_ledger_preserves_tail_skips_template_and_paused(self):
        ledger = self.art / "memory_ledger.md"
        ledger.write_text("# L1\n- Hard constraint\n" + "x" * 7000 + "\n## Active Files & Next\nlatest-file.py", encoding="utf8")
        pack = cs.build_context_pack(self.root, state_dir=self.state, explicit_ledger=str(ledger))
        self.assertIn("latest-file.py", pack["text"])
        self.assertIn("Hard constraint", pack["text"])
        self.assertFalse(cs._is_substantive_ledger("# Template\n- Done (with evidence):\n- Remaining:"))
        self.assertFalse(cs._is_substantive_ledger("<!-- context-anchor: paused -->\nReal data"))

    def test_referential_request_needs_real_prior_evidence(self):
        self.append("USER_INPUT", "组数减一，每组人数和地点沿用，发条短信。")
        with self.assertRaisesRegex(ValueError, "Continuation"):
            self.team.handle(dict(self.brief("write"), history=[]))
        self.append("USER_INPUT", "请按我之前确认的活动方案写给家长。")
        with self.assertRaisesRegex(ValueError, "Continuation"):
            self.team.handle(dict(self.brief("write"), history=[]))
        (self.art / "memory_ledger.md").write_text(
            "# Ledger\n## Hard Constraints\n合成示例要使用周五。\n## Rejected\n勿使用周二。\n", encoding="utf8")
        self.assertEqual(set(self.team.status()["available_ledger_sections"]), {"L1", "L2"})
        self.team.handle(dict(self.brief("write"), history=[], ledger_sections=["L1"]))
        self.assertIn("周五", self.calls[0][1].prompt)
        self.assertNotIn("周二", self.calls[0][1].prompt)

    def test_worker_compares_repository_relative_changes_to_nested_workdir(self):
        folder = self.root / "package"
        folder.mkdir()
        (folder / "sum.py").write_text("pass", encoding="utf8")
        task = {"outputs": ["package/sum.py"]}
        result = {"report": {"status": "completed", "blockers": [], "verification": {"verified": True}},
                  "workspace_audit": {"mode": "git", "root": str(self.base),
                                      "changed_files": [{"path": self.root.name + "/package/sum.py"}]}}
        self.team.worker_result(task, result)
        self.assertEqual(task["stage"], "audit")
        result["workspace_audit"]["changed_files"] = [{"path": "sibling/package/sum.py"}]
        with self.assertRaisesRegex(ValueError, "undeclared"):
            self.team.worker_result(task, result)

    def test_verification_binds_directory_current_version_and_background_task(self):
        self.team.handle(self.brief())
        self.agree()
        self.send("work")
        task = tc.read_json(self.team.path)
        command = {"CommandLine": task["check"]}
        self.tool("run_command", dict(command, Cwd=str(self.base)))
        self.append("PLANNER_RESPONSE", created_at="2000-01-01T10:00:00+00:00",
                    tool_calls=[{"name": "run_command", "args": command}])
        self.append("GENERIC", "Command exited with code 0.")
        self.assertIsNone(self.team.status()["receipts"]["check_step"])
        self.append("PLANNER_RESPONSE", tool_calls=[{"name": "run_command", "args": command}])
        index = tc.last_step(self.team.binding) + 1
        tid = self.cid + "/task-" + str(index)
        self.append("GENERIC", "Tool is running as a background task with task id: " + tid, status="RUNNING")
        self.append("SYSTEM_MESSAGE", 'Task id "another/task-1" finished with result:\nCommand exited with code 0.')
        self.assertIsNone(self.team.status()["receipts"]["check_step"])
        self.append("SYSTEM_MESSAGE", f'Task id "{tid}" finished with result:\nCommand exited with code 0.')
        self.assertEqual(self.team.status()["receipts"]["check_step"], index + 2)

    def test_fresh_user_correction_wins_over_lagging_full_log(self):
        full = self.log.with_name("transcript_full.jsonl")
        full.write_bytes(self.log.read_bytes())
        self.append("USER_INPUT", "<USER_REQUEST>改为只解释减法</USER_REQUEST>")
        self.team.handle(self.brief("write"))
        self.assertIn("改为只解释减法", self.calls[0][1].prompt)
        self.assertEqual(self.calls[0][1].workflow["user_steps"], ["U0", "U3"])

    def test_truncated_request_without_full_source_cannot_be_dispatched(self):
        self.append("USER_INPUT", "<USER_REQUEST>Text <truncated 952 bytes> more text</USER_REQUEST>")
        with self.assertRaisesRegex(ValueError, "truncated"):
            self.team.handle(self.brief("write"))
        self.assertFalse(self.calls)

    def test_full_or_delayed_host_transcript_and_native_mcp_guard(self):
        for value in ("", str(self.log.with_name("transcript_full.jsonl"))):
            binding = tc.bind_host(dict(self.payload, transcriptPath=value))
            self.assertEqual(binding["transcript"], str(self.log))
        params = {"conversation": self.cid, "workdir": str(self.root)}
        args = {"ServerName": "codex-bridge_monitor", "ToolName": "codex_bridge_team", "Arguments": params}
        call = dict(self.payload, toolCall={"name": "call_mcp_tool", "args": args})
        self.assertEqual(gate.evaluate_pre_tool_use(call), {"decision": "allow"})
        args["Arguments"] = json.dumps(dict(params, conversation="not_this_session"))
        self.assertEqual(gate.evaluate_pre_tool_use(call)["decision"], "deny")

    def test_team_mcp_polls_a_single_native_exchange_and_rechecks_state(self):
        mcp = server.StdioMcpServer()
        self.addCleanup(mcp._pool.shutdown)
        identity = {"conversation": self.cid, "workdir": str(self.root)}
        params = dict(identity, wait_seconds=1, request_json=json.dumps(self.brief()))
        barrier = threading.Event()

        def delayed(**kwargs):
            args = kwargs["args"]
            store = bc.BridgeTelemetryStore(Path(self.state))
            store.start_call(call_id="test-active", mode="review", alias=kwargs["alias"],
                             workdir=args.workdir, model=args.model, effort=args.effort, sandbox=args.sandbox,
                             ephemeral=False, prompt_preview="do not return", workflow=args.workflow)
            barrier.wait(8.0)
            return self.fake_codex(**kwargs)

        with patch.object(cb, "execute_codex_turn", side_effect=delayed):
            try:
                pending = mcp._dispatch_tool("codex_bridge_team", params)
                self.assertTrue(pending["structuredContent"]["running"])
                self.assertEqual(pending["structuredContent"]["live_progress"]["model"], "gpt-6.2-sol")
                status = mcp._dispatch_tool("codex_bridge_team_status", identity)
                self.assertTrue(status["structuredContent"]["running"])
                self.assertEqual(status["structuredContent"]["live_progress"]["activity"], "starting")
                self.assertNotIn("do not return", status["content"][0]["text"])
                duplicate = mcp._dispatch_tool("codex_bridge_team", dict(params, request_json='{"action":"work"}'))
                self.assertTrue(duplicate["isError"])
            finally:
                barrier.set()
            result = mcp._dispatch_tool("codex_bridge_team_status", dict(identity, wait_seconds=3))
        self.assertEqual(result["structuredContent"]["stage"], "agree")
        self.assertIn("addition for beginners", result["content"][0]["text"])
        self.assertEqual(len(self.calls), 1)
        wrong = mcp._dispatch_tool("codex_bridge_team_status", dict(identity, conversation="sibling"))
        self.assertTrue(wrong["isError"])
