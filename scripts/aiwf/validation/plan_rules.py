# -*- coding: utf-8 -*-
"""[自研工具] aiwf.validation.plan_rules —— 计划级判据：熔断/自主留痕/自研工具/越界/清理登记/知识报告/阶段门/模型档位/不可逆/用户放行/反思重试/闭环（v5.0.0 自 checks_judges 迁入）。

判据返回 `list[Diagnostic]`（不写全局），缺省分档经调用侧注入的 `route(item, note, meta, steps)`；
`checks_judges` 保留同名 `_check_*` 委托包装（`_forward` 按原顺序转发回 core）。
本模块不 import 任何 `checks_*`（依赖方向：contracts/domain ← validation ← application/入口）。
仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/validation/plan_rules.py
"""
from __future__ import annotations

import re
from pathlib import Path

from aiwf.contracts.diagnostics import Diagnostic, DiagnosticCollector
from aiwf.contracts.specs import (
    CLEANUP_COUNT_KEYS,
    CLEANUP_KEY,
    CLEANUP_MANIFEST_KEY,
    CLEANUP_REQUIRED,
    CLEANUP_STATES,
    CODE_EXT,
    DECISION_KEYS,
    FUSE_REPORT,
    FUSE_SECTIONS,
    IRREVERSIBLE_HINT,
    KNOWREP_ARCHIVE_ROOT,
    KNOWREP_KEY,
    KNOWREP_PROJECT_KEY,
    KNOWREP_REASON_KEY,
    KNOWREP_REPORT_KEY,
    KNOWREP_REQUIRED,
    KNOWREP_STATES,
    MAX_REVISIONS,
    METHOD_KEY,
    PLAN_STEP_REQUIRED,
    REVISION_KEYS,
    SCOPE_HINT,
    SEDIMENT_TOKENS,
    SELFTOOL_KEYS,
    SELFTOOL_PENDING,
    SELFTOOL_PLACEHOLDER,
    STAGE2_SIGNAL_RE,
    STAGE2_STEP_RE,
    STAGE4_EXT,
    STAGE4_SIGNAL_RE,
    VALID_CAPABILITY,
    VALID_FUSE,
    VALID_MODEL_TIERS,
    VALID_TRIGGER,
    _TRACE_HINT,
)
from aiwf.domain.scope import INFRA_EXCEPTIONS, SCOPE_AUTH_KEY
from aiwf.domain.plan_helpers import (
    _capability_ok,
    _norm_abs,
    _selftool_ledger,
    _selftool_marker_in,
    _selftool_registered,
    _selftool_scan_candidates,
    _task_dir,
    _under,
    _validate_reflect_block,
)
from aiwf.domain.artifacts import (
    candidate_paths as _candidate_paths,
    is_file_like as _is_file_like,
    step_tokens as _step_tokens,
)
from aiwf.domain.trace import read_steps_actions as _read_trace
from aiwf.validation.absent import tier_is_l1 as _tier_is_l1


def check_fuse(meta: dict, steps: list, plan_path: Path):
    """熔断门禁（v2.5.2）：已熔断的任务不得作为可交付物。

    触发：meta「熔断状态」= 已熔断，**或**任一步骤状态为「熔断」（任一命中即阻断，fail-closed）。
    熔断时必须存在同目录《熔断报告.md》，且五个必填节**以标题行形式**出现（缺一即 FAIL）。
    复位须用户明示，且**两步缺一不可**，两步**均由 `mark` 支持**（不要求手改 YAML）：
    ① `mark <plan> --fuse 正常` 把 meta 改回『正常』；
    ② `mark <plan> <步骤id> <非熔断状态>` 把熔断步骤改回。
    合一句即：`mark <plan> <步骤id> 完成 --fuse 正常`。本工具**不做自动复位**。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    raw = str(meta.get("熔断状态", "") or "").strip()
    if raw and raw not in VALID_FUSE:
        fail("meta.熔断状态 合法", f"实际『{raw}』，应为 {' / '.join(VALID_FUSE)} 之一（留空视为『正常』）")
        return _diag.ordered()
    tripped_steps = [str(s.get("id", "?")) for s in steps if str(s.get("状态", "")).strip() == "熔断"]
    if raw != "已熔断" and not tripped_steps:
        ok("熔断状态", "正常" if raw else "正常（未声明）")
        return _diag.ordered()
    detail = "meta.熔断状态=已熔断" if raw == "已熔断" else ""
    if tripped_steps:
        detail += ("；" if detail else "") + f"步骤 {'、'.join(tripped_steps)} 状态为『熔断』"
    fail("已熔断：不得作为可交付物",
         detail + " —— 自动化已停止。复位**须用户明示**，且两步缺一不可、均由 `mark` 完成："
         "① `mark <plan> --fuse 正常`；② `mark <plan> <步骤id> <非熔断状态>`。"
         "复位后重跑本命令确认 FAIL 清零（见 SKILL.md 熔断机制）")

    report = plan_path.parent / FUSE_REPORT
    if not report.exists():
        fail("熔断报告存在", f"缺失 {report}")
        return _diag.ordered()
    ok("熔断报告存在", str(report))
    text = report.read_text(encoding="utf-8", errors="replace")
    # 标题级校验：五个节名必须各自作为 markdown **标题行**出现。两步防绕过：
    #  ① 先剥除所有 fenced code block（```...```）——把节名写进代码块不算数（批D M1 复现的绕过）；
    #  ② 节名必须独占标题行（其后紧跟的不能是"单词字符"，含中文/字母/数字/下划线），
    #     防止「复位条件xx」这类前缀粘连绕过，同时允许「触发条件（质量类）」这种非单词字符后缀。
    text_body = re.sub(r"```.*?```", "", text, flags=re.S)
    miss = [s for s in FUSE_SECTIONS if not re.search(rf"^#+\s*{re.escape(s)}(?![\w])", text_body, re.M)]
    (ok if not miss else fail)(
        "熔断报告必含标题节",
        ("缺标题 " + "、".join(miss)) if miss else f"{len(FUSE_SECTIONS)}/{len(FUSE_SECTIONS)}",
    )
    return _diag.ordered()


def check_autonomy(meta: dict):
    """自主决策层留痕校验（v3.0.0）：字段**可选**，但一旦填写必须结构完整。

    设计取舍（与熔断机制同源）：不强制每个任务都产生决策记录 —— 纯本地读写的任务
    本就无外部辅助，"没写"是正常状态；此处只校验"写了的是否合法"。这样既不误伤
    历史 plan（无这些字段 → 判为未使用），也不给新 plan 添空表单负担。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    dec = meta.get("决策记录")
    if dec is None or (isinstance(dec, list) and not dec):
        ok("决策记录", "未使用（无外部辅助引入，属正常）")
    elif not isinstance(dec, list):
        fail("决策记录格式", f"应为列表（每项必含 {'/'.join(DECISION_KEYS)}；时间由工具自动填）")
    else:
        bad = []
        for i, d in enumerate(dec, 1):
            if not isinstance(d, dict):
                bad.append(f"第{i}项非映射")
                continue
            miss = [k for k in DECISION_KEYS if not str(d.get(k, "") or "").strip()]
            if miss:
                bad.append(f"第{i}项缺 {'、'.join(miss)}")
            cap = str(d.get("能力类", "") or "").strip()
            if cap and not _capability_ok(cap):
                bad.append(f"第{i}项能力类『{cap}』不在 {VALID_CAPABILITY}")
        (ok if not bad else fail)("决策记录", f"{len(dec)} 条" if not bad else "；".join(bad))

    # v4.4.0：方法选用 ↔ 决策记录 一致性（留痕对齐，WARN 非门禁）。
    # 方法选用 marked needs_tool=true 的步骤应经 checks.py decide 留痕；漏记只是提示。
    _ms_list = meta.get(METHOD_KEY)
    if isinstance(_ms_list, list) and _ms_list:
        _need = sum(1 for _e in _ms_list if isinstance(_e, dict) and _e.get("needs_tool") is True)
        _dec_n = len(dec) if isinstance(dec, list) else 0
        if _need > _dec_n:
            warn("方法选用↔决策记录",
                 f"{_need} 条 needs_tool=true 但仅 {_dec_n} 条决策记录 —— 可能漏记"
                 "（needs_tool=true 应经 checks.py decide --from-method-select 留痕）")

    rev = meta.get("计划修订")
    if rev is None or (isinstance(rev, list) and not rev):
        ok("计划修订", "未使用（未发生重规划）")
    elif not isinstance(rev, list):
        fail("计划修订格式", f"应为列表（每项必含 {'/'.join(REVISION_KEYS)}）")
    else:
        bad = []
        for i, r in enumerate(rev, 1):
            if not isinstance(r, dict):
                bad.append(f"第{i}项非映射")
                continue
            miss = [k for k in REVISION_KEYS if not str(r.get(k, "") or "").strip()]
            if miss:
                bad.append(f"第{i}项缺 {'、'.join(miss)}")
            t = str(r.get("触发", "") or "").strip()
            if t and t not in VALID_TRIGGER:
                bad.append(f"第{i}项触发『{t}』不在 {VALID_TRIGGER}")
        if len(rev) > MAX_REVISIONS:
            bad.append(f"修订 {len(rev)} 次 > 上限 {MAX_REVISIONS}（应停下与用户重新对齐目标）")
        (ok if not bad else fail)("计划修订", f"{len(rev)} 条" if not bad else "；".join(bad))
    return _diag.ordered()


def check_selftools(meta: dict, steps: list | None = None, base: Path | None = None):
    """自研工具与技能留痕校验（v3.1.0）：字段**可选**，一旦填写必须结构完整。

    与 `_check_autonomy` 同口径 —— 多数任务本就没有自研产出，"没写"是正常状态；
    此处只校验"写了的是否合法"：四项必填非空 + 仓库链接须为真实 http(s) 地址
    （占位符判 FAIL；『待推送』判 SKIP 并明确提示，因为它是中间态而非完成态）。

    v3.5.0 / P1-1 增补：**反向检测**（交付物带标注头却未登记 → WARN）与**文案订正**。
    订正的依据是一次真实误读：原文案写"未使用（本任务无自研产出，**属正常**）"，读起来像
    "已验证本任务无自研产出"，但旧实现**根本没有扫过任何代码** —— 它只是没读到登记项。
    「无登记」不等于「无自研产出」，这句话必须说出来，否则这条判据会被当成"已验证"。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    items = meta.get("自研工具")
    if items is None:
        items = []
    if not isinstance(items, list):
        fail("自研工具格式", f"应为列表（每项必含 {'/'.join(SELFTOOL_KEYS)}）")
        return _diag.ordered()
    bad, pending = [], []
    for i, t in enumerate(items, 1):
        if not isinstance(t, dict):
            bad.append(f"第{i}项非映射")
            continue
        miss = [k for k in SELFTOOL_KEYS if not str(t.get(k, "") or "").strip()]
        if miss:
            bad.append(f"第{i}项缺 {'、'.join(miss)}")
            continue
        url = str(t.get("仓库链接", "") or "").strip()
        if url == SELFTOOL_PENDING:
            pending.append(f"第{i}项『{str(t.get('名称', '')).strip() or '-'}』")
            continue
        if not re.match(r"^https?://", url) or SELFTOOL_PLACEHOLDER.search(url):
            bad.append(f"第{i}项仓库链接『{url[:40]}』非法：须为 http(s) 真实地址、禁止占位符"
                       f"（未推送前可填『{SELFTOOL_PENDING}』，但交付前必须回填）")

    # 反向检测：交付物里的自研标注头 ↔ **本 plan 的登记表 ∪ 全工作区登记总账**
    # ⚠️ 两侧都不能少（本轮被夹具的阴性对照抓到过）：只查总账 → 落在 `tasks/*/tmp/` 里的 plan
    # 自己的登记会被总账排除（总账刻意不读 tmp，因为那是探针伪造假登记的地方），
    # 于是「刚补登记却仍报警」；只查本 plan → 见 _selftool_ledger 的说明（既有工具被误判）。
    unreg: list[str] = []
    if steps is not None and base is not None:
        ledger = list(items) + _selftool_ledger(base)
        for p in _selftool_scan_candidates(steps, base):
            hit = _selftool_marker_in(p)
            if hit and not _selftool_registered(hit[1], ledger):
                unreg.append(f"{p.name}{hit[0]}")

    if bad:
        fail("自研工具登记", "；".join(bad))
    elif pending:
        skip("自研工具登记", f"{len(items)} 项，其中 {len(pending)} 项链接仍为『{SELFTOOL_PENDING}』"
                            f"（{'、'.join(pending)}）—— 交付前须回填真实仓库链接")
    elif items:
        ok("自研工具登记", f"{len(items)} 项")
    else:
        ok("自研工具登记", "未登记 —— ⚠️ 这是「**未检测**」不是「**已验证无自研**」：本判据只比对"
                           "**本任务交付物**里的自研标注头，且只扫**代码脚本**（不含 `tasks/*/tmp/`、"
                           "不遍历全盘代码、不扫文档类）；**未入交付物的自写脚本不会被发现**")

    if unreg:
        warn("自研工具漏登记", f"检出 {len(unreg)} 个带自研标注头、且**全工作区登记总账里都查不到**的交付物："
                               f"{'、'.join(unreg[:4])} —— 用 `checks.py selftool` 补登记后本告警消失"
                               f"（查表范围 = 本工作区所有 `tasks/**/plan.yaml` 的 `meta.自研工具`；"
                               f"只扫代码脚本，文档类不参与 —— 理由见 `CODE_EXT` 注释。此处只 WARN："
                               f"标注头是线索、登记才是判据，且推送前还有一道 FAIL 级交叉校验）")
    return _diag.ordered()


def check_scope(meta: dict, steps: list, base: Path):
    """交付物越界判据（v3.5.0 / P0-1）：把红线③从**纪律**变成**门禁**。

    判据：交付物解析后的绝对路径落在 `meta.工作区根` 之外，且既不在 `meta.越界授权` 登记的
    白名单内、也不属基础设施例外 → FAIL。

    ⚠️ **旧模板只警示不阻断**（关键设计，非妥协）：plan 里没有 `越界授权` 键说明它早于
    v3.3.0 的模板 —— 那种 plan 里出现根外交付物是**历史事实**，用新判据去追认它，等于拿新
    规则改写旧证据（技能在 P9-c 已立此口径：改历史记录去迁就新门禁是**为新判据篡改证据**）。
    故：无该键 → WARN 并列明；有该键（哪怕是空列表）→ 严格执行 FAIL。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    root_txt = str(meta.get("工作区根", "") or "").strip()
    root = _norm_abs(Path(root_txt)) if root_txt else _norm_abs(base)
    allowed: list[str] = []
    auth = meta.get(SCOPE_AUTH_KEY)
    if isinstance(auth, list):
        for it in auth:
            if isinstance(it, dict):
                v = str(it.get("路径", "") or "").strip()
                if v:
                    allowed.append(_norm_abs(Path(v)))
    has_key = SCOPE_AUTH_KEY in meta

    outside, authed = [], []
    for s in steps:
        if not isinstance(s, dict):
            continue
        for tok in _step_tokens(s):
            if not _is_file_like(tok):
                continue
            for cand in _candidate_paths(tok, base):
                n = _norm_abs(cand)
                if _under(n, root) or any(x in n for x in INFRA_EXCEPTIONS):
                    continue
                rec = (s.get("id", "?"), tok, str(cand))
                (authed if any(_under(n, a) for a in allowed) else outside).append(rec)

    if not outside:
        note = "全部落在工作区根内（或属基础设施例外）"
        if authed:
            note = f"根外 {len(authed)} 项，均在 meta.{SCOPE_AUTH_KEY} 登记范围内"
        ok("交付物越界检查", note)
        return _diag.ordered()
    detail = "；".join(f"步骤 {i}『{t}』→ {p}" for i, t, p in outside[:4])
    if not has_key:
        warn("交付物越界检查", f"{len(outside)} 项落在工作区根 {root} 之外，但本 plan 无"
                               f"『{SCOPE_AUTH_KEY}』键（早于 v3.3.0 的旧模板）→ 只警示不阻断：{detail}{SCOPE_HINT}")
        return _diag.ordered()
    fail("交付物越界检查", f"{len(outside)} 项越界且未获授权：{detail}{SCOPE_HINT}")
    return _diag.ordered()


def check_cleanup(meta: dict, plan_path: Path | None = None, phase: str = "final", *, route=None):
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    if route is None:
        raise TypeError("route 必须由调用侧注入（整段缺省分档出口）")

    def _absent(item, note, _meta=None, _steps=None, task_name=""):
        _diag.extend(route(item, note, meta if _meta is None else _meta, _steps))
    """v4.10.0：meta.清理 —— 任务产物清理登记（阶段 6 第 7 条 / 检查项 23）。

    与 `_check_entry_verdict` / `_check_aesthetic` 的**实际执行口径**对齐（⚠️ 2026-12-15 更正
    旧 docstring 的过时描述：它写「整段缺省 → WARN」，而 v4.14.0 起代码早已是 L2 缺省 FAIL，
    这正是架构评估 P1「文档/注释与运行代码分叉」的实例）：
      * 整段缺省 → L1 汇成一条 SKIP；**L2 / 未声明层级 → FAIL**（v4.14.0 起）；
        例外：`--phase pre-clean` 阶段允许缺省（清理登记由本次清理产出，见 `phase`），
        若已填写仍照常校验合法性
      * 非映射 / 缺必填项 / `状态` 越界 / 计数项为负或非整数 → **FAIL**
      * 登记了 `清单` 却解析不到文件 → **FAIL**（"登记了就必须到位"，同 `_check_aesthetic`
        的渲染色口径：声明了就不能静默退回"未检测"）

    ⚠️ **它不是门禁**：`状态` 由执行者填写，机器只校验**结构**与**清单文件是否存在**。
       「确实安全清过」「这个该不该清」不在射程内 —— 与「用户放行」字段同一处诚实边界
       （可自填的字段不是门禁，只能提高伪造成本）。
    """
    v = meta.get(CLEANUP_KEY, None)
    if not v:
        if phase == "pre-clean":
            skip("meta.清理",
                 "pre-clean 阶段：清理登记由本次清理产出，允许尚未填写（不视为缺口）；"
                 "清理完成后由执行者回填，`--phase final` 仍按 L2 必填校验")
            return _diag.ordered()
        _absent("meta.清理",
                "未记录 —— 阶段 6 第 7 条（任务产物清理）本应产出。"
                "**L2 必填**：v4.14.0 起整段缺省**直接判 FAIL**（不再 WARN）。本项只判「有没有落盘」，**不"
                "判判得对不对**（校准无机器 oracle）。若本计划确属 L1，请显式写 `meta.任务层级: L1` —— 那样只"
                "汇成一条 SKIP，不判缺口。", meta)
        return _diag.ordered()
    if not isinstance(v, dict):
        fail("meta.清理 合法", f"应为映射，实际 {type(v).__name__}")
        return _diag.ordered()
    bad: list[str] = []
    for k in CLEANUP_REQUIRED:
        if not str(v.get(k, "") or "").strip():
            bad.append(f"缺『{k}』或为空")
    st = str(v.get("状态", "") or "").strip()
    if st and st not in CLEANUP_STATES:
        bad.append(f"状态=『{st}』（只允许 {'/'.join(CLEANUP_STATES)}）")
    for k in CLEANUP_COUNT_KEYS:
        n = v.get(k, None)
        if n is None:
            continue
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            bad.append(f"{k}={n!r}（须为非负整数）")
    man = str(v.get(CLEANUP_MANIFEST_KEY, "") or "").strip()
    if man and plan_path is not None:
        cand = Path(man)
        if not cand.is_absolute():
            cand = plan_path.parent / man
        if not cand.is_file():
            bad.append(f"清单『{man}』不存在（登记了就必须解析到位：{cand}）")
    if bad:
        fail("meta.清理 合法", "；".join(bad[:3]))
    else:
        ok("meta.清理 合法", f"状态={st}（**留痕，非门禁**；结构合法不代表清得干净）")
    return _diag.ordered()


def check_knowrep(meta: dict, plan_path: Path | None = None):
    """v4.19.0：meta.知识报告 —— 知识报告登记（阶段 6 第 4 条 / 检查项 27）。

    背景：v4.18.1 把「每个 L2 收尾都出知识报告」写成**提示层纪律**（本机无「强制总是执行」档位），
    changelog 已如实登记「不新增 plan 字段、不新增 judge、不新增 checks.py 判据」。实测遵守率
    取决于模型记不记得 —— 10-07 多个 L2 收尾未出、也无任何痕迹。本条把它从「无声」抬到「可见」。

    ⚠️ **缺省只 WARN，不判 FAIL**（与 `_check_aesthetic` 同源口径，**刻意不同于** `_check_cleanup`）：
      · 知识报告是**条件性产出** —— 确无值得记的知识点时可合法不产出，属「未涉及」而非「缺口」；
      · 设「L2 缺省即 FAIL」会让全工作区（含他线）每个 L2 任务**回溯判红**，并迫使空任务
        写橡皮图章（`状态: 无知识点` 变成形式主义）。诚实边界：**漏报（该出没出）首版机器抓不到**，
        机器只让「登记了的」可判。
      · L1 直接 SKIP（知识报告属 L2 全流程产出，L1 未做不算缺口）。

    一旦登记则**必须结构合法**：
      · 非映射 / 缺必填项 / `状态` 越界 → **FAIL**
      · `状态: 已出` 时：`项目名` 与 `报告` 必填；`报告` 须能解析到真实文件；且路径须落在
        `知识报告/` 目录下（用户 2026-10-07 硬约束：报告只落 `<工作区根>/知识报告/<项目名>/<年-月>/`）
        —— 任一条不满足即 **FAIL**（"登记了就必须到位"，同 `_check_cleanup` 的清单口径）

    ⚠️ **它不是质量门禁**：不判报告内容好不好、对不对（校准无机器 oracle），只判「有没有落盘」
    与「归档位置是否守约」。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    v = meta.get(KNOWREP_KEY, None)
    if not v:
        if _tier_is_l1(meta):
            skip("meta.知识报告",
                 "本计划已声明 L1 —— 知识报告属 L2 全流程产出，L1 未做**不算缺口**"
                 "（是「未涉及」，不是「已通过」）")
        else:
            warn("meta.知识报告",
                 "未登记 —— 阶段 6 第 4 条（知识报告，v4.18.1 起挂载）本应产出。"
                 "**本项首版只 WARN**（不阻断、不回溯打断既有任务）：知识报告是**条件性产出**，"
                 "确无知识点可合法不产出，故未设「L2 缺省即 FAIL」。⚠️ WARN ≠ 通过 —— 它是"
                 "「这次没做、也没说明」，不是「做过且没问题」。若本就无需出，请显式登记 "
                 "`状态: 无知识点`（+ `理由`），让「确实没有」与「忘了做」在留痕上可区分。"
                 "示例：\n    " + KNOWREP_KEY + ":\n      状态: 已出\n"
                 "      项目名: <本任务所属项目（归档分区）>\n"
                 "      报告: <工作区根>/" + KNOWREP_ARCHIVE_ROOT + "/<项目名>/<年-月>/xxx_知识报告.pdf")
        return _diag.ordered()
    if not isinstance(v, dict):
        fail("meta.知识报告 合法", f"应为映射（含 {'/'.join(KNOWREP_REQUIRED)}），实际 {type(v).__name__}")
        return _diag.ordered()
    bad: list[str] = []
    for k in KNOWREP_REQUIRED:
        if not str(v.get(k, "") or "").strip():
            bad.append(f"缺『{k}』或为空")
    st = str(v.get("状态", "") or "").strip()
    if st and st not in KNOWREP_STATES:
        bad.append(f"状态=『{st}』（只允许 {'/'.join(KNOWREP_STATES)}）")
    if bad:
        fail("meta.知识报告 合法", "；".join(bad[:3]))
        return _diag.ordered()
    if st == "已出":
        proj = str(v.get(KNOWREP_PROJECT_KEY, "") or "").strip()
        rep = str(v.get(KNOWREP_REPORT_KEY, "") or "").strip()
        if not proj:
            fail("meta.知识报告 合法",
                 f"状态=已出 时必须写『{KNOWREP_PROJECT_KEY}』（归档按项目名分层，无项目名 = 无归档分区）")
            return _diag.ordered()
        if not rep:
            fail("meta.知识报告 合法", f"状态=已出 时必须写『{KNOWREP_REPORT_KEY}』（归档产物路径）")
            return _diag.ordered()
        cands: list[Path] = []
        cp = Path(rep)
        if cp.is_absolute():
            cands.append(cp)
        elif plan_path is not None:
            cands.append(plan_path.parent / rep)                     # 相对任务目录
            cands.append(plan_path.parent.parent.parent / rep)       # 相对工作区根（tasks/<任务> → 工作区根）
        found = next((c for c in cands if c.is_file()), None)
        if found is None:
            where = "；".join(str(c) for c in cands) if cands else rep
            fail("meta.知识报告 合法",
                 f"报告『{rep}』解析不到真实文件（登记了就必须到位：{where}）")
            return _diag.ordered()
        if KNOWREP_ARCHIVE_ROOT not in Path(rep).parts:
            fail("meta.知识报告 合法",
                 f"报告路径『{rep}』不含『{KNOWREP_ARCHIVE_ROOT}』目录段 —— 归档硬约束：报告**只落** "
                 f"`<工作区根>/{KNOWREP_ARCHIVE_ROOT}/<项目名>/<年-月>/` 一处（用户 2026-10-07 指定）")
            return _diag.ordered()
        ok("meta.知识报告 合法",
           f"状态=已出，项目名={proj}，报告已归档（**只校验存在与归档位置，不判内容质量**）")
    else:
        reason = str(v.get(KNOWREP_REASON_KEY, "") or "").strip()
        tail = f"；理由={reason}" if reason else "（未写 `理由` —— 建议补，便于人审）"
        ok("meta.知识报告 合法",
           f"状态={st}（**留痕，非门禁**；'确实没有值得记的' 靠人审{tail}）")
    return _diag.ordered()


def check_stage_gates(steps: list):
    """阶段 2 / 4 的两条最低成本门禁（v3.5.0 / P2-2）：**只出 WARN**。

    背景（《报告》§5.3）：门禁密度实测 —— 阶段 2 与阶段 4 均为 **0 门禁**，而这两处恰是
    「决策质量的关键节点」与技能自认「最容易静默失真」处。原因不是"不该有"，是"没人去建"。

    ⚠️ **诚实标注（三条限制，别当成已验证的保护）**：
      ① 步骤没有"阶段"字段，故此处用**代理判据**（关键词 / 交付物后缀）推断它属哪一阶段；
      ② 它检的是**验证方式里有没有对应信号词**，不是"数值真的一致"—— 能挡住"忘了写"，挡不住"写了没做"；
      ③ **首版只 WARN、不判 FAIL**：判据尚未经受真实数据检验，直接上 FAIL 会造出随机 FAIL 源
         （security-guide.md §九 末条：门禁出问题绝大多数是**误判**而非漏判）。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    g2, g4 = [], []
    for s in steps:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("id", "?"))
        do = str(s.get("做什么", "") or "")
        ver = str(s.get("验证方式", "") or "")
        exp = str(s.get("预期产出", "") or "")
        deliv = str(s.get("交付物", "") or "").lower()
        if STAGE2_STEP_RE.search(do) and not STAGE2_SIGNAL_RE.search(ver + " " + exp):
            g2.append(sid)
        if any(e in deliv for e in STAGE4_EXT) and not STAGE4_SIGNAL_RE.search(ver):
            g4.append(sid)
    if g2:
        warn("阶段 2 门禁（方案评审 ≥2 候选）",
             f"步骤 {'、'.join(g2)} 提到方案评审，但「验证方式/预期产出」里读不到「≥2 候选」的可判定信号"
             f" —— 补信号，或写明为何只有一条路（本判据首版只 WARN）")
    if g4:
        warn("阶段 4 门禁（数值口径 / 估算标注 / 脱敏）",
             f"步骤 {'、'.join(g4)} 产出 Office 类交付物，但「验证方式」里读不到口径一致 / 估算标注 / "
             f"写回读回 / 脱敏类信号 —— 这三条正是流程自认最易静默失真处（本判据首版只 WARN）")
    return _diag.ordered()


def check_model_tiers(steps: list):
    """校验每步 `模型档位` 的取值（P9-c，v3.4.0）。

    与 `_check_autonomy` / `_check_selftools` **同口径**：字段可选，**留空即合法**；
    但一旦填了，就必须在 `VALID_MODEL_TIERS` 内 —— 否则"填了"只是装饰，无法参与成本核对。

    ⚠️ 为什么把 `default` 收进合法集而不是改写历史 plan：真实数据（v3.2.0 的 plan.yaml）里
    就有 `default`。改历史记录去迁就新门禁，等于**为新判据篡改证据**；正解是把 `default`
    定义为「显式声明按阶段默认档位」并写进 `plan-template.yaml` 与 `routing-guide.md`，
    让**文档与实际用法一致**。门禁只拦真正的越界值（如拼错的 `cheep`、`fast`）。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    bad, seen = [], []
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict):
            continue
        v = str(s.get("模型档位", "") or "").strip()
        if not v:
            continue
        seen.append(v)
        if v not in VALID_MODEL_TIERS:
            bad.append(f"步骤 {s.get('id', i)}={v!r}")
    if bad:
        fail("模型档位合法", "非法取值：" + "；".join(bad) + f"（合法：{'/'.join(VALID_MODEL_TIERS)}；留空=跳过）")
    else:
        ok("模型档位合法", f"{len(seen)} 步已标注，取值均在 enum 内" if seen else "步骤均未标注（字段可选）")
    return _diag.ordered()


def check_irreversible(meta: dict, steps: list):
    """U5：不可逆副作用登记 —— **可选字段，填了就必须合法**。

    口径沿用 `_check_autonomy` / `_check_selftools`：不强制填空，填了就不能糊弄。
      * 命中不可逆关键词却留空 → **SKIP**（"是否该有副作用"无法机器判断，不做 FAIL ——
        逼执行者编造比留空更糟）
      * 登记项缺 `可否回滚`，或取值越界 → **FAIL**
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    items = meta.get("不可逆副作用") or []
    if not isinstance(items, list):
        fail("meta.不可逆副作用 合法", f"应为列表，实际 {type(items).__name__}")
        return _diag.ordered()
    if not items:
        blob = " ".join(str(s.get(k, "") or "") for s in steps
                        for k in ("做什么", "交付物", "验证方式"))
        hit = [h for h in IRREVERSIBLE_HINT if h in blob]
        if hit:
            skip("meta.不可逆副作用",
                 f"步骤文本命中不可逆关键词（{'、'.join(hit[:3])}）但本字段留空"
                 f" —— 需人工确认是否该登记（不 FAIL：无法机器判断「是否该有副作用」）")
        return _diag.ordered()
    bad = []
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            bad.append(f"第 {i} 项应为映射")
            continue
        v = str(it.get("可否回滚", "") or "").strip()
        if not v:
            bad.append(f"第 {i} 项缺『可否回滚』（未知必须显式写，空值不等于『应该没问题』）")
        elif v not in ("可回滚", "不可回滚", "未知"):
            bad.append(f"第 {i} 项『可否回滚』=『{v}』（只允许 可回滚/不可回滚/未知）")
    if bad:
        fail("meta.不可逆副作用", "；".join(bad[:3]))
    else:
        ok("meta.不可逆副作用", f"登记 {len(items)} 项，合法")
    return _diag.ordered()


def check_user_release(meta: dict):
    """U2：用户放行留痕 —— **非门禁**，只提高伪造成本。

    ⚠️ 本字段做不到真正的机器强制（执行者可自填）。字段注释与 SKILL.md 都必须
    原样保留这一事实，否则就是造「看起来有门禁其实没有」的假安全感 —— 比不做更糟。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    # 适用范围：L2 全量；**L1 可省**（命中模板即跳过追问循环，无独立放行环节 —— 清单 §2.3）
    if str(meta.get("任务层级", "") or "").strip() == "L1":
        return _diag.ordered()
    items = meta.get("用户放行") or []
    if not isinstance(items, list):
        fail("meta.用户放行 合法", f"应为列表，实际 {type(items).__name__}")
        return _diag.ordered()
    if not items:
        skip("meta.用户放行", "未记录 —— 本字段**不是门禁**（可自填，机器无法强制），留空只作提示")
        return _diag.ordered()
    bad = []
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            bad.append(f"第 {i} 项应为映射")
            continue
        for k in ("时间", "摘要"):
            if not str(it.get(k, "") or "").strip():
                bad.append(f"第 {i} 项缺『{k}』")
    if bad:
        fail("meta.用户放行", "；".join(bad[:3]))
    else:
        ok("meta.用户放行", f"登记 {len(items)} 项（**留痕，非门禁**）")
    return _diag.ordered()


def check_reflection_retry(meta: dict, steps: list):
    """v4.1.0：反思重试配置 —— **可选块，整段缺省即 SKIP（向后兼容）**。

    口径沿用「可选字段、填了就不能糊弄」：整段（meta + 步骤级覆盖均）缺省＝关闭自动重试，
    旧 plan 不受影响；一旦 meta 或某步骤填了，就校验结构合法（最大重试次数整数 ≥1 /
    触发条件为 T1-T3 子集 / 终止策略在枚举内）。**语义**（"重试是否真的改了什么"）无法
    机器判定，靠抽查。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    cfg = meta.get("反思重试配置", None)
    bad = []
    if cfg:
        bad += _validate_reflect_block(cfg, "meta.反思重试配置")
    # 步骤级覆盖：模板口径「不写则用 meta，写了只对本步生效」—— 即便 meta 无配置，
    # 单步也可独立声明自己的重试策略，故同样校验（不依赖 meta 是否存在）。
    step_overrides = []
    for s in steps:
        if not isinstance(s, dict):
            continue
        ov = s.get("反思重试", None)
        if ov:
            step_overrides.append((s.get("id", "?"), ov))
    if not cfg and not step_overrides:
        skip("meta.反思重试配置", "未配置（含步骤级覆盖）—— 旧 plan 或显式关闭自动重试（不影响判定）")
        return _diag.ordered()
    for sid, ov in step_overrides:
        bad += _validate_reflect_block(ov, f"步骤 {sid}.反思重试")
    if bad:
        fail("meta.反思重试配置 合法", "；".join(bad[:3]))
    else:
        ok("meta.反思重试配置 合法", "配置结构合法（语义靠抽查，非门禁）")
    return _diag.ordered()


def check_closure(steps: list[dict], plan_path: Path, meta: dict):
    """E′：完成态 = 状态 + trace + 沉淀登记（验证方式由 PLAN_STEP_REQUIRED 覆盖）。"""
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    done = [s for s in steps if str(s.get("状态", "")).strip() == "完成"]
    if not done:
        skip("步骤闭环不变量", "无已完成步骤")
        return _diag.ordered()
    trace_path = _task_dir(plan_path) / "trace.jsonl"
    if not trace_path.exists():
        warn("步骤闭环不变量（trace 自证）",
             f"{len(done)}/{len(steps)} 步已完成但无 trace.jsonl —— 复盘只能靠回忆，"
             f"且本次是否沉淀无法自证。{_TRACE_HINT}")
        return _diag.ordered()
    ids, actions = _read_trace(trace_path)
    if not actions:
        warn("步骤闭环不变量（trace 自证）", f"trace.jsonl 存在但 0 条记录。{_TRACE_HINT}")
        return _diag.ordered()
    miss = [str(s.get("id", "?")) for s in done if str(s.get("id", "?")) not in ids]
    if miss:
        fail("步骤闭环不变量（trace 自证）",
             f"本任务已启用 trace，但 {len(miss)} 个完成步骤无记录：{','.join(miss[:10])}"
             f"{'…' if len(miss) > 10 else ''}。{_TRACE_HINT}")
    else:
        ok("步骤闭环不变量（trace 自证）", f"{len(done)} 个完成步骤均有 trace 记录")

    # M-1′：零沉淀须**显式登记**。hermes 原文：a pass that does nothing is a missed
    # learning opportunity, **not a neutral outcome** —— 空转通过等于漏掉一次学习。
    noted = str(meta.get("复盘沉淀", "") or "").strip()
    learned = any(any(tok in a for tok in SEDIMENT_TOKENS) for a in actions)
    if noted or learned:
        pieces = []
        if noted:
            pieces.append("meta.复盘沉淀 已登记")
        if learned:
            pieces.append("trace 含沉淀/复盘动作")
        ok("复盘沉淀登记", "；".join(pieces))
    else:
        warn("复盘沉淀登记",
             "本次未登记任何沉淀（既无 meta.复盘沉淀，trace 中亦无沉淀/复盘动作）。"
             "若确无可沉淀内容，须**显式写明**『无沉淀：理由』后重跑；"
             "什么都不做的一次 pass 是漏掉的学习机会，不是中性结果。")
    return _diag.ordered()
