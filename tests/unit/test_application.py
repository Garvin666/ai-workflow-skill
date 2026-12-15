# -*- coding: utf-8 -*-
"""单元测试：application 层入口契约（注入回调 fail-closed / 参数树 / 输出与 gendocs）。"""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from tests import support


class TestCheckSkillHooks(unittest.TestCase):
    def test_missing_hooks_raise_type_error(self):
        import checks_core
        from aiwf.application import check_skill as cs
        checks_core.results.clear()
        with self.assertRaises(TypeError) as cm:
            cs.check_skill(support.ROOT)
        self.assertIn("缺少注入回调", str(cm.exception))
        self.assertIn("parity", str(cm.exception))


class TestLifecycle(unittest.TestCase):
    def test_build_parser_subcommands(self):
        from aiwf.application import lifecycle
        ap = lifecycle.build_parser()
        help_text = ap.format_help()
        for sub in ("skill", "gendocs", "visibility", "plan", "status", "mark", "decide",
                    "revise", "selftool", "trace", "checkpoint", "metrics"):
            self.assertIn(sub, help_text)
        ns = ap.parse_args(["plan", "some/task", "--json", "--phase", "pre-clean", "--base", "/tmp"])
        self.assertEqual(ns.cmd, "plan")
        self.assertTrue(ns.json)
        self.assertEqual(ns.phase, "pre-clean")
        self.assertEqual(ns.base, "/tmp")
        # visibility --skills-dir 默认应反推到技能库根（仓库内即 support.ROOT.parent），与 v4.54.0 checks.py 等值
        ns_vis = ap.parse_args(["visibility"])
        self.assertEqual(Path(ns_vis.skills_dir).resolve(), support.ROOT.resolve().parent)

    def test_emit_results_exit_code_and_format(self):
        import checks_core
        from aiwf.application import lifecycle
        checks_core.results.clear()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lifecycle.emit_results("=== hdr ===", summary=True, code=0)
        text = buf.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("=== hdr ===", text)
        self.assertIn("通过 0/0", text)

        checks_core.results.clear()
        checks_core.fail("坏项", "原因")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lifecycle.emit_results(None, summary=True, code=0)
        text = buf.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] 坏项 — 原因", text)
        self.assertIn("FAIL=1", text)
        checks_core.results.clear()

    def test_emit_results_env_error_without_results(self):
        import checks_core
        from aiwf.application import lifecycle
        checks_core.results.clear()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lifecycle.emit_results(None, summary=True, code=2)
        self.assertEqual(code, 2)
        self.assertIn("未执行", buf.getvalue())

    def test_gendocs_check_on_repo_is_clean(self):
        import checks_core
        from aiwf.application import lifecycle
        checks_core.results.clear()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = lifecycle.cmd_gendocs(support.ROOT, check_only=True)
        res = list(checks_core.results)
        checks_core.results.clear()
        self.assertEqual(rc, 0, res)
        self.assertEqual(len(res), 2)
        self.assertTrue(all(r[0] == "OK" for r in res), res)


class TestCheckPlanEntry(unittest.TestCase):
    def test_check_plan_ok_and_bad(self):
        import checks_core
        from aiwf.application import check_plan as cp
        with tempfile.TemporaryDirectory(prefix="aiwf_app_") as td:
            ws = support.make_workspace(Path(td))
            good = support.write_plan(ws, "ok_task")
            bad = support.write_plan(ws, "bad_task", meta={"任务层级": "L2"})
            for plan, want_fail in ((good, 0), (good.parent, 0), (bad, True)):
                checks_core.results.clear()
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = cp.check_plan(plan, ws)
                n_fail = sum(1 for r in checks_core.results if r[0] == "FAIL")
                checks_core.results.clear()
                self.assertEqual(rc, 0, "check_plan 的返回值只是执行码；FAIL 由渲染出口折算")
                if want_fail is True:
                    self.assertGreater(n_fail, 0)
                else:
                    self.assertEqual(n_fail, 0)

    def test_payload_contract_keys(self):
        from aiwf.application.check_plan import plan_result_payload
        p = Path("/tmp/x/plan.yaml")
        payload = plan_result_payload(p, Path("/tmp/x"), "final", 0,
                                      [("OK", "a", ""), ("FAIL", "b", "no")], None, None)
        for k in ("protocol", "version", "command", "phase", "ok", "exit_code", "summary",
                  "blocking", "diagnostics", "plan", "artifacts"):
            self.assertIn(k, payload)
        self.assertEqual(payload["blocking"], 1)
        self.assertEqual(payload["exit_code"], 1)
        self.assertFalse(payload["ok"])
        self.assertEqual([d["seq"] for d in payload["diagnostics"]], [1, 2])


if __name__ == "__main__":
    unittest.main()
