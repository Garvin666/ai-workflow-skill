# -*- coding: utf-8 -*-
"""审美判据校验器：解析、取数、各检查器、覆盖/审计与批量入口。"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests import support  # noqa: F401
import check_aesthetics as audit

RUBRIC = support.ROOT / "references" / "aesthetic-rubric.yaml"


def css_ctx(text):
    return {"css": audit.extract_css(text)}


def run_main(argv):
    old = audit.sys.argv
    audit.sys.argv = ["check_aesthetics.py"] + list(argv)
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = audit.main()
    finally:
        audit.sys.argv = old
    return rc, out.getvalue(), err.getvalue()


class TestAestheticsParser(unittest.TestCase):
    def test_rubric_selftest_passes_in_process(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(audit.self_test(RUBRIC), 0)
        self.assertIn("CIEDE2000", buf.getvalue())

    def test_mini_yaml_subset_and_scalars(self):
        data = audit.mini_yaml_load(
            "# 注释\na: 1\nb: 2.5\nc: true\nd: null\ne: 'x'\n"
            "f: {k: v, n: 3}\ng: [ui, ppt]\n"
            "items:\n  - id: A\n    params:\n      max: 4\n  - id: B\n    params: {}\n"
        )
        self.assertEqual(data["a"], 1)
        self.assertAlmostEqual(data["b"], 2.5)
        self.assertIs(data["c"], True)
        self.assertIsNone(data["d"])
        self.assertEqual(data["e"], "x")
        self.assertEqual(data["f"], {"k": "v", "n": 3})
        self.assertEqual(data["g"], ["ui", "ppt"])
        self.assertEqual(data["items"][0]["params"], {"max": 4})
        self.assertEqual(data["items"][1]["id"], "B")

    def test_color_parsing_and_math(self):
        self.assertEqual(audit.norm_hex("#abc"), (170, 187, 204))
        self.assertEqual(audit.norm_hex("#aabbccdd"), (170, 187, 204))
        self.assertEqual(audit.parse_color_value("rgb(1, 2, 3)"), (1, 2, 3))
        self.assertIsNone(audit.parse_color_value("var(--x)"))
        self.assertAlmostEqual(audit.contrast((0, 0, 0), (255, 255, 255)), 21.0, places=2)
        self.assertEqual(audit.delta_e00((50.0, 0.0, 0.0), (50.0, 0.0, 0.0)), 0.0)
        self.assertGreater(audit.apca_lc((0, 0, 0), (255, 255, 255)), 100)
        self.assertLess(audit.apca_lc((255, 255, 255), (0, 0, 0)), -100)

    def test_extract_css_registers_relative_units_and_delay(self):
        d = audit.extract_css(
            ":root{--deck-size-a:16px;--deck-motion-stagger:0 / 0.08s / 0.3s;"
            "--deck-motion-x-duration:0.8s;--bg-x:notacolor(#zzz)}"
            ".a{font-size:1em;transition:opacity 220ms ease 50ms}"
            ".b{animation-delay:0.3s;transition:none !important}"
            ".c{--ui-layer:氛围层;background:radial-gradient(circle,#fff,#000)}"
        )
        self.assertIn(16.0, d["sizes"])
        self.assertEqual([u["raw"] for u in d["unresolved_sizes"]], ["font-size:1em"])
        self.assertEqual(d["durations"], ["220ms", "0.8s"])
        self.assertEqual(set(d["delay_excluded"]), {"50ms", "0.3s", "0.08s"})
        self.assertIn("0.08s", d["delay_tokens"]["--deck-motion-stagger"])
        self.assertIn("transition: opacity 220ms ease 50ms", d["motion_decls"])
        self.assertEqual(d["motion_without_time"], [])
        self.assertTrue(d["has_radial"])
        self.assertEqual(d["radial_blocks"][0]["layer"], "氛围层")

    def test_extract_spec_sections(self):
        spec = audit.extract_spec(
            "# 视觉规范\n- 强调色：蓝\n- 记忆点：主标题\n- 主按钮：一个\n\n"
            "## 动效\n- 进场：淡入 300ms\n- 交互：悬停 120ms\n- 退场：无\n"
        )
        self.assertTrue(spec["has_accent"])
        self.assertTrue(spec["has_memory_point"])
        self.assertTrue(spec["has_cta"])
        self.assertEqual(len(spec["motion_items"]), 3)
        self.assertTrue({"进场", "交互", "退场"} <= spec["types"])


class TestAestheticsCheckers(unittest.TestCase):
    def test_color_count_requires_geom_and_skips_bad_values(self):
        self.assertEqual(audit.chk_color_count_max({"geom": None}, {"max": 1})[0], "SKIP")
        nodes = [{"color": [255, 0, 0], "bg": "bad"}, {"color": [0, 0, 255], "visible": True}]
        self.assertEqual(audit.chk_color_count_max({"geom": {"nodes": nodes}}, {"max": 1})[0], "FAIL")
        self.assertEqual(audit.chk_color_count_max({"geom": {"nodes": [{"bg": None}]}}, {"max": 1})[0], "SKIP")

    def test_contrast_roles_and_fallback(self):
        css = ".x{color:#000;background:#fff}"
        css = ":root{--x-bg:#ffffff;--x-fg:#000000;--x-fg-muted:#777777;" \
              "--x-fg-subtle:#888888;--x-accent:#333333}"
        ctx = css_ctx(css)
        self.assertEqual(audit.chk_contrast_min(ctx, {"role": "body", "min": 4.5})[0], "PASS")
        self.assertEqual(audit.chk_contrast_min(ctx, {"role": "muted", "min": 4.5})[0], "FAIL")
        self.assertEqual(audit.chk_contrast_min(ctx, {"role": "accent", "min": 3.0})[0], "PASS")
        self.assertEqual(audit.chk_contrast_min({"css": None}, {"role": "body", "min": 4.5})[0], "SKIP")
        self.assertEqual(
            audit.chk_contrast_min(css_ctx(":root{--x-fg:#000}"), {"role": "body", "min": 4.5})[0],
            "SKIP")

    def test_font_scale_count_counts_text_bearing_nodes_only(self):
        self.assertEqual(audit.chk_font_scale_count_max({}, {"max": 4})[0], "SKIP")
        nodes = [
            {"fontSize": 14, "text": "容器"},
            {"fontSize": 20, "text": "正文"},
            {"fontSize": 32, "text": ""},
            {"fontSize": 18, "visible": False, "text": "隐"},
        ]
        self.assertEqual(audit.chk_font_scale_count_max({"geom": {"nodes": nodes}}, {"max": 2})[0], "PASS")
        nodes[2]["text"] = "标题"
        self.assertEqual(audit.chk_font_scale_count_max({"geom": {"nodes": nodes}}, {"max": 2})[0], "FAIL")
        n2 = [{"fontSize": 14}, {"fontSize": 20}, {"fontSize": 30}]
        self.assertEqual(audit.chk_font_scale_count_max({"geom": {"nodes": n2}}, {"max": 2})[0], "FAIL")
        self.assertEqual(audit.chk_font_scale_count_max({"geom": {"nodes": [{"text": "x"}]}},
                                                        {"max": 2})[0], "SKIP")

    def test_font_scale_ratio_groups_and_ungrouped(self):
        p = {"min": 1.2, "max": 1.8, "group_by": "role-prefix", "min_group_size": 2}
        ok = css_ctx(":root{--deck-size-body:16px;--deck-size-body-lg:24px}")
        self.assertEqual(audit.chk_font_scale_ratio_range(ok, p)[0], "PASS")
        bad = css_ctx(":root{--deck-size-body:16px;--deck-size-body-lg:48px}")
        self.assertEqual(audit.chk_font_scale_ratio_range(bad, p)[0], "FAIL")
        named_single = css_ctx(":root{--deck-size-quote:42px;--deck-size-quote-mark:150px}")
        self.assertEqual(audit.chk_font_scale_ratio_range(named_single, p)[0], "SKIP")
        ungrouped = css_ctx(".x{font-size:16px}.y{font-size:24px}")
        st, detail = audit.chk_font_scale_ratio_range(ungrouped, p)
        self.assertEqual(st, "PASS")
        self.assertIn("未分组", detail)
        self.assertEqual(audit.chk_font_scale_ratio_range({"css": None}, p)[0], "SKIP")

    def test_palette_separation_layers_and_errors(self):
        self.assertEqual(audit.chk_palette_separation({"css": None}, {})[0], "SKIP")
        self.assertEqual(audit.chk_palette_separation(
            css_ctx(":root{--x-a:#112233;--x-b:#112233}"), {"layer_name_re": "("})[0], "SKIP")
        self.assertEqual(audit.chk_palette_separation(
            css_ctx(".x{color:#112233}"), {})[0], "SKIP")
        self.assertEqual(audit.chk_palette_separation(
            css_ctx(":root{--x-fg:#112233;--x-accent:#112234}"), {})[0], "FAIL")
        st, detail = audit.chk_palette_separation(
            css_ctx(":root{--x-bg:#ffffff;--x-bg-alt:#fefefe;--x-accent:#112233;--x-fg:#000000}"), {})
        self.assertEqual(st, "PASS")
        self.assertIn("已排除", detail)

    def test_accent_availability_is_note_never_fail(self):
        self.assertEqual(audit.chk_accent_availability({"css": None}, {})[0], "SKIP")
        low = css_ctx(":root{--x-bg:#ffffff;--x-accent:#ffff00}")
        st, detail = audit.chk_accent_availability(low, {"min_ratio": 3.0})
        self.assertEqual(st, "PASS")
        self.assertTrue(detail.startswith("NOTE:"))
        high = css_ctx(":root{--x-bg:#ffffff;--x-accent:#000000}")
        self.assertEqual(audit.chk_accent_availability(high, {"min_ratio": 3.0})[0], "PASS")

    def test_scale_conformance_all_zero_duration_and_missing(self):
        self.assertEqual(audit.chk_scale_conformance({"css": None}, {})[0], "SKIP")
        self.assertEqual(audit.chk_duration_scale_conformance({"css": None}, {})[0], "SKIP")
        zero = css_ctx(".x{transition:opacity 0s}")
        st, detail = audit.chk_duration_scale_conformance(zero, {"scale": [200.0]})
        self.assertEqual(st, "SKIP")
        self.assertIn("0ms", detail)
        bad = css_ctx(".x{transition:opacity 123ms}")
        self.assertEqual(audit.chk_duration_scale_conformance(bad, {"scale": [200.0]})[0], "FAIL")
        self.assertEqual(audit.chk_scale_conformance(css_ctx(".x{}"), {"scale": [16.0]})[0], "SKIP")
        self.assertEqual(audit._dur_to_ms("bad"), None)

    def test_spec_family_checkers(self):
        none_ctx = {"spec": None}
        self.assertEqual(audit.chk_accent_unique(none_ctx, {})[0], "SKIP")
        self.assertEqual(audit.chk_memory_point_count(none_ctx, {})[0], "SKIP")
        self.assertEqual(audit.chk_primary_cta_count(none_ctx, {})[0], "SKIP")
        self.assertEqual(audit.chk_motion_types_present(none_ctx, {"required": ["进场"]})[0], "SKIP")
        self.assertEqual(audit.chk_motion_minimal_set(none_ctx, {})[0], "SKIP")
        self.assertEqual(audit.chk_interactive_feedback_coverage(none_ctx, {})[0], "SKIP")
        self.assertEqual(audit.chk_shot_spec_present(none_ctx, {"elements": ["构图"]})[0], "SKIP")
        self.assertEqual(audit.chk_series_count_max(none_ctx, {})[0], "SKIP")
        spec = audit.extract_spec("# 规范\n- 强调色：蓝\n- 记忆点：主标题\n- 主按钮：一\n- 点击：反馈\n"
                                  "- 系列：3\n## 动效\n- 进场：淡入 300ms\n")
        ctx = {"spec": spec}
        self.assertEqual(audit.chk_accent_unique(ctx, {})[0], "PASS")
        self.assertEqual(audit.chk_memory_point_count(ctx, {})[0], "PASS")
        self.assertEqual(audit.chk_primary_cta_count(ctx, {})[0], "PASS")
        self.assertEqual(audit.chk_interactive_feedback_coverage(ctx, {})[0], "PASS")
        self.assertEqual(audit.chk_series_count_max(ctx, {})[0], "PASS")
        self.assertEqual(audit.chk_motion_types_present(ctx, {"required": ["进场"]})[0], "PASS")
        self.assertEqual(audit.chk_motion_types_present(ctx, {"required": ["退场"]})[0], "FAIL")
        self.assertEqual(audit.chk_motion_minimal_set(ctx, {})[0], "PASS")
        self.assertEqual(audit.chk_shot_spec_present(ctx, {"elements": ["构图"]})[0], "FAIL")
        self.assertEqual(audit.chk_shot_spec_present(ctx, {})[0], "FAIL")
        self.assertEqual(audit.chk_shot_spec_present(ctx, {"elements": ["未知项"]})[0], "FAIL")
        self.assertEqual(audit.chk_motion_minimal_set({"spec": audit.extract_spec("无条目")}, {})[0],
                         "FAIL")

    def test_motion_and_radial_checks_extra_branches(self):
        self.assertEqual(audit.chk_motion_has_duration({"css": None}, {})[0], "SKIP")
        ctx = css_ctx(".x{transition:opacity 220ms;}\n.y{animation:slide;}")
        st, detail = audit.chk_motion_has_duration(ctx, {"coverage": 1.0})
        self.assertEqual(st, "FAIL")
        self.assertEqual(audit.chk_motion_has_duration(ctx, {"coverage": 0.5})[0], "PASS")
        self.assertEqual(audit.chk_skeleton_no_radial({"css": None}, {})[0], "SKIP")
        self.assertEqual(audit.chk_skeleton_no_radial(css_ctx(".x{color:#000}"), {})[0], "PASS")
        self.assertEqual(audit.chk_easing_discipline({"css": None}, {})[0], "SKIP")
        self.assertEqual(audit.chk_no_glow_effects({"css": None}, {})[0], "SKIP")
        self.assertEqual(audit.chk_infinite_motion_guard({"css": None}, {})[0], "SKIP")


class TestAestheticsFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.rubric = audit.mini_yaml_load(RUBRIC.read_text(encoding="utf-8"))

    def test_overrides_validation_and_apply(self):
        base = [{"id": "G1", "check": "color_count_max", "params": {"max": 6},
                 "applies_to": ["ui"]}]

        def one(ov):
            return audit.apply_overrides(base, ov)

        _out, _ap, probs = one([None])
        self.assertTrue(any("对象" in p for p in probs))
        _out, _ap, probs = one([{"id": "G1", "params": {"max": "x"}, "reason": "待定"}])
        self.assertTrue(any("占位" in p for p in probs))
        _out, _ap, probs = one([{"id": "G1", "params": {"bogus": 1}, "reason": "实因"}])
        self.assertTrue(any("bogus" in p for p in probs))
        _out, _ap, probs = one([{"id": "G1", "reason": "空覆盖"}])
        self.assertTrue(any("空覆盖" in p for p in probs))
        _out, _ap, probs = one([{"id": "NOPE", "params": {"max": 1}, "reason": "实因"}])
        self.assertTrue(any("不存在的判据" in p for p in probs))
        _out, _ap, probs = one([{"id": "G1", "params": {"max": "str"}, "reason": "实因"}])
        self.assertTrue(any("应为数值" in p for p in probs))
        out, applied, probs = one([
            {"id": "G1", "params": {"max": 3}, "applies_to": ["ppt"], "reason": "实因"}])
        self.assertEqual(out[0]["params"]["max"], 3)
        self.assertEqual(out[0]["applies_to"], ["ppt"])
        self.assertEqual(probs, [])
        self.assertEqual(applied[0]["keys"], ["params", "applies_to"])

    def test_audit_rubric_ok_and_mismatch(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(audit.audit_rubric(self.rubric), 0)
        bad = {"criteria": [
            {"id": "X1", "judgeability": "manual", "check": "color_count_max"},
            {"id": "X2", "judgeability": "machine", "check": None},
            {"id": "X3", "judgeability": "machine", "check": "missing_impl"},
            {"id": "X4", "judgeability": "spec", "check": "color_count_max"},
            {"id": "X5", "judgeability": "machine", "check": "color_count_max",
             "applies_to": ["bogus"]},
            {"id": "X6", "judgeability": "machine", "check": "color_count_max",
             "params": {"max": "str", "unknown": 1}},
        ]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(audit.audit_rubric(bad), 1)
        text = buf.getvalue()
        for token in ("X1", "X2", "X3", "X4", "X5", "X6", "悬空参数"):
            self.assertIn(token, text)

    def test_run_with_css_spec_geom_and_json(self):
        css = self.dir / "a.css"
        css.write_text(":root{--x-bg:#fff;--x-fg:#000;--x-accent:#000}body{color:#000}",
                       encoding="utf-8")
        spec = self.dir / "spec.md"
        spec.write_text("# 规范\n- 强调色：蓝\n- 记忆点：标题\n", encoding="utf-8")
        geom = self.dir / "g.json"
        geom.write_text(json.dumps({"nodes": [
            {"i": 0, "tag": "div", "rect": {"x": 0, "y": 0, "w": 100, "h": 100},
             "visible": True, "color": [0, 0, 0], "bg": [255, 255, 255], "bgAlpha": 0.0},
            {"i": 1, "tag": "p", "text": "文字", "rect": {"x": 1, "y": 1, "w": 10, "h": 10},
             "visible": True, "fontSize": 16, "bgAlpha": None},
        ]}), encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = audit.run(self.rubric, str(css), str(spec), "ui", False, str(geom), None, None)
        self.assertIn(rc, (0, 1))
        self.assertIn("结果：", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = audit.run(self.rubric, str(css), None, "ppt", True, None,
                           [{"id": "G1", "params": {"max": 9}, "reason": "实因"}], None)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["tool"], "check_aesthetics.py")
        self.assertIn("overrides_applied", data)
        self.assertEqual(rc, 1 if data["fail"] or data["override_problems"] else 0)

    def test_scale_from_cli_and_run(self):
        src = self.dir / "tokens.css"
        src.write_text(":root{--ui-font-size-sm:13px;--ui-font-size-md:14px;"
                       "--ui-duration-fast:140ms}", encoding="utf-8")
        target = self.dir / "target.css"
        target.write_text(".x{font-size:13px;transition:opacity 140ms}", encoding="utf-8")
        ov, info, probs = audit.build_scale_overrides([], [str(src)], target)
        self.assertEqual({o["id"] for o in ov}, {"G12", "G13"})
        self.assertEqual(info["sizes"], [13.0, 14.0])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = audit.run(self.rubric, str(target), None, "ui", True, None, None, [str(src)])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["scale_from"]["sources"], [str(src)])

    def test_batch_directory_json_csv_and_empty(self):
        d = self.dir / "css"
        d.mkdir()
        (d / "a.css").write_text(":root{--x-bg:#fff;--x-fg:#000}.a{color:#000}", encoding="utf-8")
        (d / "b.css").write_text(":root{--x-bg:#fff;--x-fg:#000}.b{color:#000}", encoding="utf-8")
        out_csv = self.dir / "out.csv"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = audit.batch(self.rubric, str(d), "ui", False, str(out_csv), [], None)
        self.assertIn(rc, (0, 1))
        self.assertTrue(out_csv.is_file())
        self.assertIn("逐判据统计", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = audit.batch(self.rubric, str(d), "ui", True, None, [], None)
        data = json.loads(buf.getvalue())
        self.assertEqual(len(data["targets"]), 2)
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            self.assertEqual(audit.batch(self.rubric, str(d / "*.nope"), None), 2)

    def test_main_error_paths_and_cli(self):
        rc, _out, err = run_main(["--rubric", str(self.dir / "nope.yaml"), "--self-test"])
        self.assertEqual(rc, 2)
        self.assertIn("不存在", err)
        rc, out, _ = run_main(["--rubric", str(RUBRIC), "--self-test"])
        self.assertEqual(rc, 0)
        self.assertIn("解析器自检", out)
        rc, _out, err = run_main(["--rubric", str(RUBRIC)])
        self.assertEqual(rc, 2)
        self.assertIn("至少提供", err)
        css = self.dir / "m.css"
        css.write_text(".x{color:#000}", encoding="utf-8")
        rc, out, _ = run_main(["--rubric", str(RUBRIC), "--css", str(css), "--product", "ui"])
        self.assertIn(rc, (0, 1))
        self.assertIn("结果：", out)
        rc, out, _ = run_main(["--rubric", str(RUBRIC), "--audit"])
        self.assertEqual(rc, 0)
        self.assertIn("一致性审计", out)
        ov = self.dir / "ov.json"
        ov.write_text(json.dumps([{"id": "G1", "params": {"max": 8}, "reason": "实测"}],
                                 ensure_ascii=False), encoding="utf-8")
        rc, out, _ = run_main(["--rubric", str(RUBRIC), "--css", str(css),
                               "--override-file", str(ov), "--json"])
        self.assertIn("overrides_applied", json.loads(out))


if __name__ == "__main__":
    unittest.main()
