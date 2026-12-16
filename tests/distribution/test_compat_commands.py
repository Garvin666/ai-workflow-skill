"""旧模块为兼容入口，主命令不依赖它们。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from tests import support


class TestStandaloneCommands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        scripts = cls.root / "scripts"
        scripts.mkdir()
        cls.cli = scripts / "checks.py"
        shutil.copyfile(support.CHECKS, cls.cli)
        shutil.copytree(support.SCRIPTS / "aiwf", scripts / "aiwf")
        shutil.copytree(support.ROOT / "assets", cls.root / "assets")

    def run_cli(self, *args):
        result = support.run_py(["-I", self.cli, *args], cwd=self.root)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout[-600:])
        return result.stdout

    def test_skill_without_old_modules(self):
        text = self.run_cli("skill", "--skill-dir", support.ROOT)
        self.assertIn("FAIL=0", text)

    def test_plan_without_old_modules(self):
        ws = support.make_workspace(self.root / "check")
        plan = support.write_plan(ws, "simple")
        data = json.loads(self.run_cli("plan", plan, "--base", ws, "--json"))
        self.assertTrue(data["ok"])
        self.assertEqual(data["summary"]["FAIL"], 0)

    def test_mark_and_checkpoint_preserve_quoted_ids(self):
        ws = support.make_workspace(self.root / "mark")
        plan = ws / "tasks/fixture/plan.yaml"
        (ws / "input.txt").write_text("fixture", encoding="utf-8")
        for quote in ("'", '"', ""):
            with self.subTest(quote=quote):
                plan.write_text("meta: {}\nsteps:\n"
                                f"  - id: {quote}3{quote}  # keep\n"
                                "    输入: input.txt\n    状态: 待办\n"
                                "  - id: '4'\n    状态: 待办\n", encoding="utf-8")
                self.run_cli("mark", plan, "3", "完成", "--no-trace")
                self.run_cli("checkpoint", plan, "3", "--base", ws)
                text = plan.read_text(encoding="utf-8")
                first, second = yaml.safe_load(text)["steps"]
                self.assertIn("# keep", text)
                self.assertEqual(first["状态"], "完成")
                self.assertIn("输入指纹", first)
                self.assertEqual(second, {"id": "4", "状态": "待办"})

    def test_missing_step_does_not_partially_reset_fuse(self):
        ws = support.make_workspace(self.root / "fuse")
        plan = support.write_plan(ws, "fused", meta={"熔断状态": "已熔断"})
        before = plan.read_bytes()
        r = support.run_py(["-I", self.cli, "mark", plan, "404", "待办", "--fuse", "正常"])
        self.assertEqual(r.returncode, 1)
        self.assertEqual(plan.read_bytes(), before)
        self.assertFalse((plan.parent / "trace.jsonl").exists())

    def test_mark_changes_step_and_fuse_together(self):
        ws = support.make_workspace(self.root / "reset")
        plan = support.write_plan(ws, "reset", meta={"熔断状态": "已熔断"},
                                  steps=[{"id": "1", "状态": "熔断"}])
        self.run_cli("mark", plan, "1", "待办", "--fuse", "正常")
        data = yaml.safe_load(plan.read_text(encoding="utf-8"))
        self.assertEqual(data["meta"]["熔断状态"], "正常")
        self.assertEqual(data["steps"][0]["状态"], "待办")

    def test_metrics_upsert_is_idempotent(self):
        ws = support.make_workspace(self.root / "metrics")
        plan = support.write_plan(ws, "sample")
        for _ in range(2):
            self.run_cli("metrics", plan, "--finalize")
        lines = (plan.parent / "_metrics.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["done"], 1)

    def test_compatibility_names_reference_current_implementations(self):
        import checks
        import checks_cmds
        import checks_core
        import checks_parity
        from aiwf.application import commands, parity, plan_io

        for name in ("cmd_checkpoint", "cmd_decide", "cmd_mark", "cmd_metrics",
                     "cmd_revise", "cmd_selftool", "cmd_status", "cmd_trace"):
            self.assertIs(getattr(checks_cmds, name), getattr(commands, name))
            self.assertIs(getattr(checks, name), getattr(commands, name))
        self.assertIs(checks_core.load_plan, plan_io.load_plan)
        self.assertIs(checks_parity._check_parity, parity._check_parity)
