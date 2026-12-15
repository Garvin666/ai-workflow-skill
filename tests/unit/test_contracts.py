# -*- coding: utf-8 -*-
"""单元测试：契约读取（fail-closed）、诊断收集器、契约表结构。"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import support

from aiwf.contracts import ContractError, contract_path, load
from aiwf.contracts.diagnostics import Diagnostic, DiagnosticCollector


class TestContracts(unittest.TestCase):
    def test_known_contracts_loadable(self):
        for name in ("plan-v1.json", "modes.json", "result-v1.json", "aiwf-package.json"):
            data = load(name)
            self.assertIsInstance(data, dict)
            self.assertTrue(contract_path(name).is_file(), name)

    def test_missing_contract_raises(self):
        with self.assertRaises(ContractError):
            load("no-such-contract-xyz.json")

    def test_bad_json_raises_contract_error(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_contract_") as td:
            bad = Path(td) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            with mock.patch("aiwf.contracts.contract_path", return_value=bad):
                with self.assertRaises(ContractError):
                    load("bad.json")

    def test_non_object_top_level_rejected(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_contract_") as td:
            arr = Path(td) / "arr.json"
            arr.write_text("[1, 2]", encoding="utf-8")
            with mock.patch("aiwf.contracts.contract_path", return_value=arr):
                with self.assertRaises(ContractError):
                    load("arr.json")

    def test_modes_contract_shape(self):
        modes = load("modes.json")
        self.assertEqual(modes.get("protocol"), "aiwf-modes/1")
        self.assertEqual(modes.get("version"), 1)
        indep = modes.get("independent_modes") or []
        self.assertGreaterEqual(len(indep), 1)
        for m in indep:
            self.assertTrue(m.get("name"))
            self.assertTrue(str(m.get("manual", "")).endswith("-mode.md"))

    def test_aiwf_package_contract_shape(self):
        pkg = load("aiwf-package.json")
        self.assertEqual(pkg.get("protocol"), "aiwf-package/1")
        self.assertEqual(pkg.get("root"), "scripts")
        self.assertEqual(pkg.get("package"), "aiwf")
        mods = pkg.get("modules") or []
        self.assertEqual(len(mods), len(set(mods)))
        for must in ("contracts/specs.py", "domain/artifacts.py", "validation/plan_rules.py",
                     "application/check_plan.py", "application/check_skill.py",
                     "application/lifecycle.py", "validation/engine.py"):
            self.assertIn(must, mods)


class TestDiagnostics(unittest.TestCase):
    def test_collector_keeps_registration_order(self):
        c = DiagnosticCollector()
        c.warn("w1", "")
        c.fail("f1", "x")
        c.ok("o1", "y")
        c.skip("s1", None)
        got = c.ordered()
        self.assertEqual([d.status for d in got], ["WARN", "FAIL", "OK", "SKIP"])
        self.assertEqual(c.counts(), {"OK": 1, "FAIL": 1, "SKIP": 1, "WARN": 1})
        self.assertEqual(c.snapshot()[3], ("SKIP", "s1", ""))
        self.assertEqual(len(c), 4)
        self.assertTrue(bool(c))

    def test_unknown_status_rejected(self):
        c = DiagnosticCollector()
        with self.assertRaises(ValueError):
            c.add("BAD", "x")

    def test_extend_accepts_diagnostics_and_tuples(self):
        c = DiagnosticCollector([Diagnostic("OK", "a", "n"), ("FAIL", "b")])
        self.assertEqual([d.as_tuple() for d in c.ordered()],
                         [("OK", "a", "n"), ("FAIL", "b", "")])

    def test_render_lines_uses_marks_and_omits_empty_note(self):
        c = DiagnosticCollector([("OK", "项"), ("WARN", "警", "说明")])
        marks = {"OK": "[ OK ]", "FAIL": "[FAIL]", "SKIP": "[SKIP]", "WARN": "[WARN]"}
        self.assertEqual(c.render_lines(marks), ["[ OK ] 项", "[WARN] 警 — 说明"])

    def test_does_not_alias_input(self):
        src = [("OK", "a", "")]
        c = DiagnosticCollector(src)
        c.ok("b")
        self.assertEqual(len(src), 1)
        self.assertEqual(len(c), 2)


if __name__ == "__main__":
    unittest.main()
