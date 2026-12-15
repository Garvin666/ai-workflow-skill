# -*- coding: utf-8 -*-
"""单元测试：同进程连续/反序校验的上下文隔离（v4.52.0 P1-3 行为固化）。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests import support


class TestSameProcessIsolation(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(prefix="aiwf_ctx_")
        self.ws = support.make_workspace(Path(self.td.name))
        self.good = support.write_plan(self.ws, "good_task")  # L1 最小合法计划
        self.bad = support.write_plan(self.ws, "bad_task", meta={"任务层级": "L2"})  # L2 缺判定字段 → FAIL

    def tearDown(self):
        self.td.cleanup()

    def test_good_bad_good_matches_fresh_good(self):
        rc1, out1 = support.run_plan_inproc(self.good, self.ws)
        rc_b, out_b = support.run_plan_inproc(self.bad, self.ws)
        rc2, out2 = support.run_plan_inproc(self.good, self.ws)
        self.assertEqual(rc1, 0)
        self.assertNotEqual(rc_b, 0)
        self.assertIn("[FAIL]", out_b)
        self.assertEqual((rc1, out1), (rc2, out2), "好→坏→好后结果漂移：上下文残留")

    def test_bad_good_bad_matches_fresh_bad(self):
        rc_b1, out_b1 = support.run_plan_inproc(self.bad, self.ws)
        rc_g, out_g = support.run_plan_inproc(self.good, self.ws)
        rc_b2, out_b2 = support.run_plan_inproc(self.bad, self.ws)
        self.assertEqual(rc_g, 0)
        self.assertEqual((rc_b1, out_b1), (rc_b2, out_b2), "坏→好→坏后结果漂移：上下文残留")

    def test_state_reset_after_call(self):
        from aiwf.validation.context import state
        support.run_plan_inproc(self.bad, self.ws)
        self.assertEqual(state.cleanup_phase, "final")
        self.assertEqual(dict(state.absent), {})
        self.assertEqual(state.exempt_ctx.get("任务"), "")
        self.assertEqual(state.exempt_ctx.get("steps"), [])

    def test_task_dir_accepted_as_target(self):
        rc, out = support.run_plan_inproc(self.good.parent, self.ws)
        self.assertEqual(rc, 0, out[-400:])


if __name__ == "__main__":
    unittest.main()
