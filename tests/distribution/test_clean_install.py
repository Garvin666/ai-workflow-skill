# -*- coding: utf-8 -*-
"""分发级测试：按 `sync_copies.collect` 白名单构造干净安装目录，目录外跑自检与全 CLI。"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from tests import support


def _last_line(s: str) -> str:
    lines = [ln for ln in (s or "").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


class TestCleanInstall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory(prefix="aiwf_dist_")
        cls.tmp = Path(cls.td.name)
        cls.dist = cls.tmp / "dist"
        cls.files = _build_clean_install(cls.dist)
        cls.outside = cls.tmp / "outside"
        cls.outside.mkdir()

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_install_layout_is_whitelist_only(self):
        """干净安装只含白名单三树＋根文件：无 tasks/ _archive/ tmp/ .git/ __pycache__。"""
        self.assertGreater(len(self.files), 50)
        for bad in ("tasks", "_archive", "tmp", ".git", "tests"):
            self.assertFalse((self.dist / bad).exists(), f"干净安装不该出现 {bad}/")
        self.assertTrue((self.dist / "SKILL.md").is_file())
        self.assertTrue((self.dist / "scripts" / "aiwf" / "application" / "lifecycle.py").is_file())
        self.assertEqual(list(self.dist.rglob("__pycache__")), [])

    def assert_full_skill_check(self, output):
        summary = _last_line(output)
        counts = re.search(r"通过 (\d+)/(\d+)，FAIL=0，SKIP=0，WARN=0", summary)
        self.assertIsNotNone(counts, summary)
        passed, total = map(int, counts.groups())
        self.assertGreaterEqual(total, 105)  # v5.0.1 已有检查不得静默减少
        self.assertEqual(passed, total)
        for item in ("入口描述与分册索引", "入口手册体量预算", "文档引用完整性"):
            self.assertIn("[ OK ] " + item, output)

    def test_skill_selfcheck_from_outside_passes(self):
        r = support.run_py([self.dist / "scripts" / "checks.py", "skill", "--skill-dir", self.dist],
                           cwd=self.outside, timeout=300)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
        self.assert_full_skill_check(r.stdout)

    def test_whitelist_agrees_with_verify_copies_view(self):
        """分发器 collect 与独立验收器 walk 对同一母本键集一致，且含 v5 新模块、不含 tests/。"""
        import sync_copies
        import verify_copies
        a = set(sync_copies.collect(support.ROOT))
        b = set(verify_copies.walk(support.ROOT))
        self.assertEqual(a, b)
        for rel in ("scripts/aiwf/application/check_plan.py",
                    "scripts/aiwf/application/check_skill.py",
                    "scripts/aiwf/application/lifecycle.py",
                    "scripts/aiwf/validation/engine.py",
                    "scripts/aiwf/contracts/specs.py"):
            self.assertIn(rel, a)
        self.assertFalse(any(k == "tests" or k.startswith("tests/") for k in a))
        self.assertEqual(set(self.files), a)

    def test_all_cli_subcommands_in_clean_install(self):
        """干净安装（无 tasks/_archive/tmp/tests/.git）里逐个子命令可启动并完成任务流。"""
        py = self.dist / "scripts" / "checks.py"
        with tempfile.TemporaryDirectory(prefix="aiwf_cli_ws_") as td:
            tmp = Path(td)
            ws = tmp / "ws"
            task = ws / "tasks" / "t1"
            task.mkdir(parents=True)
            (ws / "out.md").write_text("# out\n", encoding="utf-8")
            plan = {
                "meta": {"任务": "干净安装 CLI 验证", "任务层级": "L1", "验证信号": "ok",
                         "工作区根": ws.as_posix(), "创建时间": "2026-12-15 22:00"},
                "steps": [{"id": 1, "做什么": "步骤", "验证方式": "ok", "状态": "待办",
                           "输入": "out.md", "交付物": "out.md"}],
            }
            pp = task / "plan.yaml"
            pp.write_text(yaml.safe_dump(plan, allow_unicode=True, sort_keys=False),
                          encoding="utf-8", newline="\n")
            home = tmp / "home"
            home.mkdir()
            outside = tmp / "outside"
            outside.mkdir()

            def run(args):
                return support.run_py([py] + args, cwd=outside, timeout=300)

            # 只读/检查类
            r = run(["skill", "--skill-dir", str(self.dist)])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assert_full_skill_check(r.stdout)

            r = run(["gendocs", "--skill-dir", str(self.dist), "--check"])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertIn("2/2", _last_line(r.stdout))

            r = run(["visibility", "--skills-dir", str(tmp), "--home", str(home)])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertIn("FAIL=0", _last_line(r.stdout))

            r = run(["plan", str(pp), "--base", str(ws)])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertIn("=== ai-workflow 计划对账 ===", r.stdout)

            r = run(["plan", str(pp), "--base", str(ws), "--json"])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            payload = json.loads(r.stdout)
            self.assertEqual(payload["protocol"], "aiwf-result/1")
            self.assertTrue(payload["ok"])

            r = run(["status", "--workspace", str(ws)])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])

            # 写入类：mark / decide / revise / selftool / trace / checkpoint / metrics
            r = run(["mark", str(pp), "1", "进行中"])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertIn("步骤状态已更新", r.stdout)

            r = run(["decide", str(pp), "--point", "p", "--basis", "b",
                     "--capability", "知识", "--choice", "c"])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertIn("决策记录已追加", r.stdout)

            r = run(["revise", str(pp), "--trigger", "R1", "--change", "chg"])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertIn("计划修订已追加", r.stdout)

            r = run(["selftool", str(pp), "--name", "x", "--purpose", "y",
                     "--scenario", "z", "--repo", "https://example.com/x"])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertIn("自研工具已登记", r.stdout)

            r = run(["trace", str(pp), "--step", "1", "--action", "run",
                     "--command", "echo ok", "--result", "ok", "--outcome", "ok",
                     "--duration-ms", "10"])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertIn("trace 已追加", r.stdout)

            r = run(["checkpoint", str(pp), "1", "--base", str(ws), "--note", "n"])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertIn("检查点已落盘", r.stdout)

            r = run(["metrics", str(pp)])
            self.assertEqual(r.returncode, 2, (r.stdout + r.stderr)[-800:])
            self.assertIn("--finalize", r.stdout + r.stderr)

            r = run(["metrics", str(pp), "--finalize"])
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            self.assertTrue((task / "_metrics.jsonl").is_file())

    def test_deleting_nested_module_breaks_entry_import(self):
        """删包内被 import 的嵌套模块必须让入口 rc=1（ImportError），不得自检假绿。"""
        broken = self.tmp / "dist_broken"
        shutil.copytree(self.dist, broken)
        (broken / "scripts" / "aiwf" / "validation" / "content.py").unlink()
        r = support.run_py([broken / "scripts" / "checks.py", "skill", "--skill-dir", broken],
                           cwd=self.outside, timeout=120)
        self.assertEqual(r.returncode, 1, (r.stdout + r.stderr)[-600:])
        self.assertIn("ImportError", r.stderr)
        self.assertIn("content", r.stderr)


def _build_clean_install(dst: Path):
    import sync_copies
    files = sync_copies.collect(support.ROOT)
    for rel, p in files.items():
        t = dst / rel
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, t)
    return files


if __name__ == "__main__":
    unittest.main()
