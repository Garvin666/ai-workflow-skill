"""学习判定和入库状态。无真实知识库读写。"""
import unittest
from unittest.mock import patch

from tests import support  # noqa: F401
import kb_learn as kb


class TestLearning(unittest.TestCase):
    def test_missing_and_unknown_dimension_rejected(self):
        for value in ("V1=0.5", "V1=0,V2=0,V3=0,V4=0,V5=0,V6=0", "V1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                kb.parse_dims(value)

    def test_ambiguity_blocks_automatic_decision_even_at_anchor(self):
        dims = dict(zip(kb.KB_DIMS, kb.KB_ANCHORS["领域知识"]))
        r = kb.aggregate(dims, ambiguous=True)
        self.assertAlmostEqual(sum(r["distribution"].values()), 1)
        self.assertEqual(r["_model"]["band"], "hold")
        self.assertEqual(r["kind"], "领域知识")

    def test_only_latest_evidence_in_active_pool(self):
        evidence = list(range(kb.KB_EVIDENCE_KEEP + 3))
        self.assertEqual(kb._cap_evidence(evidence), evidence[3:])

    def test_frozen_states_short_circuit_search(self):
        with patch.object(kb, "kb_search_duplicate") as lookup:
            for state, status in [(kb.KB_CONFLICT_STATE, "冲突"), (kb.KB_RETIRED_STATE, "已废止"),
                                  (kb.KB_RETIRE_PENDING, "待废止")]:
                candidate = {"state": state, "kind": "领域知识", "text": "样例"}
                self.assertEqual(kb.evaluate(candidate, True, None)[0], status)
            lookup.assert_not_called()

    def test_sensitive_content_precedes_conflict_and_is_not_echoed(self):
        candidate = {"state": kb.KB_CONFLICT_STATE, "text": "仅供测试的私有文本", "kind": "偏好"}
        with patch.object(kb, "scan_sensitive", return_value=True):
            result, reasons = kb.evaluate(candidate, False, None)
        self.assertEqual(result, "驳回")
        self.assertNotIn(candidate["text"], str(reasons))
