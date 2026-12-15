# -*- coding: utf-8 -*-
"""步骤级 loop 判据（v4.53.0 / 架构评估 P1-3：loop 进包；判据返回诊断列表）。

从 `checks_judges._check_loop` 迁入。v4.53.0 起单步计量只认**单步绑定**的 trace 事件
（`aiwf.domain.trace.bound_step`），合并事件只计覆盖并标「归属不明」（P2-1）——
修复「合并写的重试记录命中不了单步自动启用建议」与「逐 step 重复计量」两种失真。
"""
from __future__ import annotations

from pathlib import Path

from aiwf.contracts.diagnostics import Diagnostic, DiagnosticCollector
from aiwf.domain import trace as _trace
from aiwf.contracts.specs import (
    LOOP_AUTO_DEFAULTS,
    LOOP_EXEMPT_KEY,
    LOOP_EXEMPT_PLACEHOLDER,
    LOOP_KEY,
    LOOP_MAX_ROUNDS_DEFAULT,
)
from aiwf.domain.plan_helpers import (
    _loop_auto_cfg,
    _task_dir,
    _validate_loop_block,
)


def check_loop(meta: dict, steps: list, plan_path: Path) -> list[Diagnostic]:
    """v4.50.0：步骤级 loop 节点 —— 可选块；填了就必须结构合法且末轮证据可达。
    v4.51.0：新增**自动启用**判据 —— 长任务/大工作量下，某步已表现出收敛困难
    （重试耗尽、连续失败）却仍无 `循环` 块、又未写 `循环豁免` 时，报 WARN 要求补。

    机器只判可判事实：①配置结构合法；②轮数不超上限；③完成态的循环步骤有
    `action=loop` 且末轮 `outcome=ok`、`cmd` 与配置的 `达标信号` 一致；
    ④（v4.51.0）trace 硬事实显示该步收敛困难而未启用 loop。
    v4.53.0：合并步骤事件只计覆盖（闭包）不计入单步重试/失败轮数/时长；旧合并的
    retry/loop（或带计量字段）记录报「归属不明」WARN（不重复计数、也不静默丢）。

    "信号是不是真的达标"仍靠原始输出与人审——不把自报布尔当门禁。

    ⚠️ 自动启用首版只 **WARN** 不 FAIL：存量 plan 里零 loop 块是**普遍现状**（实测 0 份启用），
       直接升 FAIL 会让全工作区历史计划一次性变红。分级理由与 v4.22.0 前提审计同款。
    """
    c = DiagnosticCollector()
    cfg = meta.get("循环配置", None)
    auto = _loop_auto_cfg(cfg)
    step_list = [s for s in (steps or []) if isinstance(s, dict)]
    step_blocks = []
    exempt: dict = {}
    for s in step_list:
        sid = str(s.get("id", "?"))
        ov = s.get(LOOP_KEY, None)
        if ov:
            step_blocks.append((sid, ov, s))
        ex = s.get(LOOP_EXEMPT_KEY, None)
        if isinstance(ex, str) and ex.strip():
            exempt[sid] = ex.strip()

    bad = []
    if cfg:
        bad += _validate_loop_block(cfg, "meta.循环配置", require_signal=False)
    for sid, ov, _ in step_blocks:
        bad += _validate_loop_block(ov, f"步骤 {sid}.循环", require_signal=True)
    # 豁免理由不能是空话：占位符**全匹配**才算空话，正文里出现「无」不误判
    for s in step_list:
        sid = str(s.get("id", "?"))
        ex = s.get(LOOP_EXEMPT_KEY, None)
        if ex is None:
            continue
        if not isinstance(ex, str) or not ex.strip():
            bad.append(f"步骤 {sid}.{LOOP_EXEMPT_KEY} 须为非空字符串（写清为何本步不需要逐轮收敛）")
        elif LOOP_EXEMPT_PLACEHOLDER.fullmatch(ex):
            bad.append(f"步骤 {sid}.{LOOP_EXEMPT_KEY}={ex!r} 是占位符，不等于豁免理由")
    if bad:
        c.fail("meta.循环配置 合法", "；".join(bad[:3]))
        return c.ordered()

    recs = _trace.read_records(_task_dir(plan_path) / "trace.jsonl")
    for sid, ov, step in step_blocks:
        max_rounds = ov.get(
            "最大轮数",
            cfg.get("最大轮数", LOOP_MAX_ROUNDS_DEFAULT) if cfg else LOOP_MAX_ROUNDS_DEFAULT,
        )
        signal = str(ov.get("达标信号", "") or "").strip()
        # v4.53.0：loop 事件必须单步绑定；合并写出的旧记录不计入该步轮次（不再重复计数）
        rows = [r for r in recs
                if _trace.bound_step(r) == sid and str(r.get("action", "")) == "loop"]
        if len(rows) > max_rounds:
            bad.append(f"步骤 {sid} loop 记录 {len(rows)} 轮，超过最大轮数 {max_rounds}")
        if str(step.get("状态", "") or "").strip() == "完成":
            if not rows:
                bad.append(f"步骤 {sid} 为完成态但无 action=loop 记录（合并步骤的旧事件不计入单步，归属不明）")
            else:
                last = rows[-1]
                if str(last.get("outcome", "") or "").strip() != "ok":
                    bad.append(f"步骤 {sid} 末轮 loop outcome 非 ok（完成态不成立）")
                if str(last.get("cmd", "") or "").strip() != signal:
                    bad.append(f"步骤 {sid} 末轮 loop cmd 与配置的达标信号不一致")
            if any(str(r.get("outcome", "") or "") == "blocked" for r in rows):
                bad.append(f"步骤 {sid} loop 出现 blocked 记录，不得直接判完成")
    if bad:
        c.fail("meta.循环配置 合法", "；".join(bad[:3]))
        return c.ordered()

    if cfg or step_blocks:
        c.ok("meta.循环配置 合法",
             f"{len(step_blocks)} 个循环步骤；结构合法且末轮证据一致（语义靠抽查，非门禁）")
    else:
        c.skip("meta.循环配置 合法", "未配置（含步骤级）—— 旧 plan 或短任务；自动启用另判")

    # —— v4.53.0 / P2-1：合并事件归属（只计覆盖并被标出；不重复计量，也不静默吞）——
    unknown = _trace.attribution_unknown(recs)
    if unknown:
        n_steps_u = sum(len(_trace.record_steps(r)) for r in unknown)
        sample = "；".join(f"step={r.get('step')} action={r.get('action', '')}"
                           for r in unknown[:3])
        c.warn("trace 合并事件归属不明",
               f"{len(unknown)} 条合并步骤事件（涉及 {n_steps_u} 个 step 引用：{sample}）只计覆盖、"
               f"不计入单步重试/循环/连续失败计量；新写入请将 retry/loop 绑定单步"
               f"（`checks.py trace --step <单个id>`）")

    # —— v4.51.0 自动启用判定（只 WARN，不阻断）——
    n_steps = len(step_list)
    if not auto.get("开关", True):
        c.skip("meta.循环配置 自动启用", "显式关闭（开关: false）")
        return c.ordered()
    min_steps = int(auto.get("最小步骤数", LOOP_AUTO_DEFAULTS["最小步骤数"]))
    if n_steps < min_steps:
        c.skip("meta.循环配置 自动启用",
               f"计划仅 {n_steps} 步 < 门槛 {min_steps} 步 —— 短任务不判（开 loop 是纯浪费）")
        return c.ordered()
    done_sids = {str(s.get("id", "?")) for s in step_list
                 if str(s.get("状态", "") or "").strip() == "完成"}
    covered = {sid for sid, _, _ in step_blocks}
    hits_all = []
    for s in step_list:
        sid = str(s.get("id", "?"))
        if sid in covered or sid in exempt or sid in done_sids:
            continue
        hits = _trace.loop_trigger_hits(recs, sid, auto, n_steps)
        if hits:
            hits_all.append((sid, hits))
    if not hits_all:
        settled = len([s for s in step_list
                       if str(s.get("id", "?")) in (covered | set(exempt) | done_sids)])
        if settled:
            c.skip("meta.循环配置 自动启用",
                   f"{n_steps} 步计划；{settled} 个步骤已启用 loop / 已豁免 / 已完成 —— 无待判步骤")
        else:
            c.skip("meta.循环配置 自动启用", f"{n_steps} 步计划，trace 未见收敛困难信号 —— 未触发")
        return c.ordered()
    detail = "；".join(f"步骤 {sid}：" + "、".join(h) for sid, h in hits_all[:3])
    c.warn("meta.循环配置 自动启用",
           f"{len(hits_all)} 个步骤已表现出多轮收敛特征却未启用 loop —— {detail}。"
           f"补 `steps[].循环`（写外部可执行的 `达标信号`），或写 `{LOOP_EXEMPT_KEY}` 说明为何本步不需要")
    return c.ordered()
