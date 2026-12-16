"""对照样本的解析、脱敏与统计分母。"""
import hashlib
import json
import unittest

from tests import support  # noqa: F401
import laya_record as record


class TestLayaRecord(unittest.TestCase):
    def sample(self, raw='{"category":"code"}', **kwargs):
        return record.build_record("self-judge", "code", raw, **kwargs)

    def test_nested_response_preserves_latency(self):
        r = self.sample('{"laya":{"category":"code"},"_laya":{"latency_ms":23}}')
        self.assertEqual((r["b"], r["latency_ms"], r["comparable"]), ("code", 23, True))

    def test_invalid_json_or_shape_is_rejected(self):
        for raw in ("{", "[]", "null"):
            with self.subTest(raw=raw), self.assertRaises(record.RecordError):
                self.sample(raw)

    def test_state_default_is_digest_only(self):
        sample = self.sample(state="原文哨兵")
        expected = hashlib.sha1("原文哨兵".encode("utf-8")).hexdigest()[:16]
        self.assertEqual(sample["state_sha1"], expected)
        self.assertNotIn("原文哨兵", json.dumps(sample, ensure_ascii=False))

    def test_missing_or_degraded_response_is_never_imputed(self):
        for raw in (None, "{}", '{"degraded":true,"category":"code"}'):
            r = self.sample(raw)
            self.assertIsNone(r["b"])
            self.assertFalse(r["comparable"])

    def test_only_human_verified_comparable_samples_qualify(self):
        records = [self.sample(), self.sample(provenance="human_verified"),
                   self.sample(None, provenance="human_verified"),
                   record.build_record("thinking-judge", "接受", '{"verdict_probe":"接受"}',
                                       provenance="human_verified")]
        stats = record._stats({"records": records})
        self.assertEqual((stats["n_total"], stats["n_comparable"], stats["n_qualified"]), (4, 2, 1))
