# -*- coding: utf-8 -*-
"""[自研工具] aiwf.validation.engine —— 判据编排的共用运行态辅助（v5.0.0）。

把原 `checks_judges` 的整段缺省出口 / 豁免上下文 / 结果转发 / 待汇总字典操作集中到
`aiwf.validation.context.state`（RunState 单例），供 validation 判据、application 编排器
与 `checks_judges` 兼容包装共同使用（单一实现，避免多处各写一份）。

仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/validation/engine.py
"""
from __future__ import annotations

from pathlib import Path

from aiwf.contracts.specs import (
    ENTRY_KEY,
    MARKS,
    FIELD_EXEMPT_BASIS_KEY,
    FIELD_EXEMPT_KEY,
    FIELD_EXEMPT_VERDICT,
    FIELD_EXEMPTABLE,
    HOMEWORK_KEY,
    HUMANIZE_KEY,
    LEGACY_EXEMPT_BASIS_KEY,
    LEGACY_EXEMPT_DATE_KEY,
    LEGACY_EXEMPT_FIELDS_KEY,
    LEGACY_EXEMPT_FILE,
    LEGACY_EXEMPT_ITEM_NAMES,
    LEGACY_EXEMPT_LIST_KEY,
    RETRIEVAL_KEY,
)
from aiwf.validation import absent as _vabsent
from aiwf.validation.context import state

VALID_PLAN_PHASES = ("final", "pre-clean")

ABSENT_RULES = _vabsent.AbsentRules(
    legacy_exempt_item_names=LEGACY_EXEMPT_ITEM_NAMES,
    legacy_exempt_list_key=LEGACY_EXEMPT_LIST_KEY,
    legacy_exempt_fields_key=LEGACY_EXEMPT_FIELDS_KEY,
    legacy_exempt_basis_key=LEGACY_EXEMPT_BASIS_KEY,
    legacy_exempt_date_key=LEGACY_EXEMPT_DATE_KEY,
    field_exempt_key=FIELD_EXEMPT_KEY,
    field_exempt_verdict=FIELD_EXEMPT_VERDICT,
    field_exempt_basis_key=FIELD_EXEMPT_BASIS_KEY,
    field_exemptable=FIELD_EXEMPTABLE,
    entry_key=ENTRY_KEY,
    humanize_key=HUMANIZE_KEY,
    homework_key=HOMEWORK_KEY,
    retrieval_key=RETRIEVAL_KEY,
)


def set_cleanup_phase(phase: str) -> None:
    """设置本次 `check_plan` 的校验阶段（`final` / `pre-clean`；越界归一为 `final`）。"""
    p = str(phase or "final").strip()
    state.cleanup_phase = p if p in VALID_PLAN_PHASES else "final"


def set_exempt_context(task_name, steps) -> None:
    """设置本次校验的豁免上下文（任务名 + steps；与 `reset_absent` 成对调用）。"""
    state.exempt_ctx.clear()
    state.exempt_ctx["任务"] = str(task_name or "").strip()
    state.exempt_ctx["steps"] = steps or []


def reset_exempt_caches() -> None:
    state.legacy_cache.clear()


def reset_absent() -> None:
    state.absent.clear()


def legacy_ledger():
    """读存量豁免台账（`Path(__file__).parents[2]` = `scripts/`；缓存归 state.legacy_cache）。"""
    return _vabsent.legacy_ledger(Path(__file__).resolve().parents[2], LEGACY_EXEMPT_FILE,
                                   ABSENT_RULES, state.legacy_cache)


def route_absent(item, note, meta, steps=None, task_name=""):
    """整段缺省分档的诊断列表出口（委托 `aiwf.validation.absent.route_absent`）。"""
    task = task_name or state.exempt_ctx.get("任务", "")
    _steps = steps if steps is not None else state.exempt_ctx.get("steps") or []
    return _vabsent.route_absent(item, note, meta, _steps, task,
                                 ledger=legacy_ledger(), rules=ABSENT_RULES, pending=state.absent)


def forward(diags) -> None:
    """把判据返回的诊断列表按原顺序追加到全局结果列表（`state.results`）。"""
    for d in diags or ():
        if isinstance(d, tuple):
            state.results.append((d[0], d[1], d[2] if len(d) > 2 else ""))
        else:
            state.results.append((d.status, d.item, d.note))


def flush_absent(meta) -> None:
    """把本轮的缺省登记合并成一条 SKIP（`check_plan` 末尾调用；L1 专属）。"""
    n = len(state.absent)
    items = "、".join(sorted(state.absent))
    state.absent.clear()
    if not n:
        return
    state.results.append((
        "SKIP", "判定字段覆盖率",
        "本计划已声明 L1：未落盘 %d 项（%s）—— 这几项是 L2 全流程的产出，"
        "L1 未做**不算缺口**（v4.14.0 起 L2/层级不明会**直接逐条 FAIL**，"
        "故须先显式声明 `meta.任务层级: L1` 才免判）；已落盘的字段仍按合法性校验"
        % (n, items)))


# ---- 诊断落地/渲染（v5.0.0：原 checks_core.ok/fail/skip/warn/result_line 的单一实现）----
def ok(item: str, note: str = "") -> None:
    state.results.append(("OK", item, note))


def fail(item: str, note: str = "") -> None:
    state.results.append(("FAIL", item, note))


def skip(item: str, note: str = "") -> None:
    state.results.append(("SKIP", item, note))


def warn(item: str, note: str = "") -> None:
    """WARN：**只提示，不计入 FAIL、不改变退出码**。"""
    state.results.append(("WARN", item, note))


def result_line() -> str:
    """汇总行：四个计数分开写（`FAIL=` 子串保持原样）。"""
    res = state.results
    n = {k: sum(1 for r in res if r[0] == k) for k in MARKS}
    return (f"=== 结果：通过 {n['OK']}/{len(res)}，FAIL={n['FAIL']}，"
            f"SKIP={n['SKIP']}，WARN={n['WARN']} ===")
