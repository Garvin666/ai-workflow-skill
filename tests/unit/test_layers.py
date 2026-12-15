# -*- coding: utf-8 -*-
"""单元测试：包分层不变量（单向依赖）与兼容导出面。"""
from __future__ import annotations

import ast
import unittest

from tests import support

AIWF_DIR = support.SCRIPTS / "aiwf"
FORBIDDEN_IN_AIWF = ("checks_core", "checks_judges", "checks_parity", "checks_cmds", "checks", "artifacts")
TOP_LEVEL_FORBIDDEN = ("checks_core", "checks_judges", "checks_parity", "checks_cmds")


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                mods.add(a.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
    return mods


class TestLayering(unittest.TestCase):
    def test_aiwf_never_imports_top_level_scripts(self):
        """aiwf 包（contracts/domain/validation/application/adapters）不得 import 顶层校验脚本。"""
        bad = []
        for p in sorted(AIWF_DIR.rglob("*.py")):
            mods = _imported_modules(p)
            for m in mods:
                top = m.split(".")[0]
                if top in FORBIDDEN_IN_AIWF:
                    bad.append(f"{p.relative_to(support.ROOT).as_posix()} → {m}")
        self.assertEqual(bad, [], f"aiwf 内出现反向 import：{bad}")

    def test_validation_modules_do_not_import_checks_core(self):
        """validation 层（含 v5 迁移的 plan_rules/verdicts/skill_rules/engine）不得 import checks_core。"""
        bad = []
        for p in sorted((AIWF_DIR / "validation").glob("*.py")):
            for m in _imported_modules(p):
                if m.split(".")[0] in TOP_LEVEL_FORBIDDEN:
                    bad.append(f"{p.name} → {m}")
        self.assertEqual(bad, [])

    def test_validation_returns_diagnostics_not_global_writes(self):
        """validation 判据模块不直接写 checks_core.results（只返回 list[Diagnostic]）。"""
        bad = []
        for p in sorted((AIWF_DIR / "validation").glob("*.py")):
            if p.name == "engine.py":      # engine.py 是诊断落地/渲染的指定出口（ok/fail/forward）
                continue
            src = p.read_text(encoding="utf-8")
            if "results.append" in src:
                bad.append(p.name)
        self.assertEqual(bad, [], f"发现直接写全局结果列表：{bad}")


class TestCompatSurface(unittest.TestCase):
    def test_checks_reexports_legacy_constants(self):
        """checks.py / checks_core.py 保留既有兼容名字（外部脚本与夹具按路径加载）。"""
        import checks
        import checks_core
        for name in ("INFRA_EXCEPTIONS", "SCOPE_AUTH_KEY", "SELFTOOL_KEYS", "CODE_EXT",
                     "REF_PATTERN", "REF_PLACEHOLDER", "REF_WHITELIST", "MARKS",
                     "VALID_STATUS", "VALID_FUSE", "VALID_TRIGGER", "VALID_TRACE_OUTCOMES",
                     "results", "ok", "fail", "skip", "warn", "result_line"):
            self.assertTrue(hasattr(checks_core, name), f"checks_core 缺兼容导出 {name}")
            self.assertTrue(hasattr(checks, name), f"checks 缺兼容导出 {name}")
        self.assertIs(checks.results, checks_core.results)
        for old in ("check_plan", "check_skill", "cmd_gendocs", "_emit_results",
                    "_check_plan_body", "_plan_result_payload",
                    "_check_version_alignment", "_check_mode_contracts", "_check_visibility",
                    "_check_parity", "_check_closure", "_check_aesthetic"):
            self.assertTrue(hasattr(checks, old), f"checks 缺旧名字 {old}")

    def test_results_single_list_object(self):
        """checks_core.results 与运行态 state.results 是同一个 list 对象。"""
        import checks_core
        from aiwf.validation.context import state
        self.assertIs(checks_core.results, state.results)


if __name__ == "__main__":
    unittest.main()
