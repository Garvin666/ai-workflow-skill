"""可选 office 依赖已安装时，在临时目录执行真实文件往返。"""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests import support  # noqa: F401
import office_io


class TestOfficeFiles(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def call(self, fn, **kwargs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fn(SimpleNamespace(**kwargs))
        return out.getvalue()

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "office 组缺 openpyxl")
    def test_short_read_sheet_name_precedence_and_release(self):
        source = self.root / "sheets.json"
        source.write_text(json.dumps([{"name": "first", "rows": [["A"], ["B"]]},
                                      {"name": "0", "rows": [["数字表名"], ["末行"]]}]), encoding="utf-8")
        target = self.root / "table.xlsx"
        self.call(office_io.cmd_excel_write, file=str(target), rows=str(source),
                  sheet=None, widths=None, no_format=True)
        for sheet, value in [(None, "A"), ("0", "数字表名"), ("1", "数字表名")]:
            text = self.call(office_io.cmd_excel_read, file=str(target), sheet=sheet,
                             fmt="json", max_rows=1)
            self.assertEqual(json.loads(text), [[value]])
        with self.assertRaises(KeyError):
            self.call(office_io.cmd_excel_read, file=str(target), sheet="missing",
                      fmt="json", max_rows=1)
        # Windows 打开着的工作簿无法改名。
        target.rename(self.root / "closed.xlsx")

    @unittest.skipUnless(importlib.util.find_spec("docx"), "office 组缺 python-docx")
    def test_word_title_and_paragraph_limit(self):
        source = self.root / "source.txt"
        source.write_text("第一段\n第二段", encoding="utf-8")
        target = str(self.root / "sample.docx")
        self.call(office_io.cmd_word_write, file=target, text=str(source), title="标题")
        text = self.call(office_io.cmd_word_read, file=target, max_para=2)
        self.assertEqual(text.splitlines(), ["标题", "第一段"])

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "office 组缺 pypdf")
    def test_pdf_merge_page_order_and_extract(self):
        from pypdf import PdfWriter, PdfReader

        inputs = []
        for width in (200, 300):
            path = self.root / f"{width}.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=width, height=500)
            with path.open("wb") as stream:
                writer.write(stream)
            writer.close()
            inputs.append(str(path))
        merged = str(self.root / "merged.pdf")
        self.call(office_io.cmd_pdf_merge, inputs=inputs, out=merged)
        reader = PdfReader(merged)
        self.assertEqual([float(page.mediabox.width) for page in reader.pages], [200, 300])
        dest = self.root / "extracted.txt"
        self.call(office_io.cmd_pdf_extract, file=merged, pages="2", out=str(dest))
        self.assertEqual(dest.read_text(encoding="utf-8-sig"), "")
