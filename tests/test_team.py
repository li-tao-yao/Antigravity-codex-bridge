from __future__ import annotations

import decimal
import io
import json
import queue
import struct
import subprocess
import traceback
import os
import sys
import threading
import tempfile
import time
import unittest
from concurrent.futures import Future
from datetime import datetime, timezone
from itertools import permutations, product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/antigravity-codex-bridge/scripts"), str(ROOT / "hooks"), str(ROOT / "mcp_server")]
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


def _cleanup_temp(tmp: tempfile.TemporaryDirectory) -> None:
    for attempt in range(5):
        try:
            tmp.cleanup()
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) != 145 or attempt == 4:
                raise
            time.sleep(0.05)


class TeamTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(_cleanup_temp, tmp)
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
        self.real_defaults = cb.resolve_defaults
        self.real_execute = cb.execute_codex_turn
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

    def brief(self, route="build"):
        return {"action":"start", "mode":"building" if route == "build" else "writing",
                "sharing":"synthetic", "history":[0], "goal":"check addition",
                "design":"show addition for beginners", "draft":"" if route=="build" else "Initial text",
                "models":{"review_model":"gpt-6.2-sol", "review_effort":"medium",
                          "work_effort":"high", "reason":"simple case"}}

    def fake_codex(self, mode, args, alias, target_session_id):
        self.calls.append((mode, args, alias, target_session_id))
        report = self.bad_report or {"summary":"addition for beginners", "ready":True,
                   "checks":["checked sum"], "optional":["try blue"], "important":[], "artifacts":[]}
        return dict(ok=True, model=args.model, effort=args.effort, sandbox=args.sandbox,
                    session_alias=alias, session_id=target_session_id or "sample-thread", report=report,
                    call_id="call-"+str(len(self.calls)), files_touched=0,
                    workspace_audit={"mode":"filesystem","changed_files":[]})

    def send(self, action, **kwargs):
        current = tc.read_json(self.team.path)
        return self.team.handle({"action": action, "revision": current["revision"], **kwargs})

    def test_selected_draft_preview_does_not_publish_unrelated_data(self):
        req = dict(self.brief("write"), draft="initial draft")
        view = self.team.handle(req)
        key = view["task_id"]
        self.assertNotIn("initial draft", json.dumps(server.recent_workflows(Path(self.state))))
        self.assertEqual(server._artifact_preview(key)["text"], "initial draft")
        done = self.send("deliver", draft="revised by Gemini", presentation="final version", verified=False,
                         checks=["only read the first paragraph"])
        self.assertEqual(done["outcome"], "unchecked")
        self.assertEqual(server._artifact_preview(key)["text"], "revised by Gemini")
        with self.assertRaises(ValueError):
            server._artifact_preview("../outside")
        (self.root / ".codex-bridge-local-only").touch()
        with self.assertRaises(ValueError):
            server._artifact_preview(key)

    def test_no_preapproval_no_other_session_on_review_and_partial_implementation(self):
        self.bad_report = {"summary":"missing legend","ready":False, "important":["units"],
                           "artifacts":["chart.svg (preview)"], "important_changes":["changed a color"]}
        result = self.team.handle(dict(self.brief(), format="data analysis"))
        self.assertEqual(result["outputs"], [])
        self.assertEqual(result["important_files"], [])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0],"run")
        self.assertEqual(result["stage"], "decide")
        closed = self.send("deliver",presentation="use as draft",remaining=["legend to check"])
        self.assertIn("units",closed["remaining"])
        self.assertEqual(closed["outcome"],"attention")

    def test_recovery_does_not_spend_a_version_or_accept_a_switched_thread(self):
        self.team.handle(dict(self.brief(),max_rounds=2))
        def other(**kwargs):
            return dict(self.fake_codex(**kwargs),session_id="foreign")
        with patch.object(cb,"execute_codex_turn",side_effect=other):
            state=self.send("iterate",feedback="fix axis")
            self.assertEqual(state["stage"],"interrupted")
            self.assertEqual(state["round"],1)
        self.assertEqual(tc.read_json(self.team.path)["session"], "sample-thread")
        done=self.send("iterate",feedback="fix axis",retry=True)
        self.assertEqual(done["round"],2)
        self.assertEqual(done["stage"],"complete")

    def test_previous_task_cannot_open_another_root_while_working(self):
        other = self.base/"workspace2"
        other.mkdir()
        tc.bind_host(dict(self.payload,workspacePaths=[str(self.root),str(other)]))
        self.team = team.Collaboration(self.args,cb)
        another = team.Collaboration(SimpleNamespace(conversation=self.cid,workdir=str(other),state_dir=self.state),cb)
        self.team.handle(dict(self.brief("write"),draft="FIRST_DRAFT_ONLY",context="PREVIOUS_SOURCE_ONLY"))
        with self.assertRaises(ValueError):
            another.handle(self.brief())
        self.send("deliver", presentation="first")
        another.handle(self.brief())
        self.assertEqual(self.calls[-1][0],"run")
        self.assertIsNone(self.calls[-1][-1])
        # The host explicitly bound both folders. The shared root is permitted in
        # --add-dir and the path legend, never as state carried over from the first task.
        args=self.calls[-1][1]
        self.assertEqual(args.add_dir,[str(self.root)])
        self.assertNotIn("FIRST_DRAFT_ONLY",args.prompt)
        self.assertNotIn("PREVIOUS_SOURCE_ONLY",args.prompt)
        packet=json.loads(args.prompt.splitlines()[-1])
        self.assertNotIn(str(self.root),json.dumps(packet,ensure_ascii=False).replace("\\\\","\\"))
        self.assertFalse(packet["handoff"]["previous_gpt"])

    def test_malformed_report_cannot_be_presented_as_verified(self):
        self.bad_report={"summary":"invalid"}
        out = self.team.handle(self.brief())
        self.assertEqual(out["round"],0)
        self.assertEqual(out["stage"],"interrupted")
        self.assertEqual(self.send("deliver", presentation="nothing verified")["outcome"],"attention")

    def test_stale_usable_disk_does_not_hide_recent_cli_after_failure_or_timeout(self):
        for failure in (OSError("fixture"),subprocess.TimeoutExpired("fixture",10)):
            with self.subTest(failure=type(failure).__name__):
                root=self.base/type(failure).__name__
                root.mkdir()
                cache=root/"models_cache.json"
                tc.atomic_json(cache,catalog("gpt-6.3-astra"))
                old=time.time()-3700
                os.utime(cache,(old,old))
                good=SimpleNamespace(returncode=0,stdout=json.dumps(catalog("gpt-6.4-astra")))
                with patch.object(bc,"find_codex_binary",return_value="mock"),patch.object(
                        bc.subprocess,"run",side_effect=[good,failure,failure,failure]),patch.object(
                        bc.time,"monotonic") as clock:
                    for age in (0,4,299,301):
                        clock.return_value=1000+age
                        result=bc.read_codex_models_catalog(root,refresh=bool(age))
                        self.assertEqual(result["used_recent_catalog"],0<age<300)
                        self.assertEqual(result["stale"],age>300)
                        if age>300:
                            with self.assertRaises(bc.CatalogUnavailable):
                                team.choose_models({"route":"build"},{},result)
                        else:
                            self.assertEqual(team.choose_models({"route":"build"},{},result)["worker"],"gpt-6.4-astra")

    def test_round_advice_distinguishes_material_revision_use_and_final_scope(self):
        for route in ("build","write"):
            task=dict(round=1,limit=3,route=route)
            clean=dict(important=[],ready=True,checks=["verified"],improvements=["tone"])
            risk=dict(important=["inconsistent result"],ready=False,checks=[])
            for report in [clean,risk,dict(clean,ready=False)]:
                first=team.next_exchange(task,report)
                self.assertIn("实质改写" if route=="write" else "实测",first)
                self.assertIn("第 2",first)
                self.assertEqual("未列出核查依据" in first,not report["checks"])
                if not report["ready"]:
                    self.assertIn("尚未确认",first)
                second=team.next_exchange(dict(task,round=2),report)
                self.assertIn("第 3 轮",second)
                self.assertIn("定向修正" if report["important"] else "建议直接交付",second)
                self.assertNotIn("第 2",second)
                for stop in [dict(task,round=3),dict(task,limit=1),dict(task,stop_requested=True)]:
                    self.assertIn("不再派工",team.next_exchange(stop,report,new_turn=True))
                    self.assertNotIn("iterate",team.next_exchange(stop,report))

    def test_recommendation_never_blocks_gemini_delivery_or_causes_another_call(self):
        self.bad_report=dict(ready=False,summary="check",important=["unknown threshold"])
        for mode in ("write","build"):
            self.append("USER_INPUT","请检查这次"+mode+"任务")
            view=self.team.handle(self.brief(mode))
            self.assertTrue(view["can_iterate"])
            self.assertIn("未列出核查依据",view["next"])
            count=len(self.calls)
            done=self.send("deliver",presentation="保留现有版本")
            self.assertEqual((done["stage"],done["round"],done["outcome"]),("complete",1,"attention"))
            self.assertEqual(len(self.calls),count)

    def test_manuscripts_declared_twice_can_be_reviewed_in_place_but_evidence_stays_fixed(self):
        docs=["正文.docx","附表.docx","回信.docx"]
        source=self.root/"测量.csv"
        source.write_text("1,2","utf8")
        for n in docs:
            (self.root/n).write_text("first","utf8")
        self.bad_report=dict(ready=True,summary="已看数据与稿件",artifacts=["./测量.csv",*docs])
        first=self.team.handle(dict(self.brief("write"),draft="",inputs=[source.name,*docs],outputs=docs))
        self.assertEqual(first["outputs"],docs)
        initial=json.loads(self.calls[0][1].prompt.splitlines()[-1])
        self.assertEqual(list(initial["brief"]["inputs"]),[source.name])
        self.assertEqual(initial["outputs"],docs)
        for n in docs:
            (self.root/n).write_text("revision","utf8")
        self.append("USER_INPUT","更正，结论只适用于同一试件。")
        view=self.team.status()
        self.assertTrue(view["files_changed"] and view["can_iterate"])
        self.assertIn("关键更正",view["next"])
        self.assertIn("送审后文件有变化",view["next"])
        second=self.send("iterate")
        self.assertEqual(second["round"],2)
        self.assertEqual((self.calls[1][0],self.calls[1][3]),("resume","sample-thread"))
        self.assertEqual(self.calls[1][1].sandbox,"read-only")
        packet=json.loads(self.calls[1][1].prompt.splitlines()[-1])
        self.assertEqual(packet["revised_files"],docs)
        self.assertIn("同一试件",str(packet["brief"]["user_words"]))
        self.assertIn("本轮新增或改写",Path(second["handoffs"]["2"]["to_gpt"]).read_text("utf8"))
        for n in docs:
            self.assertNotEqual(first["history"][0]["snapshot"][n],second["history"][1]["snapshot"][n])
        self.assertNotIn("files_changed",second)
        source.write_text("1,3","utf8")
        self.assertFalse(self.team.status()["can_iterate"])
        with self.assertRaisesRegex(ValueError,"依据的文件"):
            self.send("iterate",feedback="核对",outputs=[*docs,source.name])
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.send("deliver",presentation="标明原始数据变动")["outcome"],"attention")

    def test_source_only_document_remains_immutable_and_inflight_revision_is_reported(self):
        fixed=self.root/"已发表资料.docx"
        work=self.root/"修改稿.docx"
        for file in (fixed,work):
            file.write_text("original","utf8")
        def concurrent(**kwargs):
            work.write_text("changed while reviewing","utf8")
            return self.fake_codex(**kwargs)
        with patch.object(cb,"execute_codex_turn",side_effect=concurrent):
            first=self.team.handle(dict(self.brief("write"),inputs=[fixed.name],outputs=[work.name]))
        self.assertFalse(first["last_result"]["ready"])
        self.assertIn("审阅过程中",str(first["remaining"]))
        fixed.write_text("other source","utf8")
        with self.assertRaisesRegex(ValueError,"依据的文件"):
            self.send("iterate",feedback="读修订稿",outputs=[fixed.name,work.name])
        self.assertEqual(len(self.calls),1)

    def test_same_session_new_filename_and_late_correction_have_narrow_third_round(self):
        for n in ("v1.md","v2.md"):
            (self.root/n).write_text(n,"utf8")
        first=self.team.handle(dict(self.brief("write"),draft="",outputs=["v1.md"]))
        second=self.send("iterate",outputs=["v2.md"])
        self.assertEqual(second["history"][1]["outputs"],["v2.md"])
        self.append("USER_INPUT","改为按同一块试件统计")
        view=self.team.status()
        self.assertIn("关键更正",view["next_exchange"])
        self.assertIn("第 3 轮",view["next"])
        last=self.send("iterate",feedback="核对样本单位")
        self.assertTrue(last["auto_closed"])
        self.assertFalse(last["can_iterate"])
        self.assertEqual(last["task_id"],first["task_id"])
        self.assertEqual(len(self.calls),3)

    def test_newer_account_catalog_survives_partial_refresh_without_silent_downgrade(self):
        root=self.base/"cli"
        root.mkdir()
        cache=root/"models_cache.json"
        tc.atomic_json(cache,catalog("gpt-6.3-astra","gpt-6.2-sol"))
        incomplete=SimpleNamespace(returncode=0,stdout=json.dumps(catalog("gpt-6.2-astra")))
        with patch.object(bc,"find_codex_binary",return_value="codex"),patch.object(
                bc.subprocess,"run",return_value=incomplete) as run:
            live=bc.read_codex_models_catalog(codex_home=root,refresh=True)
            self.assertTrue(live["used_recent_catalog"])
            self.assertFalse(live["stale"])
            self.assertEqual(bc.flagship_worker(live,"xhigh"),("gpt-6.3-astra","xhigh"))
            run.return_value=SimpleNamespace(returncode=0,stdout=json.dumps(catalog("gpt-6.4-astra")))
            fresh=bc.read_codex_models_catalog(codex_home=root,refresh=True)
            self.assertEqual(bc.latest_flagship(fresh),"gpt-6.4-astra")
            cache.write_text("{}",encoding="utf8")
            run.side_effect=OSError("transient model list")
            fallback=bc.read_codex_models_catalog(codex_home=root,refresh=True)
            self.assertEqual(bc.latest_flagship(fallback),"gpt-6.4-astra")
            with patch.object(bc.time,"monotonic",return_value=time.monotonic()+310):
                expired=bc.read_codex_models_catalog(codex_home=root,refresh=True)
                self.assertTrue(expired["stale"])
                with self.assertRaises(bc.CatalogUnavailable):
                    bc.latest_flagship(expired)

    def test_monitor_busy_read_still_returns_the_authoritative_task(self):
        result = self.team.handle(self.brief())
        self.send("deliver",presentation="已交付",checks=["已检查"])
        svc=server.BridgeMonitorService()
        store=svc._store(Path(self.state))
        store.start_call(call_id="dropped",mode="run",alias=f"team-{result['task_id']}-builder",
                         workdir=str(self.root),model="fixture",effort="high",sandbox="workspace-write",
                         ephemeral=False,prompt_preview="example", workflow={"id":result["task_id"],"round":1,
                         "budget_version":5,"stage":"work","owner_key":self.team.folder.name})
        with patch.object(bc,"_file_lock",side_effect=PermissionError("telemetry.lock")),patch.object(
                server.BridgeMonitorService,"_dir_size",return_value={"bytes":0}),patch.object(
                server.BridgeMonitorService,"_sqlite_size",return_value={"bytes":0}):
            snapshot=svc.get_snapshot()
        self.assertTrue(snapshot["telemetry_delayed"])
        self.assertEqual(snapshot["workflows"][0]["outcome"],"delivered")
        self.assertEqual(snapshot["summary"]["active_count"],0)
        self.assertFalse(snapshot["active_calls"])

    def test_missing_catalog_is_visible_before_dispatch(self):
        with patch.object(team,"read_codex_models_catalog",return_value=catalog("gpt-6.2-sol")):
            with self.assertRaises(bc.CatalogUnavailable):
                self.team.handle(self.brief())
        self.assertEqual(server.recent_preflight(Path(self.state))["code"],"catalog")
        self.assertFalse(self.calls)
        self.assertFalse(self.team.path.exists())

    def test_effort_choice_and_director_model_do_not_force_extra_calls(self):
        self.assertEqual(team.requested_efforts("请用6.3Astra-xhigh实现"),["xhigh"])
        self.assertEqual(team.requested_efforts("为什么没有用 xhigh？"),[])
        self.assertEqual(team.requested_efforts("审核模型用 xhigh"),[])
        self.assertEqual(team.requested_efforts("执行模型至少 high"),[])
        view=self.team.handle(dict(self.brief(),goal="跨软件 OOXML 原生公式编辑",
                                   models={"work_model":"gpt-6.3-astra","work_effort":"xhigh"}))
        self.assertEqual(view["models"]["work_effort"],"xhigh")
        self.assertEqual(view["models"]["effort_source"],"gemini")
        self.assertIn("独立判断",view["next_exchange"])
        self.send("deliver",presentation="验收通过",checks=["已打开核实"])
        self.assertEqual(len(self.calls),1)
        self.append("USER_INPUT","另一件简单任务")
        second=self.team.handle(dict(self.brief(),models={"work_model":"gpt-6.2-sol","work_effort":"high"}))
        self.assertEqual(second["models"]["worker"],"gpt-6.2-sol")
        self.assertEqual(second["models"]["work_effort"],"high")
        self.assertTrue(self.calls[-1][1].selected_team_worker)

    def test_requested_description_is_not_a_fake_file_or_a_way_around_path_checks(self):
        description="可复现误差来源的 Python 程序和中文验证说明。"
        with self.assertRaises(ValueError):
            self.team.handle(dict(self.brief(),outputs=["../工作区外。"]))
        self.assertFalse(self.calls)
        first=self.team.handle(dict(self.brief(),outputs=[description]))
        self.assertIn(description,first["shared_brief"]["acceptance"])
        self.assertNotIn(description,first["outputs"])
        self.assertIn("未定位到文件",str(first["remaining"]))
        view=self.send("iterate",feedback="补充结果",outputs=[description,"实际结果.json"])
        # The target is sent to the worker but a missing file cannot be delivered.
        self.assertEqual(json.loads(self.calls[-1][1].prompt.splitlines()[-1])["outputs"],["实际结果.json"])
        self.assertEqual(view["outputs"],[])
        self.assertIn("尚未生成",str(view["remaining"]))
        self.assertEqual(view["shared_brief"]["acceptance"].count(description),1)

    def test_plain_handoff_notes_survive_review_and_delivery_without_waiving_risks(self):
        self.bad_report = {"ready":False, "summary":"review", "important":["请核对速度假设"]}
        self.team.handle(dict(self.brief("write"),focus="解释来回的时间",acceptance="小学生能听懂"))
        view=self.send("iterate",draft="第二稿",decisions="保留原用词",checks="自己朗读过")
        self.assertIn("保留原用词",Path(view["handoffs"]["2"]["to_gpt"]).read_text("utf8"))
        notes=["采纳补全反射面的建议","保留这个比喻"]
        result=self.send("deliver",draft="最终稿",presentation="可朗读",decisions=notes,checks="已核对字数")
        self.assertEqual(result["decisions"]["notes"],notes)
        self.assertEqual(result["remaining"],["请核对速度假设"])
        self.assertEqual(len(self.calls),2)
        self.assertEqual(result["checks"],["已核对字数"])
        self.assertEqual(result["stage"],"complete")

    def test_no_keyword_routing_or_planned_second_exchange(self):
        req = dict(self.brief(),goal="复杂论文 OOXML 数值验证与重构",design="",models={})
        view = self.team.handle(req)
        self.assertEqual((view["round"],view["limit"],view["stage"]),(1,3,"decide"))
        self.assertEqual(view["models"]["effort_source"],"fallback")
        self.assertEqual(view["models"]["work_effort"],"high")
        self.assertEqual(json.loads(self.calls[0][1].prompt.splitlines()[-1])["directions"],req["goal"])
        result=self.send("deliver",presentation="已核实",reason="已复算关键值，无需再改。")
        self.assertEqual(result["decision_reason"],"已复算关键值，无需再改。")
        self.assertEqual(len(self.calls),1)

    def test_director_can_change_effort_for_same_goal_even_with_ready_and_no_open_issue(self):
        view=self.team.handle(dict(self.brief(),models={"work_effort":"high"},design="",handoff="核对基线"))
        self.assertIn("核对基线",self.calls[0][1].prompt)
        self.assertTrue(view["last_result"]["ready"])
        again=self.send("iterate",handoff="独立重算边界点",reason="验证临界值",models={
            "work_effort":"xhigh","reason":"临界点会改变结论"})
        self.assertEqual(again["history"][1]["decision_reason"],"验证临界值")
        self.assertEqual(again["history"][1]["models"]["reason"],"临界点会改变结论")
        self.assertTrue(again["can_iterate"])
        last=self.send("iterate",feedback="按校正值生成最终图")
        self.assertEqual(last["models"]["effort_source"],"inherited")
        self.assertEqual(last["models"]["reason"],"")
        self.assertTrue(last["auto_closed"])
        self.assertEqual([args.effort for _,args,*_ in self.calls],["high","xhigh","xhigh"])
        self.assertEqual([row[3] for row in self.calls],[None,"sample-thread","sample-thread"])
        with self.assertRaises(ValueError):
            self.send("iterate",feedback="第四轮")
        self.assertEqual(len(self.calls),3)

    def test_latest_user_can_hand_control_back_to_director(self):
        self.append("USER_INPUT","执行模型用 xhigh")
        view=self.team.handle(self.brief())
        self.assertEqual(view["models"]["effort_source"],"user")
        self.assertEqual(self.calls[0][1].effort,"xhigh")
        self.append("USER_INPUT","执行强度由 Gemini 自主选择")
        self.append("USER_INPUT","继续")
        updated=self.send("iterate",feedback="更正时间轴",models={"work_effort":"high"})
        self.assertEqual(updated["models"]["effort_source"],"gemini")
        self.assertEqual(self.calls[-1][1].effort,"high")
        self.assertIsNone(team.effort_change("为什么之前没有用 xhigh？"))
        self.assertIsNone(team.effort_change("审核强度由 Gemini 自主选择"))

    def test_review_effort_is_independent_and_user_floor_is_build_only(self):
        initial=self.team.handle(dict(self.brief("write"),models={"review_effort":"medium"}))
        self.assertEqual(initial["models"]["effort_source"],"gemini")
        second=self.send("iterate",draft="新稿",models={"review_effort":"xhigh"})
        self.assertEqual(second["models"]["review_effort"],"xhigh")
        self.assertTrue(all(c[1].sandbox=="read-only" for c in self.calls))
        self.assertEqual(self.send("deliver",presentation="完成")["round"],2)
        self.append("USER_INPUT","请制作报表")
        new=self.team.handle(dict(self.brief(),models={"work_effort":"low"}))
        self.assertEqual(new["models"]["work_effort"],"high")
        self.assertEqual(new["models"]["effort_source"],"minimum")

    def test_mirrored_handoffs_survive_two_rounds_and_show_in_preview(self):
        self.append("USER_INPUT","请用 GPT 6.3 Astra xhigh 处理本次任务。")
        view=self.team.handle(dict(self.brief(),max_rounds=2,context="只用虚构测站数据",design="核对三个测点"))
        self.assertEqual(self.calls[0][1].effort,"xhigh")
        self.assertTrue(view["can_iterate"])
        self.assertIn("核对三个测点",Path(view["handoffs"]["1"]["to_gpt"]).read_text("utf8"))
        self.assertIn("checked sum",Path(view["handoffs"]["1"]["from_gpt"]).read_text("utf8"))
        self.append("USER_INPUT","单位改用秒")
        self.append("USER_INPUT","继续")
        result=self.send("iterate",feedback="换算单位",checks=["第一版读回无误"])
        self.assertEqual(self.calls[-1][1].effort,"xhigh")
        self.assertEqual(self.calls[-1][-1],"sample-thread")
        self.assertEqual(len(self.calls),2)
        self.assertFalse(result["can_iterate"])
        self.assertNotIn("修第二版",result["next_exchange"])
        self.assertEqual(len(server._artifact_preview(view["task_id"])["handoffs"]),4)
        self.assertIn("单位改用秒",Path(result["handoffs"]["2"]["to_gpt"]).read_text("utf8"))
        self.assertNotIn("单位改用秒",str(server.recent_workflows(Path(self.state))))

    def test_handoff_distinguishes_runtime_evidence_from_dispatch_settings(self):
        observed = dict(model="gpt-6.3-astra",effort="xhigh",sandbox="workspace-write")
        with patch.object(team,"runtime_metadata",return_value=observed):
            first=self.team.handle(dict(self.brief(),models={"work_effort":"xhigh"}))
        text=Path(first["handoffs"]["1"]["from_gpt"]).read_text("utf8")
        self.assertIn("运行记录已核实",text)
        self.assertIn("gpt-6.3-astra · xhigh",text)
        later=self.send("iterate",feedback="核实导出")
        self.assertIn("未取得独立运行记录",Path(later["handoffs"]["2"]["from_gpt"]).read_text("utf8"))

    def test_optional_handoff_failure_never_consumes_a_retry(self):
        with patch.object(team,"write_exchange",side_effect=PermissionError("busy")):
            view=self.team.handle(self.brief("write"))
        self.assertEqual(view["round"],1)
        self.assertEqual(view["stage"],"decide")
        self.assertEqual(len(self.calls),1)
        self.assertIn("结构化交接",view["handoff_warning"])

    def test_technical_brief_can_reference_instruction_file_without_retyping_it(self):
        (self.root/"brief.md").write_text("核对表格",encoding="utf8")
        view=self.team.handle(dict(self.brief(),design="",inputs=["brief.md"],goal="按 brief.md 实施"))
        self.assertEqual(view["round"],1)
        self.assertIn("brief.md",self.calls[0][1].prompt)

    def test_no_switch_to_stale_flagship(self):
        info=catalog("gpt-6.3-astra")
        with patch.object(team,"read_codex_models_catalog",return_value=dict(info,stale=True)):
            with self.assertRaises(ValueError):
                self.team.handle(self.brief())
        self.assertFalse(self.calls)

    def test_coded_video_single_partner_and_hard_stop(self):
        req = dict(self.brief(), format="代码动画与讲解视频", max_rounds=3)
        first = self.team.handle(req)
        self.assertEqual((first["stage"], first["round"]), ("decide", 1))
        self.assertEqual(self.team.handle(req)["revision"], first["revision"])
        self.send("iterate", feedback="slow down the graph", decisions={"accepted":["add units"]})
        self.assertIn("add units", self.calls[-1][1].prompt)
        last = self.send("iterate", feedback="improve contrast")
        self.assertTrue(last["auto_closed"])
        self.assertFalse(last["can_iterate"])
        self.assertEqual([m for m,*_ in self.calls], ["run","resume","resume"])
        self.assertEqual(len({x[2] for x in self.calls}), 1)
        for _,args,_,sid in self.calls:
            self.assertEqual(args.workflow["stage"], "work")
            self.assertEqual(args.sandbox, "workspace-write")
            self.assertEqual(args.model, "gpt-6.3-astra")
            self.assertIn("代码动画", args.prompt)
        self.assertEqual([x[3] for x in self.calls], [None,"sample-thread","sample-thread"])
        with self.assertRaises(ValueError):
            self.send("iterate", feedback="one more")
        with self.assertRaises(ValueError):
            self.team.handle(dict(req,goal="reset"))
        result = self.send("deliver",presentation="已输出预览版",checks=["播放测试完成"])
        self.assertEqual(result["outcome"],"delivered")
        self.assertFalse(result["dual_approved"])
        self.assertEqual(len(self.calls),3)

    def test_gemini_can_decline_suggestions_and_edit_without_another_call(self):
        self.bad_report = {"ready":False,"summary":"Try blue","optional":["change palette"]}
        self.team.handle(dict(self.brief("write"), format="幻灯片"))
        done = self.send("deliver", presentation="保留原色",draft="Revised",checks=["看过全部页面"],
                         decisions={"declined":["保留学校配色"]})
        self.assertEqual(done["final_draft"],"Revised")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.calls[0][1].sandbox,"read-only")
        self.assertEqual(self.calls[0][1].model,"gpt-6.2-sol")
        self.assertEqual(done["outcome"],"delivered")

    def test_unresolved_at_cap_is_shown_without_an_extra_review(self):
        self.bad_report = {"ready":False, "summary":"unit mismatch", "important":["check mm vs cm"]}
        self.team.handle(dict(self.brief("write"),max_rounds=2))
        result = self.send("iterate",draft="new version",feedback="please check units")
        self.assertEqual(result["stage"],"complete")
        self.assertEqual(result["outcome"],"attention")
        self.assertEqual(self.calls[1][0],"resume")
        self.assertEqual(self.calls[1][1].sandbox,"read-only")
        delivered = self.send("deliver",presentation="待确认稿",checks=["已复算"])
        self.assertEqual(delivered["remaining"],["check mm vs cm"])
        self.assertEqual(len(self.calls),2)

    def test_select_older_version_without_overwriting_current_files(self):
        path=self.root/"slides.txt"
        path.write_text("first","utf8")
        self.team.handle(dict(self.brief("write"),outputs=["slides.txt"]))
        path.write_text("second","utf8")
        self.send("iterate",feedback="changed slides")
        out=self.send("deliver",presentation="use first",selected_round=1)
        self.assertEqual(Path(out["history"][0]["copies"]["slides.txt"]).read_text("utf8"),"first")
        self.assertEqual(path.read_text("utf8"),"second")
        self.assertEqual(out["outcome"],"attention")

    def test_change_list_tracks_undeclared_workspace_artifact_and_important_file(self):
        def build(**kwargs):
            meta=self.fake_codex(**kwargs)
            (self.root/"demo.py").write_text("pass","utf8")
            (self.root/"settings.json").write_text("{}","utf8")
            meta["workspace_audit"]["changed_files"]=[{"path":"demo.py"},{"path":"settings.json"}]
            return meta
        with patch.object(cb,"execute_codex_turn",side_effect=build):
            view=self.team.handle(self.brief())
        # Undeclared changes stay discoverable, without becoming implicit deliverables.
        self.assertEqual(view["outputs"],[])
        self.assertEqual(view["candidates"],["demo.py","settings.json"])
        self.assertEqual(view["history"][0]["changed"],{})
        self.assertEqual(view["important_files"],["settings.json"])
        done=self.send("deliver",presentation="inspect before using",outputs=["demo.py"])
        self.assertEqual(done["outcome"],"unchecked")
        self.assertEqual(done["outputs"],["demo.py"])

    def test_two_round_parallel_writes_through_cli_audit_and_both_handoffs(self):
        # Keep the real packet, filesystem audit, session, receipts and board.
        # Only the worker process and its local settings are simulated.
        for name in ("projectA", "projectB"):
            (self.root/name).mkdir()
        packets = []
        def stream(cmd, **kwargs):
            packet = json.loads(kwargs["prompt_text"].splitlines()[-1])
            packets.append(packet)
            number = packet["round"]
            def unrelated():
                for i in range(15-number):
                    (self.root/f"projectB/other-{number}-{i}.xlsx").write_text("independent", "utf8")
            writer = threading.Thread(target=unrelated)
            files = packet["outputs"] + ["projectA/verify.py"]
            writer.start()
            try:
                for name in [*files, "projectA/spare.md"]:
                    (self.root/name).write_text("edition " * number + name, "utf8")
            finally:
                writer.join()
            report = dict(summary="done", ready=True, important=[], checks=["tested"], artifacts=files)
            Path(cmd[cmd.index("-o")+1]).write_text(json.dumps(report), "utf8")
            return 0, '{"type":"thread.started","thread_id":"sample-thread"}\n{"type":"turn.completed"}\n', "", None
        outputs = [f"projectA/report{i}.md" for i in range(6)]
        with (patch.object(cb, "load_user_config", return_value={}),
              patch.object(cb, "find_codex_binary", return_value="offline"),
              patch.object(cb, "_run_codex_streaming", side_effect=stream),
              patch.object(cb, "execute_codex_turn", self.real_execute),
              patch.object(cb, "resolve_defaults", self.real_defaults)):
            first = self.team.handle(dict(self.brief(), outputs=outputs[:3]))
            second = self.send("iterate", feedback="extend", outputs=outputs)
            done = self.send("deliver", outputs=outputs+["projectA/verify.py"], presentation="done", checks="opened")
        self.assertEqual(len(packets), 2)
        for i, row in enumerate(tc.read_json(self.team.path)["history"], 1):
            self.assertEqual(sum(p.startswith("projectB/") for p in row["unclaimed_changes"]), 15-i)
            self.assertEqual(set(row["candidate_snapshot"]), {"projectA/spare.md"})
            self.assertEqual(len(row["copies"]), i*3+1)
            self.assertEqual(set(row["copies"]), set(row["changed"]))
            self.assertEqual(row["packet_sha256"], tc.digest(packets[i-1]))
        mirrors = [p for p in Path(self.state).rglob("*.md") if "handoff" in str(p).lower() or p.name=="prompt.md"]
        self.assertGreaterEqual(len(mirrors), 8)
        for path in mirrors:
            self.assertNotIn("projectB/", path.read_text("utf8"))
        self.assertNotIn("projectB/", str([first, second, done, packets, server.recent_workflows(Path(self.state))]))
        self.assertEqual(done["outcome"], "delivered")
        self.assertEqual(len(server._artifact_preview(done["task_id"])["files"]), 7)

    def test_concurrent_workspace_discovery_is_local_until_promoted(self):
        for folder in ("A", "B", ".temp", "A/.tmp"):
            (self.root/folder).mkdir()
        (self.root/"A/source.txt").write_text("original", "utf8")
        files = ["A/out.md", "A/validate.py", "A/extra.docx", "B/settings.json", ".temp/run.md", "A/.tmp/log"]
        def build(**kwargs):
            result = self.fake_codex(**kwargs)
            for name in files:
                (self.root/name).write_text(f"{name} v{len(self.calls)}", "utf8")
            result["workspace_audit"]["changed_files"] = [{"path": name} for name in files] + [
                {"path": "B/old.docx", "status": "deleted"}, {"path": "A/removed.md", "status": "D"}]
            result["report"]["artifacts"] = ["./A/out.md", "A/validate.py", "A/source.txt", "A/removed.md", "../out"]
            return result
        with patch.object(cb, "execute_codex_turn", side_effect=build):
            first = self.team.handle(dict(self.brief(), inputs=["A/source.txt"], outputs=files[:1]))
            local = tc.read_json(self.team.path)["history"][0]
            self.assertEqual(first["outputs"], files[:1])
            self.assertEqual(first["attachments"], files[1:2])
            self.assertEqual(first["candidates"], files[2:3])
            self.assertEqual(set(local["snapshot"]), set(files[:2]))
            self.assertEqual(set(local["copies"]), set(files[:2]))
            self.assertEqual(set(local["changed"]), set(files[:2]))
            self.assertEqual(set(local["unclaimed_changes"]), set(files[2:] + ["B/old.docx", "A/removed.md"]))
            self.assertEqual(set(first["important_files"]), {"A/extra.docx", "A/removed.md"})
            self.assertNotIn("unclaimed_changes", first["history"][0])
            summary = server.recent_workflows(Path(self.state))[0]
            self.assertEqual(summary["outputs"], files[:1])
            self.assertEqual(summary["history"][0]["attachments"], files[1:2])
            self.assertEqual([c["path"] for c in summary["history"][0]["changes"]], files[:2])
            self.assertNotIn("B/", str((summary, first)))
            # Fixed evidence can be included at delivery only, never in a work order.
            with self.assertRaises(ValueError):
                self.send("iterate", feedback="wrong", outputs=["./A/source.txt"])
            second = self.send("iterate", feedback="revise", outputs=files[:2])
        packet = json.loads(self.calls[-1][1].prompt.splitlines()[-1])
        prev = packet["handoff"]["previous_gpt"]
        self.assertEqual(prev["outputs"], files[:1])
        self.assertEqual(prev["attachments"], files[1:2])
        self.assertEqual(set(prev["changed"]), set(files[:2]))
        self.assertEqual(second["attachments"], [])
        self.assertEqual(second["outputs"], files[:2])
        for path in second["handoffs"].values():
            for mirror in path.values():
                text = Path(mirror).read_text("utf8")
                for name in files[2:]:
                    self.assertNotIn(name, text)
                    self.assertNotIn(name, str(packet))
        self.assertIn("A/validate.py", Path(first["handoffs"]["1"]["from_gpt"]).read_text("utf8"))
        done = self.send("deliver", selected_round=1, outputs=files[:3], presentation="use v1", checks="checked")
        self.assertEqual(done["outputs"], files[:3])
        self.assertEqual(done["attachments"], [])
        self.assertEqual(done["outcome"], "attention")
        self.assertIn("所选历史版本不同", str(done["remaining"]))
        self.assertTrue(Path(local["candidate_copies"][files[2]]).read_text("utf8").endswith("v1"))
        self.assertTrue((self.root/files[2]).read_text("utf8").endswith("v2"))

    def test_hidden_attachment_cannot_expand_discovery_or_alerts(self):
        for folder in ("A", "B", ".tools", "A/.temp"):
            (self.root/folder).mkdir()
        source, output, helper = "A/index.md", "A/out.md", ".tools/verify.py"
        (self.root/source).write_text("original", "utf8")
        unrelated = ["B/other.md", "B/other.xlsx", ".tools/cache.xlsx", "A/.temp/note.docx"]
        def build(**kwargs):
            result = self.fake_codex(**kwargs)
            names = [output, helper, *unrelated]
            if len(self.calls) > 1:
                names.append("A/extra.md")
            for n in names:
                (self.root/n).write_text(n, "utf8")
            result["workspace_audit"]["changed_files"] = [{"path":n} for n in names]
            result["report"]["artifacts"] = [output, helper]
            return result
        with patch.object(cb, "execute_codex_turn", side_effect=build):
            first = self.team.handle(dict(self.brief(), inputs=[source], outputs=[output]))
            second = self.send("iterate", feedback="add notes")
        self.assertEqual(first["candidates"], [])
        self.assertEqual(second["candidates"], ["A/extra.md"])
        for i, view in enumerate((first, second)):
            self.assertEqual(view["attachments"], [helper])
            self.assertEqual(view["important_files"], [])
            row = view["history"][i]
            self.assertEqual(set(row["snapshot"]), {output, helper})
            self.assertEqual(list(row["candidate_copies"]), view["candidates"])
            audit = tc.read_json(self.team.path)["history"][i]["unclaimed_changes"]
            for name in unrelated:
                self.assertIn(name, audit)
                self.assertNotIn(name, str(view))
        self.assertNotIn("B/", str(server.recent_workflows(Path(self.state))))
        self.assertEqual(self.send("deliver", presentation="default")["outputs"], [output])

    def test_visible_root_files_broaden_only_their_own_root(self):
        for narrow, wide in (("", "@1/"), ("@1/", "")):
            with self.subTest(narrow=narrow):
                scope = tc.ArtifactScope([narrow+"A/out.md", narrow+".tools/check.py",
                                          narrow+"B/.temp/verify.py", wide+"B/detail.txt", wide+"root.txt"])
                self.assertTrue(scope.includes(narrow+"A/notes.md"))
                self.assertFalse(scope.includes(narrow+"B/notes.md"))
                self.assertTrue(scope.unrelated_sibling(narrow+"B/notes.md"))
                self.assertFalse(scope.unrelated_sibling(narrow+"B/.temp/verify.py"))
                self.assertTrue(scope.unrelated_sibling(narrow+"C/.hidden/cache.json"))
                self.assertFalse(scope.includes(narrow+"A/.hidden/cache.json"))
                self.assertEqual(scope.priority_dirs(narrow.rstrip("/")), {Path("A"), Path("B")})
                self.assertEqual(scope.priority_dirs(wide.rstrip("/")), set())
                self.assertFalse(scope.includes(narrow+"root.txt"))
                self.assertTrue(scope.includes(wide+"C/notes.md"))
                self.assertFalse(scope.unrelated_sibling(wide+"C/notes.md"))
                self.assertFalse(scope.includes(wide+".tools/note.xlsx"))
                self.assertFalse(scope.includes("@2/A/notes.md"))

    def test_build_inherits_outputs_without_relisting_and_can_reset_them(self):
        for name in ("result.md", "second.md", "support.py", "replacement.md"):
            (self.root/name).write_text(name, "utf8")
        names = ["result.md", "second.md"]
        self.bad_report = dict(summary="initial", ready=True, artifacts=[*names, "support.py"])
        self.team.handle(dict(self.brief(), outputs=names))
        self.bad_report = dict(summary="polish", ready=True, artifacts=["support.py"])
        second = self.send("iterate", feedback="polish first file")
        self.assertEqual(json.loads(self.calls[-1][1].prompt.splitlines()[-1])["outputs"], names)
        self.assertEqual(second["outputs"], names)
        self.assertEqual(second["attachments"], ["support.py"])
        self.assertEqual(set(second["history"][1]["snapshot"]), {*names, "support.py"})
        self.bad_report = dict(summary="replace", ready=True, artifacts=["replacement.md"])
        third = self.send("iterate", feedback="replace both", outputs=[])
        self.assertEqual(json.loads(self.calls[-1][1].prompt.splitlines()[-1])["outputs"], [])
        self.assertEqual(third["outputs"], ["replacement.md"])
        self.assertEqual(third["attachments"], [])

    def test_frozen_input_can_be_explicitly_delivered_and_previewed_from_any_edition(self):
        source = "index.md"
        results = [f"result-{i}.md" for i in range(6)]
        for name in [source, *results]:
            (self.root/name).write_text(name, "utf8")
        for selection in (1, 2):
            self.append("USER_INPUT", f"check edition {selection}")
            self.bad_report = dict(summary="first", ready=True, artifacts=[source, *results])
            first = self.team.handle(dict(self.brief(), inputs=[source], outputs=results))
            self.assertEqual(first["outputs"], results)
            self.assertNotIn(source, first["history"][0]["snapshot"])
            self.assertFalse(first["attachments"])
            self.bad_report = dict(summary="second", ready=True, artifacts=[])
            second = self.send("iterate", feedback="recheck")
            self.assertEqual(second["outputs"], results)
            done = self.send("deliver", presentation="all seven", selected_round=selection,
                             outputs=["./"+source, *results], checks="opened all files")
            self.assertEqual(done["remaining"], [])
            self.assertEqual(done["outcome"], "delivered")
            self.assertEqual(done["outputs"], [source, *results])
            self.assertEqual(server._artifact_preview(done["task_id"])["files"],
                             [str(self.root/n) for n in [source, *results]])
            self.assertEqual(server._studio_summary(tc.read_json(self.team.path))["outputs_count"], 7)

    def test_changed_input_cannot_be_promoted_or_hidden_as_temporary(self):
        source = self.root/"index.md"
        source.write_text("before", "utf8")
        self.team.handle(dict(self.brief(), inputs=[source.name]))
        source.write_text("different", "utf8")
        done = self.send("deliver", presentation="recheck", outputs=[source.name], temporary_files=[source.name],
                         checks="checked", resolution="done")
        self.assertEqual(done["outcome"], "attention")
        self.assertIn("原始依据", str(done["remaining"]))
        self.assertEqual(done["outputs"], [])
        self.assertFalse(server._artifact_preview(done["task_id"])["files"])

    def test_report_fallback_bound_root_scope_and_deleted_artifacts(self):
        sibling = self.base/"external"
        for root in (self.root, sibling):
            for project in ("A", "B"):
                (root/project).mkdir(parents=True)
        tc.bind_host(dict(self.payload, workspacePaths=[str(self.root), str(sibling)]))
        self.team = team.Collaboration(self.args, cb)
        def build(**kwargs):
            result = self.fake_codex(**kwargs)
            for name in ("A/deliver.txt", "A/candidate.txt", "B/other.txt"):
                (sibling/name).write_text("version" * len(self.calls), "utf8")
            (self.root/"A/unrelated.txt").write_text("different root", "utf8")
            result["report"]["artifacts"] = ["@1/A/deliver.txt", "@2/unknown", "@1/A/missing", "A/gone.txt"]
            result["workspace_audit"]["changed_files"] = [
                {"path": "A/unrelated.txt"}, {"path": "A/gone.txt", "status": "deleted"}]
            return result
        with patch.object(cb, "execute_codex_turn", side_effect=build):
            view = self.team.handle(self.brief())
            self.assertEqual(view["outputs"], ["@1/A/deliver.txt"])
            self.assertEqual(view["attachments"], [])
            self.assertEqual(view["candidates"], ["@1/A/candidate.txt"])
            self.assertEqual(view["last_result"]["artifacts"], view["outputs"])
            second = self.send("iterate", feedback="new version")
        self.assertEqual(second["outputs"], view["outputs"])
        name = "@1/A/candidate.txt"
        self.assertNotEqual(*(row["candidate_snapshot"][name] for row in second["history"]))
        (self.root/"A/gone.txt").write_text("recreated after R1", "utf8")
        done = self.send("deliver", selected_round=1, outputs=[name, "A/gone.txt", "@1/A/missing"],
                         presentation="select first", checks="opened")
        self.assertEqual(done["outputs"], [name])
        self.assertIn("所选历史版本不同", str(done["remaining"]))
        self.assertIn("已删除", str(done["remaining"]))
        self.assertEqual((sibling/"A/candidate.txt").read_text("utf8"), "versionversion")
        saved = second["history"][0]["candidate_copies"][name]
        self.assertEqual(server._artifact_preview(done["task_id"])["files"], [saved])
        Path(saved).write_text("tampered", "utf8")
        self.assertFalse(server._artifact_preview(done["task_id"])["files"])

    def test_no_implicit_delivery_or_copies_for_deleted_files(self):
        def build(**kwargs):
            result = self.fake_codex(**kwargs)
            (self.root/"other.txt").write_text("possible", "utf8")
            result["report"]["artifacts"] = ["gone.txt"]
            result["workspace_audit"]["changed_files"] = [
                {"path": "gone.txt", "status": "deleted"}, {"path": "other.txt", "status": "added"}]
            return result
        with patch.object(cb, "execute_codex_turn", side_effect=build):
            view = self.team.handle(dict(self.brief(), outputs=["gone.txt"]))
        self.assertEqual(view["outputs"], [])
        self.assertEqual(view["important_files"], ["gone.txt"])
        self.assertEqual(view["candidates"], ["other.txt"])
        self.assertEqual(view["history"][0]["snapshot"], {})
        self.assertEqual(self.send("deliver", presentation="no file")["outputs"], [])

    def test_writing_retains_full_review_during_parallel_font_cache_write(self):
        # Use real snapshots, both gates, a session-scoped runtime receipt and both handoffs.
        source = "elsevier-desk-reject-guard/SKILL.md"
        draft = "elsevier_01_ndte_zh_work/draft.md"
        sibling = "paper06_elsevier_zh"
        for name in (source, draft):
            (self.root/name).parent.mkdir()
            (self.root/name).write_text("original", "utf8")
        cache = self.root/sibling/".mplcache/fontlist-v3.11.0.json"
        cache.parent.mkdir(parents=True)
        sid = "00000000-0000-4000-8000-000000000123"
        home = self.base/"runtime"
        issues = [f"finding {i}" for i in range(9)]

        def stream(cmd, **kwargs):
            when = datetime.now().astimezone()
            log = home/"sessions"/when.strftime("%Y/%m/%d")/f"rollout-fixture-{sid}.jsonl"
            log.parent.mkdir(parents=True)
            log.write_text(json.dumps({"timestamp": when.isoformat(), "type": "turn_context",
                "payload": {"cwd": str(self.root), "model": "gpt-6.2-sol", "effort": "medium",
                            "sandbox_policy": {"type": "read-only", "network_access": False}}})+"\n", "utf8")
            writer = threading.Thread(target=cache.write_text, args=("{}", "utf8"))
            writer.start()
            report = dict(summary="full review", ready=False, important=issues, checks=["checked both files"])
            Path(cmd[cmd.index("-o")+1]).write_text(json.dumps(report), "utf8")
            writer.join()
            return 0, json.dumps({"type":"thread.started", "thread_id":sid})+'\n{"type":"turn.completed"}\n', "", None

        with (patch.object(team, "get_codex_home", return_value=home),
              patch.object(cb, "load_user_config", return_value={}),
              patch.object(cb, "find_codex_binary", return_value="offline"),
              patch.object(cb, "_run_codex_streaming", side_effect=stream) as worker,
              patch.object(cb, "execute_codex_turn", self.real_execute),
              patch.object(cb, "resolve_defaults", self.real_defaults)):
            view = self.team.handle(dict(self.brief("write"), inputs=[source], outputs=[draft]))
        self.assertEqual(worker.call_count, 1)
        self.assertTrue(cache.is_file())
        self.assertEqual(view["stage"], "decide", view.get("problem"))
        self.assertIs(view["permissions"]["confirmed"], True)
        self.assertEqual(view["last_result"]["important"], issues)
        self.assertEqual(view["history"][0]["important"], issues)
        self.assertNotIn(sibling, str(view))
        self.assertIn(issues[-1], Path(view["handoffs"]["1"]["from_gpt"]).read_text("utf8"))

    def test_writing_only_ignores_proven_sibling_activity(self):
        (self.root/"A").mkdir()
        for n in ("A/data.txt", "A/draft.md"):
            (self.root/n).write_text("pinned", "utf8")
        for path, touches, sandbox, expected in (
            ("B/report.docx", 0, "read-only", "decide"),
            ("B/report.docx", None, "read-only", "interrupted"),
            ("B/report.docx", 1, "read-only", "interrupted"),
            ("B/.cache/file", False, "read-only", "interrupted"),
            ("B/.cache/file", 0.0, "read-only", "interrupted"),
            ("B/.env", 1, "read-only", "interrupted"),
            ("B/credentials.json", None, "read-only", "interrupted"),
            ("B/report.docx", 0, "workspace-write", "interrupted"),
            ("A/data.txt", 0, "read-only", "interrupted"),
            ("A/draft.md", 0, "read-only", "interrupted"),
            ("A/new.txt", 0, "read-only", "interrupted"),
            ("A/.hidden", 0, "read-only", "interrupted"),
            ("A/.cache/sub/file", 0, "read-only", "interrupted"),
            ("A/.env", 0, "read-only", "interrupted"),
            ("top.txt", 0, "read-only", "interrupted"),
            (".top", 0, "read-only", "interrupted"),
            (".tmp/new.txt", 0, "read-only", "interrupted"),
            ("@1/B/entry.txt", 0, "read-only", "interrupted"),
            ("B/../A/draft.md", 0, "read-only", "interrupted"),
            (None, 1, "read-only", "interrupted"),
            (None, None, "read-only", "interrupted"),
        ):
            def review(**kwargs):
                result = self.fake_codex(**kwargs)
                result.update(sandbox=sandbox, files_touched=touches)
                if path:
                    result["workspace_audit"]["changed_files"] = [{"path":path}]
                return result
            receipt = dict(model="gpt-6.2-sol", effort="medium", sandbox="read-only")
            with self.subTest(path=path, touches=touches, sandbox=sandbox), patch.object(
                    cb, "execute_codex_turn", side_effect=review), patch.object(team, "runtime_metadata", return_value=receipt):
                self.append("USER_INPUT", f"review number {len(self.calls)}")
                view = self.team.handle(dict(self.brief("write"), inputs=["A/data.txt"], outputs=["A/draft.md"]))
                self.assertEqual(view["stage"], expected)
                self.assertEqual(self.calls[-1][1].sandbox, "read-only")
                if expected == "decide":
                    self.assertNotIn("B/report", str(view))
                    row = tc.read_json(self.team.path)["history"][0]
                    self.assertIn(path, row["unclaimed_changes"])
                    self.assertFalse(row["candidate_copies"] or row["changed"] or row["important_files"])
                self.send("cancel")

    def test_clean_review_without_receipt_preserves_unconfirmed_handoff(self):
        (self.root/"A").mkdir()
        (self.root/"A/draft").write_text("draft", "utf8")
        with patch.object(team, "runtime_metadata", return_value=None):
            view = self.team.handle(dict(self.brief("write"), outputs=["A/draft"]))
        self.assertEqual((view["stage"], view["round"]), ("decide", 1))
        self.assertIs(view["permissions"]["confirmed"], False)
        self.assertIs(view["history"][0]["permissions"]["confirmed"], False)
        self.assertIn("派工设置（未取得独立运行记录）", Path(view["handoffs"]["1"]["from_gpt"]).read_text("utf8"))

    def test_review_receipt_required_for_any_concurrent_activity_or_partial_scan(self):
        (self.root/"A").mkdir()
        (self.root/"A/draft").write_text("draft", "utf8")
        receipt = dict(model="gpt-6.2-sol", effort="medium", sandbox="read-only")
        for audit in (dict(changed_files=[{"path":"B/report.docx"}]), dict(changed_files=[{"path":"B/.env"}]),
                      dict(isolated_changes=1), dict(isolated_changes=2, changed_files=[{"path":"B/.cache/font"}]),
                      dict(truncated=True, scope_truncated=False)):
            def review(**kwargs):
                result = self.fake_codex(**kwargs)
                result["workspace_audit"].update(audit)
                return result
            for observed in (None, receipt):
                with (self.subTest(audit=audit, confirmed=bool(observed)),
                      patch.object(cb, "execute_codex_turn", side_effect=review),
                      patch.object(team, "runtime_metadata", return_value=observed)):
                    self.append("USER_INPUT", f"check receipt {len(self.calls)}")
                    view = self.team.handle(dict(self.brief("write"), outputs=["A/draft"]))
                    expected = ("decide", 1) if observed else ("interrupted", 0)
                    self.assertEqual((view["stage"], view["round"]), expected)
                    self.assertIs(view["permissions"]["confirmed"], bool(observed))
                    if not observed:
                        self.assertEqual(tc.read_json(self.team.path)["failure_type"], "scope")
                    self.send("cancel")

    def test_review_rejects_invalid_isolation_count_before_redaction(self):
        for count in (-1, False, True, 0.0, None, "0"):
            for entries in ([], [{"path":"B/.env"}]):
                audit = {"mode":"filesystem", "changed_files":entries, "isolated_changes":count}
                with self.subTest(count=count, entries=entries), self.assertRaises(ValueError):
                    team.actual_changes(self.root, audit, review_anchors=["A/file"], sandbox="read-only", touched=0)
        audit = {"mode":"filesystem", "changed_files":[{"path":"B/.env"}], "isolated_changes":0}
        self.assertFalse(team.actual_changes(self.root, audit, review_anchors=["A/file"], sandbox="read-only", touched=0))
        self.assertEqual(audit["isolated_changes"], 1)

    def test_unconfirmed_clean_fallback_still_requires_complete_audit_and_zero_writes(self):
        for flags, touches in (({"scope_truncated":True}, 0), ({"protected_changed":True}, 0),
                               ({"isolated_changes":False}, 0), ({"mode":"none"}, 0),
                               ({}, 1), ({}, None), ({}, False)):
            def review(**kwargs):
                result = self.fake_codex(**kwargs)
                result["workspace_audit"].update(flags)
                result["files_touched"] = touches
                return result
            with (self.subTest(flags=flags, touches=touches),
                  patch.object(cb, "execute_codex_turn", side_effect=review),
                  patch.object(team, "runtime_metadata", return_value=None)):
                self.append("USER_INPUT", f"empty audit {len(self.calls)}")
                view = self.team.handle(self.brief("write"))
                self.assertEqual((view["stage"], view["round"]), ("interrupted", 0))
                self.assertEqual(tc.read_json(self.team.path)["failure_type"], "scope")
                self.send("cancel")

    def test_review_blocks_hidden_anchor_and_conflicting_worker_metrics(self):
        for name in ("A/draft", "B/.evidence/source"):
            (self.root/name).parent.mkdir(parents=True)
            (self.root/name).write_text("fixed", "utf8")
        for name, touched, metric in (("B/.evidence/source", 0, 0), ("C/.cache/font", 1, 0),
                                      ("C/.cache/font", 0, 1), ("C/.cache/font", 0, False)):
            def review(**kwargs):
                result = self.fake_codex(**kwargs)
                result.update(metrics={"files_touched":metric}, files_touched=touched)
                result["workspace_audit"]["changed_files"] = [{"path":name}]
                return result
            receipt = dict(model="gpt-6.2-sol", effort="medium", sandbox="read-only")
            with (self.subTest(name=name, touched=touched, metric=metric),
                  patch.object(cb, "execute_codex_turn", side_effect=review),
                  patch.object(team, "runtime_metadata", return_value=receipt)):
                self.append("USER_INPUT", f"check {len(self.calls)}")
                view = self.team.handle(dict(self.brief("write"), inputs=["B/.evidence/source"], outputs=["A/draft"]))
                self.assertEqual(view["stage"], "interrupted")
                self.assertIs(view["permissions"]["confirmed"], True)
                self.send("cancel")

    def test_review_quarantines_private_siblings_without_recording_paths(self):
        (self.root/"A").mkdir()
        (self.root/"A/draft").write_text("review me", "utf8")
        (self.root/"locked-other").mkdir()
        (self.root/"locked-other/.codex-bridge-local-only").touch()
        names = ["private-other/.env", "private-other/credentials.json", "private-other/.ssh/config",
                 "locked-other/sub/notes.txt", "cache-other/plots/.cache/list.json",
                 "removed-other/old.txt", "private-other/key.pem"]
        audit = {"mode":"filesystem", "changed_files":[
            {"path":n, "status":"deleted" if n.startswith("removed") else "added"} for n in names]}
        def review(**kwargs):
            return dict(self.fake_codex(**kwargs), workspace_audit=audit)
        receipt = dict(model="gpt-6.2-sol", effort="medium", sandbox="read-only")
        with patch.object(cb, "execute_codex_turn", side_effect=review), patch.object(team, "runtime_metadata", return_value=receipt):
            view = self.team.handle(dict(self.brief("write"), outputs=["A/draft"]))
        self.assertEqual(view["stage"], "decide")
        self.assertEqual(audit["isolated_changes"], len(names))
        active = tc.read_json(self.team.path)
        self.assertEqual(active["history"][0]["unclaimed_changes"], {})
        for projection in (active, view, self.team.status(), audit, server.recent_workflows(Path(self.state)),
                           *(Path(path).read_text("utf8") for path in view["handoffs"]["1"].values())):
            for name in names:
                self.assertNotIn(name.split("/")[0], str(projection))
        for name in (names[0], names[1], names[3], names[-1]):
            with self.subTest(build=name), self.assertRaises(ValueError):
                team.actual_changes(self.root, {"mode":"filesystem", "changed_files":[{"path":name}]})

    def test_scope_must_not_escape_or_mutate_inputs(self):
        (self.root/"ref.txt").write_text("immutable","utf8")
        for item in ("../outside","ref.txt",".env",".git/config","credentials.json","D:/outside"):
            with self.subTest(item=item), self.assertRaises(ValueError):
                self.team.handle(dict(self.brief(),inputs=["ref.txt"],outputs=[item]))
        self.assertFalse(self.calls)

    def test_steering_in_same_task_includes_latest_instruction_and_uses_same_session(self):
        view=self.team.handle(self.brief())
        self.append("USER_INPUT","改为英文")
        self.send("iterate",feedback="change labels")
        self.assertIn("改为英文",self.calls[-1][1].prompt)
        self.assertIn("给初学者讲清楚",self.calls[-1][1].prompt)
        with self.assertRaises(ValueError):
            self.team.handle(dict(action="deliver",revision=view["revision"],presentation="stale"))

    def test_continue_collects_corrections_and_verified_gemini_findings(self):
        self.team.handle(dict(self.brief("write"), max_rounds=2, history=[], context="为审稿人解释压力单位"))
        self.append("USER_INPUT", "把压力改成 kPa，之前的 MPa 作废。")
        self.append("PLANNER_RESPONSE", "已核对图表。图三仍是旧单位。无关的对话不需要发送。")
        self.append("USER_INPUT", "接着修复这些问题")
        view = self.send("iterate", history=[0,3], findings=[{"step":4, "quote":"图三仍是旧单位。"}],
                         context="图表已复算，需核对回信里的单位", draft="修订稿", feedback="复查这处变化",
                         checks=["已用原始数据复算"], decisions={"declined":["保留原摘要，符合篇幅要求"]})
        packet = json.loads(self.calls[-1][1].prompt.splitlines()[-1])
        brief = packet["brief"]
        self.assertEqual(list(brief["user_words"]), ["U0","U2","U3","U5"])
        self.assertIn("MPa 作废", brief["user_words"]["U3"])
        self.assertEqual(brief["prior_findings"], [{"step":4, "quote":"图三仍是旧单位。"}])
        self.assertNotIn("无关的对话",str(packet))
        self.assertEqual(view["shared_brief"]["context"],brief["context"])
        self.assertEqual(packet["handoff"]["latest_user_step"],"U5")
        self.assertEqual(packet["handoff"]["gemini_checks"],["已用原始数据复算"])
        self.assertEqual(packet["handoff"]["previous_gpt"]["checks"],["checked sum"])
        self.assertEqual(packet["decisions"]["declined"],["保留原摘要，符合篇幅要求"])
        self.assertEqual(view["stage"],"complete")
        self.assertFalse(view["can_iterate"])
        self.assertNotIn("才 iterate",view["next"])
        self.assertEqual(len(self.calls),2)

    def test_intermediate_user_turn_cannot_disappear_behind_continue(self):
        self.team.handle(self.brief())
        self.append("USER_INPUT","样本改成 144，旧表作废。")
        self.append("USER_INPUT","继续。")
        self.send("iterate",feedback="验证统计量")
        self.assertIn("样本改成 144",self.calls[-1][1].prompt)
        self.assertEqual(len(self.calls),2)

    def test_intermediate_local_only_is_checked_before_dispatch(self):
        self.team.handle(self.brief())
        self.append("USER_INPUT","这段内容不要发给 GPT，仅限本地处理。")
        self.append("USER_INPUT","继续。")
        before = self.team.path.read_bytes()
        with self.assertRaises(tc.PrivateMaterial):
            self.send("iterate",feedback="复查")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(before,self.team.path.read_bytes())
        # The user has moved to a new turn. Status can offer a fresh task, but the
        # previous one must close locally and must never make another call.
        self.send("deliver",presentation="仅交付第一版")
        self.assertEqual(tc.read_json(self.team.path)["stage"],"complete")
        self.assertEqual(len(self.calls),1)

    def test_same_turn_findings_and_ledger_refresh_and_declines_survive_third_round(self):
        log = self.art / "memory_ledger.md"
        log.write_text("## 决定\n原方案\n## 背景\n不转发其他章节", encoding="utf8")
        self.team.handle(dict(self.brief(),max_rounds=3,ledger_sections=["L1"]))
        log.write_text("## 决定\n方案更新\n## 背景\n不转发其他章节", encoding="utf8")
        with self.assertRaises(ValueError):
            self.send("iterate",feedback="再看",findings=[{"step":1,"quote":"并不存在的证据"}])
        with self.assertRaises(ValueError):
            self.send("iterate",feedback="再看",history=[999])
        self.send("iterate",feedback="改标题",decisions={"declined":["图例符合规范，保留"]})
        self.assertIn("方案更新", self.calls[1][1].prompt)
        self.assertNotIn("原方案", self.calls[1][1].prompt)
        self.assertNotIn("不转发其他章节", self.calls[1][1].prompt)
        log.write_text("## 其他\n同编号不同资料", encoding="utf8")
        self.send("iterate",feedback="验证导出")
        packet = json.loads(self.calls[2][1].prompt.splitlines()[-1])
        self.assertNotIn("同编号不同资料", str(packet))
        self.assertIn("图例符合规范", str(packet["handoff"]["earlier_decisions"]))
        self.assertEqual(len(self.calls),3)
        with self.assertRaises(ValueError):
            self.send("iterate",feedback="继续")
        self.assertEqual(len(self.calls),3)

    def test_decline_is_final_without_an_extra_review_and_preview_uses_selected_draft(self):
        self.bad_report = {"ready":False, "summary":"建议调整", "important":["图例可能需要移动"]}
        self.team.handle(dict(self.brief("write"),draft="第一版正文"))
        self.send("iterate",draft="第二版正文",feedback="核对缩放后的效果")
        done = self.send("deliver",presentation="沿用第一版",selected_round=1,
                         decisions={"declined":["实测图例不遮挡，保留"]},checks=["实测投影尺寸"])
        self.assertEqual(done["outcome"],"delivered")
        self.assertEqual(server._artifact_preview(done["task_id"])["text"],"第一版正文")
        self.assertEqual(len(self.calls),2)
        self.assertEqual(done["history"][0]["important"],["图例可能需要移动"])

    def test_archived_audit_text_cleanup_does_not_mask_changes_to_results_or_evidence(self):
        audit=self.root/"_r12_audit"
        audit.mkdir()
        notes=["_r12_audit/list.txt","_r12_audit/extract.txt"]
        for n in notes+["data.csv","report.docx","raw.txt"]:
            (self.root/n).write_text("base","utf8")
        self.team.handle(dict(self.brief("write"),inputs=[notes[0],"data.csv","raw.txt"],
                              outputs=[notes[1],"report.docx"]))
        result=self.send("deliver",presentation="done",outputs=[notes[1],"report.docx"],checks="opened")
        # Emulate a 5.0.0 receipt containing the obsolete text extracts.
        record=tc.read_json(self.team.path)
        record.pop("temporary_files",None)
        record["file_stamps"].update({n:[4,(self.root/n).stat().st_mtime_ns] for n in notes})
        tc.atomic_json(self.team.path,record)
        audit.rename(self.root/"recycled")
        view=server.recent_workflows(Path(self.state))[0]
        self.assertEqual(view["outcome"],"delivered")
        self.assertEqual(view["problem"],"")
        self.assertEqual(view["outputs"],["report.docx"])
        self.assertNotIn("files_changed",self.team.status())
        self.assertEqual(server._artifact_preview(result["task_id"])["files"],[str(self.root/"report.docx")])
        self.assertEqual(tc.read_json(self.team.path),record)
        for name in ("raw.txt","data.csv","report.docx"):
            (self.root/name).rename(self.root/(name+".bak"))
        alert=server.recent_workflows(Path(self.state))[0]
        self.assertEqual(alert["outcome"],"attention")
        self.assertEqual(len(alert["additional_problems"]),2)
        for name in ("raw.txt","data.csv","report.docx"):
            self.assertIn(name,alert["problem"]+str(alert["additional_problems"]))

    def test_explicit_intermediate_files_only_expire_after_delivery(self):
        for n in ("evidence.txt","draft.txt","final.txt"):
            (self.root/n).write_text("v1","utf8")
        self.team.handle(dict(self.brief("write"),inputs=["evidence.txt"],outputs=["draft.txt","final.txt"]))
        self.assertEqual(len(self.team.status()["outputs"]),2)
        result=self.send("deliver",presentation="done",outputs=["final.txt"],checks="checked",
                         temporary_files=["draft.txt","evidence.txt","final.txt"])
        self.assertEqual(result["outputs"],["final.txt"])
        for n in ("evidence.txt","draft.txt"):
            (self.root/n).rename(self.root/(n+".bak"))
        self.assertFalse(self.team.status().get("files_changed"))
        current=self.root/"final.txt"
        os.utime(current,(time.time(),time.time()+1))
        self.assertEqual(server._studio_summary(tc.read_json(self.team.path))["problem"],"")
        current.write_text("v2","utf8")
        os.utime(current,(time.time(),time.time()+4))
        self.assertIn("内容已变更",server._studio_summary(tc.read_json(self.team.path))["problem"])

    def test_report_semantics_first_round_design_and_clean_two_rounds(self):
        self.bad_report = dict(summary="completed", ready=True, important=[], checks=["tested boundary"],
                               important_changes=["design", "build", "implementation", "test"])
        view = self.team.handle(self.brief())
        args = self.calls[0][1]
        schema = json.loads(Path(args.schema).read_text("utf8"))
        for name, prop in schema["properties"].items():
            self.assertIn(name + ": " + prop["description"], args.prompt)
        for phrase in ("technical lead", "representative case", "in this turn", "no extra file"):
            self.assertIn(phrase, args.prompt)
        self.assertFalse(view["remaining"] or view["open_issues"])
        self.assertEqual(len(self.calls), 1)
        view = self.send("iterate", feedback="user changes test case")
        self.assertNotIn("仍有重要风险", view["next_exchange"])
        self.assertIn("建议直接交付", view["next_exchange"])
        self.assertEqual(self.send("deliver", presentation="done", checks="tested")["outcome"], "delivered")

    def test_legacy_and_explicit_issue_decisions_do_not_clear_neighbors(self):
        both = ["units", "P0-2｜axis"]
        decline = {"decisions":{"declined":["keep blue"]}}
        for risks, advice, disposition, remaining in (
            (["units"], {"optional":["blue"]}, decline, ["units"]),
            (["units"], {"improvements":["blue"]}, decline, ["units"]),
            (["units"], {}, decline, []),
            (["units"], {"optional":["blue"]}, {"resolution":"recalculated"}, []),
            (["units"], {}, {"resolution":"R9-9 unrelated"}, ["units"]),
            (both, {"optional":["blue"]}, decline, both),
            (both, {}, {"resolution":"done"}, both),
            (both, {}, {"resolution":"已改R1-1", **decline}, both[1:]),
            (both, {}, {"decisions":{"declined":["P0-2 not applicable"]}}, both[:1]),
            (both, {}, {"issue_resolutions":{"R1-1":"fixed", "P0-2":{"status":"open"}}}, both[1:]),
            (both, {}, {"issue_resolutions":[{"id":"P0-2", "status":"rejected", "reason":"measured"}]}, both[:1]),
            (both, {}, {"resolution":"fixed R1-1 and P0-2", "remaining":"R1-1 still open"}, ["R1-1 still open"]),
        ):
            with self.subTest(disposition=disposition, advice=advice):
                self.append("USER_INPUT", f"check {len(self.calls)}")
                self.bad_report = dict(summary="legacy", ready=True, important=risks, **advice)
                view = self.team.handle(self.brief())
                self.assertEqual(view["history"][0]["important"], risks)
                self.assertEqual(view["history"][0]["issue_items"][0]["id"], "R1-1")
                self.assertIn("R1-1 units", Path(view["handoffs"]["1"]["from_gpt"]).read_text("utf8"))
                done = self.send("deliver", presentation="result", checks="verified", **disposition)
                self.assertEqual(done["remaining"], remaining)
                self.assertEqual(done["outcome"], "attention" if remaining else "delivered")
                self.assertEqual(done["history"][0]["important"], risks)
        old = {"stage":"complete", "history":[{"important":["R2-1 old", "P0-2 second"]}],
               "remaining":["R2-1 still open", "R2-1 old", "P0-2 second"]}
        self.assertEqual(team.issue_groups(old), (["R2-1 still open"], ["P0-2 second"]))

    def test_clean_recheck_advises_verification_without_forcing_a_third_round(self):
        for route, selection, checks, expected in (
            ("write", 2, ["verified 15.38%"], "delivered"),
            ("build", 2, ["verified 15.38%"], "delivered"),
            ("write", 2, [], "unchecked"),
            ("write", 1, ["opened old draft"], "attention"),
        ):
            with self.subTest(route=route, edition=selection, expected=expected):
                count = len(self.calls)
                self.append("USER_INPUT", f"calculate ratio {count}")
                self.bad_report = dict(summary="error", ready=False, important=["denominator wrong"])
                first = self.team.handle(self.brief(route))
                self.bad_report = dict(summary="corrected", ready=True, important=[], checks=["recalculated 15.38% ok"])
                revised = self.send("iterate", draft="v2", feedback="fixed denominator, please recheck")
                self.assertEqual(json.loads(self.calls[-1][1].prompt.splitlines()[-1])["previous_issues"],
                                 ["R1-1 denominator wrong"])
                self.assertEqual(revised["open_issues"], [])
                self.assertEqual(revised["remaining"], [])
                self.assertEqual(revised["recheck_issues"], first["open_issues"])
                self.assertNotIn("仍有重要风险", revised["next_exchange"])
                self.assertIn("核实上轮问题", revised["next_exchange"])
                self.assertIn("建议直接交付", revised["next_exchange"])
                self.assertEqual(server._studio_summary(tc.read_json(self.team.path))["remaining"], [])
                mirror = Path(revised["handoffs"]["2"]["from_gpt"]).read_text("utf8")
                self.assertIn("R1-1 denominator wrong", mirror)
                self.assertNotIn("## 实质问题", mirror)
                done = self.send("deliver", presentation="selected", selected_round=selection, checks=checks)
                self.assertEqual(done["outcome"], expected)
                self.assertEqual(done["remaining"], ["denominator wrong"] if selection == 1 else [])
                self.assertEqual(done["history"][0]["issue_items"], first["open_issues"])
                self.assertEqual(len(self.calls), count+2)

    def test_recheck_preserves_manager_holds_and_nonempty_or_unready_feedback(self):
        for ready, reported, disposition, expected in (
            (True, [], {"issue_resolutions":{"R1-1":"remaining"}}, ["units"]),
            (True, [], {"remaining":"R1-1 still unverified"}, ["units"]),
            (False, [], {}, ["units", "scale"]),
            (True, ["scale"], {}, ["units", "scale"]),
            (True, ["new defect"], {}, ["units", "scale", "new defect"]),
        ):
            with self.subTest(ready=ready, reported=reported, disposition=disposition):
                self.append("USER_INPUT", f"check values {len(self.calls)}")
                self.bad_report = dict(summary="first", ready=False, important=["units", "scale"])
                self.team.handle(self.brief())
                self.bad_report = dict(summary="follow-up", ready=ready, important=reported, checks=["tested"])
                revised = self.send("iterate", feedback="verify", **disposition)
                self.assertEqual(revised["remaining"], expected)
                self.assertIn("仍有重要风险", revised["next_exchange"])
                if disposition:
                    # Manager holds survive another clean report until explicitly addressed.
                    third = self.send("iterate", feedback="check again")
                    self.assertEqual(third["remaining"], expected)
                    self.assertEqual(json.loads(self.calls[-1][1].prompt.splitlines()[-1])["previous_issues"],
                                     ["R1-1 units"])
                done = self.send("deliver", presentation="restricted", checks="verified")
                self.assertEqual(done["outcome"], "attention")
                self.assertEqual(done["remaining"], expected)

    def test_manager_can_reopen_a_clean_recheck_by_id_at_the_limit(self):
        self.bad_report = dict(summary="first", ready=False, important=["ratio"])
        self.team.handle(dict(self.brief(), max_rounds=2))
        self.bad_report = dict(summary="corrected", ready=True, important=[], checks=["recalculated"])
        revised = self.send("iterate", feedback="please fix")
        self.assertTrue(revised["auto_closed"])
        self.assertEqual(revised["outcome"], "unchecked")
        self.assertIn("核实上轮问题", revised["next"])
        done = self.send("deliver", presentation="pending", checks="cannot reproduce",
                         issue_resolutions={"R1-1":{"status":"open","reason":"wrong denominator"}})
        self.assertEqual(done["outcome"], "attention")
        self.assertEqual(done["remaining"], ["ratio"])
        self.assertEqual(len(self.calls), 2)

    def test_declined_issue_not_requeued_and_unanswered_issue_survives_resume(self):
        self.bad_report = dict(summary="findings", ready=True, important=["P1-3 legend", "units"], optional=["blue"])
        self.team.handle(self.brief())
        for invalid in ({"unknown":"fixed"}, {"R1-2":"ignore"}, "done", [{"id":"R1-2","status":"open","reason":1}]):
            with self.assertRaises(ValueError):
                self.send("iterate", feedback="again", issue_resolutions=invalid)
        # An unanswered review must not be mistaken for a clean recheck.
        self.bad_report = dict(summary="new result", ready=False, important=[])
        self.send("iterate", feedback="check scale", decisions={"declined":"keep blue"},
                  issue_resolutions=[{"id":"P1-3","status":"declined","reason":"legend visible"}])
        self.send("iterate", feedback="retest scale")
        for _, args, _, _ in self.calls[1:]:
            packet = json.loads(args.prompt.splitlines()[-1])
            self.assertEqual(packet["previous_issues"], ["R1-2 units"])
            self.assertIn("P1-3 legend", str(packet["handoff"]["declined_issues"]))
            self.assertIn("legend visible", str(packet["handoff"]["declined_issues"]))
            self.assertIn("without new objective evidence", args.prompt)
        self.assertTrue(self.team.status()["auto_closed"])
        self.assertEqual(self.team.status()["remaining"], ["units"])
        self.assertEqual(self.send("deliver", presentation="use", checks="verified")["remaining"], ["units"])
        self.assertEqual(len(self.calls), 3)

    def test_decline_on_previous_version_cannot_dispose_of_new_issue(self):
        self.team.handle(self.brief())
        self.bad_report = dict(summary="new", ready=False, important=["units"])
        view = self.send("iterate", feedback="check axis", decisions={"declined":"keep blue"})
        self.assertEqual(view["open_issues"], [{"text":"units", "id":"R2-1"}])
        self.assertEqual(self.send("deliver", presentation="ok", checks="tested")["remaining"], ["units"])

    def test_unchanged_issue_keeps_its_id_and_can_be_closed_on_new_edition(self):
        self.bad_report = dict(summary="risk", ready=True, important=["missing source"])
        self.team.handle(self.brief())
        second = self.send("iterate", feedback="check both columns")
        self.assertEqual(second["history"][1]["issue_items"], second["open_issues"])
        self.assertEqual(second["open_issues"], [{"id":"R1-1", "text":"missing source"}])
        final = self.send("deliver", issue_resolutions={"R1-1":"fixed"}, presentation="done", checks="verified")
        self.assertEqual(final["outcome"], "delivered")

    def test_mcp_combines_instructions_and_revokes_baseline_without_resurrection(self):
        mcp = server.StdioMcpServer()
        self.addCleanup(mcp._pool.shutdown)
        def call(data):
            result = mcp._dispatch_tool("codex_bridge_team", dict(
                conversation=self.cid, workdir=str(self.root), wait_seconds=5, request_json=json.dumps(data)))
            self.assertFalse(result.get("isError"), result.get("content"))
            return result["structuredContent"]
        self.bad_report = dict(summary="first", ready=False, important=["units", "scale"])
        first = call(dict(self.brief(), design="baseline", plan="approach", feedback="first goal",
                          handoff="extra check", constraints=["fixed"]))
        self.append("USER_INPUT", "use seconds instead")
        # A legacy report missing important entirely cannot certify a clean recheck.
        self.bad_report = dict(summary="done", ready=True)
        second = call(dict(action="iterate", revision=first["revision"], plan="", feedback="repair",
                           handoff="repair", issue_resolutions={"R1-1":"fixed"}))
        final = call(dict(action="iterate", revision=second["revision"], feedback="final test"))
        for i, (_, args, _, target) in enumerate(self.calls):
            packet = json.loads(args.prompt.splitlines()[-1])
            row = final["history"][i]
            self.assertEqual(args.workflow["packet_sha256"], tc.digest(packet))
            self.assertEqual(row["packet_sha256"], tc.digest(packet))
            self.assertEqual(packet["brief"]["constraints"], ["fixed"])
            self.assertEqual(packet["directions"], ["first goal\n\nextra check","repair","final test"][i])
            self.assertEqual(row["instructions"], packet["directions"])
            mirror = Path(final["handoffs"][str(i+1)]["to_gpt"]).read_text("utf8")
            self.assertIn(packet["directions"], mirror)
            if i == 0:
                self.assertEqual(packet["brief"]["design"], "baseline\n\napproach")
                self.assertIn("当前有效设计\n\nbaseline\n\napproach", mirror)
            else:
                self.assertEqual(target, "sample-thread")
                self.assertIn("use seconds instead", str(packet["brief"]["user_words"]))
                self.assertEqual(packet["brief"]["design"], "")
                self.assertNotIn("baseline", str(packet) + mirror)
                self.assertEqual(packet["previous_issues"], ["R1-2 scale"])
        result = call(dict(action="deliver",revision=final["revision"],presentation="final",checks="checked",
                           issue_resolutions=[{"id":"R1-2","status":"resolved","reason":"recalculated"}]))
        self.assertEqual(result["outcome"], "delivered")
        self.assertEqual(len(self.calls), 3)

    def test_design_update_only_and_invalid_secondary_fields(self):
        for key in ("plan", "design", "feedback", "handoff"):
            with self.assertRaisesRegex(ValueError, key):
                self.team.handle({**self.brief(), "feedback":"ok", key:[]})
        self.assertFalse(self.calls)
        self.team.handle(dict(self.brief(), design="old", plan="old"))
        second = self.send("iterate", plan="updated", design="updated")
        third = self.send("iterate", handoff="apply")
        self.assertEqual(second["shared_brief"]["design"], "updated")
        self.assertEqual(Path(second["handoffs"]["2"]["to_gpt"]).read_text("utf8").count("updated"), 1)
        self.assertEqual(third["history"][2]["design"], "updated")
        self.assertEqual(third["history"][2]["instructions"], "apply")
        self.assertNotIn("old", str(json.loads(self.calls[-1][1].prompt.splitlines()[-1])))

    def test_repeated_risk_numbers_are_grouped_and_other_review_findings_stay_visible(self):
        self.bad_report=dict(summary="check",ready=False,important=["P0-1｜旧稿问题","P0-2｜其他问题"])
        self.team.handle(self.brief("write"))
        self.send("deliver",presentation="处理过",remaining=["P0-1（补证据）","待补材料"])
        t=tc.read_json(self.team.path)
        for legacy in (False,True):
            if legacy:
                t.pop("carried_review")
            view=server._studio_summary(t)
            self.assertEqual(view["remaining"],["P0-1（补证据）","待补材料"])
            self.assertEqual(view["review_pending"],["P0-2｜其他问题"])
            self.assertEqual(view["history"][-1]["important"],self.bad_report["important"])
            self.assertEqual(view["outcome"],"attention")

    def test_public_board_tracks_changed_inputs_and_moved_outputs_without_reopening(self):
        source,output=self.root/"input.txt",self.root/"report.txt"
        source.write_text("sample","utf8")
        output.write_text("v1","utf8")
        self.team.handle(dict(self.brief(),inputs=[source.name],outputs=[output.name]))
        done=self.send("deliver",presentation="第一版",checks=["计算通过"])
        self.assertEqual(done["outcome"],"delivered")
        self.assertEqual(server.recent_workflows(Path(self.state))[0]["outcome"],"delivered")
        source.write_text("updated sample","utf8")
        self.assertTrue(self.team.status()["files_changed"])
        self.assertEqual(server.recent_workflows(Path(self.state))[0]["outcome"],"attention")
        output.rename(self.root/"moved.txt")
        self.assertIn("变更",server.recent_workflows(Path(self.state))[0]["problem"])
        self.assertEqual(self.team.status()["stage"],"complete")
        self.assertEqual(len(self.calls),1)

    def test_polished_current_output_delivers_with_checks_and_warns_without(self):
        output = self.root / "ui.html"
        output.write_text("v1", "utf8")
        self.team.handle(dict(self.brief(), outputs=[output.name]))
        output.write_text("v1 polished by Gemini", "utf8")
        done = self.send("deliver", presentation="已微调配色并复测", checks=["浏览器实测布局与交互正常"])
        self.assertEqual(done["outcome"], "delivered")
        self.assertEqual(done["remaining"], [])

        output.write_text("v2", "utf8")
        self.append("USER_INPUT", "再做一轮")
        self.team.handle(dict(self.brief(), outputs=[output.name]))
        output.write_text("v2 edited without check", "utf8")
        warned = self.send("deliver", presentation="尚未复测", checks=[])
        self.assertEqual(warned["outcome"], "attention")
        self.assertTrue(any("实测记录后有变化" in item for item in warned["remaining"]))

    def test_extra_outputs_have_stable_scope_version_and_preview(self):
        sibling, new = self.base/"图表", self.base/"later"
        sibling.mkdir()
        new.mkdir()
        def bind(paths):
            tc.bind_host(dict(self.payload,workspacePaths=list(map(str,paths))))
            self.team=team.Collaboration(self.args,cb)
        def build(**kwargs):
            result = self.fake_codex(**kwargs)
            (sibling/"report.txt").write_text("附加目录"+str(len(self.calls)),"utf8")
            return result
        (self.root/"report.txt").write_text("主目录","utf8")
        bind([self.root,sibling])
        with patch.object(cb,"execute_codex_turn",side_effect=build):
            initial=self.team.handle(dict(self.brief(),outputs=["report.txt"]))
            bind([self.root,new,sibling])
            revised=self.send("iterate",feedback="完善表格")
        self.assertEqual(self.calls[-1][1].add_dir,[str(sibling)])
        # Bound roots follow the same opt-in and versioning rules as the main root.
        self.assertEqual(initial["outputs"],["report.txt"])
        self.assertEqual(revised["outputs"],["report.txt"])
        self.assertEqual(initial["candidates"],["@1/report.txt"])
        self.assertEqual(revised["history"][1]["candidate_snapshot"]["@1/report.txt"],
                         tc.file_digests(sibling,["report.txt"])["report.txt"])
        self.assertNotEqual(revised["history"][0]["candidate_snapshot"]["@1/report.txt"],
                            revised["history"][1]["candidate_snapshot"]["@1/report.txt"])
        self.assertEqual(Path(initial["history"][0]["candidate_copies"]["@1/report.txt"]).read_text("utf8"), "附加目录1")
        done=self.send("deliver",presentation="第二版",checks=["已实测"],outputs=["report.txt","@1/report.txt"])
        self.assertEqual(set(server._artifact_preview(done["task_id"])["files"]),
                         {str(self.root/"report.txt"), str(sibling/"report.txt")})
        (sibling/".codex-bridge-local-only").touch()
        self.assertEqual(server._artifact_preview(done["task_id"])["files"],[str(self.root/"report.txt")])
        self.assertEqual(server.recent_workflows(Path(self.state))[0]["outcome"],"attention")

    def test_unbound_secondary_output_warns_but_never_prevents_delivery(self):
        other = self.base/"第二目录"
        other.mkdir()
        tc.bind_host(dict(self.payload,workspacePaths=[str(self.root),str(other)]))
        self.team=team.Collaboration(self.args,cb)
        (other/"value.csv").write_text("sample",encoding="utf8")
        self.team.handle(dict(self.brief(),outputs=["@1/value.csv"]))
        tc.bind_host(self.payload)
        self.team=team.Collaboration(self.args,cb)
        done = self.send("deliver", presentation="只交付可核对的结果", checks=["复算"])
        self.assertEqual(done["stage"], "complete")
        self.assertEqual(done["outcome"],"attention")
        self.assertFalse(server._artifact_preview(done["task_id"])["files"])
        self.assertEqual(len(self.calls),1)

    def test_dashboard_end_request_stops_dispatch_and_allows_delivery(self):
        view=self.team.handle(self.brief())
        item=server.recent_workflows(Path(self.state))[0]
        self.assertTrue(item["can_stop"])
        self.assertNotIn("user_words",json.dumps(item))
        self.assertTrue(server._end_iterations(view["task_id"])["ok"])
        self.assertTrue(self.team.status()["stop_requested"])
        self.assertNotIn("next_exchange",self.team.status())
        with self.assertRaises(ValueError):
            self.send("iterate",feedback="blocked by stop")
        self.assertEqual(self.send("deliver",presentation="available")["stage"],"complete")
        self.assertEqual(len(self.calls),1)

    def test_error_can_deliver_existing_version_but_cannot_silently_redispatch(self):
        self.team.handle(self.brief())
        with patch.object(cb,"execute_codex_turn",side_effect=TimeoutError("offline")):
            view=self.send("iterate",feedback="check again")
        self.assertEqual(view["stage"],"interrupted")
        self.assertEqual(view["round"],1)
        with self.assertRaises(ValueError):
            self.send("iterate",feedback="automatic retry")
        self.assertEqual(self.send("deliver",presentation="use previous")["outcome"],"attention")

    def test_policy_discussion_in_long_current_request_does_not_require_history(self):
        self.append("PLANNER_RESPONSE", "旧结论不能用")
        description = ("保留科研保密保护。关于科研保密，论文原文、专利交底、未公开数据。"
                       "不要把口令或密钥写入记忆。未公开数据留在本地。保密内容请留在本地。")
        self.append("USER_INPUT", "/codex-bridge 审查插件和这些材料，检查上述问题，给我建议。" + description)
        view = self.team.handle(dict(self.brief("write"), history=[], draft=description, sharing="research"))
        self.assertEqual(view["round"], 1)
        self.assertIn(description, self.calls[0][1].prompt)
        self.assertNotIn("旧结论不能用", self.calls[0][1].prompt)

    def test_preflight_notice_does_not_record_raw_input_or_consume_a_round(self):
        gate.evaluate_pre_invocation(self.payload)
        def latest():
            return server.recent_preflight(Path(self.state))
        self.assertEqual(latest()["code"], "preparing")
        self.append("USER_INPUT", "/codex-bridge 继续")
        with self.assertRaisesRegex(ValueError, "Continuation"):
            self.team.handle(dict(self.brief(), history=[]))
        self.assertEqual(latest()["code"], "context")
        self.append("USER_INPUT", "帮我核对 token=SECRET_MARKER")
        with self.assertRaisesRegex(tc.PrivateMaterial, "当前用户原话"):
            self.team.handle(self.brief())
        self.assertEqual(latest()["code"], "user")
        with self.assertRaisesRegex(tc.PrivateMaterial, "草稿"):
            self.team.handle(dict(self.brief(), draft="Bearer SECRET_MARKER"))
        self.assertEqual(latest()["code"], "draft")
        self.assertFalse(self.team.path.exists())
        self.assertEqual(len(self.calls), 0)
        self.assertNotIn("SECRET_MARKER", (self.team.folder/"preflight.json").read_text("utf8"))
        with patch.object(server.time, "time", return_value=time.time()+700):
            self.assertIsNone(latest())
        self.append("USER_INPUT", "请检查可读性")
        self.assertEqual(self.team.handle(self.brief())["round"], 1)
        self.assertIsNone(latest())

    def test_research_folder_is_open_by_default_while_local_only_marker_blocks(self):
        root = self.root / "论文"
        root.mkdir()
        payload = dict(self.payload, workspacePaths=[str(root)])
        tc.bind_host(payload)
        self.args.workdir = str(root)
        project = team.Collaboration(self.args, cb)
        self.assertFalse(tc.private_workspace(root))
        self.append("USER_INPUT", "让 GPT 帮我核对论文中波速和单位，不要上传到网络，请保密")
        req = dict(self.brief("write"), draft="核对未公开数据的误差范围。")
        req.pop("sharing", None)
        self.assertEqual(project.handle(req)["stage"], "decide")
        self.assertIn("Never upload workspace files", self.calls[0][1].prompt)
        self.assertTrue(server.recent_workflows(Path(self.state)))
        (root / ".codex-bridge-local-only").touch()
        self.assertTrue(tc.private_workspace(root))
        with self.assertRaises(tc.PrivateMaterial):
            project.handle(req)
        self.assertEqual(server.recent_workflows(Path(self.state)), [])
        self.assertEqual(len(self.calls), 1)

    def test_explicit_local_requests_and_real_values_still_block(self):
        for allowed in ("请保密", "这份材料请保密", "不要上传", "不要上传到网络", "do not upload"):
            with self.subTest(allowed=allowed):
                tc.check_shareable(allowed)
        for value in ("不要把这份论文发给 GPT", "此文件仅限本地", "不要调用 Codex",
                      "do not share this draft with GPT", "keep this local only",
                      "token=VALUE", ".env", "Bearer ABCDEFGHIJ"):
            with self.subTest(value=value), self.assertRaises(tc.PrivateMaterial):
                self.team.handle(dict(self.brief("write"), draft=value))
        self.assertFalse(self.calls)

    def test_deliver_current_text_even_when_final_draft_field_is_omitted(self):
        self.bad_report = {"ready":False, "summary":"检查分母", "important":["三分之一错误"]}
        view = self.team.handle(dict(self.brief("write"), draft="错写为三分之一"))
        self.assertIn("resolution", view["next"])
        done = self.send("deliver", presentation="节省了25%", checks=["3/12=25%"],
                         resolution="以原时长为分母重算，并修正百分比。", remaining=[])
        self.assertEqual(done["outcome"], "delivered")
        self.assertEqual(done["remaining"], [])
        self.assertEqual(server._artifact_preview(done["task_id"])["text"], "节省了25%")
        self.assertIn("三分之一错误", done["history"][0]["important"])
        self.assertEqual(len(self.calls), 1)

    def test_v5_bounded_examples_keep_summary_and_feedback(self):
        sample = '请移除示例中的 "api_key=sk-1234567890abcdef" 并改用占位符。'
        self.bad_report = {"ready":False, "summary":"缺单位", "important":[sample], "checks":["已核对表格"]}
        view = self.team.handle(self.brief("write"))
        self.assertEqual(view["stage"], "decide")
        self.assertEqual(view["last_result"]["summary"], "缺单位")
        self.assertIn("【示例已隐去】", view["last_result"]["important"][0])
        self.assertNotIn("sk-123456", self.team.path.read_text("utf8"))
        for unsafe in ("-----BEGIN PRIVATE KEY-----\nABCD\n-----END PRIVATE KEY-----",
                       '示例 "token=ABCD', "password=TEST_VALUE"):
            with self.assertRaises(tc.PrivateMaterial):
                team.clean_report({"summary":unsafe, "ready":False})

    def test_unlisted_changes_can_be_selected_after_another_build(self):
        path = self.root/"auto.py"
        def build(**kwargs):
            result = self.fake_codex(**kwargs)
            path.write_text(str(len(self.calls)), encoding="utf8")
            result["workspace_audit"]["changed_files"] = [{"path":"auto.py"}]
            return result
        with patch.object(cb, "execute_codex_turn", side_effect=build):
            self.team.handle(self.brief())
            self.send("iterate", feedback="再算一次", outputs=[])
        # Choosing a round does not implicitly claim its audit. Select the candidate by name.
        done = self.send("deliver", presentation="选择第一版", selected_round=1, outputs=["auto.py"])
        first = done["history"][0]
        self.assertNotIn("auto.py", first["snapshot"])
        self.assertIn("auto.py", first["candidate_snapshot"])
        self.assertEqual(Path(first["candidate_copies"]["auto.py"]).read_text("utf8"), "1")
        self.assertEqual(done["outputs"],["auto.py"])
        self.assertEqual(path.read_text("utf8"), "2")
        self.assertTrue(any("所选历史版本不同" in i for i in done["remaining"]))

    def test_delivery_only_clears_the_exact_workspace_alias(self):
        result = self.team.handle(self.brief())
        alias = f"team-{result['task_id']}-builder"
        folder, _, _ = cs.resolve_workspace_state_dir(self.root, self.state)
        board = folder / cs.BOARD_JSON_FILENAME
        tc.atomic_json(board, {"pending_actions":[{"alias":alias},{"alias":"other"}],
                               "open_blocking_issues":[{"alias":"other"}]})
        self.send("deliver", presentation="完成")
        self.assertEqual(tc.read_json(board)["pending_actions"], [{"alias":"other"}])
        self.assertEqual(tc.read_json(board)["open_blocking_issues"], [{"alias":"other"}])

    def test_review_privacy_never_echoes_secret_or_retries(self):
        self.bad_report={"ready":False,"summary":"password=TEST_VALUE"}
        out=self.team.handle(self.brief("write"))
        self.assertEqual(out["stage"],"interrupted")
        self.assertNotIn("TEST_VALUE",self.team.path.read_text("utf8"))
        self.assertFalse(out["can_retry"])

    def test_legacy_is_read_only_history_and_new_request_starts_new_workflow(self):
        original={"stage":"paused","task_id":"1234abcdabcd","workdir":str(self.root),"route":"write"}
        tc.atomic_json(self.team.path,original)
        self.assertEqual(self.team.status()["previous_stage"],"paused")
        self.team.handle(self.brief())
        self.assertEqual(tc.read_json(self.team.folder/"1234abcdabcd.json"),original)
        self.assertEqual(len(self.calls),1)

    def test_worker_floor_and_flagship_refresh(self):
        req=self.brief()
        req["models"]["work_effort"]="low"
        self.team.handle(req)
        self.assertEqual(self.calls[0][1].effort,"high")
        with patch.object(team,"read_codex_models_catalog",return_value=catalog("gpt-6.4-astra")) as refresh:
            self.send("iterate",feedback="improve results")
            self.assertTrue(refresh.call_args.kwargs["refresh"])
            self.assertEqual(self.calls[-1][1].model,"gpt-6.4-astra")

    def test_hook_only_reminds_once_while_a_version_needs_delivery(self):
        self.assertIn(self.cid, str(gate.evaluate_pre_invocation(self.payload)))
        self.team.handle(self.brief())
        payload=dict(self.payload,hookEventName="Stop",fullyIdle=True,terminationReason="NO_TOOL_CALL")
        self.assertEqual(gate.handle_hook_payload(payload)["decision"],"continue")
        self.assertEqual(gate.handle_hook_payload(payload),{})
        self.send("deliver",presentation="current")
        self.assertEqual(gate.handle_hook_payload(payload),{})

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


    def test_natural_language_topics_and_quoted_rules_may_be_dispatched(self):
        examples = ("真实凭据和明确禁止外发的内容仍受保护。",
                    "我说的是在 team_context.py 中收窄规则，排除“明确禁止外发的内容/规则/提示”这类谈论规则本身的定语语境。",
                    "前端不要上传原图到服务器", "论文方法部分强调不得泄露患者隐私",
                    "修改密码校验逻辑并检查 token 过期提示", "排除“禁止外发”类规则误拦",
                    "禁止外发调试日志", "不要发给 GPT 的提示怎么写？",
                    '请解释 "不要发给 Codex" 的语义', "测试 `不要发云端` 这一短语",
                    "“本次仅限本地”这条规则", "研究要求不得泄露受试者信息")
        for sample in examples:
            tc.check_shareable({"history":[sample], "draft":sample})
        self.append("USER_INPUT", "/codex-bridge " + "。".join(examples))
        self.team.handle(dict(self.brief("write"), draft=examples[0]))
        self.assertEqual(len(self.calls), 1)
        for sample in examples:
            self.assertIn(sample, json.loads(self.calls[0][1].prompt.splitlines()[-1])["brief"]["user_words"]["U3"])

    def test_quoted_credentials_and_direct_opt_out_are_never_sent(self):
        for value in ("不要发给 GPT", "不要发给 Codex", "不要发云端", "本次仅限本地",
                      "这份材料仅在本地处理，不要外发", "这段内容不要发给 GPT，仅限本地处理",
                      "请不要把“测试文本”发送给 GPT。", '“不要外发”是例子。请不要发给 GPT。',
                      '“API_KEY=sk-1234567890abcdef”', '"Bearer EXAMPLE12345"',
                      "`-----BEGIN PRIVATE KEY-----`", ".env.local", "config/token.key", "credentials.json"):
            with self.subTest(value=value), self.assertRaises(tc.PrivateMaterial):
                self.team.handle(dict(self.brief("write"), draft=value))
        self.assertEqual(self.calls, [])

    def test_natural_language_topics_are_not_secret_values(self):
        for word in ("未公开", "confidential", "密码", "口令", "私钥", "令牌", "密钥", "保密",
                     "请保密", "不要上传到网络", "do not upload", "稿件原文", "论文原文", "专利交底"):
            tc.check_shareable(word)
        for word in ("do not upload to gpt", "do not share with codex", "keep this local only", ".env",
                     "token=abc", "sk-" + "s" * 26, "Bearer " + "A" * 30):
            for field in ("context", "goal", "plan", "feedback", "independent_proposal"):
                with self.subTest(field=field, word=word), self.assertRaises(ValueError):
                    self.team.handle(dict(self.brief(), **{field: word}))
        self.assertEqual(self.calls, [])
        self.team.handle(self.brief("write"))
        with self.assertRaises(ValueError):
            self.send("iterate",feedback="本次仅限本地")
        with self.assertRaises(ValueError):
            self.send("iterate",draft="不要发给 GPT")
        with self.assertRaises(ValueError):
            self.send("iterate",draft="text",decisions={"accepted":["do not share with GPT"]})
        self.append("USER_INPUT", "本轮不要发给 GPT")
        with self.assertRaises(ValueError):
            self.send("iterate",feedback="revise")
        self.assertEqual(len(self.calls), 1)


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
            self.team.handle({"action": "start", "route": "direct", "reason": "不要发给 GPT"})
        (self.root / ".codex-bridge-local-only").touch()
        with self.assertRaisesRegex(ValueError, "Local-only"):
            self.team.handle({"action": "start", "route": "direct", "reason": "personal"})
        self.assertFalse(self.team.path.exists())
        self.assertFalse(self.calls)

    def test_direct_cannot_silently_downgrade_an_explicit_dual_review(self):
        self.append("USER_INPUT", "请你们双方审核这句话。")
        direct = {"action": "start", "route": "direct", "reason": "short wording"}
        with self.assertRaisesRegex(ValueError, "明确要求协作"):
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
            self.assertIn("codex_bridge_team", guide)
        self.team.handle(self.brief())
        self.append("USER_INPUT", sentence)
        guide = gate.evaluate_pre_invocation(payload)["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("iterate", guide)


    def test_simplify_prose_boundaries_in_feedback_and_reports(self):
        for text in ("max_tokens=32 时", "max_tokens=32 when", "secret_scan: enabled in config",
                     "\x60max_tokens=32 时\x60", "\x60max_tokens=32 when\x60", "“max_tokens=32 时”"):
            with self.subTest(text=text):
                for mode in (False, True):
                    tc.check_shareable(text, model_report=mode)
                self.assertEqual(team.checked_report(dict(review(), summary=text), "audit")["summary"], text)
                self.assertEqual(cs.redact_secrets(text), (text, 0))
                self.assertEqual(server._summary_text(text, 200), text)
        for tail in (" sid=EXAMPLE", " key: EXAMPLE", " +EXAMPLE", " @EXAMPLE", " #EXAMPLE", ' "EXAMPLE"'):
            with self.subTest(tail=tail), self.assertRaises(tc.PrivateMaterial):
                tc.check_shareable("max_tokens=32" + tail)
        self.bad_report = dict(ready=True, summary="max_tokens=32 时")
        self.assertEqual(self.team.handle(self.brief("write"))["stage"], "decide")

    def test_simplify_json_escaped_keys_preserve_scope_and_siblings(self):
        marker = "SYNTHETIC_SCOPE_TAIL"
        for field, reverse in product(("sid", "session", "account"), (False, True)):
            pairs = [(field, marker), ("mode", 'a " } { b'), ("密码", "无")]
            obj = dict(reversed(pairs) if reverse else pairs)
            raw = json.dumps(obj, indent=2)
            for depth in range(4):
                with self.subTest(field=field, reverse=reverse, depth=depth):
                    self._assert_private_example(raw, marker)
                    clean = cs.redact_secrets("intro\n" + raw + "\nfooter")[0]
                    self.assertIn("intro", clean)
                    self.assertNotIn(marker, clean)
                    if depth == 0:
                        self.assertEqual(cs.redact_secrets("intro " + raw + " footer")[0],
                                         "intro [REDACTED] footer")
                raw = json.dumps(raw)
        raw = json.dumps([{"sid": "review", "mode": 'a " } { b'}, {"密码": "无"}], indent=2)
        for _ in range(4):
            self.assertEqual(cs.redact_secrets(raw), (raw, 0))
            for mode in (False, True):
                tc.check_shareable(raw, model_report=mode)
            raw = json.dumps(raw)

    def test_simplify_composite_session_values_and_quoted_header_braces(self):
        marker = "SYNTHETIC_SCOPE_TAIL"
        for obj in ({"tag": "}", "deep": [marker]}, ["]", {"key": marker}]):
            for fields in ({"session_id": obj}, {"sid": obj, "max_tokens": 32}, {"secret_scan": "enabled", "sid": obj}):
                self._assert_private_example(json.dumps(fields, indent=2), marker)
            self._assert_private_example("Cookie: SameSite=Lax; sid=" + json.dumps(obj, indent=2), marker)
        self.assertNotIn(marker, cs.redact_secrets("session_id=(\n[1],\n" + marker + ")")[0])
        self.assertNotIn(marker, cs.redact_secrets("session_id={\n" + marker)[0])
        for value in ('"{"', '"{}"', '"a \\" } { b"', "'{'", "“{”", "\x60{\x60", '"{', "user's"):
            with self.subTest(value=value):
                self._assert_private_example(f"sid={marker}; mode={value}; Cookie: SameSite=Lax", marker)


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

    def test_cb23_quoted_examples_keep_context_and_the_rejection(self):
        for opening, closing in (('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"), ("「", "」"), ("\x60", "\x60")):
            example = opening + "API_KEY=sample-only" + closing
            text = f"第 42 行漏检了{example}导致失败。检查第 7 行。"
            with self.subTest(quote=opening):
                report = review(False)
                report["blocking_issues"][0]["evidence"] = text
                clean = team.checked_report(report, "audit")
                masked = clean["blocking_issues"][0]["evidence"]
                self.assertEqual(clean["verdict"], "request_changes")
                self.assertNotIn("sample-only", masked)
                for detail in ("第 42 行漏检了", "示例已隐去", "导致失败", "检查第 7 行"):
                    self.assertIn(detail, masked)
                tc.check_shareable(clean, model_report=True)
                self.assertEqual(tc.mask_report_text(masked), masked)
                with self.assertRaises(tc.PrivateMaterial):
                    team.checked_report(dict(review(), summary=text), "audit")

    def test_cb23_quoted_values_and_multiple_examples_are_atomic(self):
        for secret in ('API_KEY="sample. HIDDEN。more"',
                       '"password": "sample. HIDDEN。more"',
                       "‘token=sample. HIDDEN。more’", '“token=sample==”', 'token="sample=="',
                       '“API_KEY=\\\"sample. HIDDEN\\\"”',
                       '{"name":"example","password":"sample. HIDDEN。more"}'):
            with self.subTest(example=secret):
                text = 'Line 42: ' + secret + ' failed. Keep “case 8”. Retry “token=fixture”.'
                masked = tc.mask_report_text(text)
                for fragment in ("sample", "HIDDEN", "more", "fixture"):
                    self.assertNotIn(fragment, masked)
                for fragment in ("Line 42", "failed", "Keep “case 8”", "Retry"):
                    self.assertIn(fragment, masked)
                tc.check_shareable(masked, model_report=True)
        for item in ('line “token=sample. HIDDEN', 'line "token=sample. HIDDEN”',
                     'line token=sample\nHIDDEN', '-----BEGIN PRIVATE KEY----- HIDDEN'):
            self.assertEqual(tc.mask_report_text(item), "示例已隐去。")
        clean = '第 42 行“公开技术示例”正常。The "other" case passed.'
        self.assertEqual(tc.mask_report_text(clean), clean)

    def test_cb23_public_examples_share_a_narrow_policy_in_both_directions(self):
        examples = ("secret_scan: enabled", "secret_scan=disabled", "cookie_policy: strict",
                    "Cookie: SameSite=Lax", "Cookie: SameSite=Strict", "Cookie: SameSite=None",
                    "max_token: 4096", "max_tokens: 4096", "密码：无")
        for literal in examples:
            for text in (literal, f"检查 \x60{literal}\x60 的行为。", f'比较“{literal}”与旧配置。',
                         f'Case "{literal}" passed.'):
                with self.subTest(text=text):
                    for report in (False, True):
                        tc.check_shareable(text, model_report=report)
                        tc.check_shareable({"items":[{"evidence":text}]}, model_report=report)
                    tc.check_exchange_packet({"merged":{"plan":text,"feedback":{"gemini":text}},
                                              "independent_proposal":{"checked_items":[text]}})
                    self.assertEqual(cs.redact_secrets(text), (text, 0))
                    self.assertEqual(server._summary_text(text, 500), text)
        config = {"secret_scan":"enabled","cookie_policy":"strict","max_tokens":4096}
        raw = json.dumps(config)
        for item in (config, raw, {"items":[config,raw]}):
            tc.check_shareable(item)
            tc.check_shareable(item, model_report=True)
        self.assertEqual(cs.redact_secrets(raw), (raw, 0))

    def test_cb23_invalid_settings_and_adjacent_credentials_stay_private(self):
        for literal in ("secret_scan: enabled-OTHER", "secret_scan: enabledX", "cookie_policy: strict/OTHER",
                        "cookie_policy: nope", 'Cookie: SameSite=Lax, "sid=OTHER"', "cookie_policy: strict; sid=OTHER", "secret_scan: x",
                        "Cookie: SameSite=Lax; sid=OTHER", "Cookie: SameSite=Lax ; sid=OTHER",
                        "Cookie: SameSite=LaxExtra", "max_token: 12x", "密码：无其他值",
                        "secret_scan: enabled。token=abc", '“cookie_policy: strict” password=xyz',
                        "secret_scan: enabled\nAPI_KEY=OTHER", '“API_KEY”：”sample-only”',
                        {"secret_scan":"test"}, {"cookie_policy":"strict","token":"abc"},
                        {"note":"Cookie: SameSite=Lax","more":[{"password":"x"}]}):
            for report in (True, False):
                with self.subTest(text=literal, report=report), self.assertRaises(tc.PrivateMaterial):
                    tc.check_shareable(literal, model_report=report)
        for private_text in ("本次仅限本地", "不要发给 GPT", "do not upload to GPT", ".env", "密码=DEMO", "私钥=DEMO"):
            with self.assertRaises(tc.PrivateMaterial):
                tc.check_shareable("secret_scan: enabled。" + private_text)
        masked, count = cs.redact_secrets("secret_scan: enabled\nAPI_KEY=example-only\ncookie_policy: strict")
        self.assertEqual(count, 1)
        self.assertNotIn("example-only", masked)
        self.assertIn("secret_scan: enabled", masked)
        self.assertIn("cookie_policy: strict", masked)


    def test_cb23_public_terms_need_a_complete_boundary(self):
        for known in ("Cookie: SameSite=Lax", "cookie_policy: strict", "secret_scan: enabled", "max_token: 4096"):
            for suffix in ('"extra', '" ; sid=OTHER', '\x60suffix', " ; sid=OTHER", '=OTHER', '.OTHER'):
                for report in (False, True):
                    with self.subTest(key=known, suffix=suffix, report=report), self.assertRaises(tc.PrivateMaterial):
                        tc.check_shareable(known + suffix, model_report=report)
        for text in ('secret_scan: enabled"extra', 'cookie_policy: strict" ; sid=OTHER'):
            self.assertGreater(cs.redact_secrets(text)[1], 0)
        wrapped = '正文“secret_scan: enabled”对照 \x60cookie_policy: strict\x60。'
        self.assertEqual(cs.redact_secrets(wrapped), (wrapped, 0))
        for text in ('"API_KEY": "secret_scan: enabled"', "token=secret_scan: enabled"):
            self.assertGreater(cs.redact_secrets(text)[1], 0)
            with self.assertRaises(tc.PrivateMaterial):
                tc.check_shareable(text)

    def test_cb23_ambiguous_quotes_and_safe_quoted_sentences(self):
        for text in ('Here "token"="sample"OTHER failed.', 'Here “token=” “sample-only” failed.',
                     'Here token="sample" + "OTHER" failed.', 'Before "token=sample. OTHER'):
            masked = tc.mask_report_text(text)
            for piece in ("sample", "OTHER"):
                self.assertNotIn(piece, masked)
        text = 'Here "token=sample-only" failed: API_KEY=other-fake. Keep “A. B”.'
        result = tc.mask_report_text(text)
        self.assertIn("Here", result)
        self.assertIn("Keep “A. B”", result)
        self.assertNotIn("sample-only", result)
        self.assertNotIn("other-fake", result)

    def test_cb23_context_redaction_does_not_leave_quoted_credentials(self):
        for example in ('“API_KEY=sample-only”', '"token=sample-only"', "'password=sample-only'",
                        "‘cookie_policy: sample-only’", '“API_KEY”： “sample-only extra”',
                        'API_KEY="sample-only \\"extra\\" text"', 'token=“sample-only extra”',
                        'API_KEY=“sample-only extra', 'token="sample-only extra'):
            with self.subTest(example=example):
                raw = "secret_scan: enabled\n检查 " + example
                masked, count = cs.redact_secrets(raw)
                self.assertEqual(count, 1)
                self.assertIn("secret_scan: enabled", masked)
                self.assertIn("检查", masked)
                for value in ("sample-only", "extra"):
                    self.assertNotIn(value, masked)
        self.assertEqual(cs.redact_secrets('{"password":"example-only"}'),
                         ('{"password":"[REDACTED]"}', 1))
        for header in ("Cookie: SameSite=Lax; sid=OTHER", "Cookie: SameSite=Lax ; account=OTHER"):
            masked, count = cs.redact_secrets(header + "\ncookie_policy: strict")
            self.assertEqual(count, 1)
            self.assertNotIn("OTHER", masked)
            self.assertIn("cookie_policy: strict", masked)
        public = "secret_scan: enabled, cookie_policy: strict"
        self.assertEqual(cs.redact_secrets(public), (public, 0))
        for is_report in (False, True):
            tc.check_shareable(public, model_report=is_report)
            with self.assertRaises(tc.PrivateMaterial):
                tc.check_shareable(public + "; sid=fixture", model_report=is_report)

    def test_cb23_escaped_json_private_at_every_handoff(self):
        marker = "EXAMPLE-VALUES-DoNotCopy"
        for key in ("API_KEY", "accessToken", "password", "密钥"):
            msg = json.dumps({key: marker}, ensure_ascii=False)
            for _ in range(3):
                msg = json.dumps(msg, ensure_ascii=False)
                for text in (msg, "log=" + msg, {"notes": [msg]}):
                    for report in (True, False):
                        with self.subTest(key=key, report=report), self.assertRaises(tc.PrivateMaterial):
                            tc.check_shareable(text, model_report=report)
                clean, count = cs.redact_secrets("log=" + msg)
                self.assertGreater(count, 0)
                self.assertNotIn(marker, clean)
                with self.assertRaises(tc.PrivateMaterial):
                    team.checked_report(dict(review(), summary=msg), "audit")
                bad = dict(review(False), summary=msg)
                bad["blocking_issues"][0]["evidence"] = "log=" + msg
                safe = team.checked_report(bad,"audit")
                self.assertNotIn(marker, json.dumps(safe))
                self.assertEqual(safe["verdict"], "request_changes")
                tc.check_exchange_packet({"agreed":{"feedback":safe}})
                self.assertNotIn(marker, server._summary_text(msg, 300))

    def _assert_private_example(self, text, marker):
        for mode in (False, True):
            with self.assertRaises(tc.PrivateMaterial):
                tc.check_shareable(text, model_report=mode)
        with self.assertRaisesRegex(ValueError, "private material"):
            self.team.handle(dict(self.brief(), context=text))
        self.assertFalse(self.calls)
        self.assertFalse(self.team.path.exists())
        with self.assertRaises(tc.PrivateMaterial):
            team.checked_report(dict(review(), summary=text), "audit")
        rejection = review(False)
        rejection["blocking_issues"][0]["evidence"] = text
        safe = team.checked_report(rejection, "audit")
        self.assertEqual(safe["verdict"], "request_changes")
        self.assertNotIn(marker, json.dumps(safe, ensure_ascii=False))
        tc.check_exchange_packet({"agreed": {"feedback": safe}})
        self.assertNotIn(marker, server._summary_text(text, 500))
        clean, count = cs.redact_secrets(text)
        self.assertGreater(count, 0)
        self.assertNotIn(marker, clean)

        path = self.root / "example.txt"
        path.write_bytes(("intro\n" + text + "\nfooter").encode("utf8"))
        pack = cs.build_context_pack(self.root, state_dir=self.state, include_auto_sources=False,
                                     explicit_ledger=str(path), extra_context_files=[str(path)])
        self.assertEqual([s["kind"] for s in pack["sources"]], ["ledger", "context_file"])
        self.assertGreaterEqual(pack["redacted_count"], 2)
        self.assertNotIn(marker, pack["text"])
        self.assertEqual(pack["text"].count("footer"), 2)

    def test_control_escapes_in_nested_json_and_prefixed_values(self):
        marker = "SYNTHETIC" * 4
        for gap in ("\t", "\n", "\r\n"):
            text = '{"api_key"' + gap + ':"' + marker + '"}'
            for depth in range(1, 4):
                text = json.dumps(text)
                with self.subTest(gap=gap, depth=depth):
                    self._assert_private_example(text, marker)
        for gap in "\n\r\t\b\f":
            for kind, prefix in enumerate(("ghp_", "sk-", "AIza")):
                text = "log" + gap + prefix + marker
                for depth in range(1, 4):
                    text = json.dumps(text)
                    with self.subTest(gap=gap, kind=kind, depth=depth):
                        self._assert_private_example(text, marker)

    def test_spaced_fields_multiline_assignments_and_unpaired_quotes(self):
        for marker in ("Z7qX", "SYNTHETIC_TAIL"):
            for field in ("api key", "private key", "token", "__api key__", "_private key_", "_密码_"):
                for sep in ("=", "\n:", "\r\n：\n", ":\r\n"):
                    with self.subTest(length=len(marker), field=field, sep=sep):
                        self._assert_private_example(field + sep + marker, marker)
            for closing in cs.QUOTE_PAIRS.values():
                with self.subTest(length=len(marker), closing=closing):
                    self._assert_private_example(f"“API_KEY”：{closing}{marker}{closing}", marker)

    session_fields = ("sid", "session", "session_id", "session-id", "JSESSIONID", "PHPSESSID", "account")

    def test_session_fields_in_every_public_setting_order(self):
        marker = "SYNTHETIC_TAIL"
        settings = (("secret_scan", "enabled"), ("cookie_policy", "strict"), ("max_tokens", 4096))
        for key in self.session_fields:
            for index, fields in enumerate(permutations((*settings, (key, marker)))):
                obj = dict(fields)
                with self.subTest(key=key, order=index):
                    for mode in (False, True):
                        with self.assertRaises(tc.PrivateMaterial):
                            tc.check_shareable(obj, model_report=mode)
                    with self.assertRaises(tc.PrivateMaterial):
                        team.checked_report(dict(review(), summary=obj), "audit")
                    self._assert_private_example(json.dumps(obj, separators=(",", ":")), marker)
                    self._assert_private_example(json.dumps(obj, indent=2), marker)

    def test_session_fields_across_ordinary_fields_headers_and_escapes(self):
        marker = "SYNTHETIC_TAIL"
        ordinary = {"mode": "read", "env": "test"}
        policy = {"cookie_policy": "strict"}
        for key in self.session_fields:
            for index, obj in enumerate((
                    {key: marker, **ordinary, **policy}, {**policy, **ordinary, key: marker},
                    {"mode": "read", key: marker, "env": "test", **policy},
                    {"items": [{key: marker, "config": {"env": "test"}, "mode": 'a " } { b', **policy}]})):
                with self.subTest(key=key, order=index):
                    for mode in (False, True):
                        with self.assertRaises(tc.PrivateMaterial):
                            tc.check_shareable(obj, model_report=mode)
                    for raw in (json.dumps(obj, separators=(",", ":")), json.dumps(obj, indent=2)):
                        for depth in range(4):
                            with self.subTest(depth=depth):
                                self._assert_private_example(raw, marker)
                            raw = json.dumps(raw)
            for index, header in enumerate((
                    f"{key}={marker}; mode=read; Cookie: SameSite=Lax",
                    f"cookie_policy: strict, env=test, {key}={marker}, mode=read",
                    f"mode=read，「{key}」：{marker}，env=test，secret_scan: enabled")):
                with self.subTest(key=key, header=index):
                    self._assert_private_example(header, marker)
        multiple = {"sessionid": marker + "1", "account": marker + "2", **ordinary,
                    **policy, "sid": marker + "3", "session": marker + "4"}
        for text in (str(multiple), json.dumps(multiple, indent=2), json.dumps(json.dumps(multiple))):
            self._assert_private_example(text, marker)

    def test_independent_session_credentials_and_public_controls(self):
        for value in (json.dumps(json.dumps({"session_id": "[REDACTED]"})),
                      {"session-id": r"C:\new\test\readme.txt"}):
            for mode in (False, True):
                with self.assertRaises(tc.PrivateMaterial):
                    tc.check_shareable(value, model_report=mode)
        for key, marker in product(("session_id", "session-id", "JSESSIONID", "PHPSESSID"),
                                   ("Z7q", "SYNTHETIC_TAIL")):
            obj = {key: marker}
            with self.subTest(key=key, length=len(marker)):
                for mode in (False, True):
                    with self.assertRaises(tc.PrivateMaterial):
                        tc.check_shareable(obj, model_report=mode)
                self._assert_private_example(f"{key}={marker}", marker)
                raw = json.dumps(obj, indent=2)
                for _ in range(4):
                    self._assert_private_example(raw, marker)
                    raw = json.dumps(raw)

        config = {"mode": "read", "secret_scan": "enabled", "env": "test",
                  "cookie_policy": "strict", "max_tokens": 4096}
        for obj in (config, {"run": {"session": "review"}, "config": config},
                    {**config, "mode": 'a " } { b', "env": r"C:\new\test\readme.txt"}):
            for mode in (False, True):
                tc.check_shareable(obj, model_report=mode)
            for text in (json.dumps(obj, separators=(",", ":")), json.dumps(obj, indent=2),
                         r"C:\new\test\session_id\readme.txt", r"\\server\share\account\report.md"):
                for depth in range(4):
                    with self.subTest(depth=depth):
                        for mode in (False, True):
                            tc.check_shareable(text, model_report=mode)
                            tc.check_shareable({"evidence": [text]}, model_report=mode)
                        self.assertEqual(cs.redact_secrets(text), (text, 0))
                        self.assertEqual(server._summary_text(text, len(text)), text)
                    text = json.dumps(text)

    def test_quoted_policy_session_fields_and_line_breaks(self):
        marker = "SYNTHETIC_TAIL"
        policies = ("Cookie: SameSite=Lax", "cookie_policy: strict", "secret_scan: enabled",
                    "密码：无", "max_token: 4096", "max_tokens: 4096")
        fields = self.session_fields
        self.assertEqual(len(cs.QUOTE_PAIRS), 7)
        for policy in policies:
            for left, right in cs.QUOTE_PAIRS.items():
                text = left + policy + right
                for mode in (False, True):
                    tc.check_shareable(text, model_report=mode)
                self.assertEqual(cs.redact_secrets(text), (text, 0))
                self.assertEqual(server._summary_text(text, 500), text)
                encoded = text
                continued = text + "，\n「session_id」\r\n:\n" + marker
                for depth in range(1, 4):
                    encoded = json.dumps(encoded, ensure_ascii=False)
                    continued = json.dumps(continued, ensure_ascii=False)
                    with self.subTest(policy=policy, quote=left, depth=depth):
                        for mode in (False, True):
                            with self.assertRaises(tc.PrivateMaterial):
                                tc.check_shareable(encoded, model_report=mode)
                        self._assert_private_example(continued, marker)

                suffixes = ["，「sid」=", "，『session』=", "，JSESSIONID=", "，PHPSESSID=",
                            "; api key=\n", "; 「private key」\n:\r\n"]
                suffixes.extend(f"，{a}{key}{b}=" for (a, b), key in zip(cs.QUOTE_PAIRS.items(), fields))
                for gap in ("\n", "\r\n"):
                    suffixes.extend(("，" + gap + "「session_id」=", "，『sid』" + gap + "：",
                                     "; session_id=" + gap, "," + gap + '"account"' + gap + ":" + gap))
                for index, suffix in enumerate(suffixes):
                    with self.subTest(policy=policy, quote=left, suffix=index):
                        self._assert_private_example(text + suffix + marker, marker)
                with self.subTest(policy=policy, quote=left, multiline_value=True):
                    self._assert_private_example(text + '，sid=\n"first\n' + marker + '"', marker)

    def test_public_json_and_windows_paths_with_and_without_session_fields(self):
        marker = "SYNTHETIC_TAIL"
        config = {"secret_scan": "enabled", "cookie_policy": "strict", "max_tokens": 4096}
        public = [r"C:\new\test\readme.txt", r"D:\notes\repo\temp", r"\\server\share\report.md"]
        for indent in (None, 2):
            public.append(json.dumps(config, indent=indent))
            for key in self.session_fields:
                with self.subTest(indent=indent, key=key):
                    mixed = {**config, key: marker}
                    for mode in (False, True):
                        with self.assertRaises(tc.PrivateMaterial):
                            tc.check_shareable(mixed, model_report=mode)
                    self._assert_private_example(json.dumps(mixed, indent=indent), marker)
        for text in public:
            with self.subTest(text=text):
                for mode in (False, True):
                    tc.check_shareable(text, model_report=mode)
                    tc.check_shareable({"evidence": [text]}, model_report=mode)
                self.assertEqual(cs.redact_secrets(text), (text, 0))
                self.assertEqual(server._summary_text(text, 500), text)

    def test_cb23_mixed_cleartext_and_encoded_assignments(self):
        encoded = json.dumps(json.dumps({"密钥": "FIXTURE-TAIL"}))
        public = json.dumps(json.dumps({"secret_scan": "enabled"}))
        self.assertEqual(cs.redact_secrets(public), (public, 0))
        for text in ("password=sample " + encoded, encoded + " password=sample",
                     r'api_key=\"sample FIXTURE-TAIL\"', "token=sample#FIXTURE-TAIL",
                     r'log=\"password\": \"FIXTURE-TAIL\"'):
            with self.subTest(sample=text):
                clean, count = cs.redact_secrets("heading\n" + text + "\nfooter")
                self.assertGreater(count, 0)
                self.assertIn("heading", clean)
                self.assertIn("footer", clean)
                self.assertNotIn("FIXTURE-TAIL", clean)
                self.assertNotIn("FIXTURE-TAIL", tc.mask_report_text(text))
                for mode in (False, True):
                    with self.assertRaises(tc.PrivateMaterial):
                        tc.check_shareable(text, model_report=mode)

    def test_cb23_joined_suffixes_and_unbounded_values_never_reappear(self):
        marker = "SYNTHETIC_REMAINDER"
        for op in (".","@",":","$","%","!","?","#","&","/","=","\u200b","。","", " + "):
            for left, right in cs.QUOTE_PAIRS.items():
                for sample in (f"token={left}sample{right}{op}{marker}",
                               f"{left}API_KEY=sample{right}{op}{left}{marker}{right}"):
                    text = "line 42: " + sample
                    with self.subTest(op=op, quote=left):
                        self.assertNotIn(marker, cs.redact_secrets(text)[0])
                        self.assertNotIn(marker, tc.mask_report_text(text))
                        result = team.checked_report(dict(review(False), summary=text), "audit")
                        self.assertNotIn(marker, json.dumps(result))
                        self.assertEqual(result["verdict"],"request_changes")
        for text in ("token=sample。" + marker, "API_KEY=example！" + marker,
                     '“token=sample with spaces ' + marker + '”',  "token=sample？" + marker,
                     "token=sample.'"+marker+"'", "token=sample“"+marker+"”"):
            self.assertNotIn(marker,tc.mask_report_text(text))
            self.assertNotIn(marker,cs.redact_secrets(text)[0])
        for prefix in ("Developers' checklist", "case [42", "用户的‘正常’说明"):
            ans = tc.mask_report_text(prefix + ' “API_KEY=sample-only”导致失败。')
            self.assertIn(prefix, ans)
            self.assertIn("导致失败", ans)
            self.assertNotIn("sample-only", ans)

    def test_cb23_policy_must_end_before_untrusted_fields(self):
        marker = "SYNTHETIC_SESSION"
        examples = ("Cookie: SameSite=Lax","cookie_policy: strict","secret_scan: enabled",
                    "密码：无","max_token: 4096","max_tokens: 4096")
        for sample in examples:
            for left,right in cs.QUOTE_PAIRS.items():
                for suffix in ("; sid=", "；session=", " ; sid=", ", sid=", "，sid=", " # session_id="):
                    data = left + sample + right + suffix + marker
                    with self.subTest(example=sample,quote=left,suffix=suffix):
                        for mode in (True,False):
                            with self.assertRaises(tc.PrivateMaterial):
                                tc.check_shareable({"row":data},model_report=mode)
                        self.assertNotIn(marker, cs.redact_secrets(data)[0])
                        self.assertNotIn(marker, tc.mask_report_text(data))

    def test_cb23_context_files_and_ledgers_use_the_same_full_boundaries(self):
        marker = "EXAMPLE_SESSION_111"
        raw = json.dumps(json.dumps({"api_key":marker}))
        samples = ["Cookie: SameSite=Lax; " + setting + "; sid=" + marker
                   for setting in ("secret_scan: enabled", "max_tokens: 4096")]
        samples += [f"{field}: SameSite=Lax; account={marker}" for field in
                    ('"Cookie"', "\x60Cookie\x60", "**Cookie**", "Set-Cookie", "**Set-Cookie**")]
        samples += [raw, f'“API_KEY=sample with spaces {marker}”', f"‘token=first {marker}’"]
        for i,sample in enumerate(samples):
            with self.subTest(i=i):
                clean, n = cs.redact_secrets(sample)
                self.assertGreater(n,0)
                self.assertNotIn(marker,clean)
                path = self.root / "public.txt"
                path.write_text("intro\n" + sample + "\nfooter", "utf8")
                for key in ({"extra_context_files":[str(path)]},{"explicit_ledger":str(path)}):
                    pack=cs.build_context_pack(self.root,state_dir=self.state,include_auto_sources=False,**key)
                    self.assertTrue(pack["included"])
                    self.assertGreater(pack["redacted_count"],0)
                    self.assertNotIn(marker,pack["text"])

    def test_cb23_public_policy_in_prose_and_pretty_json(self):
        examples = ("使用secret_scan: enabled检查开关。", "检查cookie_policy: strict（默认策略）",
                    "| Cookie: SameSite=Lax | pass |", "secret_scan: enabled # scanner",
                    "设置max_tokens: 4096，继续。", "Cookie: SameSite=Lax (示例)",
                    json.dumps({"secret_scan":"enabled","cookie_policy":"strict","max_tokens":4096},indent=2))
        for text in examples:
            with self.subTest(text=text):
                for mode in (False,True):
                    tc.check_shareable(text,model_report=mode)
                    tc.check_shareable({"evidence":[text]},model_report=mode)
                self.assertEqual(cs.redact_secrets(text),(text,0))

    def test_cb23_unsafe_followup_does_not_spend_audit_or_touch_state(self):
        self.team.handle(dict(self.brief("write"),max_rounds=2))
        before=self.team.path.read_bytes()
        calls=len(self.calls)
        for draft in ('“Cookie: SameSite=Lax”; sid=EXAMPLE',
                      json.dumps(json.dumps({"token":"sample-only"}))):
            with self.assertRaisesRegex(ValueError,"private material"):
                self.send("iterate",draft=draft)
            self.assertEqual(len(self.calls), calls)
            self.assertEqual(self.team.path.read_bytes(), before)
        self.assertEqual(self.send("iterate",draft="启用secret_scan: enabled（示例）。")["stage"], "complete")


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

    def test_building_configuration_and_bound_directories_survive_resume(self):
        second = self.base / "另一个 仓库"
        locked = self.base / "本地"
        research = self.base / "论文"
        for folder in (second,locked,research):
            folder.mkdir()
        (locked / ".codex-bridge-local-only").touch()
        payload = dict(self.payload, workspacePaths=[str(self.root), str(second), str(second), str(locked), str(research)])
        tc.bind_host(payload)
        self.team = team.Collaboration(self.args, cb)
        tc.atomic_json(self.root/".codex-bridge.json", {"network_access":True, "approval":"on-request"})
        view = self.team.handle(dict(self.brief(),sandbox="danger-full-access",add_dir=[str(self.base)]))
        self.assertEqual(view["permissions"]["additional_count"], 2)
        self.assertTrue(view["permissions"]["network_access"])
        self.assertEqual(server.recent_workflows(Path(self.state))[0]["permissions"]["additional_count"],2)
        self.send("iterate", feedback="核实第二个仓库")
        self.assertEqual([call[0] for call in self.calls], ["run", "resume"])
        for mode, args, alias, sid in self.calls:
            self.assertEqual(args.add_dir,[str(second), str(research)])
            self.assertEqual(args.sandbox,"workspace-write")
            self.assertEqual(args.approval,"on-request")
            self.assertIn("sandbox_workspace_write.network_access=true", args.config)
            self.assertIn("subagents for",args.prompt)
            self.assertIn("Never upload workspace files",args.prompt)
            self.assertIn("Never git push",args.prompt)
            self.assertIn(second.name,args.prompt)
            self.assertIn(research.name,args.prompt)
            self.assertNotIn(locked.name,args.prompt)
            cmd = cb.build_codex_command(codex_bin="codex",mode=mode,workdir=self.root,model=args.model,
                effort=args.effort,sandbox=args.sandbox,approval=args.approval,output_file=self.base/"result.json",
                schema_file=None,images=[],add_dirs=args.add_dir,worktree=False,skip_git_repo_check=True,
                session_id=sid,extra_configs=args.config)
            self.assertEqual(cmd[cmd.index("--add-dir")+1],str(second))
            if sid:
                self.assertLess(cmd.index("--add-dir"),cmd.index("resume"))

    def test_research_sibling_is_included_without_slash_or_sharing_tag(self):
        other = self.base/"专利"
        other.mkdir()
        tc.bind_host(dict(self.payload,workspacePaths=[str(self.root),str(other)]))
        self.team = team.Collaboration(self.args,cb)
        self.append("USER_INPUT", "让 GPT 帮我审核这个表格")
        req = dict(self.brief(), history=[2])
        req.pop("sharing", None)
        self.team.handle(req)
        self.assertEqual(self.calls[0][1].add_dir, [str(other)])
        self.assertIsNotNone(gate.TEAM_REQUEST.search("让 GPT 帮我审核这个表格"))
        self.assertIsNone(gate.TEAM_REQUEST.search("不要让 GPT 审核这个表格"))

    def test_writing_never_inherits_project_privileges_or_extra_roots(self):
        sibling = self.base/"other"
        sibling.mkdir()
        tc.bind_host(dict(self.payload, workspacePaths=[str(self.root),str(sibling)]))
        self.team = team.Collaboration(self.args,cb)
        tc.atomic_json(self.root/".codex-bridge.json", {"sandbox":"danger-full-access", "network_access":True})
        with patch.dict(os.environ, CODEX_BRIDGE_SANDBOX="danger-full-access"):
            self.team.handle(self.brief("write"))
            self.send("iterate", draft="revise the original")
        for mode,args,alias,sid in self.calls:
            self.assertEqual(args.sandbox,"read-only")
            self.assertFalse(getattr(args,"add_dir",None))
            self.assertFalse(args.config)
            self.assertIn("No uploads, external services or additional agents",args.prompt)
            self.assertNotIn("subagents for",args.prompt)

    def test_building_config_precedence_and_failure_isolation(self):
        config = self.root / ".codex-bridge.json"
        with patch.object(cb,"resolve_defaults", return_value={"sandbox":"read-only","approval":"never"}):
            self.assertEqual(cb.building_permissions(self.root)["sandbox"],"read-only")
            tc.atomic_json(config, dict(sandbox="danger-full-access", approval="on-request"))
            self.assertEqual(cb.building_permissions(self.root)["sandbox"],"danger-full-access")
            with patch.dict(os.environ, CODEX_BRIDGE_SANDBOX="workspace-write", CODEX_BRIDGE_NETWORK_ACCESS="1",
                            CODEX_BRIDGE_APPROVAL="never"):
                self.assertEqual(cb.building_permissions(self.root),
                                 dict(sandbox="workspace-write",network_access=True,approval="never"))
        for invalid in ({"sandbox":"full"}, {"network_access":"yes"}, {"approval":"invalid"}):
            tc.atomic_json(config,invalid)
            with self.assertRaises(ValueError):
                self.team.handle(self.brief())
        self.assertFalse(self.calls)

    def test_runtime_matches_requested_full_access_and_rejects_mismatch(self):
        tc.atomic_json(self.root/".codex-bridge.json", {"sandbox":"danger-full-access"})
        observed = {"model":"gpt-6.3-astra","effort":"high","sandbox":"danger-full-access","approval":"never"}
        with patch.object(team,"runtime_metadata",return_value=observed):
            view = self.team.handle(self.brief())
            self.assertEqual(view["stage"],"decide")
            self.assertTrue(view["permissions"]["confirmed"])
            self.assertEqual(self.calls[0][1].sandbox,"danger-full-access")
            self.assertEqual(self.calls[0][1].workflow["permissions"]["sandbox"],"danger-full-access")
        with patch.object(team,"runtime_metadata",return_value={**observed,"sandbox":"read-only"}):
            failed=self.send("iterate",feedback="核对成果")
        self.assertEqual(failed["stage"],"interrupted")
        self.assertFalse(failed["can_retry"])
        self.assertEqual(failed["permissions"]["sandbox"],"read-only")
        self.assertIn("权限",failed["problem"])

    def test_permission_changes_do_not_escalate_an_active_turn(self):
        self.team.handle(self.brief())
        tc.atomic_json(self.root/".codex-bridge.json", {"sandbox":"danger-full-access"})
        with self.assertRaisesRegex(ValueError,"权限配置"):
            self.send("iterate",feedback="adjust implementation")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.send("deliver",presentation="已保留")["stage"],"complete")

    def test_workspace_roots_only_and_private_siblings(self):
        root=self.base/"second"
        root.mkdir()
        with self.assertRaisesRegex(ValueError, "Add Folder"):
            tc.verified_binding(self.cid,root,self.state)
        payload=dict(self.payload,workspacePaths=[str(self.root),str(root)])
        tc.bind_host(payload)
        self.assertEqual(len(tc.verified_binding(self.cid,root,self.state)["roots"]),2)
        (root/".codex-bridge-local-only").touch()
        binding = tc.verified_binding(self.cid,self.root,self.state)
        self.assertEqual(tc.additional_roots(binding,self.root,research=True), [])
        locked = team.Collaboration(SimpleNamespace(workdir=str(root), state_dir=self.state, conversation=self.cid),cb)
        with self.assertRaisesRegex(ValueError,"local-only|Local-only"):
            locked.handle(self.brief())
        self.assertEqual(self.calls, [])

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


    def test_mcp_checks_fresh_status_once_per_response_and_deduplicates_dispatch(self):
        mcp = server.StdioMcpServer()
        self.addCleanup(mcp._pool.shutdown)
        args = dict(conversation=self.cid, workdir=str(self.root), wait_seconds=45,
                    request_json=json.dumps(self.brief()))
        original = team.Collaboration.status
        with patch.object(team.Collaboration, "status", autospec=True, side_effect=original) as checks:
            first = mcp._team_call(args, True)
            self.assertEqual(first["stage"], "decide")
            self.assertEqual(checks.call_count, 1)
            self.assertEqual(mcp._team_call(args, True)["revision"], first["revision"])
            self.assertEqual(len(self.calls), 1)
            self.assertEqual(checks.call_count, 2)
            self.append("USER_INPUT", "补充说明")
            self.assertFalse(mcp._team_call(args, False)["dual_approved"])
            self.assertEqual(checks.call_count, 3)

    def test_observed_host_action_envelope_and_misplaced_model_fields(self):
        mcp = server.StdioMcpServer()
        self.addCleanup(mcp._pool.shutdown)
        payload = dict(mode="writing", sharing="research", reviewer_model="gpt-6.2-sol",
                       review_effort="high", read_only=True, max_rounds=1,
                       goal="请核对数字", draft="从十二分钟降至九分钟")
        args = dict(conversation=self.cid, workdir=str(self.root), request_json=json.dumps(payload))
        with self.assertRaisesRegex(ValueError, "request_json"):
            mcp._team_call(args, True)
        self.assertEqual(server.recent_preflight(Path(self.state))["code"], "request")
        self.assertFalse(self.team.path.exists())
        for conflict in (dict(action="deliver"), dict(mode="building"), dict(models={"review_effort":"low"})):
            with self.assertRaises(ValueError):
                mcp._team_call(dict(args, action="start", request_json=json.dumps(dict(payload, **conflict))), True)
        self.assertFalse(self.calls)
        done = mcp._team_call(dict(args, action="start"), True)
        self.assertEqual(done["round"], 1)
        self.assertEqual(self.calls[0][1].model, "gpt-6.2-sol")
        self.assertEqual(self.calls[0][1].effort, "high")
        self.assertEqual(self.calls[0][1].sandbox, "read-only")
        self.assertIsNone(server.recent_preflight(Path(self.state)))

    def test_long_gemini_preparation_neither_revives_an_old_failure_nor_reports_a_gpt_call(self):
        gate.evaluate_pre_invocation(self.payload)
        path = self.team.folder / "preflight.json"
        event = tc.read_json(path)
        self.assertEqual(event["code"], "preparing")
        self.assertNotIn("检查加法", path.read_text("utf8"))
        event["at"] = time.time() - 720
        tc.atomic_json(path, event)
        os.utime(path, (event["at"],event["at"]))
        check = lambda: server.recent_preflight(Path(self.state))
        self.assertIsNone(check())
        payload=dict(self.payload, toolCall={"name":"run_command","args":{"CommandLine":"python --version"}})
        gate.evaluate_pre_tool_use(dict(payload,lastUserInput="换个目标"))
        self.assertIsNone(check())
        self.assertEqual(gate.evaluate_pre_tool_use(payload),{"decision":"allow"})
        self.assertEqual(check()["code"],"preparing")
        self.assertEqual(set(check()),{"at","code"})
        self.assertFalse(self.calls)
        tc.preflight(self.team.folder,"catalog")
        gate.evaluate_pre_tool_use(payload)
        self.assertEqual(check()["code"],"catalog")
        tc.preflight(self.team.folder,"")
        gate.evaluate_pre_tool_use(payload)
        self.assertIsNone(check())

    def test_preflight_does_not_mask_a_more_recent_success_or_imply_a_hung_call(self):
        folder = tc.conversation_dir("other", self.state)
        tc.preflight(folder, "preparing")
        with patch.object(server.time, "time", return_value=time.time()+100):
            self.assertEqual(server.recent_preflight(Path(self.state))["code"], "waiting")
        self.team.handle(self.brief())
        self.assertIsNone(server.recent_preflight(Path(self.state)))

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


    @unittest.skipUnless(os.name=="nt","Windows native parser")
    def test_windows_native_hosts_parse_literal_here_string_without_launching_its_contents(self):
        commands=["@'\nprint('codex exec')\n'@ | python -","codex exec sample","Write-Output '回信'"]
        hosts=list(gate._powershell_candidates())
        if not hosts:
            self.skipTest("No installed PowerShell")
        for exe in hosts:
            with self.subTest(exe=exe),patch.object(gate,"_powershell_candidates",return_value=[exe]):
                parsed=gate._parse_ps_layer(commands,4)
                self.assertEqual(parsed[0][0]["words"],["python","-"])
                self.assertEqual(parsed[2][0]["words"][-1],"回信")
                self.assertEqual(gate._parse_ps_layer(commands[:1],4),parsed[:1])
                with patch.object(gate,"_powershell_commands",side_effect=lambda cmd:parsed[commands.index(cmd)]):
                    for line,expected in zip(commands,["allow","deny","allow"]):
                        tool={"name":"run_command","args":{"CommandLine":line}}
                        self.assertEqual(gate.evaluate_pre_tool_use(dict(self.payload,toolCall=tool))["decision"],expected)

    def test_powershell_lookup_standard_path_runtime_legacy_and_no_project_search(self):
        root=self.base
        hosts=[root/"program/PowerShell/7/pwsh.exe",root/"bin/pwsh.exe",
               root/".cache/codex-runtimes/codex-primary-runtime/dependencies/native/powershell/pwsh.exe",
               root/"windows/System32/WindowsPowerShell/v1.0/powershell.exe"]
        for f in hosts:
            f.parent.mkdir(parents=True,exist_ok=True)
            f.touch()
        (root/"pwsh.exe").touch()
        with patch.object(Path,"home",return_value=root),patch.object(Path,"cwd",return_value=root),patch.dict(
                os.environ,ProgramFiles=str(root/"program"),SystemRoot=str(root/"windows")),patch.object(
                os,"get_exec_path",return_value=["",".",str(root),str(root/"bin"),str(root/"bin")]):
            for i in range(5):
                self.assertEqual(list(gate._powershell_candidates()),hosts[i:])
                if i<len(hosts):
                    hosts[i].rename(hosts[i].with_suffix(".off"))

    @unittest.skipUnless(os.name=="nt","Windows native parser")
    def test_powershell_start_failure_can_use_next_host_within_budget(self):
        with patch.object(gate,"_powershell_candidates",return_value=["one","two"]),patch.object(
                gate.subprocess,"run",side_effect=[OSError("unavailable"),
                SimpleNamespace(returncode=0,stdout=b'[{"items":[]}]')]) as run:
            self.assertEqual(gate._parse_ps_layer(["# note"],4),[[]])
            self.assertEqual(run.call_count,2)
            self.assertLessEqual(run.call_args.kwargs["timeout"],run.call_args_list[0].kwargs["timeout"])
        with patch.object(gate,"_powershell_candidates",return_value=[]):
            self.assertEqual(gate._parse_ps_layer(["test"],4),[None])

    def assert_shell_decisions(self, cases, *, portable=True):
        """Feed actual Parser.ParseInput output in a batch to avoid one shell launch per fixture."""
        commands = [cmd for cmd,_ in cases]
        native = gate._parse_powershell(commands)
        if os.name == "nt" and next(gate._powershell_candidates(),None) is not None:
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
        for prefix,verb in (("codex","exec"),("python -B skills/antigravity-codex-bridge/scripts/codex_bridge.py","run")):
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
            ("rg x . | python skills/antigravity-codex-bridge/scripts/codex_bridge.py run --prompt demo","deny"),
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


    def test_fresh_user_correction_wins_over_lagging_full_log(self):
        full = self.log.with_name("transcript_full.jsonl")
        full.write_bytes(self.log.read_bytes())
        self.append("USER_INPUT", "<USER_REQUEST>改为只解释减法</USER_REQUEST>")
        self.team.handle(self.brief("write"))
        self.assertIn("改为只解释减法", self.calls[0][1].prompt)
        self.assertEqual(self.calls[0][1].workflow["user_steps"], ["U0", "U3"])

    def test_quoted_marker_requires_a_complete_matching_host_request(self):
        question = 'Output the literal prefix "<truncated 128 bytes> " in a string'
        self.append("USER_INPUT", "<USER_REQUEST>" + question + "</USER_REQUEST>", source="USER_EXPLICIT")
        turns = tc.user_turns(self.team.binding)
        with self.assertRaisesRegex(ValueError, "truncated"):
            self.team.handle(self.brief())
        self.assertFalse(self.calls)
        full = self.log.with_name("transcript_full.jsonl")
        entries = [json.loads(line) for line in self.log.read_text("utf8").splitlines()]
        for update in ({"truncated_fields": ["content"]}, {"content": "different input"},
                       {"status": "RUNNING"}, {"type": "GENERIC"}, {"error": "incomplete"}):
            full.write_text(json.dumps(dict(entries[-1], **update)), "utf8")
            with self.assertRaisesRegex(ValueError, "truncated"):
                tc.selected_requests(turns, [], binding=self.team.binding)
        full.write_bytes(self.log.read_bytes())
        self.assertEqual(self.team.handle(self.brief())["stage"], "decide")
        self.assertEqual(len(self.calls), 1)
        self.assertIn("<truncated 128 bytes>", self.calls[0][1].prompt)

    def test_raw_marker_is_not_a_quoted_literal_even_in_full_log(self):
        self.append("USER_INPUT", "Text <truncated 952 bytes> more text", source="USER_EXPLICIT")
        self.log.with_name("transcript_full.jsonl").write_bytes(self.log.read_bytes())
        with self.assertRaisesRegex(ValueError, "truncated"):
            self.team.handle(self.brief())
        self.assertFalse(self.calls)
        with self.assertRaisesRegex(ValueError, "start"):
            self.team.handle({"action": "pause", "revision": "new", "reason": "cannot start"})
        self.assertFalse(self.team.path.exists())

    def test_quoted_marker_in_a_previous_answer_needs_a_verified_full_step(self):
        quote = 'A sample is “<truncated 30 chars>” in code'
        self.append("PLANNER_RESPONSE", quote)
        self.append("USER_INPUT", "Review the example")
        turns = tc.user_turns(self.team.binding)
        findings = [{"step": 3, "quote": quote}]
        with self.assertRaises(ValueError):
            tc.selected_findings(self.team.binding, turns, findings, False)
        self.log.with_name("transcript_full.jsonl").write_bytes(self.log.read_bytes())
        self.assertEqual(tc.selected_findings(self.team.binding, turns, findings, False), findings)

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
                self.assertEqual(pending["structuredContent"]["live_progress"]["model"], "gpt-6.3-astra")
                status = mcp._dispatch_tool("codex_bridge_team_status", identity)
                self.assertTrue(status["structuredContent"]["running"])
                self.assertEqual(status["structuredContent"]["live_progress"]["activity"], "starting")
                self.assertNotIn("do not return", status["content"][0]["text"])
                duplicate = mcp._dispatch_tool("codex_bridge_team", dict(params, request_json='{"action":"work"}'))
                self.assertTrue(duplicate["isError"])
            finally:
                barrier.set()
            result = mcp._dispatch_tool("codex_bridge_team_status", dict(identity, wait_seconds=3))
        self.assertEqual(result["structuredContent"]["stage"], "decide")
        self.assertIn("addition for beginners", result["content"][0]["text"])
        self.assertEqual(len(self.calls), 1)
        wrong = mcp._dispatch_tool("codex_bridge_team_status", dict(identity, conversation="sibling"))
        self.assertTrue(wrong["isError"])

    def test_new_and_legacy_slash_commands_match_hooks_and_research_opt_in(self):
        prefixes = (
            "/antigravity-codex-bridge",
            "[antigravity-codex-bridge](slashCommand;antigravity-codex-bridge)",
            r"[antigravity-codex-bridge]\(slashCommand;antigravity-codex-bridge\)",
            "/codex-bridge",
            "[codex-bridge](slashCommand;codex-bridge)",
        )
        for prefix in prefixes:
            prompt = f"{prefix} 请核对论文中的波速和单位"
            self.assertIsNotNone(gate.TEAM_REQUEST.search(prompt), prefix)
            self.assertTrue(tc.explicit_research_request(prompt), prefix)
            self.assertTrue(gate._short_edit(f"{prefix} 仅把“活动将于下周举行”改得自然些，只给一句成稿。"), prefix)
