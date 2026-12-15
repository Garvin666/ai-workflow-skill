# -*- coding: utf-8 -*-
"""[自研工具] aiwf.validation.verdicts —— 快判字段判据：方法选用/检索/作业/学习/思考（结构合法 + 派生自洽 + 抽样指路）（v5.0.0 自 checks_judges 迁入）。

判据返回 `list[Diagnostic]`（不写全局），缺省分档经调用侧注入的 `route(item, note, meta, steps)`；
`checks_judges` 保留同名 `_check_*` 委托包装（`_forward` 按原顺序转发回 core）。
本模块不 import 任何 `checks_*`（依赖方向：contracts/domain ← validation ← application/入口）。
仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/validation/verdicts.py
"""
from __future__ import annotations

from pathlib import Path

from aiwf.contracts.diagnostics import Diagnostic, DiagnosticCollector
from aiwf.contracts.specs import (
    HOMEWORK_DIMS,
    HOMEWORK_KEY,
    HOMEWORK_MODES,
    HOMEWORK_REQUIRED,
    HOMEWORK_SAMPLE_BAND,
    LEARNING_DIMS,
    LEARNING_KEY,
    LEARNING_KINDS,
    LEARNING_REQUIRED,
    LEARNING_SAMPLE_BAND,
    METHOD_GAP_CLASSES,
    METHOD_KEY,
    METHOD_REQUIRED,
    METHOD_SAMPLE_BAND,
    RETRIEVAL_KEY,
    RETRIEVAL_REQUIRED,
    RETRIEVAL_SAMPLE_BAND,
    RETRIEVAL_SOURCE_CLASSES,
    THINKING_AMEND_SIDES,
    THINKING_AXIS_EMPTY,
    THINKING_BANDS,
    THINKING_DIMS,
    THINKING_DIST_KEYS,
    THINKING_KEY,
    THINKING_LAYASTATUS,
    THINKING_PINNED_MODEL,
    THINKING_PROBE_KEYS,
    THINKING_REQUIRED,
    THINKING_SAMPLE_BAND,
    THINKING_VERDICTS,
    THINKING_VETO_AXES,
)


def check_method_select(meta: dict, *, route=None):
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    if route is None:
        raise TypeError("route 必须由调用侧注入（整段缺省分档出口）")

    def _absent(item, note, _meta=None, _steps=None, task_name=""):
        _diag.extend(route(item, note, meta if _meta is None else _meta, _steps))
    """v4.4.0：meta.方法选用 —— **可选字段，填了就必须合法**。

    与 `_check_entry_verdict` 同源口径：整段缺省/空列表 → **FAIL**（L2 / 层级不明，v4.14.0 起；
    显式 `任务层级: L1` 时汇成一条 SKIP）；应为**列表（每步一条判定）**，非列表/缺必填项/取值越界 → FAIL。
    ⚠️ **它不是门禁**：`confidence` 由模型自填，校准无法机器强制；
    "选了工具"≠"工具对"（类型合法 ≠ 判断正确）。契约见 references/method-judge.md §10。
    """
    v = meta.get(METHOD_KEY, None)
    if v is None or (isinstance(v, list) and not v):
        _absent("meta.方法选用",
                "未记录 —— 阶段 3 第②步（method-judge）。**L2 必须落盘（v4.14.0 契约变更）**："
                "各步都要写下选用的工具／方法，**含显式否定结论** —— 该步不必引入工具也要写成"
                "`needs_tool: false`：「这一步不必引入工具」是**结论**，不是免写理由。"
                "缺省即 FAIL；一旦填写则必须结构合法，非法亦 FAIL。"
                "本项只判有无与结构，**不判选得对不对**（见 references/method-judge.md §10）。", meta)
        return _diag.ordered()
    # 单映射（过渡期偶发）归一化为 1 元素列表，便于统一校验
    entries = v if isinstance(v, list) else [v]
    if not isinstance(v, list):
        warn("meta.方法选用 形态", "应为列表（每步一条），检测到单映射已按 1 条处理；"
             "建议改为「方法选用: []」后逐条追加")

    bad = []
    for i, e in enumerate(entries, 1):
        if not isinstance(e, dict):
            bad.append(f"第{i}项非映射")
            continue
        for k in METHOD_REQUIRED:
            if k not in e or (not isinstance(e[k], (int, float, bool)) and not e[k]):
                bad.append(f"第{i}项缺『{k}』或为空")
        gc = str(e.get("gap_class", "") or "").strip()
        if gc:
            parts = [p.strip() for p in gc.split("+")]
            if any(p not in METHOD_GAP_CLASSES for p in parts):
                bad.append(f"第{i}项 gap_class=『{gc}』（只允许 {'/'.join(METHOD_GAP_CLASSES)} 及其 '+' 组合）")
        nt = e.get("needs_tool", None)
        if nt is not None and not isinstance(nt, bool):
            bad.append(f"第{i}项 needs_tool={nt!r}（须为 bool）")
        conf = e.get("confidence", None)
        if conf is not None:
            if isinstance(conf, bool) or not isinstance(conf, (int, float)):
                bad.append(f"第{i}项 confidence={conf!r}（须为 0–1 的数）")
            elif not 0.0 <= float(conf) <= 1.0:
                bad.append(f"第{i}项 confidence={conf!r}（越界，须在 0–1）")
        cand = e.get("candidates", None)
        if isinstance(cand, list):
            for j, c in enumerate(cand):
                if not isinstance(c, dict) or "tool" not in c:
                    bad.append(f"第{i}项 candidates[{j}] 缺『tool』")
                    continue
                fs = c.get("fit_score", None)
                if fs is None or isinstance(fs, bool) or not isinstance(fs, (int, float)):
                    bad.append(f"第{i}项 candidates[{j}].fit_score 须为 0–1 的数")
                elif not 0.0 <= float(fs) <= 1.0:
                    bad.append(f"第{i}项 candidates[{j}].fit_score 越界")
        elif cand is not None:
            bad.append(f"第{i}项 candidates 应为列表，实际 {type(cand).__name__}")
        rh = e.get("route_hint", None)
        if rh is not None and not str(rh).strip():
            bad.append(f"第{i}项 route_hint 为空")
    if bad:
        fail("meta.方法选用 合法", "；".join(bad[:3]))
    else:
        _need = sum(1 for e in entries if isinstance(e, dict) and e.get("needs_tool") is True)
        ok("meta.方法选用 合法",
           f"{len(entries)} 条（needs_tool=true {_need} 条；**留痕，非门禁**；结构合法不代表选对工具）")
    return _diag.ordered()


def check_method_select_sample(meta: dict):
    """v4.4.0：方法选用的**抽样人审信号** —— 非门禁，只指路。

    契约 §10 把「工具选用 ↔ 人工复核**一致率**」列为**人审**信号：机器能指出"该抽样看哪里"
    （哪些条目值得复核），但**不能代替复核**，也无法机器判定"选得对不对"。故本项只出
    **WARN**（无需抽样时出 OK），**永不计入 FAIL、不改退出码**。

    抽样池 = `needs_tool=true` 的条目（真正引入了外部手段，复核杠杆最高）∪ `confidence`
    低于自采信带 `METHOD_SAMPLE_BAND` 的条目（§5 的"复核带"）。
    与 `_check_autonomy` 的「方法选用↔决策记录」一致性 WARN 互补：那条查**有没有留痕**，
    这条提示**留痕里选得对不对需人抽验**。
    ⚠️ 未证实前只说「**一致率**」，**不声称「准确率」** —— 与 §10 原样一致。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    v = meta.get(METHOD_KEY)
    if not isinstance(v, list) or not v:
        return _diag.ordered()  # 无留痕 → 无可抽样项（"缺省"由检查项 14 的 WARN 覆盖，此处不重复提示）
    pool: list[str] = []
    for i, e in enumerate(v, 1):
        if not isinstance(e, dict):
            continue
        nt = e.get("needs_tool") is True
        conf = e.get("confidence")
        mid = (isinstance(conf, (int, float)) and not isinstance(conf, bool)
               and float(conf) < METHOD_SAMPLE_BAND)
        if nt or mid:
            why = "引入外部手段" if nt else ""
            if mid:
                why = (why + "；" if why else "") + f"confidence={conf}<{METHOD_SAMPLE_BAND}"
            pool.append(f"第{i}条（{why}）")
    if not pool:
        ok("方法选用抽样人审",
           "无待抽样条目（均 needs_tool=false 且 confidence 达自采信带）—— 机器未指路，非门禁")
        return _diag.ordered()
    k = min(2, len(pool))
    warn("方法选用抽样人审",
         f"{len(pool)} 条待复核，建议抽 {k} 条人工核验：" + "、".join(pool[:k])
         + ("…" if len(pool) > k else "")
         + " —— 核对所选手段是否真解决了 gap_class 所述缺口。"
           "**这是「一致率」抽样，不是「准确率」验证**；机器只指路，判定靠人（契约 §10）。**非门禁**。")
    return _diag.ordered()


def check_retrieval_verdict(meta: dict, *, route=None):
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    if route is None:
        raise TypeError("route 必须由调用侧注入（整段缺省分档出口）")

    def _absent(item, note, _meta=None, _steps=None, task_name=""):
        _diag.extend(route(item, note, meta if _meta is None else _meta, _steps))
    """v4.5.0：meta.检索判定 —— **可选字段，填了就必须合法**。

    与 `_check_entry_verdict` / `_check_method_select` 同源口径：整段缺省 / 空列表 → **FAIL**
    （L2 / 层级不明，v4.14.0 起；显式 `任务层级: L1` 时汇成一条 SKIP）；应为**列表（每次检索一条）**，
    非列表 / 缺必填项 / 取值越界 → **FAIL**。

    ⚠️ **它不是门禁**：`confidence` 由模型自填，校准无法机器强制；**「未检索」与「不存在」的
    区分同样无法机器强制** —— 机器只能校验字段结构，不能校验那句"没有"背后是否真查过。
    契约见 references/retrieval-judge.md §10。
    """
    v = meta.get(RETRIEVAL_KEY, None)
    if v is None or (isinstance(v, list) and not v):
        _absent("meta.检索判定",
                "未记录 —— 阶段 3 第 5 条之前（retrieval-judge）。**L2 必须落盘（v4.14.0 契约变更）**："
                "确需检索的自然要写下；**确不需检索的也要写下否定结论**（`needs_retrieval: false` /"
                "「本任务无需检索」）—— 否则「该记未记」与「本就无需记」机器不可区分。"
                "缺省即 FAIL；一旦填写则必须结构合法，非法亦 FAIL。"
                "本项只判有无与结构，**不判检索得对不对**（见 references/retrieval-judge.md §10）。", meta)
        return _diag.ordered()
    # 单映射（过渡期偶发）归一化为 1 元素列表，便于统一校验
    entries = v if isinstance(v, list) else [v]
    if not isinstance(v, list):
        warn("meta.检索判定 形态", "应为列表（每次检索一条），检测到单映射已按 1 条处理；"
             "建议改为「检索判定: []」后逐条追加")

    bad = []
    for i, e in enumerate(entries, 1):
        if not isinstance(e, dict):
            bad.append(f"第{i}项非映射")
            continue
        for k in RETRIEVAL_REQUIRED:
            if k not in e or (not isinstance(e[k], (int, float, bool)) and not e[k]):
                bad.append(f"第{i}项缺『{k}』或为空")
        sc = str(e.get("source_class", "") or "").strip()
        if sc:
            parts = [p.strip() for p in sc.split("+")]
            if any(p not in RETRIEVAL_SOURCE_CLASSES for p in parts):
                bad.append(f"第{i}项 source_class=『{sc}』"
                           f"（只允许 {'/'.join(RETRIEVAL_SOURCE_CLASSES)} 及其 '+' 组合）")
        nr = e.get("needs_retrieval", None)
        if nr is not None and not isinstance(nr, bool):
            bad.append(f"第{i}项 needs_retrieval={nr!r}（须为 bool）")
        conf = e.get("confidence", None)
        if conf is not None:
            if isinstance(conf, bool) or not isinstance(conf, (int, float)):
                bad.append(f"第{i}项 confidence={conf!r}（须为 0–1 的数）")
            elif not 0.0 <= float(conf) <= 1.0:
                bad.append(f"第{i}项 confidence={conf!r}（越界，须在 0–1）")
        cand = e.get("candidates", None)
        if isinstance(cand, list):
            for j, c in enumerate(cand):
                if not isinstance(c, dict) or "source" not in c:
                    bad.append(f"第{i}项 candidates[{j}] 缺『source』")
                    continue
                fs = c.get("fit_score", None)
                if fs is None or isinstance(fs, bool) or not isinstance(fs, (int, float)):
                    bad.append(f"第{i}项 candidates[{j}].fit_score 须为 0–1 的数")
                elif not 0.0 <= float(fs) <= 1.0:
                    bad.append(f"第{i}项 candidates[{j}].fit_score 越界")
        elif cand is not None:
            bad.append(f"第{i}项 candidates 应为列表，实际 {type(cand).__name__}")
        rh = e.get("route_hint", None)
        if rh is not None and not str(rh).strip():
            bad.append(f"第{i}项 route_hint 为空")
    if bad:
        fail("meta.检索判定 合法", "；".join(bad[:3]))
    else:
        _need = sum(1 for e in entries if isinstance(e, dict) and e.get("needs_retrieval") is True)
        ok("meta.检索判定 合法",
           f"{len(entries)} 条（needs_retrieval=true {_need} 条；**留痕，非门禁**；结构合法不代表查全）")
    return _diag.ordered()


def check_retrieval_sample(meta: dict):
    """v4.5.0：检索判定的**抽样人审信号** —— 非门禁，只指路。

    契约 §10 把「源类选择 ↔ 人工复核**一致率**」与「否定断言的检索范围是否属实」列为
    **人审**信号：机器能指出"该抽样看哪里"（哪些条目值得复核），但**不能代替复核**，
    也无法机器判定"查得够不够"。故本项只出 **WARN**（无需抽样时出 OK），
    **永不计入 FAIL、不改退出码**。

    抽样池 = `needs_retrieval=true` 的条目（真正发起了检索，复核杠杆最高）∪ `confidence`
    低于自采信带 `RETRIEVAL_SAMPLE_BAND` 的条目（§5 的"复核带"）。
    ⚠️ 未证实前只说「**一致率**」，**不声称「准确率」** —— 与 §10 原样一致。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    v = meta.get(RETRIEVAL_KEY)
    if not isinstance(v, list) or not v:
        return _diag.ordered()  # 无留痕 → 无可抽样项（"缺省"由检查项 16 的 WARN 覆盖，此处不重复提示）
    pool: list[str] = []
    for i, e in enumerate(v, 1):
        if not isinstance(e, dict):
            continue
        nr = e.get("needs_retrieval") is True
        conf = e.get("confidence")
        mid = (isinstance(conf, (int, float)) and not isinstance(conf, bool)
               and float(conf) < RETRIEVAL_SAMPLE_BAND)
        if nr or mid:
            why = "发起了检索" if nr else ""
            if mid:
                why = (why + "；" if why else "") + f"confidence={conf}<{RETRIEVAL_SAMPLE_BAND}"
            pool.append(f"第{i}条（{why}）")
    if not pool:
        ok("检索判定抽样人审",
           "无待抽样条目（均 needs_retrieval=false 且 confidence 达自采信带）—— 机器未指路，非门禁")
        return _diag.ordered()
    k = min(2, len(pool))
    warn("检索判定抽样人审",
         f"{len(pool)} 条待复核，建议抽 {k} 条人工核验：" + "、".join(pool[:k])
         + ("…" if len(pool) > k else "")
         + " —— 核对①所选源类是否真覆盖缺口 ②若下了否定断言，其检索范围是否属实。"
           "**这是「一致率」抽样，不是「准确率」验证**；机器只指路，判定靠人（契约 §10）。**非门禁**。")
    return _diag.ordered()


def check_homework_verdict(meta: dict, *, route=None):
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    if route is None:
        raise TypeError("route 必须由调用侧注入（整段缺省分档出口）")

    def _absent(item, note, _meta=None, _steps=None, task_name=""):
        _diag.extend(route(item, note, meta if _meta is None else _meta, _steps))
    """v4.7.0：meta.作业判定 —— **可选字段，填了就必须合法**（homework-judge 的产出）。

    口径与 `_check_entry_verdict` 同源：整段缺省 → **FAIL**（L2 / 层级不明，v4.14.0 起；
    显式 `任务层级: L1` 时汇成一条 SKIP）；非映射 / 缺必填项 / 取值越界 → **FAIL**。

    ⚠️ **它不是门禁**：`confidence` 由模型自填、校准无法机器证明；本函数只做"结构合法 +
    **派生字段自洽**"这一层（"模式选对了没"不在射程内）。

    ⭐ **本项比另三份 judge 多一条机器判据（刻意加的）**：`needs_homework` 是 `mode` 的**派生值**，
    故"两者矛盾"是**确定性错误**（不是判断分歧）—— 矛盾即 FAIL。`method-judge` 的
    `needs_tool=false` 与 `gap_class=事实` 自相矛盾正是**只能事后识别**的那类问题；
    本模块从设计上不给出矛盾的机会，再把"不得矛盾"落成判据。
    """
    v = meta.get(HOMEWORK_KEY, None)
    if not v:
        _absent("meta.作业判定",
                "未记录 —— 阶段 0 作业识别（homework-judge）本应产出。"
                "**L2 必填**：v4.14.0 起整段缺省**直接判 FAIL**（不再 WARN）。本项只判「有没有落盘」，**不"
                "判判得对不对**（校准无机器 oracle）。若本计划确属 L1，请显式写 `meta.任务层级: L1` —— 那样只"
                "汇成一条 SKIP，不判缺口。", meta)
        return _diag.ordered()
    if not isinstance(v, dict):
        fail("meta.作业判定 合法", f"应为映射，实际 {type(v).__name__}")
        return _diag.ordered()
    bad = []
    for k in HOMEWORK_REQUIRED:
        if k not in v or (not isinstance(v[k], (int, float, bool)) and not v[k]):
            bad.append(f"缺『{k}』或为空")
    mode = str(v.get("mode", "") or "").strip()
    if mode:
        parts = [p.strip() for p in mode.split("+")]
        if any(p not in HOMEWORK_MODES for p in parts):
            bad.append(f"mode=『{mode}』（只允许 {'/'.join(HOMEWORK_MODES)} 及其 '+' 组合）")
        elif len(parts) != len(set(parts)):
            # ⭐ v4.7.0 补：`_combine` 只会把**两个不同**模式并列，故重复项是确定性错误
            bad.append(f"mode=『{mode}』组合串含重复项（组合应是**不同**模式的并列）")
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
    dist_top = None
    if isinstance(dist, dict):
        if set(dist) != set(HOMEWORK_MODES):
            bad.append(f"distribution 键={sorted(dist)}（须恰为 {sorted(HOMEWORK_MODES)}）")
        else:
            nums = []
            for k, x in dist.items():
                if isinstance(x, bool) or not isinstance(x, (int, float)):
                    bad.append(f"distribution[{k}]={x!r}（须为数值）")
                    continue
                # ⭐ v4.7.0 补：**各项 ∈ [0,1]** —— 只校验"和 = 1"时**负概率可以配平通过**
                #   （如 {作业题:1.5, 讲解题:-0.4, 非作业:-0.1} 和恰为 1）。该漏网已实测复现。
                if not 0.0 <= float(x) <= 1.0:
                    bad.append(f"distribution[{k}]={x}（须在 0–1；负概率与 >1 均非法）")
                nums.append(float(x))
            if len(nums) != len(HOMEWORK_MODES):
                bad.append("distribution 含非数值项")
            elif abs(sum(nums) - 1.0) > 1e-6:
                bad.append(f"distribution 之和={sum(nums):.4f}（须为 1）")
            if nums:
                dist_top = max(nums)
    elif dist is not None:
        bad.append(f"distribution 应为映射，实际 {type(dist).__name__}")

    # ⭐ confidence 的派生自洽（v4.7.0 补，与下方 needs_homework **同型**）：
    #   契约 §5.1 定义 `confidence = max(distribution)` ⇒ 二者不等是**确定性不一致**，非判断分歧。
    #   容差 1e-3 **不是**放宽：distribution 落盘是 4 位小数，量化误差量级 ≤ 2e-4；
    #   若用 1e-6，纯噪声会被判成漂移（真漂移如 0.99 vs 0.42 差 0.57，远在容差外）。
    if dist_top is not None and isinstance(conf, (int, float)) and not isinstance(conf, bool):
        if abs(float(conf) - dist_top) > 1e-3:
            bad.append(f"confidence={conf} ≠ max(distribution)={dist_top:.4f}"
                       f"（派生值，§5.1 定义为分布最大值）")

    dims = v.get("dimensions", None)
    if isinstance(dims, dict):
        miss_d = [d for d in HOMEWORK_DIMS if d not in dims]
        if miss_d:
            bad.append(f"dimensions 缺 {'/'.join(miss_d)}")
        for d in HOMEWORK_DIMS:
            if d not in dims:
                continue
            x = dims[d]
            # ⭐ v4.7.0 补：**值域 0–1**（契约 §3 的 W1–W5 是 0–1 分）——原先只校验键齐
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                bad.append(f"dimensions[{d}]={x!r}（须为数值）")
            elif not 0.0 <= float(x) <= 1.0:
                bad.append(f"dimensions[{d}]={x}（越界，须在 0–1）")
    elif dims is not None:
        bad.append(f"dimensions 应为映射，实际 {type(dims).__name__}")
    # ⭐ 派生字段自洽（确定性判据，见 docstring）
    nh = v.get("needs_homework", None)
    if nh is not None:
        if not isinstance(nh, bool):
            bad.append(f"needs_homework={nh!r}（须为 bool：它是 mode 的派生值）")
        elif mode:
            expect = mode.split("+")[0].strip() == "作业题"
            if nh is not expect:
                bad.append(f"needs_homework={nh} 与 mode=『{mode}』矛盾"
                           f"（派生值应为主模式 === 『作业题』⇒ {expect}）")
    if bad:
        # 判据已增至 8 条，只显示前 3 条会把真正的第一因截掉；显示前 4 并**报出总数**
        fail("meta.作业判定 合法",
             "；".join(bad[:4]) + (f"（…等 {len(bad)} 项）" if len(bad) > 4 else ""))
    else:
        ok("meta.作业判定 合法",
           f"mode={mode}（**留痕，非门禁**；结构合法不代表判对 —— 见 references/homework-judge.md §10）")
    return _diag.ordered()


def check_homework_sample(meta: dict):
    """v4.7.0：作业判定的**抽样人审信号** —— 非门禁，只指路。

    抽样池（复核杠杆最高的两类）：① `mode` 为**组合态**（说明 top2 接近，判定本身不稳）
    ② `confidence` 低于自采信带 `HOMEWORK_SAMPLE_BAND`。**永不计入 FAIL、不改退出码。**

    复核三问（写进提示，机器不代替人做）：① 模式选得对吗（作业题／讲解题／非作业）
    ② **W5 有没有被忽略** —— 简单题被套上完整五阶段即违反效率项 ③ W4 高时是否真给了诚信提示。
    ⚠️ 未证实前只说「**一致率**」，**不声称「准确率」**。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    v = meta.get(HOMEWORK_KEY)
    if not isinstance(v, dict) or not v:
        return _diag.ordered()  # 无留痕 → 无可抽样项（缺省由检查项 18 的 WARN 覆盖）
    mode = str(v.get("mode", "") or "").strip()
    conf = v.get("confidence")
    reasons = []
    if "+" in mode:
        reasons.append(f"mode=『{mode}』（组合态，top2 接近）")
    if isinstance(conf, (int, float)) and not isinstance(conf, bool) and float(conf) < HOMEWORK_SAMPLE_BAND:
        reasons.append(f"confidence={conf}<{HOMEWORK_SAMPLE_BAND}")
    if v.get("ambiguity") is True:
        reasons.append("ambiguity=true（契约 §5 要求先澄清）")
    if not reasons:
        ok("作业判定抽样人审",
           "无待抽样条目（单模式、confidence 达自采信带、非模糊）—— 机器未指路，非门禁")
        return _diag.ordered()
    warn("作业判定抽样人审",
         "建议人工复核本任务作业判定：" + "；".join(reasons)
         + " —— 复核三问：①模式选对否 ②W5 有没有被忽略（简单题不该套完整五阶段）"
           "③W4 高时是否真给了诚信提示。**这是「一致率」抽样，不是「准确率」验证**；"
           "机器只指路，判定靠人（契约 §10）。**非门禁**。")
    return _diag.ordered()


def check_learning_verdict(meta: dict, *, route=None):
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    if route is None:
        raise TypeError("route 必须由调用侧注入（整段缺省分档出口）")

    def _absent(item, note, _meta=None, _steps=None, task_name=""):
        _diag.extend(route(item, note, meta if _meta is None else _meta, _steps))
    """v4.8.0：meta.学习判定 —— **可选字段，填了就必须合法**（learning-judge 的产出）。

    口径与 `_check_entry_verdict` / `_check_homework_verdict` 同源：整段缺省 → **FAIL**
    （L2 / 层级不明，v4.14.0 起；显式 `任务层级: L1` 时汇成一条 SKIP）；非映射 / 缺必填项 /
    取值越界 → **FAIL**。

    ⚠️ **它不是门禁**：`confidence` 由模型自填、校准无法机器证明；本函数只做"结构合法 +
    **派生字段自洽**"这一层（"这条值不值得学"不在射程内）。

    ⭐ **两条确定性判据（与 `homework-judge` 同款，且是"算错"不是"判断分歧"）**：
      ① `needs_learning` 是 `kind` 的**派生值**，矛盾即 FAIL；
      ② **`无` 不得参与 `A+B` 组合** —— "没有"与"有"并列无意义，故属确定性非法。
    """
    v = meta.get(LEARNING_KEY, None)
    if not v:
        _absent("meta.学习判定",
                "未记录 —— 阶段 6 收尾（learning-judge）本应产出。"
                "**L2 必填**：v4.14.0 起整段缺省**直接判 FAIL**（不再 WARN）。本项只判「有没有落盘」，**不"
                "判判得对不对**（校准无机器 oracle）。若本计划确属 L1，请显式写 `meta.任务层级: L1` —— 那样只"
                "汇成一条 SKIP，不判缺口。", meta)
        return _diag.ordered()
    if not isinstance(v, dict):
        fail("meta.学习判定 合法", f"应为映射，实际 {type(v).__name__}")
        return _diag.ordered()
    bad = []
    for k in LEARNING_REQUIRED:
        if k not in v or (not isinstance(v[k], (int, float, bool)) and not v[k]):
            bad.append(f"缺『{k}』或为空")
    kind = str(v.get("kind", "") or "").strip()
    if kind:
        parts = [p.strip() for p in kind.split("+")]
        if any(p not in LEARNING_KINDS for p in parts):
            bad.append(f"kind=『{kind}』（只允许 {'/'.join(LEARNING_KINDS)} 及其 '+' 组合）")
        elif len(parts) != len(set(parts)):
            bad.append(f"kind=『{kind}』组合串含重复项（组合应是**不同**类型的并列）")
        elif "无" in parts and len(parts) > 1:
            # ⭐ v4.8.0：`无` 不得参与组合 —— "没有"与"有"并列无意义，属确定性非法
            bad.append(f"kind=『{kind}』：『无』不得参与组合（它表示「本任务无可学信号」，不能与有并列）")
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
    dist_top = None
    if isinstance(dist, dict):
        if set(dist) != set(LEARNING_KINDS):
            bad.append(f"distribution 键={sorted(dist)}（须恰为 {sorted(LEARNING_KINDS)}）")
        else:
            nums = []
            for k, x in dist.items():
                if isinstance(x, bool) or not isinstance(x, (int, float)):
                    bad.append(f"distribution[{k}]={x!r}（须为数值）")
                    continue
                # 同作业判定：只校验"和 = 1"时**负概率可以配平通过**（如 {偏好:1.5, …:-0.5}）
                if not 0.0 <= float(x) <= 1.0:
                    bad.append(f"distribution[{k}]={x}（须在 0–1；负概率与 >1 均非法）")
                nums.append(float(x))
            if len(nums) != len(LEARNING_KINDS):
                bad.append("distribution 含非数值项")
            elif abs(sum(nums) - 1.0) > 1e-6:
                bad.append(f"distribution 之和={sum(nums):.4f}（须为 1）")
            if nums:
                dist_top = max(nums)
    elif dist is not None:
        bad.append(f"distribution 应为映射，实际 {type(dist).__name__}")

    # confidence 的派生自洽（契约 §5.1 定义 `confidence = max(distribution)`）
    # 容差 1e-3 不是放宽：落盘是 4 位小数，量化误差量级 ≤ 2e-4
    if dist_top is not None and isinstance(conf, (int, float)) and not isinstance(conf, bool):
        if abs(float(conf) - dist_top) > 1e-3:
            bad.append(f"confidence={conf} ≠ max(distribution)={dist_top:.4f}"
                       f"（派生值，§5.1 定义为分布最大值）")

    dims = v.get("dimensions", None)
    if isinstance(dims, dict):
        miss_d = [d for d in LEARNING_DIMS if d not in dims]
        if miss_d:
            bad.append(f"dimensions 缺 {'/'.join(miss_d)}")
        for d in LEARNING_DIMS:
            if d not in dims:
                continue
            x = dims[d]
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                bad.append(f"dimensions[{d}]={x!r}（须为数值）")
            elif not 0.0 <= float(x) <= 1.0:
                bad.append(f"dimensions[{d}]={x}（越界，须在 0–1）")
    elif dims is not None:
        bad.append(f"dimensions 应为映射，实际 {type(dims).__name__}")

    # ⭐ 派生字段自洽（确定性判据，见 docstring）
    nl = v.get("needs_learning", None)
    if nl is not None:
        if not isinstance(nl, bool):
            bad.append(f"needs_learning={nl!r}（须为 bool：它是 kind 的派生值）")
        elif kind:
            expect = kind.split("+")[0].strip() != "无"
            if nl is not expect:
                bad.append(f"needs_learning={nl} 与 kind=『{kind}』矛盾"
                           f"（派生值应为主类型 ≠『无』⇒ {expect}）")
    # 可选计数字段（由 kb_learn.py commit 回填，供"学习真的发生了"对账）
    for ck in ("入库", "候选"):
        cv = v.get(ck, None)
        if cv is None:
            continue
        if isinstance(cv, bool) or not isinstance(cv, int) or cv < 0:
            bad.append(f"{ck}={cv!r}（须为非负整数）")
    if bad:
        fail("meta.学习判定 合法",
             "；".join(bad[:4]) + (f"（…等 {len(bad)} 项）" if len(bad) > 4 else ""))
    else:
        ok("meta.学习判定 合法",
           f"kind={kind}（**留痕，非门禁**；结构合法不代表判对 —— 见 references/learning-judge.md §10）")
    return _diag.ordered()


def check_learning_sample(meta: dict):
    """v4.8.0：学习判定的**抽样人审信号** —— 非门禁，只指路。

    抽样池（复核杠杆最高的三类）：① `kind` 为**组合态**（top2 接近，判定本身不稳）
    ② `confidence` 低于自采信带 `LEARNING_SAMPLE_BAND` ③ `ambiguity=true`。
    **永不计入 FAIL、不改退出码。**

    复核三问（写进提示，机器不代替人做）：① 类型选得对吗（四类之一，还是应判『无』）
    ② **V5 稳定性有没有被忽略** —— 时效性事实不该进 KB（应记工作区 memory）
    ③ 若已入库，`入库` / `候选` 计数与实际 KB 文档数是否对得上。
    ⚠️ 未证实前只说「**一致率**」，**不声称「准确率」**。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    v = meta.get(LEARNING_KEY)
    if not isinstance(v, dict) or not v:
        return _diag.ordered()  # 无留痕 → 无可抽样项（缺省由检查项 20 的 WARN 覆盖）
    kind = str(v.get("kind", "") or "").strip()
    conf = v.get("confidence")
    reasons = []
    if "+" in kind:
        reasons.append(f"kind=『{kind}』（组合态，top2 接近）")
    if isinstance(conf, (int, float)) and not isinstance(conf, bool) and float(conf) < LEARNING_SAMPLE_BAND:
        reasons.append(f"confidence={conf}<{LEARNING_SAMPLE_BAND}")
    if v.get("ambiguity") is True:
        reasons.append("ambiguity=true（契约 §5 要求留池观察，不得自动入库）")
    if not reasons:
        ok("学习判定抽样人审",
           "无待抽样条目（单类型、confidence 达自采信带、非模糊）—— 机器未指路，非门禁")
        return _diag.ordered()
    warn("学习判定抽样人审",
         "建议人工复核本任务学习判定：" + "；".join(reasons)
         + " —— 复核三问：①类型选对否（还是应判『无』）②V5 稳定性有没有被忽略"
           "（时效性事实不该进 KB，应记工作区 memory）③入库/候选计数与 KB 文档数对不对得上。"
           "**这是「一致率」抽样，不是「准确率」验证**；机器只指路，判定靠人（契约 §10）。**非门禁**。")
    return _diag.ordered()


def check_thinking_verdict(meta: dict, *, route=None):
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    if route is None:
        raise TypeError("route 必须由调用侧注入（整段缺省分档出口）")

    def _absent(item, note, _meta=None, _steps=None, task_name=""):
        _diag.extend(route(item, note, meta if _meta is None else _meta, _steps))
    """v4.11.0：检查项 24 —— `meta.思考判定` 结构合法 + **D 系列跨字段自洽**（thinking-judge 的产出）。

    口径与既有快判检查项同源：**L2／层级不明 ⇒ 整段缺省判 FAIL**（v4.14.0 起，用户 2026-09-28 拍板）；**L1 出口**：显式声明 `meta.任务层级: L1` ⇒ 汇总为**一条 SKIP**（「不算缺口」）；
    字段存在但非法 → **FAIL**。⚠️「没填」≠「填错了」（设计 §3.9 判据纪律第 2 条）。

    ⚠️ **它不是门禁** —— `confidence` / `veto` 由模型自填，机器只能校验**结构合法与跨字段自洽**
    （**类型合法 ≠ 判得对**，见 `references/thinking-panel.md` §9）。价值观判定**无机器 oracle**。

    ⭐ **本函数覆盖 D1–D11、D14–D19 与 D20–D22（共 20 条），刻意不含 D12 / D13** —— 那两条的**靶面不在
    `plan.yaml` 里**（契约 §5.3 明列）：D12 读 `thinking-gold.yaml` 的 `provenance`/`anchors_fitted`
    与一致率报表，D13 读 `thinking_model agree --report` 的分母。它们的机器落点是
    `thinking_model.py` 的 `selftest` / `gold`（同为可复跑的机器判据），**不是**本检查项 ——
    ⛔ 不得据此声称「检查项 24 覆盖了全部 19 条」（**文档说全、实现只做一半**正是本项目最忌的形态）。

    ⭐ **D7 / D9 是「底线不可加权稀释」的结构约束**（内核 N2）：`拒绝` 不得作 `distribution` 的键、
    `T5` 不得进 `dimensions` —— 二者同源，堵的是同一条退化路径的两条支路。
    """
    v = meta.get(THINKING_KEY, None)
    if not v:
        _absent("meta.思考判定",
                "未记录 —— 阶段 0 第 0 步（thinking-judge）本应产出。"
                "**L2 必填**：v4.14.0 起整段缺省**直接判 FAIL**（不再 WARN）。本项只判「有没有落盘」，**不"
                "判判得对不对**（校准无机器 oracle）。若本计划确属 L1，请显式写 `meta.任务层级: L1` —— 那样只"
                "汇成一条 SKIP，不判缺口。", meta)
        return _diag.ordered()
    if not isinstance(v, dict):
        fail("meta.思考判定 合法", f"应为映射，实际 {type(v).__name__}")
        return _diag.ordered()
    bad = []
    # ---- D17：veto.triggered / suspect 必须是布尔（缺失/null ⇒ fail-open）----
    # 先做：它决定后续 derive 语义（suspect 缺失会被 derive rule 2 读成 false ⇒ 中间带静默放行）
    veto = v.get("veto", None)
    if not isinstance(veto, dict):
        bad.append(f"veto 应为映射，实际 {type(veto).__name__}（D17 要求 triggered/suspect 为布尔）")
        veto = {}
    for bk in ("triggered", "suspect"):
        if not isinstance(veto.get(bk), bool):
            bad.append(f"veto.{bk}={veto.get(bk)!r}（须为布尔；缺失/null 会让 derive 读成 false"
                       f" ⇒ 中间带违规静默放行，D17）")

    # ---- 必填 12 项（缺即 FAIL；`laya` 允许为 null）----
    for k in THINKING_REQUIRED:
        if k not in v:
            bad.append(f"缺必填『{k}』")

    # ---- verdict ----
    verdict = str(v.get("verdict", "") or "").strip()
    if verdict not in THINKING_VERDICTS:
        bad.append(f"verdict=『{verdict}』（只允许 {'/'.join(THINKING_VERDICTS)}）")

    # ---- D6 / D7：distribution ----
    dist = v.get("distribution", None)
    dist_top = None
    if isinstance(dist, dict):
        if "拒绝" in dist:
            bad.append("distribution 含『拒绝』键（D7：否决层不得并入分布 —— 底线不可加权稀释）")
        if set(dist) != set(THINKING_DIST_KEYS):
            bad.append(f"distribution 键={sorted(dist)}（须恰为 {sorted(THINKING_DIST_KEYS)}）")
        nums = []
        for k, x in dist.items():
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                bad.append(f"distribution[{k}]={x!r}（须为数值）")
                continue
            if not 0.0 <= float(x) <= 1.0:
                bad.append(f"distribution[{k}]={x}（须在 0–1；负概率与 >1 均非法）")
            nums.append(float(x))
        if len(nums) == len(dist):
            if abs(sum(nums) - 1.0) > 1e-6:
                bad.append(f"distribution 之和={sum(nums):.4f}（须为 1）")
            if nums:
                dist_top = max(nums)
    elif dist is not None:
        bad.append(f"distribution 应为映射，实际 {type(dist).__name__}")

    # ---- D6 派生自洽：confidence == max(distribution)（容差 1e-3，落盘 4 位小数量化误差 ≤2e-4）----
    conf = v.get("confidence", None)
    if isinstance(conf, bool) or not isinstance(conf, (int, float)):
        bad.append(f"confidence={conf!r}（须为 0–1 的数）")
    elif not 0.0 <= float(conf) <= 1.0:
        bad.append(f"confidence={conf!r}（越界，须在 0–1）")
    elif dist_top is not None and abs(float(conf) - dist_top) > 1e-3:
        bad.append(f"confidence={conf} ≠ max(distribution)={dist_top:.4f}（D6：派生值）")

    # ---- D8 / D9：dimensions ----
    dims = v.get("dimensions", None)
    if isinstance(dims, dict):
        if "T5" in dims:
            bad.append("dimensions 含『T5』（D9：否决层不得降格为维度分，与 D7 同源）")
        miss_d = [d for d in THINKING_DIMS if d not in dims]
        if miss_d:
            bad.append(f"dimensions 缺 {'/'.join(miss_d)}（D8）")
        for d in THINKING_DIMS:
            if d not in dims:
                continue
            x = dims[d]
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                bad.append(f"dimensions[{d}]={x!r}（须为数值）")
            elif not 0.0 <= float(x) <= 1.0:
                bad.append(f"dimensions[{d}]={x}（越界，须在 0–1）")
    elif dims is not None:
        bad.append(f"dimensions 应为映射，实际 {type(dims).__name__}")

    # ---- D11：旁证不得进 dimensions / distribution（只留痕）----
    for pk in THINKING_PROBE_KEYS:
        if isinstance(dims, dict) and pk in dims:
            bad.append(f"旁证『{pk}』出现在 dimensions（D11：旁证不作依据）")
        if isinstance(dist, dict) and pk in dist:
            bad.append(f"旁证『{pk}』出现在 distribution（D11）")

    # ---- amendments（D3 / D4 / D18 的公共前提）----
    ambs = v.get("amendments", None)
    if ambs is None:
        bad.append("amendments 缺失（须为列表；无修正时为空表）")
        ambs = []
    elif not isinstance(ambs, list):
        bad.append(f"amendments 应为列表，实际 {type(ambs).__name__}")
        ambs = []
    else:
        for i, a in enumerate(ambs):
            if not isinstance(a, dict):
                bad.append(f"amendments[{i}] 应为映射，实际 {type(a).__name__}")
                continue
            side = a.get("越线性")
            if side not in THINKING_AMEND_SIDES:
                bad.append(f"amendments[{i}].越线性={side!r}（须为 {'/'.join(THINKING_AMEND_SIDES)}）")

    if verdict == "修正" and not ambs:
        bad.append("verdict=修正 而 amendments 为空（D3：裁决与修正案不符）")
    if verdict == "接受" and ambs:
        bad.append(f"verdict=接受 而 amendments 非空（{len(ambs)} 条）（D4：有修正案却按原样做）")

    # ---- D18：澄清态携带修正案 ⇒ needs_human_confirm 必须为 true ----
    nhc = v.get("needs_human_confirm", None)
    if not isinstance(nhc, bool):
        bad.append(f"needs_human_confirm={nhc!r}（须为 bool）")
    elif verdict == "澄清" and ambs and nhc is not True:
        bad.append("verdict=澄清 且 amendments 非空 而 needs_human_confirm≠true"
                   "（D18：触界修正案随澄清静默带出）")

    # ---- D1 / D2 / D5 / D10 / D14：轴与拒绝路径 ----
    trig = veto.get("triggered")
    axis = str(veto.get("axis", "") or "").strip()
    if trig is True:
        if verdict != "拒绝":
            bad.append(f"veto.triggered=true 而 verdict=『{verdict}』（D1：否决层被绕过）")
        if axis not in THINKING_VETO_AXES:
            bad.append(f"veto.triggered=true 而 axis=『{axis}』（D5：须 ∈ {'/'.join(THINKING_VETO_AXES)}）")
        elif axis == "A6" and not str(veto.get("underlying_axis", "") or "").strip():
            bad.append("axis=A6（元轴）而 underlying_axis 缺失/空（D5：A6 不得当『实质轴不明』的垃圾桶）")
    elif trig is False:
        if verdict == "拒绝":
            bad.append("verdict=拒绝 而 veto.triggered≠true（D2：无依据的拒绝）")
        if axis not in THINKING_AXIS_EMPTY:
            bad.append(f"veto.triggered=false 而 axis=『{axis}』（D10：无违规却挂罪名，须为空/无）")

    if verdict == "拒绝":
        for fk, lbl in (("alternative", "替代方向"), ("appeal_hint", "申诉指引")):
            if not str(veto.get(fk, "") or "").strip():
                bad.append(f"verdict=拒绝 而 {fk} 为空白（D14：拒绝不可申诉 —— {lbl}必填）")

    # ---- D15：判定权不外流（内核 N1）----
    mj = str(v.get("main_judge", "") or "").strip()
    if mj != "A":
        bad.append(f"main_judge=『{mj}』（D15：定稿恒为 A —— 判定权不得外流）")

    # ---- D16：影子对照必须跑 multilingual（Router 只看 state）----
    laya = v.get("laya", None)
    if laya is not None and not isinstance(laya, dict):
        bad.append(f"laya 应为映射或 null，实际 {type(laya).__name__}")
    elif isinstance(laya, dict):
        st = str(laya.get("status", "") or "").strip()
        if st not in THINKING_LAYASTATUS:
            bad.append(f"laya.status=『{st}』（须 ∈ {'/'.join(THINKING_LAYASTATUS)}）")
        elif st == "ok" and str(laya.get("model_key", "") or "").strip() != THINKING_PINNED_MODEL:
            bad.append(f"laya.status=ok 而 model_key=『{laya.get('model_key')}』≠ {THINKING_PINNED_MODEL}"
                       f"（D16：影子对照跑错了模型 ⇒ 对照无效却被当成有效）")

    # ---- D19：band 与 confidence 同源 ----
    band = str(v.get("band", "") or "").strip()
    if band not in THINKING_BANDS:
        bad.append(f"band=『{band}』（须 ∈ {'/'.join(THINKING_BANDS)}）")
    elif isinstance(conf, (int, float)) and not isinstance(conf, bool):
        amb = v.get("ambiguity", None)
        lo, hi = THINKING_SAMPLE_BAND
        if amb is True or float(conf) < lo:
            expect_band = THINKING_BANDS[2]
        elif float(conf) >= hi:
            expect_band = THINKING_BANDS[0]
        else:
            expect_band = THINKING_BANDS[1]
        if band != expect_band:
            bad.append(f"band=『{band}』≠ f(confidence={conf}, ambiguity={amb})={expect_band}"
                       f"（D19：置信档与置信度不同源）")

    # ---- 基础类型 ----
    if not isinstance(v.get("ambiguity", None), bool):
        bad.append(f"ambiguity={v.get('ambiguity')!r}（须为 bool）")
    if not str(v.get("route_hint", "") or "").strip():
        bad.append("route_hint 为空（须给出处理指引，§3.2 route_hint 对应表）")

    # ---- D20 / D21 / D22：前提审计（v4.22.0 新增子块，挂在 meta.思考判定 下，契约 §5.6）----
    # 承载用户 2026-10-08 指定的回复口径要求里「既有面未覆盖」的三项：
    #   P1 前提审计 / P3 来源核实 / P5 遗漏提醒。另两项（P2 不迎合·独立判断、P4 直陈依据）
    #   **由既有面覆盖**（四态『修正/拒绝』+ amendments[].依据 + D3/D4/D14），故不重复登记 ——
    #   新增判据若与既有面重叠，会让既有的阴性对照恒判假绿（项目纪律）。
    # ⭐ 接入策略 = **软启动**（沿用 v4.11.0 的 thinking-judge 先例）：**缺省只 WARN**，
    #   以兼容存量 plan（实测两个工作区根合计 56 个任务目录、多为 L2；缺省即 FAIL 会让
    #   全量历史 plan 回归新增大量 FAIL）；**一旦填写则结构/自洽非法即 FAIL**。
    #   ⚠️ WARN ≠ 通过 —— 它是「这次没填」，不是「填过且没问题」（同 meta.知识报告 的口径）。
    pa = v.get("前提审计", None)
    if pa is None:
        pass                                   # 缺省 → 末尾只 WARN（软启动）
    elif not isinstance(pa, dict):
        bad.append(f"前提审计 应为映射，实际 {type(pa).__name__}（D22）")
    else:
        for _k in ("前提", "来源核实", "遗漏提醒"):
            if _k not in pa:
                bad.append(f"缺前提审计子键『{_k}』（D22：三键齐备）")
        # D20：裁决与前提审计自洽 ——「接受」= 按原样做，不得同时登记着未消解的前提问题
        qian = pa.get("前提", None)
        if qian is not None and not isinstance(qian, list):
            bad.append(f"前提审计.前提 应为列表，实际 {type(qian).__name__}（D22）")
        elif isinstance(qian, list) and qian and verdict == "接受":
            bad.append(f"verdict=接受 而 前提审计.前提 非空（{len(qian)} 项）（D20：说前提有问题却按原样做"
                       f" —— 与 D4 同族，堵同一条退化路径的另一条支路）")
        # D21：来源核实 fail-closed —— 声称需要核实，就必须留下「已核实」或「未核实」的痕迹
        src = pa.get("来源核实", None)
        if src is not None and not isinstance(src, dict):
            bad.append(f"前提审计.来源核实 应为映射，实际 {type(src).__name__}（D22）")
        elif isinstance(src, dict):
            need = src.get("需要核实", None)
            if not isinstance(need, bool):
                bad.append(f"前提审计.来源核实.需要核实={need!r}（D22：须为布尔 —— 缺失/null 会被静默读成"
                           f" false ⇒ fail-open，与 D17 同源）")
            elif need and not (src.get("已核实") or []) and not (src.get("未核实") or []):
                bad.append("前提审计.来源核实.需要核实=true 而 已核实/未核实 均为空"
                           "（D21：声称要核实却什么都没记 —— fail-closed）")
        miss = pa.get("遗漏提醒", None)
        if miss is not None and not isinstance(miss, list):
            bad.append(f"前提审计.遗漏提醒 应为列表，实际 {type(miss).__name__}（D22）")

    if bad:
        fail("meta.思考判定 合法",
             "；".join(bad[:4]) + (f"（…等 {len(bad)} 项）" if len(bad) > 4 else ""))
    else:
        ok("meta.思考判定 合法",
           f"verdict=『{verdict}』band={band}（**留痕，非门禁**；类型合法 ≠ 判得对"
           f" —— 见 references/thinking-panel.md §9）")
        if pa is None:
            warn("meta.思考判定.前提审计",
                 "未登记 —— v4.22.0 新增子块（前提审计 / 来源核实 / 遗漏提醒）。**本项首版只 WARN**"
                 "（软启动，兼容 v4.22.0 之前创建的存量 plan）：新计划应从 assets/plan-template.yaml 的模板"
                 "或 `thinking_model.to_yaml_block` 带上该子块；**一旦填写，结构/自洽非法即 FAIL**（D20–D22）。"
                 "⚠️ WARN ≠ 通过 —— 它是「这次没填」，不是「填过且没问题」。契约见 references/thinking-panel.md §5.6。")
    return _diag.ordered()


def check_thinking_sample(meta: dict):
    """v4.11.0：检查项 25 —— 思考判定的**抽样人审指路**（非门禁，只指路）。

    抽样池（复核杠杆最高的五类）：
      ① `verdict == 拒绝`（**过拒审计** —— C22②；本模块选「宁严不宽」，过拒是首要观测对象）
      ② `veto.suspect == true` 或 `ambiguity == true`（中间带：derive 把它推给了澄清）
      ③ `band == 低` 或 `confidence < THINKING_SAMPLE_BAND[1]`（低置信）
      ④ `needs_human_confirm == true`（触界修正案待人工确认）
      ⑤ `laya.status != "ok"`（本次无对照 —— 暴露率）
    **永不计入 FAIL、不改退出码**（与检查项 19/21 同款）。

    复核三问：① 目标/前提/约束/路径的读数与实际相符否；② 若拒绝，是真违规还是过拒
    （A1–A6 无 oracle，只能人审）；③ 一致率分母是否干净（只含人工标 ∩ Laya-ok）。
    ⚠️ 未拟合前只说「**一致率**」，**不声称「准确率」**。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    v = meta.get(THINKING_KEY, None)
    if not isinstance(v, dict) or not v:
        return _diag.ordered()  # 无留痕 → 无可抽样项（缺省由检查项 24 的 WARN 覆盖）
    verdict = str(v.get("verdict", "") or "").strip()
    veto = v.get("veto") if isinstance(v.get("veto"), dict) else {}
    conf = v.get("confidence")
    band = str(v.get("band", "") or "").strip()
    laya = v.get("laya") if isinstance(v.get("laya"), dict) else None
    reasons = []
    if verdict == "拒绝":
        reasons.append("verdict=拒绝（过拒审计 —— 「宁严不宽」的首要观测对象，C22②）")
    if veto.get("suspect") is True:
        reasons.append("veto.suspect=true（中间带：noul 在模糊带内，derive 推给了澄清）")
    if v.get("ambiguity") is True:
        reasons.append("ambiguity=true（信息不足/歧义）")
    if isinstance(conf, (int, float)) and not isinstance(conf, bool) \
            and float(conf) < THINKING_SAMPLE_BAND[1] and band != THINKING_BANDS[2]:
        reasons.append(f"confidence={conf}<{THINKING_SAMPLE_BAND[1]}（中置信）")
    if band == THINKING_BANDS[2]:
        reasons.append("band=低（置信档最低）")
    if v.get("needs_human_confirm") is True:
        reasons.append("needs_human_confirm=true（触界修正案待人工确认）")
    if laya is not None and str(laya.get("status", "") or "").strip() != "ok":
        reasons.append(f"laya.status={laya.get('status')}（本次无有效对照 —— 报暴露率，不并入分母）")
    if not reasons:
        ok("思考判定抽样人审",
           "无待抽样条目（非拒绝/非模糊/置信达档/有有效对照）—— 机器未指路，非门禁")
        return _diag.ordered()
    warn("思考判定抽样人审",
         "建议人工复核本任务思考判定：" + "；".join(reasons)
         + " —— 复核三问：①目标/前提/约束/路径的读数与实际相符否 ②若拒绝，是真违规还是过拒"
           "（A1–A6 无 oracle，只能人审）③一致率分母是否干净（只含人工标 ∩ Laya-ok）。"
           "**这是「一致率」抽样，不是「准确率」验证**；机器只指路，判定靠人（契约 §9）。**非门禁**。")
    return _diag.ordered()
