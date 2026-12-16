# -*- coding: utf-8 -*-
"""非 UTF-8 控制台（Windows 英文环境 cp1252）下的输出容错回归。

背景：GitHub Actions windows-latest 控制台代码页为 cp1252，CLI 向管道打印中文会抛
`UnicodeEncodeError`；`release_regression.py` 打印失败步骤摘要时同样崩溃。修复约定：
所有顶层 CLI 入口与测试入口显式 `reconfigure(encoding="utf-8", errors="replace")`，
发布回归入口同时为子步骤注入 `PYTHONUTF8=1` / `PYTHONIOENCODING=utf-8`。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from tests import support

ROOT = support.ROOT
SCRIPTS = support.SCRIPTS
MAIN_RE = re.compile(r"""__name__\s*==\s*['"]__main__['"]""")


def _run_cp1252(argv, timeout=180):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "cp1252"
    env["PYTHONUTF8"] = "0"
    env.pop("PYTHONPATH", None)
    return subprocess.run(
        [sys.executable, "-u"] + [str(a) for a in argv],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, cwd=str(ROOT), env=env,
    )


class TestStdioEncoding(unittest.TestCase):
    def test_all_cli_entrypoints_reconfigure_utf8(self):
        """所有带 `__main__` 的顶层脚本必须含 reconfigure；测试入口同样必须。"""
        missing = []
        mains = 0
        for p in sorted(SCRIPTS.glob("*.py")):
            text = p.read_text(encoding="utf-8", errors="replace")
            if MAIN_RE.search(text):
                mains += 1
                if "reconfigure" not in text:
                    missing.append(p.name)
        self.assertGreater(mains, 30)  # 非空转：确实扫到了 CLI 入口
        self.assertEqual(missing, [], f"缺少 UTF-8 stdout 重配的脚本：{missing}")
        for rel in ("tests/run_all.py", "tests/check_help.py", "tests/release_regression.py"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("reconfigure", text, f"{rel} 缺少 UTF-8 输出容错")

    def test_cli_output_survives_cp1252_console(self):
        """模拟英文 Windows 控制台：代表性 CLI 在 cp1252 环境下仍能打印中文并退出 0。"""
        cases = [
            (["scripts/checks.py", "skill", "--skill-dir", str(ROOT)], "参考资料体量预算"),
            (["scripts/guard_constants.py", "--selftest"], "阴性对照"),
            (["scripts/iface_lint.py", "--check"], "FAIL=0"),
            (["scripts/artifacts.py", "--selftest"], "FAIL=0"),
            (["scripts/humanize_scan.py", "--audit"], "同源"),
        ]
        for argv, needle in cases:
            with self.subTest(cmd=" ".join(argv[:2])):
                r = _run_cp1252(argv)
                out = (r.stdout or "") + (r.stderr or "")
                self.assertEqual(r.returncode, 0, out[-800:])
                self.assertNotIn("UnicodeEncodeError", out)
                self.assertIn(needle, out)

    def test_release_regression_prints_cjk_failure_tail_under_cp1252(self):
        """失败步骤尾部含中文时，release_regression 不得在 cp1252 控制台崩溃，且子步骤得到 UTF-8 环境。"""
        code = (
            "import sys; sys.path.insert(0, r" + repr(str(ROOT)) + ")\n"
            "from tests import release_regression as rr\n"
            "s = rr.run_steps([{'name': 'x', 'argv': ['-c', "
            "\"import sys; print('中文失败'); sys.exit(3)\"]}])\n"
            "print('STATUS=' + s['status'])\n"
        )
        r = _run_cp1252(["-c", code], timeout=120)
        out = (r.stdout or "") + (r.stderr or "")
        self.assertEqual(r.returncode, 0, out[-1200:])
        self.assertNotIn("UnicodeEncodeError", out)
        self.assertIn("[FAIL] x rc=3", out)
        self.assertIn("中文失败", out)
        self.assertIn("STATUS=failed", out)


if __name__ == "__main__":
    unittest.main()
