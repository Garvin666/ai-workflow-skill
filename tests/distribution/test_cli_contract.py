# -*- coding: utf-8 -*-
"""分发级测试：CLI 契约（`plan --json` 协议 / 退出码）与分发一致性工具自检。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests import support


def _last_line(s: str) -> str:
    lines = [ln for ln in (s or "").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


class TestPlanCliContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory(prefix="aiwf_cli_")
        cls.ws = support.make_workspace(Path(cls.td.name))
        cls.good = support.write_plan(cls.ws, "good_task")
        cls.bad = support.write_plan(cls.ws, "bad_task", meta={"任务层级": "L2"})

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def _json(self, plan: Path):
        r = support.run_py([support.CHECKS, "plan", plan, "--base", self.ws, "--json"])
        try:
            data = json.loads(r.stdout)
        except ValueError as e:
            self.fail(f"--json 输出不可解析：{e}；stdout={r.stdout[-300:]} stderr={r.stderr[-300:]}")
        return r, data

    def test_good_plan_json_contract_invariants(self):
        r, p = self._json(self.good)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(p["protocol"], "aiwf-result/1")
        self.assertEqual(p["version"], 1)
        self.assertEqual(p["command"], "plan")
        self.assertEqual(p["phase"], "final")
        self.assertTrue(p["ok"])
        self.assertEqual(p["exit_code"], r.returncode)
        s = p["summary"]
        self.assertEqual(s["total"], len(p["diagnostics"]))
        self.assertEqual(p["blocking"], s["FAIL"])
        self.assertEqual(p["blocking"], 0)
        self.assertEqual([d["seq"] for d in p["diagnostics"]],
                         list(range(1, len(p["diagnostics"]) + 1)))
        for d in p["diagnostics"]:
            self.assertIn(d["level"], ("OK", "FAIL", "SKIP", "WARN"))
        self.assertEqual(p["plan"]["steps"], 1)
        self.assertRegex(p["plan"]["sha256"] or "", r"^[0-9a-f]{64}$")
        self.assertEqual(p["artifacts"]["protocol"], "aiwf-artifacts/1")

    def test_bad_plan_json_reports_blocking(self):
        r, p = self._json(self.bad)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(p["exit_code"], 1)
        self.assertFalse(p["ok"])
        self.assertGreater(p["blocking"], 0)
        self.assertEqual(p["blocking"], p["summary"]["FAIL"])
        self.assertTrue(any(d["level"] == "FAIL" for d in p["diagnostics"]))

    def test_good_plan_text_output(self):
        r = support.run_py([support.CHECKS, "plan", self.good, "--base", self.ws])
        tail = _last_line(r.stdout)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("=== ai-workflow 计划对账 ===", r.stdout)
        self.assertIn("FAIL=0", tail)
        self.assertRegex(tail, r"通过 \d+/\d+")

    def test_plan_accepts_task_directory(self):
        r = support.run_py([support.CHECKS, "plan", self.good.parent, "--base", self.ws])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestDistributionTooling(unittest.TestCase):
    """分发/静态契约工具的自检与检查在当前母本上全绿（分发兼容闭环的仓内版本）。"""

    def test_tool_selftests(self):
        specs = [
            ("guard_constants --selftest", "scripts/guard_constants.py", ["--selftest"], 0),
            ("iface_lint --check", "scripts/iface_lint.py", ["--check"], 0),
            ("gendocs --check", "scripts/checks.py", ["gendocs", "--check", "--skill-dir", str(support.ROOT)], 0),
            ("verify_copies --selftest", "scripts/verify_copies.py", ["--selftest"], 0),
            ("sync_copies --selftest", "scripts/sync_copies.py", ["--selftest"], 0),
            ("artifacts --selftest", "scripts/artifacts.py", ["--selftest"], 0),
        ]
        for label, script, extra, want in specs:
            with self.subTest(tool=label):
                r = support.run_py([support.ROOT / script] + extra, cwd=support.ROOT)
                self.assertEqual(r.returncode, want, f"{label}: {(r.stdout + r.stderr)[-600:]}")
                self.assertTrue(_last_line(r.stdout + r.stderr), f"{label} 无输出")


if __name__ == "__main__":
    unittest.main()
