# -*- coding: utf-8 -*-
"""单元测试：domain 层纯函数（artifacts / plan_helpers / category_decl / trace / numeric）。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests import support

from aiwf.contracts.specs import _DECL_BEGIN, _DECL_END
from aiwf.domain import artifacts, category_decl, numeric, plan_helpers, scope, trace


class TestArtifacts(unittest.TestCase):
    def test_split_tokens_separators_and_braces(self):
        self.assertEqual(artifacts.split_tokens("a.md、b.md,c.md;d.md"),
                         ["a.md", "b.md", "c.md", "d.md"])
        self.assertEqual(artifacts.split_tokens("out/{a,b}.md"), ["out/a.md", "out/b.md"])
        self.assertEqual(artifacts.split_tokens(""), [])

    def test_clean_token_strips_trailing_note_and_quotes(self):
        self.assertEqual(artifacts.clean_token("path/a.md（说明）"), "path/a.md")
        self.assertEqual(artifacts.clean_token("`path/a.md`"), "path/a.md")

    def test_candidate_paths_relative_only_under_base(self):
        base = Path("/tmp/aiwf_base_x")
        self.assertEqual(artifacts.candidate_paths("a/b.md", base), [base / "a/b.md"])
        abs_p = Path("/tmp/elsewhere/x.md")
        self.assertEqual(artifacts.candidate_paths(str(abs_p), base), [abs_p])

    def test_audit_step_missing_and_nonfile(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_dom_") as td:
            base = Path(td)
            (base / "tasks" / "fixture").mkdir(parents=True)
            (base / "tasks" / "fixture" / "ok.md").write_text("x", encoding="utf-8")
            step = {"id": "7", "状态": "完成",
                    "交付物": "tasks/fixture/ok.md、tasks/fixture/nope.md、本次对话记录"}
            a = artifacts.audit_step(step, base)
            self.assertEqual(a["id"], "7")
            self.assertEqual(a["交付物总数"], 2)
            self.assertEqual(a["存在数"], 1)
            self.assertEqual(a["缺失"], ["tasks/fixture/nope.md"])
            self.assertEqual(a["非文件型"], ["本次对话记录"])

    def test_build_manifest_protocol_and_blocking(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_dom_") as td:
            base = Path(td)
            (base / "tasks" / "fixture").mkdir(parents=True)
            (base / "tasks" / "fixture" / "a.md").write_text("a", encoding="utf-8")
            data = {"meta": {}, "steps": [
                {"id": "1", "状态": "完成", "交付物": "tasks/fixture/a.md"}]}
            m = artifacts.build_manifest(data, base)
            self.assertEqual(m["protocol"], "aiwf-artifacts/1")
            self.assertEqual(m["version"], 1)
            self.assertEqual(m["blocking"], [])
            self.assertTrue(any(f.endswith("tasks/fixture/a.md") for f in m["files"]))
            # 换行歧义进阻断项（解析层无法判定，必须暴露而不是静默拆）
            data2 = {"meta": {}, "steps": [
                {"id": "1", "状态": "完成", "交付物": "tasks/fixture/a.md\nb.md"}]}
            m2 = artifacts.build_manifest(data2, base)
            self.assertGreaterEqual(len(m2["blocking"]), 1)
            self.assertTrue(m2["diagnostics"])


class TestPlanHelpers(unittest.TestCase):
    def test_frontmatter_structural_not_window(self):
        body = "---\nname: x\ndescription: " + ("长" * 1200) + "\nagent_created: true\n---\n# t\n"
        fm = plan_helpers._frontmatter(body)
        self.assertIn("agent_created: true", fm)
        self.assertEqual(plan_helpers._frontmatter("# no fm\n"), "")

    def test_norm_abs_and_under(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_dom_") as td:
            a = plan_helpers._norm_abs(Path(td) / "A" / "b")
            self.assertTrue(a.endswith("/a/b"), a)
            self.assertFalse(a.endswith("/"), a)
            self.assertEqual(a, a.lower())
            parent = plan_helpers._norm_abs(Path(td) / "A")
            self.assertTrue(plan_helpers._under(a, parent))
            self.assertFalse(plan_helpers._under(a, parent + "x"))
            self.assertTrue(plan_helpers._under(a, a))

    def test_capability_ok(self):
        self.assertTrue(plan_helpers._capability_ok("知识"))
        self.assertTrue(plan_helpers._capability_ok("知识+算力"))
        self.assertFalse(plan_helpers._capability_ok(""))
        self.assertFalse(plan_helpers._capability_ok("乱写"))

    def test_resolve_only_within_skill_layout(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_dom_") as td:
            root = Path(td)
            (root / "references").mkdir()
            (root / "references" / "r.md").write_text("r", encoding="utf-8")
            self.assertEqual(plan_helpers._resolve("references/r.md", root),
                             root / "references" / "r.md")
            self.assertIsNone(plan_helpers._resolve("references/missing.md", root))

    def test_sha256_file_matches_hashlib(self):
        import hashlib
        with tempfile.TemporaryDirectory(prefix="aiwf_dom_") as td:
            p = Path(td) / "f.bin"
            p.write_bytes(b"abc123" * 1000)
            self.assertEqual(plan_helpers._sha256_file(p), hashlib.sha256(p.read_bytes()).hexdigest())
            self.assertEqual(numeric.sha256(p), plan_helpers._sha256_file(p))


class TestCategoryDecl(unittest.TestCase):
    BLOCK = (f"{_DECL_BEGIN}\n| 主类 | 说明 |\n| --- | --- |\n"
             "| chat | 对话 |\n| code | 代码 |\n| content | 内容 |\n"
             f"{_DECL_END}\n")

    def test_parses_values(self):
        self.assertEqual(category_decl._p_category_decl(self.BLOCK), {"chat", "code", "content"})

    def test_requires_single_marker(self):
        with self.assertRaises(plan_helpers._DeclError):
            category_decl._p_category_decl("无标记表格")

    def test_rejects_non_bare_first_cell(self):
        bad = (f"{_DECL_BEGIN}\n| 主类 | 说明 |\n| --- | --- |\n"
               "| chat,code | 连写 |\n"
               f"{_DECL_END}\n")
        with self.assertRaises(plan_helpers._DeclError):
            category_decl._p_category_decl(bad)


class TestTraceAndNumeric(unittest.TestCase):
    def test_split_and_bound(self):
        self.assertEqual(trace.split_steps("1,2"), ["1", "2"])
        self.assertEqual(trace.split_steps(None), [])
        self.assertEqual(trace.bound_step({"step": "3"}), "3")
        self.assertIsNone(trace.bound_step({"step": "1,2"}))
        self.assertTrue(trace.is_merged({"step": "1,2"}))
        self.assertFalse(trace.is_merged({"step": "3"}))

    def test_read_steps_actions_counts_merged_for_all(self):
        with tempfile.TemporaryDirectory(prefix="aiwf_dom_") as td:
            p = Path(td) / "trace.jsonl"
            p.write_text('{"step": "1", "action": "mark"}\n'
                         '{"step": "2,3", "action": "mark"}\n'
                         'not-json\n\n', encoding="utf-8")
            steps, actions = trace.read_steps_actions(p)
            self.assertEqual(steps, {"1", "2", "3"})
            self.assertEqual(set(actions), {"mark"})
            self.assertEqual(len(trace.read_records(p)), 2)

    def test_softmax_normalized_and_stable(self):
        out = numeric.softmax({"a": 1000.0, "b": 1000.0}, 1.0)
        self.assertAlmostEqual(out["a"], 0.5)
        self.assertAlmostEqual(out["a"] + out["b"], 1.0)

    def test_scope_constants_single_source(self):
        self.assertTrue(scope.INFRA_EXCEPTIONS)
        self.assertEqual(scope.SCOPE_AUTH_KEY, "越界授权")


if __name__ == "__main__":
    unittest.main()
