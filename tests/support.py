# -*- coding: utf-8 -*-
"""测试公共夹具：技能根定位 / 子进程调用 / 临时工作区与计划构造 / 进程内调用捕获。

约定：所有测试只写系统临时目录（`tempfile.TemporaryDirectory`），不碰母本与工作区。
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
CHECKS = SCRIPTS / "checks.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

BASE_META = {
    "任务": "仓内测试夹具",
    "任务层级": "L1",
    "验证信号": "最小可校验计划",
    "创建时间": "2026-12-15 22:00",
}


def run_py(args, *, cwd=None, timeout=300):
    """子进程运行 python -u；返回 CompletedProcess（文本 utf-8）。

    固定注入 PYTHONDONTWRITEBYTECODE=1：测试用的干净安装目录/工作区不得因调用 CLI 而出现
    `__pycache__`（否则「干净安装布局」断言依赖测试执行顺序，CI 未设该环境变量时必红）。
    """
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-u"] + [str(a) for a in args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, cwd=None if cwd is None else str(cwd), env=env,
    )


def make_workspace(base: Path | None = None) -> Path:
    """临时工作区：`<tmp>/ws`，含 `tasks/` 与共享夹具目录 `tasks/fixture/`。"""
    ws = Path(base) if base else Path(tempfile.mkdtemp(prefix="aiwf_test_ws_"))
    (ws / "tasks" / "fixture").mkdir(parents=True, exist_ok=True)
    return ws


def write_plan(ws: Path, name: str, meta: dict | None = None, steps: list | None = None,
               files: dict | None = None) -> Path:
    """在 ws/tasks/<name>/plan.yaml 写一份计划；files 落到 ws/tasks/fixture/ 供交付物对账。"""
    task = ws / "tasks" / name
    task.mkdir(parents=True, exist_ok=True)
    support = ws / "tasks" / "fixture"
    support.mkdir(parents=True, exist_ok=True)
    for rel, content in (files or {}).items():
        p = support / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")
    full_meta = dict(BASE_META)
    full_meta.update({"任务": name, "工作区根": ws.as_posix()})
    full_meta.update(meta or {})
    for k in [k for k, v in full_meta.items() if v is None]:
        full_meta.pop(k)
    steps = steps if steps is not None else [
        {"id": "1", "做什么": "夹具步骤", "验证方式": "ok", "状态": "完成",
         "交付物": "tasks/fixture/out.md"}]
    if steps and files is None and any("out.md" in str(s.get("交付物", "")) for s in steps):
        (support / "out.md").write_text("# out\n", encoding="utf-8", newline="\n")
    plan = {"meta": full_meta, "steps": steps}
    pp = task / "plan.yaml"
    pp.write_text(yaml.safe_dump(plan, allow_unicode=True, sort_keys=False),
                  encoding="utf-8", newline="\n")
    return pp


def run_plan_inproc(plan: Path, base: Path):
    """进程内等价于 `checks.py plan`：清结果 → check_plan → 渲染，返回 (rc, stdout)。"""
    import checks
    import checks_core

    checks_core.results.clear()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = checks.check_plan(plan, base)
        if isinstance(code, int):
            code = checks._emit_results("=== ai-workflow 计划对账 ===", summary=True, code=code)
    return code, buf.getvalue()
