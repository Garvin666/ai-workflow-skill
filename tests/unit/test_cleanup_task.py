"""仅构造候选清单与验证预清理协议，不执行删除。"""
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

from tests import support
import cleanup_task as cleanup


class TestCleanup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ws = support.make_workspace(temp.name)
        self.plan = support.write_plan(self.ws, "cleanup")
        self.output = (self.ws / "tasks/fixture/out.md").resolve()

    def test_empty_unfinished_and_fused_stop_before_gate(self):
        for data in ({}, {"steps": [{"状态": "进行中"}]},
                     {"steps": [{"状态": "完成"}], "meta": {"熔断状态": "已熔断"}}):
            gate = Mock()
            self.assertFalse(cleanup.check_triggers(data, gate)[0])
            gate.assert_not_called()

    def test_real_preclean_result_protects_deliverable(self):
        gate = cleanup._gate_checks_py(self.plan, self.ws, support.CHECKS)
        passed, detail = gate()
        self.assertTrue(passed, detail)
        self.assertEqual(cleanup.protected_paths({}, self.ws, gate.cache["payload"]), {self.output})

    def test_manifest_takes_priority_and_bad_shape_falls_back(self):
        data = {"steps": [{"交付物": "tasks/fixture/out.md"}]}
        manifest = {"artifacts": {"files": [str(self.plan)]}}
        self.assertEqual(cleanup.protected_paths(data, self.ws, manifest), {self.plan.resolve()})
        self.assertEqual(cleanup.protected_paths(data, self.ws, {"artifacts": {}}), {self.output})

    def test_invalid_phase_hash_and_counts_block_cleanup(self):
        valid, detail = cleanup._invoke_plan_json(self.plan, self.ws, support.CHECKS)
        self.assertIsNotNone(valid, detail)
        for key, bad in (("phase", "final"), ("plan", {"sha256": "wrong"}),
                         ("summary", dict(valid["summary"], FAIL=1)), ("exit_code", 1)):
            response = Mock(returncode=0, stdout=json.dumps({**valid, key: bad}))
            with self.subTest(key=key), patch.object(cleanup.subprocess, "run", return_value=response):
                result, _ = cleanup._invoke_plan_json(self.plan, self.ws, support.CHECKS)
                self.assertIsNone(result)

    def test_protected_descendant_prevents_bulk_removal(self):
        tmp = self.plan.parent / "tmp"
        leaf = tmp / "deep" / "nested" / "result.csv"
        leaf.parent.mkdir(parents=True)
        leaf.touch()
        scratch = leaf.with_name("scratch.bin")
        scratch.touch()
        remove, keep = cleanup.collect(tmp, {leaf.resolve()}, self.plan.parent, self.ws)
        self.assertEqual(remove, [scratch])
        self.assertIn(leaf, dict(keep))
