# -*- coding: utf-8 -*-
"""[自研工具] aiwf.application.check_plan —— 计划校验编排（`checks.py plan` 的校验体，v5.0.0）。

从 `scripts/checks.py` 迁出：`check_plan` / `_check_plan_body` / `plan_result_payload`
（规则、文案、检查项顺序与退出码与迁移前逐条一致）。本模块只依赖 `aiwf.*` 与标准库：
判据来自 `aiwf.validation.*`，诊断经 `aiwf.validation.engine.forward` 落 `context.state.results`。

仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/application/check_plan.py
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from aiwf.contracts.specs import (
    ENTRY_DIMS,
    ENTRY_KEY,
    ENTRY_REQUIRED,
    PLAN_META_REQUIRED,
    PLAN_STEP_REQUIRED,
    VALID_CATEGORY,
    VALID_STATUS,
)
from aiwf.domain import artifacts
from aiwf.domain.plan_helpers import _require_yaml
from aiwf.validation import checkpoint as _vcheckpoint
from aiwf.validation import content as _vcontent
from aiwf.validation import context as _vctx
from aiwf.validation import engine as _vengine
from aiwf.validation import entry as _ventry
from aiwf.validation import loop as _vloop
from aiwf.validation import plan_rules as _vplanrules
from aiwf.validation import verdicts as _vverdicts
from aiwf.validation.context import state as _state

# `checks.py plan --json` 的结构化结果协议（v4.51.4 / 架构评估 P1-1）。
#   ⚠️ 跨仓消费者（`cleanup_task`）只认本协议，不解析 `FAIL=` 等人读文本。
PLAN_RESULT_PROTOCOL = "aiwf-result/1"
PLAN_RESULT_VERSION = 1

_fail = _vengine.fail
_ok = _vengine.ok
_skip = _vengine.skip
_warn = _vengine.warn
_forward = _vengine.forward


def check_plan(plan_path: Path, base: Path, phase: str = "final") -> int:
    """计划校验入口（v4.52.0 / P1-3：单次运行上下文包裹）。

    进入前设置校验阶段并清空缺省/豁免缓存；退出（**含异常与提前 return**）后再清一次并复位阶段
    —— 使同进程连续/反序调用与各自新进程结果一致（上下文对象见 `aiwf.validation.context`）。
    """
    pp = plan_path / "plan.yaml" if plan_path.is_dir() else plan_path
    steps: list = []
    try:
        data0 = _require_yaml().safe_load(pp.read_text(encoding="utf-8")) or {}
        if isinstance(data0, dict):
            steps = data0.get("steps") or []
    except Exception:                          # noqa: BLE001 —— plan 不可解析由主体判 FAIL，这里只取空 steps
        steps = []
    ctx = _vctx.make_plan_context(pp, steps, phase=phase)

    def _enter(c):
        _vengine.set_cleanup_phase(c.phase)
        _vengine.reset_absent()
        _vengine.reset_exempt_caches()

    def _exit(c):
        _vengine.reset_absent()
        _vengine.reset_exempt_caches()
        _vengine.set_exempt_context("", [])
        _vengine.set_cleanup_phase("final")

    with _vctx.scoped(ctx, enter=_enter, exit=_exit):
        return _check_plan_body(plan_path, base, phase)


def _check_plan_body(plan_path: Path, base: Path, phase: str = "final") -> int:
    yaml = _require_yaml()
    # v4.51.4：校验阶段（final 默认 / pre-clean 仅豁免尚未产生的 meta.清理 登记缺省）。
    _vengine.set_cleanup_phase(phase)

    if plan_path.is_dir():
        plan_path = plan_path / "plan.yaml"
    if not plan_path.exists():
        _fail("plan.yaml 存在", str(plan_path))
        return 1
    _ok("plan.yaml 存在", str(plan_path))

    try:
        data = yaml.safe_load(plan_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        _fail("plan.yaml 可解析", str(e).splitlines()[0][:120])
        return 1
    _ok("plan.yaml 可解析")

    meta = data.get("meta") or {}
    for k in PLAN_META_REQUIRED:
        value = str(meta.get(k, "") or "").strip()
        (_ok if value else _fail)(f"meta.{k}", "" if value else "为空")

    steps = data.get("steps") or []
    if not steps:
        _fail("steps 非空")
        return 1
    _ok("steps 非空", f"{len(steps)} 步")

    # v4.51.4 / P0-2：交付物清单的解析层阻断项（如换行歧义）单独 FAIL —— 清理器只认
    #   `--json` 里的 blocking 计数，不能靠「恰好对账也缺」间接挡住。
    for _bt in artifacts.build_manifest(data, base)["blocking"]:
        _fail(_bt["item"], _bt["note"])

    done_total = deliverable_ok = 0
    for s in steps:
        sid = s.get("id", "?")
        miss = [k for k in PLAN_STEP_REQUIRED if not str(s.get(k, "") or "").strip()]
        if miss:
            _fail(f"步骤 {sid} 必填字段", "缺 " + ",".join(miss))
        st = str(s.get("状态", "")).strip()
        if st not in VALID_STATUS:
            _fail(f"步骤 {sid} 状态合法", f"实际『{st}』")
        if st != "完成":
            continue
        done_total += 1
        a = artifacts.audit_step(s, base)
        for token in a["缺失"]:
            hint = "（未在 --base=<工作区根> 下找到；相对路径以 --base 为基准，工作区根之外的文件须写绝对路径）"
            _fail(f"步骤 {sid} 交付物缺失", token[:80] + hint)
        for token in a["非文件型"]:
            _skip(f"步骤 {sid} 交付物", f"『{token[:40]}』非文件型，需人工确认")
        if not a["缺失"] and a["交付物总数"] > 0:
            deliverable_ok += 1

    _ok("Anti-drop 对账", f"已完成步骤 {done_total} 个，交付物确认 {deliverable_ok} 个")

    _forward(_vplanrules.check_scope(meta, steps, base))
    _forward(_vplanrules.check_irreversible(meta, steps))
    _forward(_vplanrules.check_user_release(meta))
    _vengine.reset_absent()   # v4.13.0 起：清上一轮残留（本函数可能异常提前返回）
    # v4.21.0：设置豁免上下文（存量台账按任务名匹配、字段级豁免需读 steps[].验证方式）。
    #   与 `reset_absent` 并列清缓存 —— **两者都必须在入口调用**，否则上一轮的台账/上下文会串到本轮。
    _vengine.set_exempt_context(plan_path.parent.name, steps)
    _vengine.reset_exempt_caches()   # v4.21.0：清台账缓存（与上下文成对，同理必须每轮清）
    _forward(_ventry.check_entry_verdict(
        meta, route=_vengine.route_absent, entry_key=ENTRY_KEY, entry_required=ENTRY_REQUIRED,
        valid_category=VALID_CATEGORY, entry_dims=ENTRY_DIMS))
    _forward(_vverdicts.check_method_select(meta, route=_vengine.route_absent))
    _forward(_vverdicts.check_method_select_sample(meta))
    _forward(_vverdicts.check_retrieval_verdict(meta, route=_vengine.route_absent))
    _forward(_vverdicts.check_retrieval_sample(meta))
    # v4.7.0：检查项 18 = 作业判定结构合法（+ 派生字段自洽）；19 = 抽样人审指路（只 WARN）
    _forward(_vverdicts.check_homework_verdict(meta, route=_vengine.route_absent))
    _forward(_vverdicts.check_homework_sample(meta))
    # v4.8.0：检查项 20 = 学习判定结构合法（+ needs_learning 派生自洽 + 『无』组合非法）；21 = 抽样人审指路（只 WARN）
    _forward(_vverdicts.check_learning_verdict(meta, route=_vengine.route_absent))
    _forward(_vverdicts.check_learning_sample(meta))
    _forward(_vplanrules.check_autonomy(meta))
    _forward(_vplanrules.check_selftools(meta, steps, base))
    # v4.9.0：检查项 22 = 审美判据门禁（设计类产物：交付物含 .css）。与上面几条**不同族** ——
    # 它不做识别，也不信 plan 里自报的数字：登记了产物，就把校验器**实跑一遍**，跑出 FAIL 即 FAIL。
    _forward(_vcontent.check_aesthetic(meta, steps, base))
    # v4.15.0：检查项 26 = 文风判据门禁（面向人阅读的散文正文）。与检查项 22 **同族但触发信号不同**：
    #   它不用交付物后缀（散文正文可内嵌在别的产物里，靠后缀会漏），改由 style-judge 自报 ——
    #   故整段缺省按 **L2 FAIL / L1 SKIP** 分档（与 13/14/16/18/20/23/24 同口径），
    #   而审美判据缺省只 WARN。**登记了产物就把校验器实跑一遍，跑出 FAIL 即 FAIL。**
    #   独立 try 包裹（与检查项 24 同源理由）：异常降级为 FAIL，不让异常吞掉整批输出。
    try:
        _forward(_vcontent.check_humanize(
            meta, steps, base,
            route_absent=lambda item, note, m: _vengine.route_absent(item, note, m)))
    except Exception as e:                       # noqa: BLE001 —— 刻意兜底，防穿透崩栈
        _fail("meta.文风判定 合法（检查器异常）",
              f"{type(e).__name__}: {e} —— 已降级为 FAIL，不让异常吞掉整批输出")
    # v4.10.0：检查项 23 = 任务产物清理登记（可选字段；缺省 WARN、填写须合法；
    #   登记了 `清单` 却解析不到文件即 FAIL）。与检查项 22 同源口径：可选、填了就不能糊弄。
    _forward(_vplanrules.check_cleanup(meta, plan_path, phase=_state.cleanup_phase,
                                      route=_vengine.route_absent))
    # v4.19.0：检查项 27 = 知识报告登记（可选字段；**缺省 WARN**、填写须合法；
    #   状态=已出 时 `报告` 须解析到位且落在 `知识报告/` 目录下，否则 FAIL）。
    #   ⚠️ 刻意**不**沿用 `_check_cleanup` 的「L2 缺省即 FAIL」—— 知识报告是条件性产出（确无知识点
    #   可合法不产出），升 FAIL 会让全工作区 L2 任务回溯判红。理由与边界见 `check_knowrep` docstring。
    _forward(_vplanrules.check_knowrep(meta, plan_path))
    # v4.11.0：检查项 24 = 思考判定结构合法（含 D1–D11、D14–D19 跨字段自洽；D12/D13 的靶面在
    #   报表/gold 而不在 plan.yaml，机器落点是 thinking_model.py 的 selftest/gold）；25 = 抽样人审
    #   指路（只 WARN）。⭐ 独立 try 包裹（设计 §9.2 第 4 条）：check_plan 原仅 1 个 try
    #   （except yaml.YAMLError），新增检查器若抛异常会穿透到 main ⇒ rc=1 且 stdout 残缺
    #   （整批结果被吞）——「崩栈比跳过更坏」。异常一律降级：24 → FAIL（没跑成必须显式）；
    #   25 → WARN（该检查项契约上永不计入 FAIL，崩溃只是「未能指路」）。
    try:
        _forward(_vverdicts.check_thinking_verdict(meta, route=_vengine.route_absent))
    except Exception as e:                       # noqa: BLE001 —— 刻意兜底，防穿透崩栈
        _fail("meta.思考判定 合法（检查器异常）",
              f"{type(e).__name__}: {e} —— 已降级为 FAIL，不让异常吞掉整批输出")
    try:
        _forward(_vverdicts.check_thinking_sample(meta))
    except Exception as e:                       # noqa: BLE001
        _warn("思考判定抽样人审（检查器异常）",
              f"{type(e).__name__}: {e} —— 该检查项契约上只 WARN，故降级为 WARN")
    # v4.13.0 起：把散落的「整段缺省」合并为一条（L1 出口专用；L2 已在 _absent 里直接 FAIL）。
    #   漏调 ⇒ 已声明 L1 的计划其缺省项会**静默消失**（静音 ≠ 通过），故此处不可省。
    _vengine.flush_absent(meta)
    _forward(_vplanrules.check_stage_gates(steps))
    _forward(_vplanrules.check_model_tiers(steps))
    # v4.47.0 / P2：检查项 28 = 输入指纹 + 检查点（断点续跑登记）。**可选字段** ——
    #   缺省 SKIP；填了结构非法即 FAIL；输入/产物与磁盘不一致只 WARN（事实变了，不是格式错）。
    _forward(_vcheckpoint.check_checkpoint(steps, base))
    _forward(_vplanrules.check_reflection_retry(meta, steps))
    _forward(_vloop.check_loop(meta, steps, plan_path))
    _forward(_vplanrules.check_fuse(meta, steps, plan_path))
    # v4.3.0 / 批次 B：E′ 步骤闭环不变量（trace 自证 + 零沉淀须显式登记）。放最后，
    # 因为它依赖前面各项的判定结果（plan 可解析、meta 完整），且它的输出会引用 step id。
    _forward(_vplanrules.check_closure(steps, plan_path, meta))
    return 0


def plan_result_payload(plan_path: Path, base: Path, phase: str, code: int,
                        diags: list, manifest: dict | None, plan_data: dict | None) -> dict:
    """`checks.py plan --json` 的结构化结果（协议 `aiwf-result/1`，v4.51.4 / P1-1）。

    包含：协议版本、阶段、诊断列表（seq/level/item/note）、汇总计数、阻断数、
    计划摘要（路径/sha256/任务/层级/步数）与 `aiwf-artifacts/1` 交付物清单。
    `exit_code` 与进程真实退出码同口径：有 FAIL → 1，否则沿用 `check_plan` 的 code。
    """
    counts = {k: sum(1 for r in diags if r[0] == k) for k in ("OK", "FAIL", "SKIP", "WARN")}
    meta = (plan_data or {}).get("meta") or {}
    steps = (plan_data or {}).get("steps") or []
    sha = None
    try:
        if plan_path.is_file():
            sha = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    except OSError:
        sha = None
    n_fail = counts["FAIL"]
    ok = code == 0 and n_fail == 0
    exit_code = 1 if n_fail else code
    return {
        "protocol": PLAN_RESULT_PROTOCOL,
        "version": PLAN_RESULT_VERSION,
        "command": "plan",
        "phase": phase,
        "ok": ok,
        "exit_code": exit_code,
        "summary": {**counts, "total": len(diags)},
        "blocking": n_fail,
        "diagnostics": [
            {"seq": i + 1, "level": lvl, "item": item, "note": note}
            for i, (lvl, item, note) in enumerate(diags)
        ],
        "plan": {
            "path": str(plan_path),
            "sha256": sha,
            "task": str(meta.get("任务", "") or ""),
            "层级": str(meta.get("任务层级", "") or ""),
            "steps": len(steps),
        },
        "artifacts": manifest,
    }
