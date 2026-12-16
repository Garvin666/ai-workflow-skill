"""命令帮助契约与不完整帮助的反例。"""
import ast
import tempfile
import unittest
from pathlib import Path

from tests import support
import iface_lint


class TestInterfaceHelp(unittest.TestCase):
    def test_all_commands_have_help(self):
        infos = iface_lint.scan_all(support.SCRIPTS)
        self.assertGreaterEqual(len(infos), 41)
        self.assertEqual({k: v["args_without_help"] for k, v in infos.items()
                          if v["args_without_help"]}, {})

    def test_formatted_help_is_recognized_without_evaluation(self):
        source = """p.add_argument('--limit', help=f'上限 {LIMIT}')
p.add_argument('--branch', help='分支 %s' % DEFAULT)
p.add_argument('path', help='输入路径')"""
        info = iface_lint._scan_parser_ast(ast.parse(source))
        self.assertEqual(info["nohelp"], [])
        self.assertEqual(info["args"], ["--limit", "--branch"])

    def test_missing_blank_and_unknown_help_fail(self):
        source = """p.add_argument('path')
p.add_argument('--empty', help=' ')
p.add_argument('--unknown', help=call())
p.add_argument('--bad', help=f'{value}')"""
        info = iface_lint._scan_parser_ast(ast.parse(source))
        self.assertEqual(set(info["nohelp"]), {"path", "--empty", "--bad", "--unknown"})

    def test_c3b_is_blocking_even_when_another_subcommand_has_help(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts/demo.py").write_text("""import argparse
def main():
    parser = argparse.ArgumentParser(description='demo')
    sub = parser.add_subparsers()
    sub.add_parser('a').add_argument('--id', help='样本编号')
    sub.add_parser('b').add_argument('--id')
if __name__ == '__main__':
    main()
""", encoding="utf-8")
            rows = [r for r in iface_lint.check(root) if r[1].startswith("C3b")]
            self.assertEqual(rows[0][0], "FAIL")
            self.assertIn("--id", rows[0][2])
