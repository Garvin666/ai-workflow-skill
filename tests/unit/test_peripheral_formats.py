"""小型离线样例覆盖文档读取与矢量检查。"""
import tempfile
import unittest
from pathlib import Path

from tests import support  # noqa: F401
import check_vector_export as vector
import office_io


class TestOffice(unittest.TestCase):
    def test_pages_clip_out_of_range_and_keep_requested_order(self):
        self.assertEqual(office_io._parse_pages("4,1-2,9", 4), [3, 0, 1])
        self.assertEqual(office_io._parse_pages(None, 3), [0, 1, 2])

    def test_invalid_range_is_rejected(self):
        with self.assertRaises(ValueError):
            office_io._parse_pages("1-X", 2)

    def test_csv_encoding_limit_and_quoted_comma(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "rows.csv"
            for enc in ("utf-8-sig", "gbk"):
                file.write_bytes('名称,"数,值"\n甲,1\n'.encode(enc))
                self.assertEqual(office_io._read_csv(str(file), 1), [["名称", "数,值"]])


class TestVector(unittest.TestCase):
    def test_nonembedded_type3_trips_both_checks(self):
        counts = vector.classify_fonts([("", "Type 3", "Font"), ("ttf", "TrueType", "Other")])
        self.assertEqual((counts["type3"], counts["not_embedded"]), (1, 1))

    def test_missing_expected_size_is_not_a_pass_for_size(self):
        info = dict(pages=1, w_pt=100, h_pt=60, fonts=[], text_chars=20)
        result = vector.judge_pdf(info, expect_pt=None, allow_pages=1, min_chars=20)
        self.assertIsNone(result["checks"]["页面尺寸符合图幅"])
        self.assertTrue(result["checks"]["文本可提取"])

    def test_page_and_text_limit_fail_independently(self):
        info = dict(pages=2, w_pt=100, h_pt=60, fonts=[], text_chars=19)
        result = vector.judge_pdf(info, expect_pt=(100, 60), allow_pages=1, min_chars=20)
        self.assertEqual(set(result["fails"]), {"单页", "文本可提取"})

    def svg(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "fixture.svg"
            file.write_text(data, encoding="utf-8")
            return vector.judge_svg(file, expect=(100, 60))

    def test_inline_bitmap_fails_vector_check(self):
        result = self.svg('<svg viewBox="0 0 100 60"><image href="data:image/png;base64,YQ=="/></svg>')
        self.assertEqual((result["verdict"], result["raster_images"]), ("FAIL", 1))

    def test_invalid_xml_or_dimensions_report_failure(self):
        for value in ("<svg", '<svg viewBox="0 0 bad 60"/>', '<svg viewBox="0 0 10 60"/>'):
            with self.subTest(svg=value):
                self.assertEqual(self.svg(value)["verdict"], "FAIL")

    def test_pure_vector_passes(self):
        self.assertEqual(self.svg('<svg viewBox="0 0 100 60"><rect/></svg>')["verdict"], "PASS")
