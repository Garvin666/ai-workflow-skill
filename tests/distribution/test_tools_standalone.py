# -*- coding: utf-8 -*-
"""分发兼容：工具仓独立运行依赖（gate / homework_model / thinking_model）。

工具仓 `ai-workflow-tools` 只发布自研脚本与配套公开文件，不含 `scripts/checks_core.py` 等
技能本体模块。本测试按「随工具仓发布的最小配套集」构造临时目录（与母本隔离、独立子进程），
证明三脚本在工具仓布局下可独立自证；并做单向阴性对照（删配套文件必须失败/拒绝，不得静默降级）。

发布配套集（母本 `scripts/...` 相对路径 ⇔ 工具仓同路径）：
  scripts/{gate,homework_model,thinking_model,laya_client}.py + scripts/judges.json
  scripts/aiwf/__init__.py、scripts/aiwf/contracts/{__init__,specs}.py、
  scripts/aiwf/domain/{__init__,numeric,scope}.py
  assets/thinking-gold.yaml
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from tests import support

TOOL_SCRIPT_FILES = (
    "scripts/gate.py",
    "scripts/homework_model.py",
    "scripts/thinking_model.py",
    "scripts/laya_client.py",
    "scripts/judges.json",
)
TOOL_AUX_FILES = (
    "scripts/aiwf/__init__.py",
    "scripts/aiwf/contracts/__init__.py",
    "scripts/aiwf/contracts/specs.py",
    "scripts/aiwf/domain/__init__.py",
    "scripts/aiwf/domain/numeric.py",
    "scripts/aiwf/domain/scope.py",
    "assets/thinking-gold.yaml",
)
TOOL_MIN_FILES = TOOL_SCRIPT_FILES + TOOL_AUX_FILES


def build_tools_like(dst: Path) -> None:
    for rel in TOOL_MIN_FILES:
        src = support.ROOT / rel
        if not src.is_file():
            raise AssertionError(f"母本缺工具仓配套文件：{rel}")
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, out)


class TestToolsStandalone(unittest.TestCase):
    def test_three_scripts_selftest_in_tool_layout(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_tools_") as td:
            root = Path(td)
            build_tools_like(root)
            cases = (
                ("gate.py --selftest", ["scripts/gate.py", "--selftest"], "阴性对照：全部符合预期"),
                ("homework_model.py selftest", ["scripts/homework_model.py", "selftest"], "FAILS=0"),
                ("thinking_model.py selftest", ["scripts/thinking_model.py", "selftest"], "FAILS=0"),
            )
            for label, args, needle in cases:
                argv = [root / args[0]] + list(args[1:])
                cp = support.run_py(argv, cwd=root)
                self.assertEqual(cp.returncode, 0, f"{label} rc={cp.returncode}\n{cp.stdout[-800:]}\n{cp.stderr[-800:]}")
                self.assertIn(needle, cp.stdout, label)

    def test_missing_aux_fails_closed(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_tools_neg_") as td:
            root = Path(td)
            build_tools_like(root)
            # ① gate：删口径源 → 拒绝（rc=3），不得放行
            (root / "scripts/aiwf/domain/scope.py").unlink()
            target = root / "inside.txt"
            target.write_text("x\n", encoding="utf-8")
            cp = support.run_py(["scripts/gate.py", "check", str(target), "--base", str(root), "--intent", "read"], cwd=root)
            self.assertEqual(cp.returncode, 3, cp.stdout + cp.stderr)
            self.assertIn("FAIL-CLOSED", cp.stdout + cp.stderr)
            # ② homework_model：删 numeric → 非 0（ImportError，不静默）
            build_tools_like(root)
            (root / "scripts/aiwf/domain/numeric.py").unlink()
            cp = support.run_py(["scripts/homework_model.py", "selftest"], cwd=root)
            self.assertNotEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertIn("aiwf", cp.stderr)
            # ③ thinking_model：删 specs → 非 0（ImportError，不静默）
            build_tools_like(root)
            (root / "scripts/aiwf/contracts/specs.py").unlink()
            cp = support.run_py(["scripts/thinking_model.py", "selftest"], cwd=root)
            self.assertNotEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertIn("aiwf", cp.stderr)


if __name__ == "__main__":
    unittest.main()
