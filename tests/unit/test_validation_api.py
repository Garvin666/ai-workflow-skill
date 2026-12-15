# -*- coding: utf-8 -*-
"""单元测试：validation 判据 API 形态（返回 list[Diagnostic]）与关键分支。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests import support

from aiwf.contracts.diagnostics import Diagnostic
from aiwf.contracts.specs import (
    ENTRY_DIMS,
    ENTRY_KEY,
    ENTRY_REQUIRED,
    VALID_CATEGORY,
)
from aiwf.validation import checkpoint, content, entry, loop, package, plan_rules, skill_rules, verdicts


def _route(*a, **k):
    item = a[0] if a else "x"
    note = a[1] if len(a) > 1 else ""
    return [Diagnostic("SKIP", str(item), str(note))]


class _RouteSpy:
    def __init__(self):
        self.calls = []

    def __call__(self, *a, **k):
        self.calls.append(a[0] if a else None)
        return [Diagnostic("FAIL", str(a[0] if a else "x"), str(a[1] if len(a) > 1 else ""))]


class TestDiagnosticApiInvariant(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(prefix="aiwf_val_")
        self.tmp = Path(self.td.name)
        self.plan = self.tmp / "task" / "plan.yaml"
        (self.tmp / "task").mkdir(parents=True, exist_ok=True)
        self.plan.write_text("meta: {}\nsteps: []\n", encoding="utf-8")

    def tearDown(self):
        self.td.cleanup()

    def _judges(self):
        tmp, plan = self.tmp, self.plan
        return {
            "plan_rules.check_fuse": lambda: plan_rules.check_fuse({}, [], plan),
            "plan_rules.check_autonomy": lambda: plan_rules.check_autonomy({}),
            "plan_rules.check_selftools": lambda: plan_rules.check_selftools({}),
            "plan_rules.check_scope": lambda: plan_rules.check_scope({}, [], tmp),
            "plan_rules.check_cleanup": lambda: plan_rules.check_cleanup({}, plan, route=_route),
            "plan_rules.check_knowrep": lambda: plan_rules.check_knowrep({}, plan),
            "plan_rules.check_stage_gates": lambda: plan_rules.check_stage_gates([]),
            "plan_rules.check_model_tiers": lambda: plan_rules.check_model_tiers([]),
            "plan_rules.check_irreversible": lambda: plan_rules.check_irreversible({}, []),
            "plan_rules.check_user_release": lambda: plan_rules.check_user_release({}),
            "plan_rules.check_reflection_retry": lambda: plan_rules.check_reflection_retry({}, []),
            "plan_rules.check_closure": lambda: plan_rules.check_closure([], plan, {}),
            "verdicts.check_method_select": lambda: verdicts.check_method_select({}, route=_route),
            "verdicts.check_method_select_sample": lambda: verdicts.check_method_select_sample({}),
            "verdicts.check_retrieval_verdict": lambda: verdicts.check_retrieval_verdict({}, route=_route),
            "verdicts.check_retrieval_sample": lambda: verdicts.check_retrieval_sample({}),
            "verdicts.check_homework_verdict": lambda: verdicts.check_homework_verdict({}, route=_route),
            "verdicts.check_homework_sample": lambda: verdicts.check_homework_sample({}),
            "verdicts.check_learning_verdict": lambda: verdicts.check_learning_verdict({}, route=_route),
            "verdicts.check_learning_sample": lambda: verdicts.check_learning_sample({}),
            "verdicts.check_thinking_verdict": lambda: verdicts.check_thinking_verdict({}, route=_route),
            "verdicts.check_thinking_sample": lambda: verdicts.check_thinking_sample({}),
            "entry.check_entry_verdict": lambda: entry.check_entry_verdict(
                {}, route=_route, entry_key=ENTRY_KEY, entry_required=ENTRY_REQUIRED,
                valid_category=VALID_CATEGORY, entry_dims=ENTRY_DIMS),
            "content.check_aesthetic": lambda: content.check_aesthetic({}, [], tmp),
            "content.check_humanize": lambda: content.check_humanize({}, [], tmp, route_absent=_route),
            "checkpoint.check_checkpoint": lambda: checkpoint.check_checkpoint([], tmp),
            "loop.check_loop": lambda: loop.check_loop({}, [], plan),
            "skill_rules.check_category_decl": lambda: skill_rules.check_category_decl(support.ROOT),
            "skill_rules.check_platform": lambda: skill_rules.check_platform(support.ROOT),
        }

    def test_every_judge_returns_list_of_diagnostic(self):
        for name, fn in self._judges().items():
            with self.subTest(judge=name):
                out = fn()
                self.assertIsInstance(out, list, name)
                for d in out:
                    self.assertIsInstance(d, Diagnostic)
                    self.assertIn(d.status, ("OK", "FAIL", "SKIP", "WARN"))
                    self.assertTrue(d.item)

    def test_absent_capable_judges_route_through_callback(self):
        callers = {
            "method_select": lambda spy: verdicts.check_method_select({}, route=spy),
            "retrieval_verdict": lambda spy: verdicts.check_retrieval_verdict({}, route=spy),
            "homework_verdict": lambda spy: verdicts.check_homework_verdict({}, route=spy),
            "learning_verdict": lambda spy: verdicts.check_learning_verdict({}, route=spy),
            "thinking_verdict": lambda spy: verdicts.check_thinking_verdict({}, route=spy),
        }
        for name, call in callers.items():
            with self.subTest(judge=name):
                spy = _RouteSpy()
                out = call(spy)
                self.assertEqual(len(spy.calls), 1, f"{name} 未走缺省出口回调")
                self.assertTrue(out and out[0].status == "FAIL")


class TestKeyBranches(unittest.TestCase):
    def test_fuse_normal_ok_and_tripped_fail(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_val_") as td:
            plan = Path(td) / "plan.yaml"
            ok_out = plan_rules.check_fuse({}, [], plan)
            self.assertEqual([d.status for d in ok_out], ["OK"])
            bad = plan_rules.check_fuse({"熔断状态": "已熔断"}, [], plan)
            self.assertTrue(any(d.status == "FAIL" and "已熔断" in d.item for d in bad))
            self.assertTrue(any(d.status == "FAIL" and d.item == "熔断报告存在" for d in bad))

    def test_package_checker_ok_on_repo_and_fail_on_missing_files(self):
        res = package.check_package(support.ROOT)
        self.assertTrue(all(d.status == "OK" for d in res), res)
        with tempfile.TemporaryDirectory(prefix="aiwf_val_") as td:
            fake = Path(td)
            (fake / "scripts" / "aiwf").mkdir(parents=True)
            (fake / "scripts" / "aiwf" / "__init__.py").write_text("", encoding="utf-8")
            res2 = package.check_package(fake)
            self.assertEqual(res2[0].status, "FAIL")
            self.assertIn("清单有而磁盘缺", res2[0].note)


if __name__ == "__main__":
    unittest.main()
