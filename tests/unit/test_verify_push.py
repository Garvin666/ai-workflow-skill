# -*- coding: utf-8 -*-
"""verify_push.py 判据 3 的 --allow-delete 闸门自测（纯函数 + CLI 参数暴露 + selftest）。"""
from __future__ import annotations

import unittest
from pathlib import Path

from tests import support  # noqa: F401
import verify_push as vp

SCRIPT = Path(support.SCRIPTS) / "verify_push.py"


class TestVerifyPushAllowDelete(unittest.TestCase):
    def test_blob_count_gate_truth_table(self):
        # 默认（未声明 --allow-delete）：减少必拒；相等/增加放行
        self.assertFalse(vp.blob_count_gate(595, 530, False))
        self.assertTrue(vp.blob_count_gate(530, 530, False))
        self.assertTrue(vp.blob_count_gate(530, 595, False))
        # 显式声明：减少放行（授权删除），其余同样放行
        self.assertTrue(vp.blob_count_gate(595, 530, True))
        self.assertTrue(vp.blob_count_gate(530, 530, True))

    def test_help_exposes_allow_delete(self):
        r = support.run_py([SCRIPT, "--help"])
        self.assertEqual(r.returncode, 0)
        self.assertIn("--allow-delete", r.stdout)

    def test_selftest_covers_allow_delete_gate(self):
        r = support.run_py([SCRIPT, "--selftest"], timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("--allow-delete 闸门", r.stdout)
        self.assertIn("全部通过", r.stdout)


if __name__ == "__main__":
    unittest.main()
