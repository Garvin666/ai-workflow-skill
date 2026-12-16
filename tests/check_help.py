"""离线渲染每个帮助页。运行 python tests/check_help.py，返回可归档的 JSON。"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

from tests import support
import iface_lint


def main():
    # 两处 add_parser(name) 通过循环生成，静态扫描仅记录常量名。
    extra = {"laya_ensure.py": {"check", "status"},
             "memory_handoff.py": {"stats", "index"}}
    targets = []
    for name, info in iface_lint.scan_all(support.SCRIPTS).items():
        targets.append((name,))
        targets.extend((name, sub) for sub in sorted(set(info["subcommands"]) | extra.get(name, set())))

    def render(target):
        script, *subs = target
        with tempfile.TemporaryDirectory() as temp:
            result = support.run_py([support.SCRIPTS / script, *subs, "--help"], cwd=temp, timeout=60)
        ok = result.returncode == 0 and "usage:" in result.stdout.lower()
        return {"command": " ".join(target), "exit": result.returncode, "ok": ok,
                "detail": "" if ok else (result.stderr or result.stdout)[-500:]}

    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(render, targets))
    failed = sum(not item["ok"] for item in rows)
    print(json.dumps({"total": len(rows), "failed": failed, "pages": rows},
                     ensure_ascii=False, indent=2))
    return int(bool(failed) or not rows)


if __name__ == "__main__":
    raise SystemExit(main())
