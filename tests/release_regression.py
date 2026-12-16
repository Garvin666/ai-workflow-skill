# -*- coding: utf-8 -*-
"""发布回归统一入口（本地与 CI 共用）。

把分散的复验命令收口成一条可重复执行的门禁：

    python tests/release_regression.py
    python tests/release_regression.py --out regression-report.json
    python tests/release_regression.py --copies-root E:/ChatGPT/知识库
    python tests/release_regression.py --external-skill ppt-master \
        --external-lock ../.vendor/ppt-master.lock.json

默认只跑仓内可移植五步（不依赖本机宿主目录），供 GitHub Actions 等 CI 直接调用；
宿主侧的副本一致性与外部技能锁核验通过显式参数追加。退出码：0 全部通过／1 有失败／2 用法错误。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ensure_utf8_stdio() -> None:
    """非 CJK Windows 控制台（如 cp1252）下也能安全打印中文摘要与失败输出。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_ensure_utf8_stdio()


def build_steps(skill_dir: Path, copies_root: str | None = None,
                external_skill: str | None = None, external_lock: str | None = None,
                ppt_skill: str | None = None) -> list[dict]:
    """构造待执行步骤（名称 + 命令参数，解释器由调用时注入 sys.executable）。"""
    steps = [
        {"name": "unit-tests", "argv": [str(ROOT / "tests/run_all.py")]},
        {"name": "help-render", "argv": [str(ROOT / "tests/check_help.py")]},
        {"name": "skill-check", "argv": [str(ROOT / "scripts/checks.py"), "skill", "--skill-dir", str(skill_dir)]},
        {"name": "gendocs-check", "argv": [str(ROOT / "scripts/checks.py"), "gendocs", "--check", "--skill-dir", str(skill_dir)]},
        {"name": "iface-lint", "argv": [str(ROOT / "scripts/iface_lint.py"), "--check"]},
    ]
    if copies_root:
        steps.append({"name": "verify-copies",
                      "argv": [str(ROOT / "scripts/verify_copies.py"), "--root", copies_root]})
    if external_skill and external_lock:
        steps.append({"name": "external-skill-lint",
                      "argv": [str(ROOT / "scripts/external_skill_lint.py"), "--skill", external_skill,
                               "--lock", external_lock, "--verify-lock"]})
    if ppt_skill:
        steps.append({"name": "ppt-regression",
                      "argv": [str(ROOT / "tests/ppt_regression.py"), "--ppt-skill", str(ppt_skill),
                               "--phase", "all"]})
    return steps


def run_steps(steps: list[dict], *, cwd: Path = ROOT, runner=subprocess.run,
              timeout: int = 900) -> dict:
    """逐条执行；runner 可注入以便单测。返回含 results/status 的摘要字典。"""
    results = []
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    for step in steps:
        cmd = [sys.executable, "-u"] + step["argv"]
        t0 = time.perf_counter()
        try:
            proc = runner(cmd, cwd=str(cwd), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, env=env)
            rc = proc.returncode
            tail = ((proc.stdout or "") + (proc.stderr or ""))[-1200:]
        except Exception as exc:  # 超时/启动失败等一律记为失败（fail-closed）
            rc = None
            tail = f"{type(exc).__name__}: {exc}"
        elapsed = round(time.perf_counter() - t0, 3)
        ok = rc == 0
        results.append({"name": step["name"], "ok": ok, "rc": rc, "elapsed_s": elapsed,
                        "tail": tail})
        print(f"[{'PASS' if ok else 'FAIL'}] {step['name']} rc={rc} {elapsed:.2f}s", flush=True)
        if not ok:
            print(tail, flush=True)
    failed = sum(1 for r in results if not r["ok"])
    return {"schema": "aiwf-release-regression/1", "root": str(cwd),
            "status": "passed" if failed == 0 else "failed",
            "total": len(results), "failed": failed, "results": results}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ai-workflow 发布回归统一入口")
    ap.add_argument("--skill-dir", default=str(ROOT), help="技能目录（默认本仓根）")
    ap.add_argument("--copies-root", help="额外校验宿主副本一致性（verify_copies --root）")
    ap.add_argument("--external-skill", help="额外校验外部技能锁（需同时给 --external-lock）")
    ap.add_argument("--external-lock", help="外部技能锁文件路径")
    ap.add_argument("--ppt-skill", help="可选：追加运行 tests/ppt_regression.py（需 ppt-master 目录）")
    ap.add_argument("--out", help="把 JSON 摘要写入该路径")
    ap.add_argument("--list", action="store_true", help="只列出步骤不执行")
    args = ap.parse_args(argv)
    if bool(args.external_skill) != bool(args.external_lock):
        print("[FAIL] --external-skill 与 --external-lock 必须同时提供", file=sys.stderr)
        return 2
    steps = build_steps(Path(args.skill_dir), args.copies_root, args.external_skill,
                        args.external_lock, args.ppt_skill)
    if args.list:
        for s in steps:
            print(s["name"])
        return 0
    summary = run_steps(steps)
    if args.out:
        Path(args.out).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8", newline="\n")
    print(f"=== 发布回归：status={summary['status']} total={summary['total']} failed={summary['failed']} ===")
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
