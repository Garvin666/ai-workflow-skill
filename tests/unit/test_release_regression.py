# -*- coding: utf-8 -*-
"""发布回归入口（tests/release_regression.py）的自测：步骤清单、失败判定与退出码。"""
from __future__ import annotations

import io
import contextlib
import unittest
from types import SimpleNamespace
from pathlib import Path

from tests import release_regression as rr


class _FakeRunner:
    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)
        code = self.codes.pop(0) if self.codes else 0
        if isinstance(code, Exception):
            raise code
        return SimpleNamespace(returncode=code, stdout="out", stderr="")


class TestReleaseRegression(unittest.TestCase):
    def test_build_steps_portable_and_optional(self):
        steps = rr.build_steps(Path("E:/demo/skill"))
        self.assertEqual([s["name"] for s in steps],
                         ["unit-tests", "help-render", "skill-check", "gendocs-check", "iface-lint"])
        self.assertEqual(Path(steps[2]["argv"][-1]), Path("E:/demo/skill"))
        steps = rr.build_steps(Path("E:/demo/skill"), copies_root="E:/Copies",
                               external_skill="ppt-master", external_lock="../lock.json")
        self.assertEqual([s["name"] for s in steps][-2:], ["verify-copies", "external-skill-lint"])
        self.assertIn("--verify-lock", steps[-1]["argv"])
        steps = rr.build_steps(Path("E:/demo/skill"), ppt_skill="C:/tools/ppt-master")
        self.assertEqual(steps[-1]["name"], "ppt-regression")
        self.assertIn("--ppt-skill", steps[-1]["argv"])
        self.assertIn("C:/tools/ppt-master", steps[-1]["argv"])

    def test_run_steps_marks_failure_and_exception(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            summary = rr.run_steps([{"name": "a", "argv": ["a"]}, {"name": "b", "argv": ["b"]},
                                    {"name": "c", "argv": ["c"]}],
                                   runner=_FakeRunner([0, 1, TimeoutError("boom")]))
        self.assertEqual(summary["status"], "failed")
        self.assertEqual(summary["failed"], 2)
        self.assertEqual([r["rc"] for r in summary["results"]], [0, 1, None])
        self.assertIn("TimeoutError", summary["results"][2]["tail"])
        self.assertIn("[FAIL] b rc=1", buf.getvalue())
        self.assertIn("[FAIL] c rc=None", buf.getvalue())

    def test_main_list_and_argument_validation(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(rr.main(["--list"]), 0)
        self.assertEqual(buf.getvalue().splitlines()[0], "unit-tests")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rr.main(["--external-skill", "ppt-master"]), 2)

    def test_main_writes_json_summary(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.json"
            old = rr.run_steps
            try:
                rr.run_steps = lambda steps, **kw: {
                    "schema": "aiwf-release-regression/1", "root": str(rr.ROOT),
                    "status": "passed", "total": len(steps), "failed": 0, "results": []}
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(rr.main(["--out", str(out)]), 0)
            finally:
                rr.run_steps = old
            self.assertTrue(out.exists())
            self.assertIn("aiwf-release-regression/1", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
