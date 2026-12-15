# -*- coding: utf-8 -*-
"""契约表 → 文档生成（v4.52.0 / 架构评估 P1-2）。

**单一机器源**是 `assets/contracts/{plan-v1.json, modes.json}`；本模块只做**纯渲染**：
不读 SKILL.md、不写盘（写盘与比对由 `checks.py gendocs` / `checks.py skill` 负责），
故同一份契约重复渲染逐字节一致（幂等）。生成的文档片段夹在 HTML 注释标记之间，
由 `checks.py gendocs` 重写、由 `checks.py skill` 校验（漂移 = FAIL）。

为什么生成而不是手写两处：架构评估实测入口与镜像里「六模式 / 七模式 / 必填否」各写一套，
改一处忘一处无人发现；把「数量 / 索引 / 必填摘要 / 枚举取值」降为由契约渲染，才能
「改契约 → 重生成 → 文档随动」，手写部分只剩语义说明。
"""
from __future__ import annotations

import re

from aiwf.contracts import load

#: 生成块标记（SKILL.md 的模式索引块；references/data-model.md 的契约摘要块）。
MODE_INDEX_BEGIN = "<!-- gen:mode-index:begin -->"
MODE_INDEX_END = "<!-- gen:mode-index:end -->"
PLAN_SUMMARY_BEGIN = "<!-- gen:plan-contract:begin -->"
PLAN_SUMMARY_END = "<!-- gen:plan-contract:end -->"

#: 枚举键 → 中文含义（渲染用表头第二列）。键集必须与 plan-v1.json 的 `enums` 相等
#: （`checks_parity._check_contract_rules` 校验；契约新增枚举而忘补标签 = FAIL）。
ENUM_LABELS = {
    "status": "步骤状态",
    "fuse": "熔断状态",
    "capability": "能力类",
    "trigger": "重规划触发",
    "model_tiers": "模型档位",
    "reflect_trigger": "反思触发",
    "termination": "终止策略",
    "category": "主类（入口判定）",
    "commit_types": "提交类型",
    "trace_outcomes": "执行结果",
    "homework_modes": "作业模式",
    "learning_kinds": "学习类型",
    "retrieval_source_classes": "检索源类别",
    "cleanup_states": "清理状态",
    "knowrep_states": "知识报告状态",
    "thinking_verdicts": "思考裁决",
    "thinking_veto_axes": "思考否决轴",
    "humanize_verdicts": "文风判定",
}

#: 附属登记允许的层级取值（架构评估口径三分：独立模式 / 可单独触发的子阶段 / 附属输出）。
ATTACHED_LAYERS = ("可单独触发的子阶段", "附属输出")


def load_modes() -> dict:
    """读 `assets/contracts/modes.json`（缺失/坏 JSON 抛 ContractError，调用方 fail-closed）。"""
    return load("modes.json")


def load_plan_contract() -> dict:
    """读 `assets/contracts/plan-v1.json`。"""
    return load("plan-v1.json")


def _compress_ids(ids) -> str:
    """把编号列表压成区间串：`S0,S1,S2` → `S0–S2`；`R0..R6,N1..N6` → `R0–R6、N1–N6`。"""
    toks = [str(x).strip() for x in (ids or []) if str(x).strip()]
    if not toks:
        return "—"
    groups: list[list] = []
    for tok in toks:
        m = re.match(r"^(.*?)(\d+)$", tok)
        if not m:
            groups.append([tok, None, None])
            continue
        prefix, num = m.group(1), int(m.group(2))
        if groups and groups[-1][0] == prefix and groups[-1][2] is not None and groups[-1][2] == num - 1:
            groups[-1][2] = num
        else:
            groups.append([prefix, num, num])
    out = []
    for prefix, a, b in groups:
        if a is None:
            out.append(prefix)
        elif a == b:
            out.append(f"{prefix}{a}")
        else:
            out.append(f"{prefix}{a}–{prefix}{b}")
    return "、".join(out)


def mode_cards_from_contract(modes: dict | None = None) -> dict:
    """兼容常量来源：独立模式 → `{名称: (手册文件名, 编号元组)}`（原 `checks.MODE_CARDS`）。"""
    modes = modes or load_modes()
    out = {}
    for m in modes.get("independent_modes") or []:
        manual = str(m.get("manual", ""))
        doc = manual.rsplit("/", 1)[-1]
        out[str(m.get("name", ""))] = (doc, tuple(str(x) for x in (m.get("ids") or [])))
    return out


def attached_docs_from_contract(modes: dict | None = None) -> set:
    """附属登记手册文件名集合（原 `checks.MODE_DOC_EXEMPT`）。"""
    modes = modes or load_modes()
    return {str(m.get("manual", "")).rsplit("/", 1)[-1] for m in (modes.get("attached_substages") or [])}


def render_mode_index(modes: dict | None = None) -> str:
    """自 `modes.json` 渲染 SKILL.md 的模式索引块（数量 + 表）。"""
    modes = modes or load_modes()
    indep = modes.get("independent_modes") or []
    attached = modes.get("attached_substages") or []
    counts: dict[str, int] = {"独立模式": len(indep)}
    for m in attached:
        layer = str(m.get("layer", "附属输出"))
        counts[layer] = counts.get(layer, 0) + 1
    order = ["独立模式", *ATTACHED_LAYERS]
    count_txt = " · ".join(f"{k} {counts[k]} 个" for k in order if counts.get(k))
    lines = [
        f"> 登记数量：{count_txt}（由 `scripts/checks.py gendocs` 自 `assets/contracts/modes.json` 生成，勿手改）",
        "",
        "| # | 模式 | 层级 | 编号 | 手册 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for i, m in enumerate(indep, 1):
        lines.append("| %d | %s | %s | %s | `%s` |" % (
            i, m.get("name", ""), m.get("layer", "独立模式"),
            _compress_ids(m.get("ids")), m.get("manual", "")))
    for i, m in enumerate(attached, 1):
        layer = str(m.get("layer", "附属输出"))
        parent = str(m.get("parent", "") or "")
        layer_txt = f"{layer}（{parent}）" if parent else layer
        lines.append("| 辅%d | %s | %s | %s | `%s` |" % (
            i, m.get("name", ""), layer_txt, _compress_ids(m.get("ids")), m.get("manual", "")))
    return "\n".join(lines)


def render_plan_summary(data: dict | None = None) -> str:
    """自 `plan-v1.json` 渲染 references/data-model.md 的契约摘要块（必填 / 分层 / 枚举）。"""
    data = data or load_plan_contract()
    layered = data.get("layered_required") or {}
    l1 = layered.get("L1") or []
    l2 = layered.get("L2") or []
    warn_absent = data.get("warn_when_absent") or []

    def _codes(xs) -> str:
        return "、".join(f"`{x}`" for x in xs) if xs else "—"

    l1_txt = _codes(l1) if l1 else "无（声明 `任务层级: L1` 时经出口汇总为一条 SKIP）"
    lines = [
        f"> 本块由 `scripts/checks.py gendocs` 自 `assets/contracts/plan-v1.json` v{data.get('version')} 生成，勿手改；改契约后重跑生成。",
        "",
        "| 规则 | 字段 |",
        "| --- | --- |",
        f"| meta 必填 | {_codes(data.get('meta_required') or [])} |",
        f"| steps[] 必填 | {_codes(data.get('step_required') or [])} |",
        f"| L2 必填判定（缺省即 FAIL） | {_codes(l2)} |",
        f"| L1 判定字段 | {l1_txt} |",
        f"| 缺省只 WARN | {_codes(warn_absent)} |",
        "",
        "| 枚举键 | 含义 | 取值 |",
        "| --- | --- | --- |",
    ]
    for key, vals in (data.get("enums") or {}).items():
        lines.append("| `%s` | %s | %s |" % (key, ENUM_LABELS.get(key, key), " / ".join(vals)))
    return "\n".join(lines)


def replace_block(text: str, begin: str, end: str, inner: str) -> str | None:
    """把 `text` 中 `begin`…`end` 之间的内容替换为 `inner`；标记缺失/倒序返回 None（调用方 FAIL）。"""
    i = text.find(begin)
    j = text.find(end)
    if i < 0 or j < 0 or j < i:
        return None
    if text.find(begin, i + len(begin)) >= 0 or text.find(end, j + len(end)) >= 0:
        return None
    return text[:i + len(begin)] + "\n" + inner.rstrip("\n") + "\n" + text[j:]
