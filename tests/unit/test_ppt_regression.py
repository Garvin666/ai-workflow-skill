# -*- coding: utf-8 -*-
"""可选 PPT 全模板回归（tests/ppt_regression.py）的依赖解析与失败汇总自测。"""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from tests import ppt_regression as pr


class TestPptRegressionHelpers(unittest.TestCase):
    def test_resolve_requires_all_marker_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for rel in pr.PPT_MARKERS:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("", encoding="utf-8")
            self.assertEqual(pr.resolve_ppt_skill(str(root)), root)
            (root / pr.PPT_MARKERS[0]).unlink()
            self.assertIsNone(pr.resolve_ppt_skill(str(root)))
            self.assertIsNone(pr.resolve_ppt_skill(str(root / "missing")))

    def test_collect_failures_detects_each_phase(self):
        phases = ["templates", "exports", "transitions", "animations"]
        good = {
            "templates": {"targets": 1, "failed": 0, "results": [{"kind": "layouts", "id": "a", "ok": True, "rc": 0}]},
            "exports": {"layouts-a": {"check": {"rc": 0}, "export": {"rc": 0},
                                      "delivery": {"status": "passed"}}},
            "transitions": {"validate": 0, "check": {"rc": 0}, "export": {"rc": 0},
                            "delivery": {"status": "passed"}, "missing_effects": []},
            "animations": {"validate": 0, "check": {"rc": 0}, "export": {"rc": 0},
                           "delivery": {"status": "passed"},
                           "auto_push": {"rc": 0, "delivery": {"status": "passed"}}},
        }
        self.assertEqual(pr.collect_failures(good, phases), [])
        bad_cases = [
            ({"templates": {"targets": 1, "failed": 1, "results": []}}, "templates:"),
            ({"exports": {"layouts-a": {"check": {"rc": 1}, "export": {"rc": 0},
                                        "delivery": {"status": "failed"}}}}, "exports:"),
            ({"transitions": {"validate": 1, "check": {"rc": 0}, "export": {"rc": 0},
                              "delivery": {"status": "passed"}, "missing_effects": ["push"]}},
             "transitions:"),
            ({"animations": {"validate": 0, "check": {"rc": 0}, "export": {"rc": 0},
                             "delivery": {"status": "passed"},
                             "auto_push": {"rc": 1}}}, "animations:"),
            ({"errors": ["templates: boom"]}, "error:"),
        ]
        for patch, needle in bad_cases:
            data = dict(good)
            data.update(patch)
            failures = pr.collect_failures(data, phases)
            self.assertTrue(any(f.startswith(needle) for f in failures), (patch, failures))

    def test_main_missing_ppt_returns_2(self):
        with tempfile.TemporaryDirectory() as td:
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf):
                rc = pr.main(["--ppt-skill", str(Path(td) / "nope")])
        self.assertEqual(rc, 2)
        self.assertIn("ppt-master", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
