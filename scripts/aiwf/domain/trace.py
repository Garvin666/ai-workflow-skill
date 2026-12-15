# -*- coding: utf-8 -*-
r"""trace 追踪语义（v4.53.0 / 架构评估 P1-3 迁移 + P2-1）。

**要解决的问题**：`checks_core._read_trace` / `checks_judges._check_closure` 与
`_check_loop` / `_loop_trigger_hits` 对合并步骤 `step="1,2"` 的处理此前不一致 ——
覆盖检查切分后认出两步，而 loop 自动启用按整串精确匹配 `step == sid`，于是
「合并写的重试记录命中不了任何一步的单步建议」（2026-12-15 实测报告复现）。

**本模块的规则（单一事实源）**：
  1. **覆盖**（闭包 / trace 自证）：`step` 按 `[,，、;；／/\s]+` 切分，合并事件
     **覆盖**它列出的每一个步骤（`record_steps` / `read_steps_actions`）。
  2. **单步计量**（retry / loop 自动启用建议等）：只有**恰好绑定单步**的事件
     （`bound_step(rec) == sid`）才计入该步；合并事件**不归属**任何单步，
     避免「一条合并事件被每一步各算一次」的重复计量。
  3. **旧记录**：合并的 retry/loop（或携带 outcome/耗时等计量字段）事件仍计入
     覆盖，并由 `attribution_unknown()` 标出「归属不明」；新写入由
     `checks.py trace` 强制 retry / loop 事件绑定单步。
  · 纯标准库、不 import checks_*（domain 层）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

STEP_SEP = r"[,，、;；／/\s]+"
STEP_SPLIT_RE = re.compile(STEP_SEP)
#: trace 行的「执行结果」四态（与 `assets/contracts/plan-v1.json` 的 trace_outcomes 同源；
#: `checks_core.VALID_TRACE_OUTCOMES` 由本常量别名导出）。
TRACE_OUTCOMES = ("ok", "fail", "blocked", "skip")
#: 必须绑定单步的动作（v4.53.0 起写入侧强制；旧合并记录只计覆盖并标归属不明）。
SINGLE_STEP_ACTIONS = ("retry", "loop")
#: 携带单步计量信息、合并即归属不明的字段。
METRIC_KEYS = ("retries", "attempt", "round", "duration_ms")


def split_steps(raw) -> list[str]:
    """把 `step` 字段切成步骤 id 列表（去重、保序；空/None → 空列表）。"""
    if raw is None:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for part in STEP_SPLIT_RE.split(str(raw)):
        if part and part not in seen:
            seen.add(part)
            out.append(part)
    return out


def record_steps(rec) -> list[str]:
    """一条 trace 记录覆盖的步骤 id 列表（合并事件覆盖多步）。"""
    if not isinstance(rec, dict):
        return []
    return split_steps(rec.get("step"))


def bound_step(rec) -> str | None:
    """**单步绑定**的步骤 id：恰好一个 id 时返回它；合并/缺失返回 None（不归属任何单步）。"""
    st = record_steps(rec)
    return st[0] if len(st) == 1 else None


def is_merged(rec) -> bool:
    """是否为覆盖多步的合并事件。"""
    return len(record_steps(rec)) > 1


def read_records(path: Path) -> list[dict]:
    """读 trace.jsonl → 记录字典列表（UTF-8-SIG，空行/坏 JSON 行跳过 —— 与旧口径一致）。"""
    recs: list[dict] = []
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        return recs
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            rec = json.loads(ln)
        except ValueError:
            continue
        if isinstance(rec, dict):
            recs.append(rec)
    return recs


def read_steps_actions(path: Path) -> tuple[set[str], list[str]]:
    """读 trace.jsonl → (覆盖的 step id 集合, action 列表)。合并步骤切分后入集合。"""
    ids: set[str] = set()
    actions: list[str] = []
    for rec in read_records(path):
        ids.update(record_steps(rec))
        actions.append(str(rec.get("action", "") or ""))
    return ids, actions


def attribution_unknown(recs: list[dict]) -> list[dict]:
    """标出「合并写入且携带单步计量语义」的旧记录（归属不明）。

    · 合并的 `action=retry/loop` 记录 —— 未说明重试/轮次属于哪一步；
    · 合并且携带 `retries`/`attempt`/`round`/`duration_ms` 或 `outcome=fail/blocked` 的记录；
    · `mark --batch` 自动写的 `action=mark…` + `outcome=ok` 汇总行**不在此列**（合法覆盖事件）。
    这些记录只计覆盖、不计入任何单步的重试/连续失败/时长计量（不重复计数）。
    """
    out: list[dict] = []
    for rec in recs or []:
        if not isinstance(rec, dict) or not is_merged(rec):
            continue
        action = str(rec.get("action", "") or "")
        outcome = str(rec.get("outcome", "") or "")
        if (action in SINGLE_STEP_ACTIONS or outcome in ("fail", "blocked")
                or any(k in rec for k in METRIC_KEYS)):
            out.append(rec)
    return out


def loop_trigger_hits(recs: list, sid: str, auto: dict, n_steps: int) -> list[str]:
    """判一个**尚无 `循环` 块**的步骤是否该自动启用 loop，返回命中理由列表。

    只读 trace.jsonl 的**硬事实**，不采信任何自报字段：
      · A 收敛困难（主判据）：该步（**单步绑定**）`action=retry` 行的 `retries`（或 `attempt-1`）达阈值；
      · B 系统性偏差（主判据）：该步（**单步绑定**）`outcome=fail` **连续**出现达阈值；
      · C 长步骤（辅助，默认关闭）：`duration_ms` 累加达阈值 —— 阈值 0 时不参与。

    v4.53.0 / P2-1：只计 `bound_step(rec) == sid` 的单步事件；合并事件不归属任何单步
    （见 `attribution_unknown`：只计覆盖并标归属不明），故不会再出现「合并写命中不了 /
    逐 step 重复计数」两种失真。
    """
    if not auto.get("开关", True):
        return []
    if n_steps < int(auto.get("最小步骤数", 6)):
        return []
    rows = [r for r in recs or [] if isinstance(r, dict) and bound_step(r) == sid]
    reasons: list[str] = []

    retry_max = 0
    for r in rows:
        if str(r.get("action", "")) != "retry":
            continue
        rv = r.get("retries")
        if isinstance(rv, int) and not isinstance(rv, bool):
            retry_max = max(retry_max, rv)
        else:
            av = r.get("attempt")
            if isinstance(av, int) and not isinstance(av, bool):
                retry_max = max(retry_max, av - 1)
    thr = int(auto.get("单步重试阈值", 2))
    if retry_max >= thr:
        reasons.append(f"该步重试已达 {retry_max} 次（阈值 {thr}）")

    run = best = 0
    for r in rows:
        oc = str(r.get("outcome", "") or "")
        if oc == "fail":
            run += 1
            best = max(best, run)
        elif oc in TRACE_OUTCOMES:
            run = 0
    cthr = int(auto.get("连续失败轮数", 2))
    if best >= cthr:
        reasons.append(f"该步连续失败 {best} 次（阈值 {cthr}）")

    ms_thr = int(auto.get("单步时长阈值_ms", 0) or 0)
    if ms_thr > 0:
        total = 0
        for r in rows:
            dv = r.get("duration_ms")
            if isinstance(dv, int) and not isinstance(dv, bool):
                total += dv
        if total >= ms_thr:
            reasons.append(f"该步累计耗时 {total}ms（阈值 {ms_thr}ms）")

    return reasons
