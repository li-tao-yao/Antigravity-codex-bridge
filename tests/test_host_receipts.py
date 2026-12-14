"""Synthetic desktop transcripts. Never open the host's log or dispatch a model."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/antigravity-codex-bridge/scripts"))
import team_context as tc


class HostReceiptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.wd = self.root / "sub"
        self.wd.mkdir()
        self.log = self.root / "transcript.jsonl"
        self.binding = dict(roots=[str(self.root)], conversation="host", transcript=str(self.log),
                            artifact_dir=str(self.root))
        self.task = dict(inspect_after=-1, outputs=[], check="pytest")

    def run_cmd(self, command="pytest", **args):
        return dict(name="run_command", args=dict(CommandLine=command, **args))

    def inspect(self, *steps, wd=None):
        self.log.write_text("\n".join(json.dumps(dict(step_index=i, **s)) for i, s in enumerate(steps)), "utf8")
        return tc.inspect_receipts(self.binding, wd or self.root, self.task)

    def plan(self, *calls, **props):
        return dict(type="PLANNER_RESPONSE", tool_calls=list(calls), **props)

    def result(self, content="Command exited with code 0.", status="DONE", **props):
        return dict(type="GENERIC", content=content, status=status, **props)

    def test_rejected_check_cannot_borrow_another_calls_success(self):
        plan = self.plan(dict(self.run_cmd(), id="test"), dict(self.run_cmd("other"), id="other"))
        receipt = self.inspect(plan, self.result(call_id="other"), self.result(call_id="test", status="ERROR"))
        self.assertIsNone(receipt["check_step"])
        self.assertIsNone(self.inspect(plan, self.result(call_id="foreign"))["check_step"])

    def test_named_and_anonymous_calls_can_finish_out_of_order_after_checkpoint(self):
        (self.root / "out").touch()
        self.task["outputs"] = ["out"]
        read = dict(name="read_file", args={"Path": "out"})
        receipt = self.inspect(self.plan(read, dict(self.run_cmd(), call_id="cmd")),
                               dict(type="CHECKPOINT"), self.result(call_id="cmd"), self.result("read"))
        self.assertEqual(receipt["reads"], {"out": 3})
        self.assertEqual(receipt["check_step"], 2)

    def test_anonymous_receipt_cannot_occupy_a_named_slot(self):
        plan = self.plan(dict(self.run_cmd(), id="cmd"), self.run_cmd("other"))
        receipt = self.inspect(plan, self.result(), self.result(call_id="cmd", error="denied"))
        self.assertIsNone(receipt["check_step"])
        result = self.inspect(self.plan(dict(self.run_cmd(), id="cmd"), self.run_cmd("other")),
                              self.result(), self.result(call_id="foreign"))
        self.assertIsNone(result["check_step"])

    def test_different_relative_origin_and_secondary_root(self):
        for cwd, expected in ((".", False), ("sub", True), (str(self.wd), True)):
            with self.subTest(cwd=cwd):
                result = self.inspect(self.plan(self.run_cmd(Cwd=cwd)), self.result(), wd=self.wd)
                self.assertEqual(result["check_step"] is not None, expected)
        self.binding["roots"].insert(0, str(self.root / "other"))
        receipt = self.inspect(self.plan(self.run_cmd(f'cd "{self.wd}" && pytest')), self.result(), wd=self.wd)
        self.assertEqual(receipt["check_step"], 1)

    def test_nested_relative_read_is_host_relative(self):
        (self.wd / "out").touch()
        self.task["outputs"] = ["out"]
        for path, expected in (("out", False), ("sub/out", True), (str(self.wd / "out"), True)):
            with self.subTest(path=path):
                receipt = self.inspect(self.plan(dict(name="read_file", args={"Path": path})), self.result("read"),
                                       wd=self.wd)
                self.assertEqual(bool(receipt["reads"]), expected)

    def test_only_real_success_in_the_correct_async_envelope_counts(self):
        plan = self.plan(self.run_cmd())
        start = self.result("Tool is running as a background task with task id: host/task-1", "RUNNING")
        marker = 'Task id "host/task-1" finished with result:\nCommand exited with code 0.'
        for running, text, error in ((start, marker, "failure"), (start, "Command output:\n" + marker, None),
                                     (dict(start, content=start["content"] + "0"), marker, None)):
            with self.subTest(text=text, error=error):
                done = dict(type="SYSTEM_MESSAGE", content=text, status="DONE", error=error)
                self.assertIsNone(self.inspect(plan, running, done)["check_step"])
        conflict = self.result("Command exited with code 1.\nCommand exited with code 0.")
        self.assertIsNone(self.inspect(plan, conflict)["check_step"])

    def test_different_files_have_separate_read_timestamps(self):
        self.task["outputs"] = ["one", "two"]
        for i, name in enumerate(self.task["outputs"]):
            path = self.root / name
            path.touch()
            os.utime(path, (1700000000 + i * 60,) * 2)
        calls = [dict(name="read_file", args={"Path": p}) for p in self.task["outputs"]]
        receipt = self.inspect(self.plan(*calls, self.run_cmd(), created_at="2023-11-14T22:13:21Z"),
                               self.result("read"), self.result("read"), self.result())
        self.assertEqual(receipt["reads"], {"one": 1})
        self.assertIsNone(receipt["check_step"])

    def test_changed_audited_bytes_invalidate_same_second_receipts(self):
        path = self.root / "out"
        path.write_text("old", "utf8")
        self.task["outputs"] = ["out"]
        stamp = 1700000000.75
        os.utime(path, (stamp, stamp))
        plan = self.plan(dict(name="read_file", args={"Path": "out"}), self.run_cmd(),
                         created_at="2023-11-14T22:13:20Z")
        rows = [plan, self.result("read"), self.result()]
        self.task["receipts"] = self.inspect(*rows)
        self.task["snapshot"] = tc.file_digests(self.root, ["out"])
        path.write_text("new", "utf8")
        os.utime(path, (stamp, stamp))
        result = self.inspect(*rows)
        self.assertFalse(result["reads"])
        self.assertIsNone(result["check_step"])
        self.assertEqual(self.inspect(*rows, *rows)["check_step"], 5)

    def test_noop_and_masked_exit_are_not_checks(self):
        for command in ("cd sub; echo passed", "cd sub; Write-Host OK", "pytest; exit 0",
                        "pytest || true", 'python -c "print(123)"', 'python -c "assert True"',
                        'python -c "pass"', 'python -c "import sys; sys.exit(0)"', "python --version"):
            with self.subTest(command=command):
                self.task["check"] = command
                self.assertIsNone(self.inspect(self.plan(self.run_cmd(command)), self.result())["check_step"])
        for command in ('python -c "from app import add; assert add(1, 2) == 3"', "npm test",
                        "python -B -m unittest", "pytest -q", "pytest -v", "pytest -c pytest.ini", "git diff --check"):
            self.task["check"] = command
            self.assertEqual(self.inspect(self.plan(self.run_cmd(command)), self.result())["check_step"], 1)

    def test_report_credentials_do_not_appear_in_history_or_ledger_previews(self):
        for value in ("**Password**: xyz", "apiKey=abc", "token=abc", "accessToken: foo",
                      "密钥：示例", "Bearer X1x2x3X4X", {"clientSecret": "abc"}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                tc.check_exchange_packet({"independent_proposal": {"checked_items": [value]}})
        for word in ("Cookie policy", "password hashing", "Bearer token rotation", "Bearer tokens（RFC 6750）",
                     "risk-based-authentication", "Bearer token-based authentication", "confidential",
                     "Bearer authentication", "Bearer authorization scheme"):
            tc.check_shareable(word, model_report=True)
        (self.root / "memory_ledger.md").write_text("## Test\n**Password**: xyz", "utf8")
        self.assertFalse(tc.available_notes(self.binding, self.root))
        self.assertFalse(tc.context_candidates({1: "apiKey=abc", 2: "go"}, {})["earlier_user_steps"])

    def test_deictic_request_needs_actual_prior_instructions(self):
        turns = {1: "检查加法", 2: "更正，改为检查乘法", 5: "/codex-bridge 修复这些问题"}
        for history in ([], [1], [5]):
            with self.subTest(history=history), self.assertRaises(ValueError):
                tc.selected_requests(turns, history, has_source=True)
        self.assertEqual(list(tc.selected_requests(turns, [1, 2])), ["U1", "U2", "U5"])

    def test_broken_or_empty_new_request_cannot_replay_the_previous_instruction(self):
        for broken in ("<USER_REQUEST>new", "<USER_REQUEST></USER_REQUEST>"):
            rows = [json.dumps(dict(type="USER_INPUT", step_index=i, content=t))
                    for i, t in enumerate(("prior", broken, "new"))]
            self.log.write_text("\n".join(rows[:2]), "utf8")
            with self.assertRaises(ValueError):
                tc.user_turns(self.binding)
            self.log.write_text("\n".join(rows), "utf8")
            self.assertEqual(tc.user_turns(self.binding), {0: "prior", 2: "new"})
    def test_source_markers_require_actual_content_and_correct_position(self):
        path = self.root/"out"
        self.task["outputs"] = ["out"]
        read = self.plan(dict(name="read_file", args=dict(Path="out")))
        for text in ('short = entry(0, left + "\\n<truncated 128 bytes>\\n" + right)',
                     'print("[output truncated]")', "<truncated 10 chars>"):
            path.write_text("first\n"+text+"\nlast\n","utf8")
            good = "Showing lines 1-3 of 3\n1: first\n2: " + text + "\n3: last"
            self.assertEqual(self.inspect(read,self.result(good))["reads"],{"out":1})
            for bad in (good + "\n[output truncated]",good.replace("2: ", "1: "),
                        good.replace("2: ","2: extra"),good.replace("3: last","<truncated 4 bytes>"),
                        good.replace("1-3 of 3","2-3 of 3"), good.replace("3: last","")):
                self.assertFalse(self.inspect(read,self.result(bad))["reads"],bad)
            head="Showing lines 1-2 of 3\n1: first\n2: "+text
            tail="Showing lines 3-3 of 3\n3: last"
            self.assertFalse(self.inspect(read,self.result(head))["reads"])
            self.assertTrue(self.inspect(read,self.result(head),read,self.result(tail))["reads"])
        self.assertFalse(self.inspect(read,self.result("Output <truncated 10 chars>"))["reads"])

    def test_partial_read_requires_all_ranges_and_no_truncation(self):
        (self.root/"out").write_text("one\ntwo\nthree\n","utf8")
        self.task["outputs"]=["out"]
        a=self.plan(dict(name="read_file",args=dict(Path="out",StartLine=1,EndLine=1)))
        b=self.plan(dict(name="read_file",args=dict(Path="out",StartLine=2,EndLine=3)))
        head=self.result("Showing lines 1-1 of 3\n1: one")
        tail=self.result("Showing lines 2-3 of 3\n2: two\n3: three")
        self.assertFalse(self.inspect(a,head)["reads"])
        self.assertFalse(self.inspect(a,self.result("truncated"))["reads"])
        self.assertFalse(self.inspect(a,head,a,head)["reads"])
        self.assertTrue(self.inspect(a,head,b,tail)["reads"])
        self.assertTrue(self.inspect(b,tail,a,head)["reads"])
        self.assertFalse(self.inspect(a,head,b,self.result("Showing lines 2-3 of 3\n<truncated 120 bytes>"))["reads"])

    def test_empty_test_process_never_authorizes_submission(self):
        for output in ("Ran 0 tests in 0.000s\nOK", "no tests ran in 0.01s", "ℹ tests 0","Ran 2 tests in 1s\nFAILED (errors=1)"):
            done=self.result("Command exited with code 0.\nCommand output:\n"+output)
            self.assertIsNone(self.inspect(self.plan(self.run_cmd()), done)["check_step"], output)
    def test_missing_delimiter_and_inline_truncation_are_not_receipts(self):
        output="Command exited with code 0.\nRan 0 tests in 0.000s\nOK"
        self.assertIsNone(self.inspect(self.plan(self.run_cmd()),self.result(output))["check_step"])
        (self.root/"out").write_text("one\ntwo\nthree\n","utf8")
        self.task["outputs"]=["out"]
        read=self.plan(dict(name="read_file",args=dict(Path="out")))
        head=self.result("Showing lines 1-1 of 3\n1: one")
        tail=self.result("Showing lines 2-3 of 3\n2: tw<truncated 50 bytes>o\n3: three")
        self.assertFalse(self.inspect(read,head,read,tail)["reads"])
    def test_host_byte_limit_requires_contiguous_bytes_for_every_line_range(self):
        self.task["outputs"]=["out"]
        (self.root/"out").write_text("a"*48000 + "\n"+"b"*400+"\nlast\n", encoding="utf-8")
        def read(offset=0):
            return self.plan(dict(name="read_file",args=dict(Path="out", StartLine=1, EndLine=2, ByteOffset=offset)))
        def chunk(start,end,limit=48402):
            suffix=", truncated at the 46080-byte limit. To read the rest, retry." if end<limit else "."
            return self.result(f"Partial read (lines 1-2 of 3). Showing bytes {start}-{end} of {limit} in this line range"+suffix+"\ntext")
        whole=self.plan(dict(name="read_file",args=dict(Path="out")))
        last=self.result("Showing lines 3-3 of 3\n3: last")
        self.assertFalse(self.inspect(whole,chunk(0,46080))["reads"])
        self.assertFalse(self.inspect(whole,self.result("Partial read ... truncated at the 46080-byte limit"))["reads"])
        self.assertFalse(self.inspect(whole,chunk(0,46080),read(46081),chunk(46081,48402),whole,last)["reads"])
        self.assertFalse(self.inspect(whole,chunk(0,46080),read(46080),chunk(46080,48400,48400),whole,last)["reads"])
        self.assertFalse(self.inspect(whole,chunk(0,46080),read(46080),chunk(46080,48402))["reads"])
        self.assertEqual(self.inspect(whole,chunk(0,46080),read(46080),chunk(46080,48402),
                                      whole,last)["reads"],{"out":5})
