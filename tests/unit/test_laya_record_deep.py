# -*- coding: utf-8 -*-
"""Laya 影子采样器：样本读写、解析边界、人工抽查闸门与 run 编排。"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests import support  # noqa: F401
import laya_record as rec

GOOD_B = json.dumps({"category": "code", "confidence": 0.69,
                     "_laya": {"model_key": "multilingual", "latency_ms": 788.6}},
                    ensure_ascii=False)


def ns(**kw):
    defaults = dict(file=None, judge=None, a=None, state=None, state_file=None,
                    base=None, ensure=False, timeout=180.0, id=None,
                    keep_state=False, b_out=None, b=None, b_file=None,
                    provenance=None, out=None, comparable_only=False,
                    verdict="user_spot_checked", note=None, ids=None)
    defaults.update(kw)
    return SimpleNamespace(**defaults)


class FakeEnsure:
    EXIT_UNAVAILABLE = 3
    EXIT_MISCONFIG = 4

    def __init__(self, ready=True, preconditions=(), wait_ok=True):
        self.ready = ready
        self._pre = list(preconditions)
        self.wait_ok = wait_ok
        self.lc = SimpleNamespace(DEFAULT_BASE="http://127.0.0.1:9")
        self.killed = []
        self.launched = 0

    def probe(self, base):
        return None, self.ready, "ready" if self.ready else "down"

    def preconditions(self):
        return self._pre

    def log_offset(self):
        return 0

    def launch(self, detach=False):
        self.launched += 1
        return object()

    def wait_ready(self, base, timeout):
        return (True, "up", 1.2) if self.wait_ok else (False, "timeout", 0.1)

    def _kill(self, proc):
        self.killed.append(proc)

    def _server_log_tail(self, from_offset=None):
        return "tail"


class TestLayaRecordDeep(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.file = self.dir / "samples.json"

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = rec.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_selftest_in_process(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rec.selftest()
        self.assertEqual(rc, 0)
        self.assertIn("laya_record selftest", out.getvalue())

    def test_load_save_shapes_and_atomic_file(self):
        self.assertEqual(rec.load_samples(str(self.file))["records"], [])
        self.file.write_text(json.dumps([{"id": 1}]), encoding="utf-8")
        self.assertEqual(rec.load_samples(str(self.file))["records"], [{"id": 1}])
        self.file.write_text(json.dumps({"bad": 1}), encoding="utf-8")
        with self.assertRaises(rec.RecordError):
            rec.load_samples(str(self.file))
        self.file.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            rec.load_samples(str(self.file))
        target = self.dir / "sub" / "out.json"
        rec.save_samples(str(target), rec._empty())
        self.assertTrue(target.is_file())
        self.assertEqual(list(target.parent.glob(".laya_rec_*")), [])

    def test_parse_b_variants(self):
        self.assertEqual(rec.parse_b("self-judge", None)[1], "absent")
        self.assertEqual(rec.parse_b("self-judge", json.dumps({"degraded": True, "reason": "x"}))[0], None)
        nested = json.dumps({"laya": {"category": "code"},
                             "_laya": {"model_key": "english", "latency_ms": 5}})
        self.assertEqual(rec.parse_b("self-judge", nested), ("code", "ok", "english", 5, ""))
        missing = json.dumps({"_laya": {"model_key": "multilingual"}})
        b, status, _mk, _lat, reason = rec.parse_b("self-judge", missing)
        self.assertEqual((b, status), (None, "absent"))
        self.assertIn("category", reason)
        for bad in ("{", "[]", "null"):
            with self.subTest(bad=bad), self.assertRaises(rec.RecordError):
                rec.parse_b("self-judge", bad)

    def test_build_record_rejects_unknown_judge_and_keeps_privates(self):
        with self.assertRaises(rec.RecordError):
            rec.build_record("nope", "code", GOOD_B)
        r = rec.build_record("self-judge", "code", GOOD_B, state="原文", rec_id=2)
        self.assertNotIn("state", r)
        self.assertEqual(r["state_sha1"], rec._state_sha1("原文"))
        r2 = rec.build_record("self-judge", "code", GOOD_B, state="原文", keep_state=True)
        self.assertEqual(r2["state"], "原文")
        r3 = rec.build_record("self-judge", "code", json.dumps({"category": "code",
                                                                 "_laya": {"model_key": "english"}}))
        self.assertTrue(r3["d16_violation"])

    def test_shadow_record_discipline(self):
        r = rec.build_shadow_record("mmdecide-shadow", "q", 0.8, 0.8, state="s", rec_id=1,
                                    prob_a=0.8, prob_b=0.9, comp="c", run="r",
                                    file="f", task="t")
        self.assertEqual(r["provenance"], "agent_seed")
        self.assertTrue(r["comparable"])
        self.assertNotIn("state", r)
        self.assertIn("state_sha1", r)
        self.assertEqual(r["facts"]["prob_b"], 0.9)
        for args in (("bad-source", "q", 1, 1), ("mmdecide-shadow", "q", None, 1)):
            with self.subTest(args=args), self.assertRaises(rec.RecordError):
                rec.build_shadow_record(*args)

    def test_append_stats_export_cli(self):
        bf = self.dir / "b.json"
        bf.write_text(GOOD_B, encoding="utf-8")
        rc, out, _ = self.run_cli(["append", "--file", str(self.file), "--judge", "self-judge",
                                   "--a", "code", "--b-file", str(bf), "--state", "原始请求",
                                   "--id", "5"])
        self.assertEqual(rc, 0)
        self.assertIn("累计 1 条", out)
        self.assertNotIn("原始请求", self.file.read_text(encoding="utf-8"))
        rc, out, _ = self.run_cli(["append", "--file", str(self.file), "--judge", "self-judge",
                                   "--a", "code", "--b", GOOD_B, "--id", "6",
                                   "--keep-state"])
        self.assertEqual(rc, 0)
        rc, out, _ = self.run_cli(["stats", "--file", str(self.file)])
        self.assertIn("n_qualified", out)
        self.assertIn("n_qualified = 0", out)
        rc, out, _ = self.run_cli(["export", "--file", str(self.file),
                                   "--out", str(self.dir / "pairs.json"),
                                   "--judge", "self-judge", "--comparable-only"])
        self.assertEqual(rc, 0)
        pairs = json.loads((self.dir / "pairs.json").read_text(encoding="utf-8"))
        self.assertEqual(len(pairs["records"]), 2)

    def test_stats_guide_when_zero_qualified_seed_only(self):
        rec.save_samples(str(self.file), {"_note": rec.NOTE, "records": [
            rec.build_record("self-judge", "code", GOOD_B, rec_id=1)]})
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = rec.cmd_stats(ns(file=str(self.file)))
        self.assertEqual(rc, 0)
        self.assertIn("出口条件当前**不可达**", out.getvalue())
        self.assertIn("review", out.getvalue())

    def test_review_errors_and_success(self):
        records = [
            rec.build_record("self-judge", "code", GOOD_B, rec_id=1),
            rec.build_record("self-judge", "code", json.dumps({"degraded": True}), rec_id=2),
            rec.build_record("thinking-judge", "修正", json.dumps(
                {"verdict_probe": "修正", "_laya": {"model_key": "multilingual"}}), rec_id=3),
        ]
        rec.save_samples(str(self.file), {"_note": rec.NOTE, "records": records})
        with self.assertRaises(rec.RecordError):
            rec.cmd_review(ns(file=str(self.file), id=None, ids=None))
        with self.assertRaises(rec.RecordError):
            rec.cmd_review(ns(file=str(self.file), ids="99"))
        # 未知子命令被 argparse 拒绝（退出码 2，不落回 selftest）
        with self.assertRaises(SystemExit) as cm:
            rec.main(["__nope__"])
        self.assertEqual(cm.exception.code, 2)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rec.cmd_review(ns(file=str(self.file), id=1, ids="2,3", note="抽查依据"))
        self.assertEqual(rc, 0)
        res = json.loads(out.getvalue().split("[review]")[0])
        self.assertEqual(res["changed"], [1, 3])
        self.assertEqual(res["refused"][0]["id"], 2)
        self.assertTrue(res["notes"])
        data = rec.load_samples(str(self.file))
        self.assertEqual(data["records"][0]["provenance"], "user_spot_checked")
        self.assertEqual(data["records"][0]["review_note"], "抽查依据")
        self.assertEqual(data["records"][1]["provenance"], "agent_seed")

    def test_worksheet_to_file_and_empty(self):
        rec.save_samples(str(self.file), {"_note": rec.NOTE, "records": [
            rec.build_shadow_record("mmdecide-shadow", "q", 0.8, 0.9, state="s", rec_id=1,
                                    prob_a=0.8, prob_b=0.9, comp="c", run="r",
                                    file="f", task="t")]})
        out_file = self.dir / "ws.md"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rec.cmd_worksheet(ns(file=str(self.file), out=str(out_file)))
        self.assertEqual(rc, 0)
        text = out_file.read_text(encoding="utf-8")
        self.assertIn("待抽查", text)
        self.assertIn("id=1", text)
        self.assertIn("state sha1", text)
        self.assertIn("无「全部标合格」", text)
        empty = self.dir / "empty.json"
        rec.save_samples(str(empty), rec._empty())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rec.cmd_worksheet(ns(file=str(empty), out=None))
        self.assertIn("没有待抽查的样本", out.getvalue())

    def test_split_a_list_rules(self):
        self.assertEqual(rec._split_a_list(["a", "b"]), [(None, "a"), (None, "b")])
        self.assertEqual(rec._split_a_list(["self-judge=x"]), [("self-judge", "x")])
        for vals in (["self-judge=x", "raw"], ["bad=x"], ["self-judge="], [""]):
            with self.subTest(vals=vals), self.assertRaises(rec.RecordError):
                rec._split_a_list(vals)

    def test_run_argument_errors_before_probe(self):
        le = FakeEnsure()
        cases = [
            dict(a=["self-judge=code", "raw"], judge=None),
            dict(a=["self-judge=code", "thinking-judge=修正"], judge="self-judge"),
            dict(a=["code"], judge=None),
            dict(a=["a", "b"], judge="self-judge"),
            dict(a=["self-judge=a", "thinking-judge=b"], judge=None, id=3),
        ]
        with patch.object(rec, "_load_laya_ensure", return_value=le):
            for kw in cases:
                err = io.StringIO()
                with self.subTest(kw=kw), contextlib.redirect_stderr(err):
                    rc = rec.cmd_run(ns(file=str(self.file), **kw))
                self.assertEqual(rc, le.EXIT_MISCONFIG)
        self.assertEqual(le.launched, 0)

    def test_run_success_multi_judge_and_b_out(self):
        le = FakeEnsure(ready=True)
        self.file.write_text(json.dumps({"records": [{"id": 1}]}), encoding="utf-8")
        state_file = self.dir / "state.txt"
        state_file.write_text("从文件读取的请求原文", encoding="utf-8")
        raw = GOOD_B
        with patch.object(rec, "_load_laya_ensure", return_value=le), \
                patch.object(rec, "_call_b", return_value=(raw, 0, "")) as call:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = rec.cmd_run(ns(file=str(self.file), a=["self-judge=code", "thinking-judge=修正"],
                                    state_file=str(state_file), b_out=str(self.dir / "b.json")))
        self.assertEqual(rc, 0)
        self.assertEqual(call.call_count, 2)
        data = rec.load_samples(str(self.file))
        self.assertEqual(len(data["records"]), 3)
        self.assertEqual(data["records"][-2]["runner"]["batch"], [1, 2])
        self.assertTrue((self.dir / "b.self-judge.json").is_file())
        self.assertTrue((self.dir / "b.thinking-judge.json").is_file())
        self.assertEqual(data["records"][-1]["state_sha1"], rec._state_sha1("从文件读取的请求原文"))

    def test_run_nonjson_b_never_uses_a(self):
        le = FakeEnsure(ready=True)
        with patch.object(rec, "_load_laya_ensure", return_value=le), \
                patch.object(rec, "_call_b", return_value=("not-json", 1, "boom")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = rec.cmd_run(ns(file=str(self.file), a=["code"], judge="self-judge",
                                    state="原文请求", b_out=str(self.dir / "raw.json")))
        self.assertEqual(rc, 0)
        data = rec.load_samples(str(self.file))
        r = data["records"][0]
        self.assertIsNone(r["b"])
        self.assertEqual(r["laya_status"], "absent")
        self.assertIn("B 侧输出非 JSON", r["reason"])
        self.assertNotIn("原文请求", self.file.read_text(encoding="utf-8"))

    def test_run_ensure_launch_paths(self):
        down = FakeEnsure(ready=False, wait_ok=True)
        with patch.object(rec, "_load_laya_ensure", return_value=down), \
                patch.object(rec, "_call_b", return_value=(GOOD_B, 0, "")):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                rc = rec.cmd_run(ns(file=str(self.file), a=["code"], judge="self-judge",
                                    ensure=True, timeout=5))
        self.assertEqual(rc, 0)
        self.assertEqual(down.launched, 1)
        self.assertEqual(len(down.killed), 1)
        self.assertIn("已拉起并就绪", err.getvalue())
        missing = FakeEnsure(ready=False, preconditions=["缺 lua"])
        with patch.object(rec, "_load_laya_ensure", return_value=missing):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = rec.cmd_run(ns(file=str(self.file), a=["code"], judge="self-judge",
                                    ensure=True))
        self.assertEqual(rc, missing.EXIT_MISCONFIG)
        self.assertIn("缺 lua", err.getvalue())
        slow = FakeEnsure(ready=False, wait_ok=False)
        with patch.object(rec, "_load_laya_ensure", return_value=slow):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = rec.cmd_run(ns(file=str(self.file), a=["code"], judge="self-judge",
                                    ensure=True))
        self.assertEqual(rc, slow.EXIT_UNAVAILABLE)
        self.assertEqual(len(slow.killed), 1)


if __name__ == "__main__":
    unittest.main()
