# -*- coding: utf-8 -*-
"""任务清理器：触发条件、保护面、通道约束、dry-run/apply 与失败路径。"""
import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

from tests import support
import cleanup_task as cleanup


def clean_args(plan, checks_py=None, **kw):
    base = dict(plan=str(plan), base="", apply=False, no_trash=False,
                checks_py=str(checks_py or support.CHECKS))
    base.update(kw)
    return argparse.Namespace(**base)


class TestCleanupDeep(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = support.make_workspace(tmp.name)
        self.plan = support.write_plan(self.ws, "cleanup-deep")
        self.task = self.plan.parent
        self.tmpdir = self.task / "tmp"
        self.tmpdir.mkdir(exist_ok=True)
        (self.tmpdir / "scratch.bin").write_bytes(b"12345")
        (self.tmpdir / "nested").mkdir()
        (self.tmpdir / "nested" / "mid.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        self.deliverable = (self.ws / "tasks" / "fixture" / "out.md").resolve()

    def run_clean(self, **kw):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cleanup.main_clean(clean_args(self.plan, **kw))
        return rc, out.getvalue(), err.getvalue()

    def test_resolve_plan_and_is_file_like(self):
        self.assertEqual(cleanup.resolve_plan(str(self.task)), self.plan)
        self.assertEqual(cleanup.resolve_plan(str(self.plan)), self.plan)
        self.assertIsNone(cleanup.resolve_plan(str(self.task / "missing.yaml")))
        self.assertTrue(cleanup.is_file_like("tasks/a/out.md"))
        self.assertTrue(cleanup.is_file_like("a/b"))
        self.assertFalse(cleanup.is_file_like(""))
        self.assertFalse(cleanup.is_file_like("这是一段说明文字"))
        self.assertFalse(cleanup.is_file_like("x" * 261))

    def test_trigger_matrix(self):
        gate = Mock(return_value=(True, "ok"))
        self.assertFalse(cleanup.check_triggers({}, gate)[0])
        self.assertFalse(cleanup.check_triggers({"steps": [{"状态": "进行中"}]}, gate)[0])
        self.assertFalse(cleanup.check_triggers(
            {"steps": [{"状态": "完成"}], "meta": {"熔断状态": "已熔断"}}, gate)[0])
        self.assertFalse(cleanup.check_triggers(
            {"steps": [{"id": "2", "状态": "熔断"}]}, gate)[0])
        self.assertFalse(cleanup.check_triggers({"steps": [{"状态": "完成"}]},
                                               Mock(return_value=(False, "FAIL=1")))[0])
        passed, okk, bad = cleanup.check_triggers(
            {"steps": [{"状态": "完成"}], "meta": {"熔断状态": "正常"}}, gate)
        self.assertTrue(passed)
        self.assertEqual(bad, [])
        self.assertEqual(len(okk), 3)

    def test_deliverable_protection_paths(self):
        data = {"steps": [{"交付物": "tasks/fixture/out.md（说明）；tasks/fixture/extra.md"}]}
        paths = cleanup.deliverable_paths(data, self.ws)
        self.assertIn(self.deliverable, paths)
        self.assertIn((self.ws / "tasks/fixture/extra.md").resolve(), paths)
        legacy = cleanup.legacy_deliverable_paths({"steps": [{"交付物": "tasks/fixture/out.md"}]},
                                                  self.ws)
        self.assertEqual(legacy, {self.deliverable})
        self.assertEqual(cleanup.manifest_protected({"artifacts": {"files": ["", str(self.deliverable)]}}),
                         {self.deliverable})
        self.assertEqual(cleanup.manifest_protected({"artifacts": {}}), set())
        self.assertEqual(cleanup.manifest_protected({"artifacts": []}), set())
        self.assertEqual(cleanup.protected_paths(data, self.ws, {"artifacts": {"files": []}}), set())
        # files 非 list ⇒ 不走 manifest_protected，回退 deliverable_paths
        self.assertEqual(cleanup.protected_paths(data, self.ws, {"artifacts": {"files": "bad"}}),
                         paths)
        with patch.object(cleanup, "HONOR_DELIVERABLE_PROTECTION", False):
            self.assertEqual(cleanup.protected_paths(data, self.ws, None), set())

    def test_referenced_paths_and_in_task(self):
        skill_root = self.ws / "skill"
        (skill_root / "references").mkdir(parents=True)
        (skill_root / "SKILL.md").write_text("见 `tasks/cleanup-deep/tmp/scratch.bin`\n",
                                             encoding="utf-8")
        (skill_root / "references" / "a.md").write_text("无关\n", encoding="utf-8")
        refs = cleanup.referenced_paths(skill_root)
        (skill_root / "SKILL.md").write_text(
            "见 `tasks/foo-2026-01-01/report.md`\n", encoding="utf-8")
        refs = cleanup.referenced_paths(skill_root)
        self.assertIn((skill_root / "tasks/foo-2026-01-01/report.md").resolve(), refs)
        (self.task / "记录.md").write_text(
            "证据见 tmp/nested/mid.csv；以及 `tmp/scratch.bin`\n", encoding="utf-8")
        in_task = cleanup.referenced_in_task(self.task)
        self.assertIn((self.tmpdir / "nested" / "mid.csv").resolve(), in_task)
        self.assertIn((self.tmpdir / "scratch.bin").resolve(), in_task)

    def test_collect_respects_protected_and_nested(self):
        protected = {self.deliverable, (self.tmpdir / "nested" / "mid.csv").resolve()}
        kill, keep = cleanup.collect(self.tmpdir, protected, self.task, self.ws / "skill")
        self.assertEqual(kill, [self.tmpdir / "scratch.bin"])
        self.assertEqual([Path(p) for p, _ in keep],
                         [self.tmpdir / "nested" / "mid.csv"])
        self.assertEqual(cleanup.collect(self.task / "missing", protected, self.task,
                                         self.ws / "skill"), ([], []))

    def test_measure_and_remove_path(self):
        n, b = cleanup.measure([self.tmpdir / "scratch.bin", self.tmpdir / "nested",
                                self.task / "missing"])
        self.assertEqual(n, 2)
        self.assertEqual(b, 5 + (self.tmpdir / "nested" / "mid.csv").stat().st_size)
        ok, note = cleanup.remove_path(self.tmpdir / "scratch.bin", None, False)
        self.assertFalse(ok)
        self.assertIn("fail-closed", note)
        ok, _ = cleanup.remove_path(self.tmpdir / "scratch.bin", None, True)
        self.assertTrue(ok)
        self.assertFalse((self.tmpdir / "scratch.bin").exists())
        with patch.object(Path, "unlink", side_effect=OSError("busy")), \
                patch.object(cleanup.time, "sleep"):
            ok, note = cleanup.remove_path(self.tmpdir / "nested" / "mid.csv", "shim-rmtree", True)
        self.assertFalse(ok)
        self.assertIn("OSError", note)

    def test_manifest_contents(self):
        man = cleanup.write_manifest(self.task, [("tmp/a.txt", 3, "abc")])
        text = man.read_text(encoding="utf-8")
        self.assertIn("清理清单", text)
        self.assertRegex(text, r"abc\s+3  tmp/a\.txt")

    def test_trash_channel_detection(self):
        with patch.dict(sys.modules, {"send2trash": None}), \
                patch.dict(cleanup.os.environ, {"PYTHONPATH": ""}):
            name, _note = cleanup.trash_channel()
            self.assertIsNone(name)
        with patch.dict(sys.modules, {"send2trash": None}), \
                patch.dict(cleanup.os.environ, {"PYTHONPATH": "x/cli/shim/y"}):
            self.assertEqual(cleanup.trash_channel()[0], "shim-rmtree")
        with patch.dict(sys.modules, {"send2trash": ModuleType("send2trash")}), \
                patch.dict(cleanup.os.environ, {"PYTHONPATH": ""}):
            name, _note = cleanup.trash_channel()
            self.assertEqual(name, "send2trash")

    def test_main_clean_refusals(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            args = clean_args(self.ws / "nope.yaml")
            self.assertEqual(cleanup.main_clean(args), 2)
        self.assertIn("找不到", out.getvalue())
        bad = self.task / "bad.yaml"
        bad.write_text("a: [\n", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cleanup.main_clean(clean_args(bad)), 2)
        self.assertIn("不可解析", out.getvalue())
        with patch.object(cleanup, "_load_yaml", return_value=None):
            self.assertEqual(cleanup.main_clean(clean_args(self.plan)), 2)

    def test_main_clean_dry_run(self):
        rc, out, _err = self.run_clean()
        self.assertEqual(rc, 0)
        self.assertIn("DRY-RUN", out)
        self.assertIn("scratch.bin", out)
        self.assertTrue((self.tmpdir / "scratch.bin").exists())
        self.assertFalse(list(self.task.glob("清理清单-*.txt")))

    def test_main_clean_apply_without_trash_refused(self):
        with patch.object(cleanup, "trash_channel", return_value=(None, "无通道")):
            rc, out, _err = self.run_clean(apply=True)
        self.assertEqual(rc, 2)
        self.assertIn("fail-closed", out)
        self.assertTrue((self.tmpdir / "scratch.bin").exists())

    def test_main_clean_apply_deletes_and_keeps_deliverable(self):
        # 交付物放进 tmp：保护必须优先于删除，且 apply 后仍存在
        in_tmp = self.tmpdir / "deliv.md"
        in_tmp.write_text("交付物", encoding="utf-8")
        data = {"meta": {"任务": "cleanup-deep", "任务层级": "L1", "验证信号": "ok",
                         "创建时间": "2026-12-16 16:00", "工作区根": self.ws.as_posix(),
                         "熔断状态": "正常"},
                "steps": [{"id": "1", "做什么": "x", "验证方式": "ok", "状态": "完成",
                           "交付物": "tasks/cleanup-deep/tmp/deliv.md"}]}
        import yaml
        self.plan.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                             encoding="utf-8")
        support_files = []
        with patch.object(cleanup, "trash_channel", return_value=(None, "无通道")):
            rc, out, _err = self.run_clean(apply=True, no_trash=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("已落快照", out)
        self.assertIn("均完好", out)
        self.assertFalse((self.tmpdir / "scratch.bin").exists())
        self.assertFalse((self.tmpdir / "nested").exists())
        self.assertTrue(in_tmp.exists())
        self.assertTrue(list(self.task.glob("清理清单-*.txt")))
        self.assertTrue(self.plan.exists())

    def test_main_clean_apply_idempotent_empty(self):
        (self.tmpdir / "scratch.bin").unlink()
        (self.tmpdir / "nested" / "mid.csv").unlink()
        (self.tmpdir / "nested").rmdir()
        with patch.object(cleanup, "trash_channel", return_value=(None, "无通道")):
            rc, out, _err = self.run_clean(apply=True, no_trash=True)
        self.assertEqual(rc, 0)
        self.assertIn("无待清理项", out)

    def test_invoke_plan_json_missing_checks_and_protocol_errors(self):
        self.assertIsNone(cleanup._invoke_plan_json(self.plan, self.ws, self.ws / "nope.py")[0])
        self.assertIsNone(cleanup._invoke_plan_json(self.task / "missing.yaml", self.ws,
                                                    support.CHECKS)[0])
        valid, _detail = cleanup._invoke_plan_json(self.plan, self.ws, support.CHECKS)
        self.assertIsNotNone(valid)
        cases = [
            Mock(returncode=0, stdout="not json"),
            Mock(returncode=0, stdout="[]"),
            Mock(returncode=0, stdout=json.dumps({**valid, "protocol": "x"})),
            Mock(returncode=0, stdout=json.dumps({**valid, "command": "other"})),
            Mock(returncode=0, stdout=json.dumps({**valid, "summary": "x"})),
            Mock(returncode=0, stdout=json.dumps({**valid, "summary": dict(valid["summary"], OK="x")})),
            Mock(returncode=0, stdout=json.dumps({**valid, "summary": dict(valid["summary"], total=999)})),
            Mock(returncode=0, stdout=json.dumps({**valid, "blocking": True})),
            Mock(returncode=0, stdout=json.dumps({**valid, "plan": {"sha256": "bad"}})),
            Mock(returncode=0, stdout=json.dumps({**valid, "artifacts": {}})),
        ]
        for resp in cases:
            with self.subTest(stdout=resp.stdout[:60]), \
                    patch.object(cleanup.subprocess, "run", return_value=resp):
                self.assertIsNone(cleanup._invoke_plan_json(self.plan, self.ws, support.CHECKS)[0])
        with patch.object(cleanup.subprocess, "run", side_effect=OSError("boom")):
            self.assertIsNone(cleanup._invoke_plan_json(self.plan, self.ws, support.CHECKS)[0])
        gate = cleanup._gate_checks_py(self.plan, self.ws, support.CHECKS)
        self.assertTrue(gate()[0])
        self.assertIn("payload", gate.cache)


if __name__ == "__main__":
    unittest.main()
