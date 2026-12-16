# -*- coding: utf-8 -*-
"""[自研工具] aiwf.application.lifecycle —— CLI 生命周期辅助（v5.0.0 自 `scripts/checks.py` 迁出）。

包含：命令行参数树（`build_parser`）、统一结果输出（`emit_results`，按登记顺序渲染诊断 +
结果行）、`plan --json` 的结构化输出流程（`run_plan_json`）、契约表 → 文档生成块（`cmd_gendocs`）。
只依赖 `aiwf.*` 与标准库；`checks.py` 只保留解析入口与子命令分派。

仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/application/lifecycle.py
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
from pathlib import Path

from aiwf.application import docgen as _docgen
from aiwf.application.check_plan import check_plan, plan_result_payload
from aiwf.contracts import ContractError
from aiwf.contracts.diagnostics import DiagnosticCollector
from aiwf.contracts.specs import (
    DEFAULT_SKILL_DIR,
    MARKS,
    VALID_FUSE,
    VALID_STATUS,
    VALID_TRIGGER,
)
from aiwf.domain import artifacts
from aiwf.domain.plan_helpers import _require_yaml
from aiwf.domain.trace import TRACE_OUTCOMES
from aiwf.validation import engine as _vengine
from aiwf.validation.context import state as _state

_fail = _vengine.fail
_ok = _vengine.ok
_result_line = _vengine.result_line


def build_parser() -> argparse.ArgumentParser:
    """命令行参数树（沿用既有子命令、选项和默认值，v5.0.2 补齐帮助文本）。"""
    ap = argparse.ArgumentParser(description="ai-workflow 自检工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("skill", help="技能自身完整性自检")
    p.add_argument("--skill-dir", default=str(DEFAULT_SKILL_DIR), help="技能根目录，包含 SKILL.md、references 和 assets")

    p = sub.add_parser("gendocs", help="契约表 → 文档生成块（SKILL.md 模式索引 / data-model 契约摘要，幂等）")
    p.add_argument("--skill-dir", default=str(DEFAULT_SKILL_DIR), help="技能根目录，包含 SKILL.md、references 和 assets")
    p.add_argument("--check", action="store_true", help="只比对不写盘（漂移 rc=1）")

    p = sub.add_parser("visibility", help="技能可见性双开关比对（防假复位 / 跨数据家不一致，只 WARN）")
    # 本文件在 scripts/aiwf/application/ 下：parents[3] 为技能根、parents[4] 为 skills/（与 v4.54.0 checks.py 的 parent×3 等值）
    p.add_argument("--skills-dir", default=str(Path(__file__).resolve().parents[4]),
                   help="技能库根目录（默认按本文件位置反推，即 skills/）")
    p.add_argument("--home", action="append",
                   help="数据家目录（可重复；默认 $CODEBUDDY_CONFIG_DIR + 同族 */.workbuddy）")

    p = sub.add_parser("plan", help="计划校验 + Anti-drop 对账")
    p.add_argument("target", help="plan.yaml 路径或任务目录")
    p.add_argument("--base", default=str(Path.cwd()), help="相对路径解析基准（默认当前目录）")
    p.add_argument("--phase", choices=("final", "pre-clean"), default="final",
                   help="校验阶段：final（默认，完整要求）/ pre-clean（仅允许 meta.清理 缺省，"
                        "供清理器 T3 门禁使用；若已填写仍校验合法性）")
    p.add_argument("--json", action="store_true",
                   help="输出结构化 JSON（协议 aiwf-result/1：诊断/汇总/阻断数/计划摘要/交付物清单）")

    p = sub.add_parser("status", help="工作区任务总览（含交付物完成度与归档建议）")
    p.add_argument("--workspace", default=str(Path.cwd()), help="工作区根目录（含 tasks/）")
    p.add_argument("--archive-days", type=int, default=30, help="超过该天数未改动则建议归档（默认 30）")
    p.add_argument("--max-tasks", type=int, default=10, help="任务目录数超过该值则提示归档（默认 10）")
    p.add_argument("--light", action="store_true", help="轻量模式：仅统计 meta/步数/状态，跳过逐交付物 exists 检查（N6）")

    p = sub.add_parser("mark", help="更新 plan.yaml 的步骤状态与/或 meta 熔断状态（替代手工编辑）")
    p.add_argument("plan", help="plan.yaml 路径或任务目录")
    p.add_argument("step_id", nargs="?", help="步骤 id（只改熔断状态时可省略）")
    p.add_argument("status", nargs="?", choices=VALID_STATUS, help="该步骤的新状态")
    p.add_argument("--fuse", choices=VALID_FUSE,
                   help="设置 meta.熔断状态；复位填『正常』（须与步骤状态一并复位，见 _check_fuse）")
    p.add_argument("--batch", help="批量文件：每行 `<step_id> <status>`（空行/# 忽略）；一次性落盘，避免 N 步 N 次重写（N7）")
    p.add_argument("--no-trace", action="store_true",
                   help="不自动追加 trace（缺省会自动写一行，含 ts_epoch 与 gap_ms；"
                        "建议 1／2026-11-25：耗时不再靠自报）")

    p = sub.add_parser("decide", help="追加一条能力决策记录到 meta.决策记录（自主决策层留痕，v3.0.0）")
    p.add_argument("plan", help="plan.yaml 路径或任务目录")
    p.add_argument("--point", required=True, help="决策点：这一步缺什么/要决定什么（方法选用不记录步骤名，故必填）")
    p.add_argument("--basis", help="依据：一句话判据（说不出可验证收益就别引入）；--from-method-select 时可省略")
    p.add_argument("--capability", help="能力类：知识/算力/事实/手脚（支持「+」组合）；--from-method-select 时可省略（校验走 _capability_ok，故不设 argparse choices）")
    p.add_argument("--choice", help="选择：实际引入的具体手段；--from-method-select 时可省略")
    p.add_argument("--from-method-select", nargs="?", const=-1, type=int, default=None,
                   help="v4.4.0：从 meta.方法选用 列表推导 能力类/选择/依据；缺省取最新一条，传正整数为 1-based 序号")

    p = sub.add_parser("revise", help="追加一条计划修订到 meta.计划修订（重规划留痕）")
    p.add_argument("plan", help="plan.yaml 路径或任务目录")
    p.add_argument("--trigger", required=True, choices=VALID_TRIGGER, help="触发编号：R1–R6")
    p.add_argument("--change", required=True, help="变化摘要（改了什么）")
    p.add_argument("--unchanged", help="未变部分（已完成步骤是否受影响）")

    p = sub.add_parser("selftool", help="追加一条自研工具/技能登记到 meta.自研工具（公开留痕，v3.1.0）")
    p.add_argument("plan", help="plan.yaml 路径或任务目录")
    p.add_argument("--name", required=True, help="名称：工具/技能叫什么")
    p.add_argument("--purpose", required=True, help="用途：一句话，它做什么")
    p.add_argument("--scenario", required=True, help="适用场景：什么情况该用；什么情况不该用")
    p.add_argument("--repo", required=True, help="仓库链接：http(s) 真实地址；尚未推送时填『待推送』（交付前须回填）")

    p = sub.add_parser("trace", help="追加一条执行 trace（v4.0.0 / U3：补 plan.yaml 缺失的时序）")
    p.add_argument("plan", help="plan.yaml 路径或任务目录")
    p.add_argument("--step", help="步骤 id（--replay 时不需要）")
    p.add_argument("--action", default="", help="本步动作摘要")
    p.add_argument("--command", default="", help="实际执行的命令（避免与子命令名 cmd 冲突，故拼全）")
    p.add_argument("--result", default="", help="结果摘要")
    p.add_argument("--elapsed", type=float, help="耗时（秒）")
    p.add_argument("--note", default="", help="执行备注（v4.1.0：反思重试时填根因·调整摘要）")
    p.add_argument("--attempt", type=int, help="重试轮次（v4.1.0：action=retry 时填第几轮）")
    p.add_argument("--round", type=int, dest="round_no",
                   help="loop 轮次（v4.50.0：action=loop 时填第几轮，≥1）")
    # v4.47.0 / P2：四个可选计量字段（供月度协同健康度聚合）
    p.add_argument("--duration-ms", type=int, dest="duration_ms",
                   help="本步耗时（毫秒）；给了 --elapsed 也会自动折算，二者不必同时给")
    p.add_argument("--outcome", choices=list(TRACE_OUTCOMES),
                   help="执行结果四态（ok/fail/blocked/skip）—— `--result` 仍是人读文字，本项是机器口径")
    p.add_argument("--retries", type=int, help="本步累计重试次数（≥0）")
    p.add_argument("--tokens", type=int, help="本步 token 用量（≥0）；量不到就留空，不要估")
    p.add_argument("--replay", action="store_true", help="回放该任务的完整时序")

    p = sub.add_parser("checkpoint",
                       help="给某一步落「输入指纹 + 检查点」（v4.47.0 / P2：断点续跑的依据）")
    p.add_argument("plan", help="plan.yaml 路径或任务目录")
    p.add_argument("step_id", help="步骤 id")
    p.add_argument("--base", default=str(Path.cwd()),
                   help="相对路径解析基准（默认当前目录；与 plan 子命令同口径）")
    p.add_argument("--note", default="", help="检查点说明（写清楚「从这里接着跑」的前提）")
    p.add_argument("--no-resume", action="store_true",
                   help="标记该点不可续跑（默认 true；有不可逆副作用时务必置此开关）")

    p = sub.add_parser("metrics", help="任务级指标沉淀（v4.0.0 / U8：写入 <任务目录>/_metrics.jsonl，v4.10.1 起幂等）")
    p.add_argument("plan", help="plan.yaml 路径或任务目录")
    p.add_argument("--finalize", action="store_true", help="收尾时汇总写入一次")

    return ap


def emit_results(header: str | None = None, *, summary: bool = True, code: int = 0) -> int:
    """入口统一输出（v4.53.0 / P1-3；v5.0.0 迁入 application）：诊断按登记顺序稳定输出，不按级别重排。

    诊断经 `DiagnosticCollector.ordered()`（按登记序号升序 = 规则执行顺序）渲染；
    `summary=True` 时末尾补 `result_line()`。有 FAIL 返回 1，否则沿用 `code`。
    """
    if header:
        print(header)
    for line in DiagnosticCollector(_state.results).render_lines(MARKS):
        print(line)
    n_fail = sum(1 for r in _state.results if r[0] == "FAIL")
    if summary:
        if code != 0 and not _state.results:
            # 环境/输入不满足，检查根本没跑起来 —— 绝不能输出"全绿"误导调用方
            print("=== 结果：未执行（环境或输入不满足，见上方 [ERROR]）===")
            return code
        print(_result_line())
    return 1 if n_fail else code


def run_plan_json(target: Path, base: Path, phase: str) -> int:
    """`checks.py plan --json`：捕获本次诊断切片 → 结构化 payload（`aiwf-result/1`）→ 打印并返回退出码。"""
    start = len(_state.results)
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        code = check_plan(target, base, phase)
    diags = list(_state.results[start:])
    pp = target / "plan.yaml" if target.is_dir() else target
    plan_data = None
    manifest = None
    try:
        if pp.is_file():
            plan_data = _require_yaml().safe_load(pp.read_text(encoding="utf-8")) or {}
            manifest = artifacts.build_manifest(plan_data, base)
    except Exception:                          # noqa: BLE001 —— 解析失败：JSON 里 artifacts=None，退出码仍按 results
        plan_data, manifest = None, None
    payload = plan_result_payload(pp, base, phase, code, diags, manifest, plan_data)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return payload["exit_code"]


def cmd_gendocs(skill_dir: Path, check_only: bool = False) -> int:
    """契约表 → 文档生成块（v4.52.0 / P1-2；幂等）。

    生成面仅两处（其余文档仍是手写语义说明，不被本命令触碰）：
      · `SKILL.md` 的 `<!-- gen:mode-index -->` ← `assets/contracts/modes.json`
      · `references/data-model.md` 的 `<!-- gen:plan-contract -->` ← `assets/contracts/plan-v1.json`
    同一契约重复渲染逐字节一致（纯函数渲染）；`--check` 只比对不写盘，漂移 rc=1。
    """
    try:
        blocks = [
            (skill_dir / "SKILL.md", _docgen.MODE_INDEX_BEGIN, _docgen.MODE_INDEX_END,
             _docgen.render_mode_index()),
            (skill_dir / "references" / "data-model.md", _docgen.PLAN_SUMMARY_BEGIN, _docgen.PLAN_SUMMARY_END,
             _docgen.render_plan_summary()),
        ]
    except ContractError as exc:
        _fail("文档生成：读取契约", str(exc))
        return 1
    bad, stale = [], False
    for p, b, e, inner in blocks:
        if not p.is_file():
            bad.append(f"缺文件 {p}")
            continue
        raw = p.read_bytes()
        if b"\r\n" in raw:
            bad.append(f"{p.name} 含 CRLF（本仓约定 LF，先归一再生成）")
            continue
        t = raw.decode("utf-8")
        new = _docgen.replace_block(t, b, e, inner)
        if new is None:
            bad.append(f"{p.name} 缺 {b}/{e} 标记")
            continue
        if new == t:
            _ok("文档生成：无变化", f"{p.name} 已是最新")
            continue
        if check_only:
            stale = True
            _fail("文档生成：需重生成", p.name)
            continue
        p.write_bytes(new.encode("utf-8"))
        _ok("文档生成：已写入", f"{p.name}（LF，{len(new.encode('utf-8'))} B）")
    if bad:
        _fail("文档生成：失败", "；".join(bad))
    return 1 if (bad or stale) else 0
