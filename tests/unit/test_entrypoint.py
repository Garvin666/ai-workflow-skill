"""固定入口成本、分册可达性与旧导入边界。"""
import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import support
from aiwf.application.check_skill import _check_entry_budget
from aiwf.contracts import specs
from aiwf.validation.context import state
import iface_lint


class TestEntryBudget(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.refs = self.root / "references"
        self.refs.mkdir()
        (self.refs / "workflow-index.md").write_text("demo.py", encoding="utf-8")
        self.entry = "---\ndescription: demo\n---\n`references/workflow-index.md`\n"

    def levels(self, text):
        (self.root / "SKILL.md").write_text(text, encoding="utf-8", newline="\n")
        with patch.object(state, "results", []):
            _check_entry_budget(self.root)
            return {item: level for level, item, _ in state.results}

    def test_budget_boundaries(self):
        for limit, equal, over in ((specs.SKILL_MD_BUDGET_BYTES, "OK", "WARN"),
                                   (specs.SKILL_MD_HARD_BYTES, "WARN", "FAIL")):
            entry = self.entry + "\n" * (limit - len(self.entry.encode()))
            self.assertEqual(self.levels(entry)["入口手册体量预算"], equal)
            self.assertEqual(self.levels(entry + "x")["入口手册体量预算"], over)

    def test_references_budget_boundaries(self):
        """references 总量：软预算 WARN、硬上限 FAIL（与入口体量同构）。"""
        base = sum(p.stat().st_size for p in self.refs.rglob("*") if p.is_file())
        big = self.refs / "big.md"
        cases = (
            (specs.REFERENCES_BUDGET_BYTES - base, "OK"),
            (specs.REFERENCES_BUDGET_BYTES - base + 1, "WARN"),
            (specs.REFERENCES_HARD_BYTES - base, "WARN"),
            (specs.REFERENCES_HARD_BYTES - base + 1, "FAIL"),
        )
        for size, expected in cases:
            with self.subTest(size=size):
                big.write_bytes(b"x" * size)
                self.assertEqual(self.levels(self.entry)["参考资料体量预算"], expected)
        self.assertIn("参考资料体量预算", self.levels(self.entry))
        self.assertEqual([k for k, v in self.levels(self.entry).items()
                          if k == "参考资料体量预算"],
                         ["参考资料体量预算"])

    def test_reject_long_description_and_lines(self):
        for desc in ("x" * (specs.SKILL_DESCRIPTION_LIMIT + 1),
                     ">\n" + ("  " + "x" * 80 + "\n") * 5):
            self.assertEqual(self.levels(self.entry.replace("demo", desc))["入口描述与分册索引"], "FAIL")
        long_line = "中" * (specs.SKILL_LINE_LIMIT + 1)
        self.assertEqual(self.levels(self.entry + long_line)["入口描述与分册索引"], "FAIL")

    def test_missing_and_unlisted_manual(self):
        key = "入口描述与分册索引"
        entry = self.entry + "`references/workflow-extra.md`"
        self.assertEqual(self.levels(entry)[key], "FAIL")
        (self.refs / "workflow-extra.md").write_text("# new", encoding="utf-8")
        self.assertEqual(self.levels(entry)[key], "OK")
        self.assertEqual(self.levels(self.entry)[key], "FAIL")

    def test_c5_requires_link_and_registration(self):
        self.levels(self.entry)
        self.assertIn("demo.py", iface_lint._check_docs(self.root)[1])
        self.levels("demo.py")
        self.assertNotIn("demo.py", iface_lint._check_docs(self.root)[1])
        self.levels(self.entry + "demo.py")
        (self.refs / "workflow-index.md").write_text("# empty", encoding="utf-8")
        self.assertNotIn("demo.py", iface_lint._check_docs(self.root)[1])

    def test_manual_lines_fit_review_budget(self):
        for manual in (support.ROOT / "references").glob("workflow-*.md"):
            lines = manual.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines, manual)
            self.assertLessEqual(max(map(len, lines)), specs.SKILL_LINE_LIMIT, manual)


class TestLegacyImports(unittest.TestCase):
    def test_legacy_imports_do_not_spread(self):
        # 只有 checks.py 被旧代码按模块导入时才能加载兼容层。夹具也直接访问新包。
        allowed = {"checks.py": {"checks_core", "checks_judges", "artifacts"}}
        legacy = {"checks", "checks_core", "checks_cmds", "checks_parity", "checks_judges", "artifacts"}
        for file in support.SCRIPTS.rglob("*.py"):
            tree = ast.parse(file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    sources = {node.module}
                    if node.module in legacy or (node.module or "").startswith("aiwf."):
                        self.assertNotIn("*", [a.name for a in node.names], file)
                elif isinstance(node, ast.Import):
                    sources = {a.name for a in node.names}
                else:
                    continue
                self.assertFalse((sources & legacy) - allowed.get(file.relative_to(support.SCRIPTS).as_posix(), set()), file)

    def test_new_internal_settings_do_not_leak_into_legacy_api(self):
        import checks
        import checks_core

        for facade in (checks_core, checks):
            self.assertIs(facade.VALID_FUSE, specs.VALID_FUSE)
            self.assertIs(facade.results, state.results)
            self.assertFalse(hasattr(facade, "SKILL_DESCRIPTION_LIMIT"))
            self.assertFalse(hasattr(facade, "SKILL_LINE_LIMIT"))
