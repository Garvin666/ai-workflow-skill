# -*- coding: utf-8 -*-
"""旧 API 退役守卫：兼容层只转出、不新增逻辑；内部依赖点冻结在 checks.py 兼容分支。

旧名清单（checks_core / checks_cmds / checks_parity / checks_judges）在 v5.0.2 保留为导入兼容层，
不在本轮删除。退役前先锁住「不继续生长」：新增判据/逻辑只能进 aiwf.*，禁止往兼容层加函数；
新增脚本不得再导入旧模块。移除旧模块时，本文件的快照与 test_entrypoint 的允许集合应同步收紧。
"""
from __future__ import annotations

import ast
import unittest

from tests import support

LEGACY_MODULES = ("checks", "checks_core", "checks_cmds", "checks_parity", "checks_judges", "artifacts")
LEGACY_SHIMS = ("checks_core.py", "checks_cmds.py", "checks_parity.py", "checks_judges.py")

# 冻结快照：兼容层当前只含这些顶层函数（无类）。增长即视为把新逻辑写回旧层。
FROZEN_DEFS = {
    "checks_core.py": [
        "_loop_trigger_hits", "_read_trace", "_read_trace_records",
    ],
    "checks_cmds.py": [],
    "checks_parity.py": [],
    "checks_judges.py": [
        "_tier_is_l1", "_forward", "_stock_exempt", "_item_to_semantic", "_decl_matches_evidence",
        "_retrieval_signal", "_field_exempt", "_absent", "_check_fuse", "_check_autonomy",
        "_check_selftools", "_check_scope", "_aesthetic_invoke", "_check_aesthetic",
        "_humanize_invoke", "_check_humanize", "_check_category_decl", "_check_cleanup",
        "_check_knowrep", "_check_stage_gates", "_check_model_tiers", "_check_checkpoint",
        "_check_irreversible", "_check_user_release", "_check_entry_verdict",
        "_check_method_select", "_check_method_select_sample", "_check_retrieval_verdict",
        "_check_retrieval_sample", "_check_homework_verdict", "_check_homework_sample",
        "_check_learning_verdict", "_check_learning_sample", "_check_thinking_verdict",
        "_check_thinking_sample", "_check_reflection_retry", "_check_loop", "_check_closure",
        "_check_platform", "_check_gate",
    ],
}

# 冻结快照：scripts/**/*.py 中旧模块导入点仅 checks.py 的 4 条语句（3 个旧模块名 + artifacts）。
FROZEN_IMPORT_SITES = {
    "checks.py": ["artifacts", "checks_core", "checks_core", "checks_judges"],
}


def _legacy_imports(tree: ast.AST) -> list[str]:
    """按源码顺序列出所有直接导入旧模块的语句（模块顶层名）。"""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            if top in LEGACY_MODULES:
                out.append((node.lineno, top))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in LEGACY_MODULES:
                    out.append((node.lineno, top))
    return [name for _, name in sorted(out)]


class TestLegacyCompatibilityLayer(unittest.TestCase):
    def test_compat_modules_have_no_new_logic(self):
        for name in LEGACY_SHIMS:
            path = support.SCRIPTS / name
            tree = ast.parse(path.read_text(encoding="utf-8"))
            defs = [
                n.name for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            ]
            self.assertEqual(defs, FROZEN_DEFS[name],
                             f"{name} 兼容层函数清单变化：新增逻辑请迁到 aiwf.*，并同步快照")
            self.assertNotIn("__all__", [t.id for n in tree.body
                                        if isinstance(n, ast.Assign) for t in n.targets
                                        if isinstance(t, ast.Name)],
                             f"{name} 不应新增导出清单，兼容面靠导入星号转出")

    def test_import_sites_frozen_to_checks_compat_branch(self):
        sites = {}
        for file in sorted(support.SCRIPTS.rglob("*.py")):
            tree = ast.parse(file.read_text(encoding="utf-8"))
            names = _legacy_imports(tree)
            if names:
                sites[file.relative_to(support.SCRIPTS).as_posix()] = names
        self.assertEqual(sites, FROZEN_IMPORT_SITES,
                         "旧模块导入点变化：新增脚本请改用 aiwf.*；收紧时同步更新快照")

    def test_checks_imports_legacy_only_when_imported_as_module(self):
        tree = ast.parse(support.CHECKS.read_text(encoding="utf-8"))
        guards = []
        for node in tree.body:
            if not isinstance(node, ast.If):
                continue
            test = node.test
            if (isinstance(test, ast.Compare)
                    and isinstance(test.left, ast.Name) and test.left.id == "__name__"
                    and len(test.ops) == 1 and isinstance(test.ops[0], ast.NotEq)
                    and len(test.comparators) == 1
                    and isinstance(test.comparators[0], ast.Constant)
                    and test.comparators[0].value == "__main__"):
                guards.append(node)
        self.assertEqual(len(guards), 1, "checks.py 须保留唯一的 `if __name__ != __main__` 兼容分支")
        names = _legacy_imports(guards[0])
        self.assertEqual(names, ["artifacts", "checks_core", "checks_core", "checks_judges"])
        # 兼容分支之外，checks.py 顶层不得再导入旧模块（CLI 路径不加载它们）
        top_imports = []
        for node in tree.body:
            if node is guards[0]:
                continue
            top_imports.extend(_legacy_imports(node))
        self.assertEqual(top_imports, [])


if __name__ == "__main__":
    unittest.main()
