# -*- coding: utf-8 -*-
"""内容校验工具的子进程适配（v4.53.0 / 架构评估 P1-3：内容工具进包）。

从 `checks_judges._aesthetic_invoke` / `_humanize_invoke` 抽出的**子进程调用**部分：
组装命令行、执行、解析 `--json` 输出，返回 `(exit, payload_or_None, raw)`。
**fail-closed**：启动失败/超时/非 JSON 输出一律不当作通过（payload=None 由判据侧处置）。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def invoke_json(cmd: list[str], timeout: int = 120):
    """执行外部命令并解析 stdout JSON；异常/超时/坏 JSON 返回 (127|rc, None, raw)。"""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, None, f"{type(exc).__name__}: {exc}"
    raw = (p.stdout or "") + (p.stderr or "")
    try:
        return p.returncode, json.loads(p.stdout), raw
    except (ValueError, TypeError):
        return p.returncode, None, raw


def aesthetic_invoke(tool: Path, rubric: Path, css: Path, product: str,
                     geom: Path | None = None, scale_from: list | None = None):
    """实跑审美校验器，返回 `(exit, payload_or_None, raw)`。

    `geom`（可选渲染色 JSON）/ `scale_from`（可选声明刻度源 CSS 列表）缺省时不传对应参数
    —— R1-R3 / G12-G13 由判据侧如实报 SKIP（「未检测」不是「通过」）。
    """
    cmd = [sys.executable, str(tool), "--rubric", str(rubric), "--css", str(css),
           "--product", product, "--json"]
    if geom is not None:
        cmd += ["--geom", str(geom)]
    for _s in scale_from or []:
        cmd += ["--scale-from", str(_s)]
    return invoke_json(cmd)


def humanize_invoke(tool: Path, rubric: Path, text: Path | None = None,
                    gate: bool = False, diff: tuple | None = None):
    """实跑 AI 味校验器，返回 `(exit, payload_or_None, raw)`。

    `diff=(before, after)` 时跑 `--diff-fidelity`（保真比对）；否则跑 `--text <产物> --gate`。
    两者都带 `--json`，便于调用侧读结构化结果而不解析人读文本。
    """
    cmd = [sys.executable, str(tool)]
    if diff is not None:
        cmd += ["--diff-fidelity", str(diff[0]), str(diff[1]), "--json"]
    else:
        cmd += ["--text", str(text), "--rubric", str(rubric), "--json"]
        if gate:
            cmd += ["--gate"]
    return invoke_json(cmd)
