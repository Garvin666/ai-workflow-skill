# -*- coding: utf-8 -*-
"""入口判定判据（v4.53.0 / 架构评估 P1-3：「入口判定与分层缺省逻辑」迁移）。

从 `checks_judges._check_entry_verdict` 迁入：结构校验 + 整段缺省经 `route`
（`aiwf.validation.absent.route_absent` 的调用侧闭包）走分层出口；**返回诊断列表**，
不再直接写全局结果。
"""
from __future__ import annotations

from aiwf.contracts.diagnostics import Diagnostic, DiagnosticCollector

ABSENT_ENTRY_NOTE = (
    "未记录 —— 阶段 0 第 1 步（self-judge）本应产出。"
    "**L2 必填**：v4.14.0 起整段缺省**直接判 FAIL**（不再 WARN）。本项只判「有没有落盘」，**不"
    "判判得对不对**（校准无机器 oracle）。若本计划确属 L1，请显式写 `meta.任务层级: L1` —— 那样只"
    "汇成一条 SKIP，不判缺口。")


def check_entry_verdict(meta: dict, *, route, entry_key: str, entry_required,
                        valid_category, entry_dims) -> list[Diagnostic]:
    """v4.2.0：meta.入口判定 —— **可选字段，填了就必须合法**。

    口径与 `_check_user_release` / `_check_reflection_retry` 同源（v4.14.0 起缺省判据）：
      * 整段缺省 → **FAIL**（L2 / 层级不明；显式 `任务层级: L1` 时汇成一条 SKIP；
        存量豁免台账与字段级适用性见 `references/data-model.md` §2.3）
      * 非映射 / 缺必填项 / 取值越界 → **FAIL**

    ⚠️ **它不是门禁**：`confidence` 由模型自填，**校准无法被机器证明**。
    本函数只做"结构合法"这一层；"类别选对了没"不在此判据射程内
    （类型合法 ≠ 判断正确）。依据与原文见 references/self-judge.md §10。
    """
    c = DiagnosticCollector()
    v = (meta or {}).get(entry_key, None)
    if not v:
        c.extend(route("meta.入口判定", ABSENT_ENTRY_NOTE, meta, None))
        return c.ordered()
    if not isinstance(v, dict):
        c.fail("meta.入口判定 合法", f"应为映射，实际 {type(v).__name__}")
        return c.ordered()
    bad = []
    for k in entry_required:
        if k not in v or (not isinstance(v[k], (int, float, bool)) and not v[k]):
            bad.append(f"缺『{k}』或为空")
    cat = str(v.get("category", "") or "").strip()
    if cat and cat not in valid_category:
        bad.append(f"category=『{cat}』（只允许 {'/'.join(valid_category)}）")
    conf = v.get("confidence", None)
    if conf is not None:
        if isinstance(conf, bool) or not isinstance(conf, (int, float)):
            bad.append(f"confidence={conf!r}（须为 0–1 的数）")
        elif not 0.0 <= float(conf) <= 1.0:
            bad.append(f"confidence={conf!r}（越界，须在 0–1）")
    amb = v.get("ambiguity", None)
    if amb is not None and not isinstance(amb, bool):
        bad.append(f"ambiguity={amb!r}（须为 bool）")
    dist = v.get("distribution", None)
    if isinstance(dist, dict):
        if set(dist) != set(valid_category):
            bad.append(f"distribution 键={sorted(dist)}（须恰为 {sorted(valid_category)}）")
        else:
            nums = [float(x) for x in dist.values()
                    if isinstance(x, (int, float)) and not isinstance(x, bool)]
            if len(nums) != len(valid_category):
                bad.append("distribution 含非数值项")
            elif abs(sum(nums) - 1.0) > 1e-6:
                bad.append(f"distribution 之和={sum(nums):.4f}（须为 1）")
    elif dist is not None:
        bad.append(f"distribution 应为映射，实际 {type(dist).__name__}")
    dims = v.get("dimensions", None)
    if isinstance(dims, dict):
        miss_d = [d for d in entry_dims if d not in dims]
        if miss_d:
            bad.append(f"dimensions 缺 {'/'.join(miss_d)}")
    elif dims is not None:
        bad.append(f"dimensions 应为映射，实际 {type(dims).__name__}")
    sec = v.get("secondary", None)
    if sec not in (None, "") and str(sec).strip() not in valid_category:
        bad.append(f"secondary=『{sec}』（留空或在 {'/'.join(valid_category)} 内）")
    if bad:
        c.fail("meta.入口判定 合法", "；".join(bad[:3]))
    else:
        c.ok("meta.入口判定 合法", f"category={cat}（**留痕，非门禁**；结构合法不代表判对）")
    return c.ordered()
