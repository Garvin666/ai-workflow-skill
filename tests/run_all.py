# -*- coding: utf-8 -*-
"""仓内测试入口：`python tests/run_all.py`（等价于 `python -m unittest discover -s tests -t .`）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ensure_utf8_stdio() -> None:
    """非 CJK Windows 控制台（如 cp1252）下也能安全打印中文用例名与失败输出。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_ensure_utf8_stdio()


def main(argv=None) -> int:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(ROOT / "tests"), top_level_dir=str(ROOT))
    runner = unittest.TextTestRunner(verbosity=2)
    res = runner.run(suite)
    print("=== 仓内测试：run=%d failures=%d errors=%d ==="
          % (res.testsRun, len(res.failures), len(res.errors)))
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
