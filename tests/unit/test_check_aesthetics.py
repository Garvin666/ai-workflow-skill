"""渲染色、前景回退、阈值与覆盖理由。"""
import unittest

from tests import support  # noqa: F401
import check_aesthetics as audit


class TestAesthetics(unittest.TestCase):
    def contrast(self, **colors):
        return audit.chk_contrast_min(
            {"css": {"variables": colors}}, {"role": "primary", "min": 21})[0]

    def test_missing_primary_falls_back_to_accent_at_threshold(self):
        self.assertEqual(self.contrast(accent="#000", bg="#fff"), "PASS")

    def test_actual_primary_takes_precedence(self):
        self.assertEqual(self.contrast(primary="#ddd", accent="#000", bg="#fff"), "FAIL")

    def test_missing_background_is_not_a_pass(self):
        self.assertEqual(self.contrast(primary="#000"), "SKIP")

    def test_visible_colors_are_deduplicated(self):
        red, blue = [255, 0, 0], [0, 0, 255]
        nodes = [{"color": red, "bg": red}, {"color": blue, "visible": False}]
        ctx = {"geom": {"nodes": nodes}}
        self.assertEqual(audit.chk_color_count_max(ctx, {"max": 1})[0], "PASS")
        nodes[1]["visible"] = True
        self.assertEqual(audit.chk_color_count_max(ctx, {"max": 1})[0], "FAIL")

    def test_unjustified_override_reported_without_mutating_source(self):
        original = [{"id": "G1", "check": "color_count_max", "params": {"max": 6}}]
        _, _, errors = audit.apply_overrides(original, [{"id": "G1", "params": {"max": 7}}])
        self.assertTrue(any("reason" in e for e in errors))
        self.assertEqual(original[0]["params"], {"max": 6})
