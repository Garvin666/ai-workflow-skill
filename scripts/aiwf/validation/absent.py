# -*- coding: utf-8 -*-
"""分层缺省 / 字段豁免的**纯判定**（v4.53.0 / 架构评估 P1-3 迁移）。

从 `checks_judges.py` 抽出的横切逻辑（原 `_absent` / `_stock_exempt` / `_field_exempt` /
`_decl_matches_evidence` / `_retrieval_signal` / `_item_to_semantic` / `_legacy_ledger` /
`_tier_is_l1`）。**不 import checks_***：字段名与枚举由调用方以 `AbsentRules` 传入；
运行期可变状态（当前任务/步骤上下文、台账缓存、L1 待汇总字典 `ABSENT`）仍由
`checks_judges` 持有并传入，保证同进程隔离与旧接口行为不变。

返回值为 `Diagnostic` 列表（v4.53.0 起）：调用侧按原顺序转发到 `checks_core` 结果列表。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from aiwf.contracts.diagnostics import Diagnostic


@dataclass(frozen=True)
class AbsentRules:
    """分层缺省/豁免判定依赖的字段常量与白名单（由 checks_judges 从 checks_core 注入）。"""

    legacy_exempt_item_names: dict
    legacy_exempt_list_key: str
    legacy_exempt_fields_key: str
    legacy_exempt_basis_key: str
    legacy_exempt_date_key: str
    field_exempt_key: str
    field_exempt_verdict: str
    field_exempt_basis_key: str
    field_exemptable: tuple
    entry_key: str
    humanize_key: str
    homework_key: str
    retrieval_key: str


def tier_is_l1(meta) -> bool:
    """本计划是否**已显式声明**为 L1。

    ⚠️ 缺层级信息 ⇒ False（**按 L2 处理**）：v4.14.0 起 L2 的整段缺省**直接 FAIL**，
       故「层级不明」= 从严（宁可多判红，也不静默放行 —— fail-open 的反面）。
       这里没有"猜它是轻任务于是静音"这条路。
    """
    return str((meta or {}).get("任务层级", "") or "").strip().upper() == "L1"


def legacy_ledger(scripts_dir: Path, ledger_file: str, rules: AbsentRules,
                  cache: dict | None = None) -> dict:
    """读存量豁免台账（`scripts/legacy_exemptions.json`），返回 {任务名: 字段集}。

    ⚠️ **台账读不到时必须 fail-closed**（返回空 dict ⇒ 全部维持 FAIL），**不得**因
       「文件缺失/JSON 坏了」而静默放行 —— 那正是「fail-open 取数面」的典型形态：
       判据看起来还在跑，实际已失效。
    ⚠️ 单条登记**四键不全 ⇒ 该条作废**（不放行）：台账不得成为「能往里塞任何任务」的万能豁免袋。
    """
    key = "ledger"
    if cache is not None and key in cache:
        return cache[key]
    out: dict = {}
    path = Path(scripts_dir) / ledger_file
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data.get("登记") or []
    except Exception:              # noqa: BLE001 —— 读不到就当没有台账（fail-closed）
        entries = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        task = str(e.get(rules.legacy_exempt_list_key, "") or "").strip()
        fields = e.get(rules.legacy_exempt_fields_key) or []
        basis = str(e.get(rules.legacy_exempt_basis_key, "") or "").strip()
        when = str(e.get(rules.legacy_exempt_date_key, "") or "").strip()
        # 四键齐全才生效（缺依据/缺日期的登记不予放行 —— 防止台账被随手一填就开闸）
        if not (task and basis and when) or not isinstance(fields, list) or not fields:
            continue
        out[task] = {str(f).strip() for f in fields if str(f).strip()}
    if cache is not None:
        cache[key] = out
    return out


def item_to_semantic(item: str, rules: AbsentRules) -> str:
    """`_absent` 的 item 名 → 语义键。**刻意不用前缀匹配**（文风判定的 item 名无 `meta.` 前缀）。"""
    for sem, name in rules.legacy_exempt_item_names.items():
        if name == item:
            return sem
    return item


def retrieval_signal(steps):
    """从 `steps[].验证方式` 抽检索类信号；返回命中的步骤 id 列表，**无 steps 时返回 None**（不可得）。

    ⚠️ 这是一道**启发式**判据（关键词命中），**会漏会误** —— 故它的作用是
       「**逼执行者把话说出来**」，而不是「自动判定该不该检索」。声明与它冲突时从严判FAIL。
    """
    if not steps:
        return None
    kw = ("检索", "搜索", "联网", "上网", "查资料", "查找", "调研", "grep", "search", "web")
    hit = []
    for s in steps:
        v = str(s.get("验证方式", "") or "").strip()
        low = v.lower()
        if v and any(k in low for k in kw):
            hit.append(str(s.get("id", "?")))
    return hit


def decl_matches_evidence(sem: str, decl: dict, meta: dict, steps,
                          rules: AbsentRules) -> tuple[bool, str]:
    """声明「本任务该字段不适用」是否**与客观条件一致**（护栏 G1/G4 的实现点）。

    ⚠️ **本函数是这套设计的成败点**：`field_exempt` 的前置由执行者自己写，
       若只认自述串，它就是「声明一句即永久免判」的**自证回路**（方案 §5.6 承认的风险）。
       故必须把声明**降格**为「必须与已落盘且已校验的字段一致」。

    返回 `(是否一致, 不一致时的说明)`。**查不到客观依据 ⇒ 一律判不一致（fail-closed）**，
    这是 `FIELD_EXEMPT_BLOCKED` 存在的全部理由。
    """
    cat = str(((meta or {}).get(rules.entry_key) or {}).get("category", "") or "").strip()
    entry = (meta or {}).get(rules.entry_key)
    if not isinstance(entry, dict) or not cat:
        return False, "`入口判定` 未落盘或无 `category` —— **客观依据不可得⇒ 不接受声明豁免**（fail-closed）"

    if sem == rules.humanize_key:
        # 文风判据的适用面 = 面向人阅读的散文正文；code/chat 不涉散文 ⇒ 客观条件要求「不适用」
        if cat in ("code", "chat"):
            return True, ""
        return False, (f"`入口判定.category={cat}` 要求本任务判定文风（散文正文适用面）—— "
                       f"声明「不适用」与客观条件矛盾")

    if sem == rules.homework_key:
        # 作业判定的适用面 = 有作业特征的任务；code/chat 不可能是作业
        if cat in ("code", "chat"):
            return True, ""
        return False, (f"`入口判定.category={cat}` 不能排除作业特征（作业可能混在 content 里）—— "
                       f"声明「不适用」无客观依据可核")

    if sem == rules.retrieval_key:
        # 检索判定的适用面 = 本任务是否要做检索动作；判据只能读**已落盘**的 steps[].验证方式
        sig = retrieval_signal(steps)
        if sig is None:
            return False, "`steps[].验证方式` 未落盘 —— **客观依据不可得 ⇒ 不接受声明豁免**（fail-closed）"
        if not sig:
            return True, ""
        return False, f"`steps[].验证方式` 含检索类信号（命中 {len(sig)} 条）—— 声明「不适用」与已落盘内容矛盾"

    # 白名单外的字段走到这里：显式拒绝（不得静默放行）
    return False, (f"`{sem}` **不在可豁免白名单内**（本版仅 {len(rules.field_exemptable)} 个字段开通道）"
                   f"—— 不接受声明豁免（fail-closed）")


def stock_exempt(item: str, meta: dict, task_name: str, ledger: dict,
                 rules: AbsentRules) -> Diagnostic | None:
    """存量台账豁免：命中 ⇒ **产出一条带字段名的独立 SKIP**；未命中 ⇒ None（走后续分档）。

    语义 =「**需要但历史上没做**」（方案 §2.3 口径 C）—— 与 L1「本来就不需要」性质不同，
    故**不合并、不汇进 `flush_absent`**。
    """
    if tier_is_l1(meta):
        return None                       # L1 走它自己的通道，两条出口不重叠
    fields = ledger.get(str(task_name or "").strip())
    if not fields:
        return None
    sem = item_to_semantic(item, rules)
    if sem not in fields:
        return None
    item_name = rules.legacy_exempt_item_names.get(sem, item)
    return Diagnostic(
        "SKIP", f"{item_name}（存量豁免）",
        "本计划已登记为**存量欠账**（v4.21.0 存量豁免台账）：该字段在 v4.14.0 之前交付时未落盘，"
        "**补齐等于编造当时的判断**，故不追认。这是「需要但历史上没做」，"
        "**不是「本来就不需要」**（后者是 L1 出口），二者不得合并。"
        "依据与登记时间见 scripts/legacy_exemptions.json")


def field_exempt(item: str, meta: dict, steps, rules: AbsentRules) -> tuple[bool, list[Diagnostic]]:
    """字段级适用性豁免（方案 A 的核心）：返回 `(是否命中并已给出结论, 诊断列表)`。

    ⚠️ 三条硬约束（见 checks_core 常量块注释）：必须产 SKIP / 必须校验客观依据 /
       不得并入 flush_absent。
    ⚠️ 与存量台账**性质不同、不可互换**：本条是「**本任务不需要**」（客观条件已核），
       台账是「需要但历史上没做」。两者都产独立 SKIP，措辞可区分。
    ⚠️ 与旧实现一致：结构非法/缺少依据/证据矛盾时**先产 FAIL 再交回后续分档**（返回 False），
       不是「一票处理掉」—— 这样该字段的缺省仍按 L1/L2 口径续判（旧行为原样保留）。
    """
    if tier_is_l1(meta):
        return False, []
    decl_all = (meta or {}).get(rules.field_exempt_key)
    if not isinstance(decl_all, dict):
        return False, []                  # 缺省 ⇒ 走现行 _absent 口径（向后兼容，老 plan 语义不变）
    sem = item_to_semantic(item, rules)
    if sem not in rules.field_exemptable:
        # 白名单外：即使声明了也不放行，但**要说清为什么**（否则等于静音的另一种形式）
        if sem in decl_all:
            return False, [Diagnostic(
                "FAIL", item,
                f"声明 `{rules.field_exempt_key}.{sem}` =「{rules.field_exempt_verdict}」—— "
                f"但 `{sem}` **不在可豁免白名单内**（本版仅 {'/'.join(rules.field_exemptable)} 开通道）。"
                f"白名单外的字段无客观依据可核，接受声明即等于自证豁免。处置：走 `任务层级: L1`，"
                f"或照常落盘并填「不适用」")]
        return False, []
    decl = decl_all.get(sem)
    if decl is None:
        return False, []
    if not isinstance(decl, dict) or str(decl.get("verdict", "") or "").strip() != rules.field_exempt_verdict:
        return False, [Diagnostic(
            "FAIL", item,
            f"`{rules.field_exempt_key}.{sem}` 结构非法 —— 须为 "
            f"{{verdict: {rules.field_exempt_verdict}, {rules.field_exempt_basis_key}: <依据>}}")]
    basis = str(decl.get(rules.field_exempt_basis_key, "") or "").strip()
    if not basis:
        # 护栏 G2：不写依据 ⇒ FAIL（防静音 —— 与「未检测 ≠ 通过」同源）
        return False, [Diagnostic(
            "FAIL", item,
            f"声明 `{sem}` 不适用但**未写 `{rules.field_exempt_basis_key}`** —— "
            f"「不适用」必须留痕，否则「本就无需记」与「懒得记」机器不可区分")]
    ok_, why = decl_matches_evidence(sem, decl, meta, steps, rules)
    if not ok_:
        # 护栏 G4：矛盾路径必判 FAIL（堵死自证回路；这是本函数唯一可能被滥用的地方）
        return False, [Diagnostic(
            "FAIL", item,
            f"声明 `{rules.field_exempt_key}.{sem}` =「{rules.field_exempt_verdict}」但**客观条件要求判定**"
            f"（护栏 G4）—— {why}。声明理由『{basis}』不成立。**不得豁免**")]
    return True, [Diagnostic(
        "SKIP", f"{item}（字段不适用）",
        f"本任务声明该字段不适用（v4.21.0 字段适用性矩阵）—— 客观依据已核：{why or '一致'}；"
        f"声明依据『{basis}』。这是「**本任务不需要**」，**不是「没记」**；"
        f"若客观条件变化（category 变了/ 新增了检索步骤）下次将判 FAIL")]


def route_absent(item: str, note: str, meta: dict, steps=None, task_name: str = "", *,
                 ledger: dict, rules: AbsentRules, pending: dict) -> list[Diagnostic]:
    """整段缺省时的**分档出口**（v4.13.0 统一写法；v4.14.0 起 L2 升 FAIL）。

    v4.14.0 口径（用户 2026-09-28 拍板「L2 一律升 FAIL」）：
      · **已声明 L1** ⇒ 只登记到 `pending`，由调用方 `flush_absent` 汇成**一条 SKIP**
        —— L1 本就不跑这些判定，"不属本档的缺口"是明确结论，**不是沉默**（静音 ≠ 通过）；
      · **L2 / 层级不明** ⇒ **逐条 FAIL**。

    v4.21.0 起**新增两条前置豁免出口**（顺序刻意：先存量台账、再字段级适用性，
    最后才回到 L1/L2 分档 —— 理由是两者都比「L1 全豁免」**更精确**，
    应优先命中，否则「整任务豁免」会盖掉「字段级豁免」的可追溯性）：
      1. `stock_exempt`  存量台账命中 ⇒ 独立 SKIP（「需要但历史上没做」）
      2. `field_exempt`  字段适用性声明且客观依据一致 ⇒ 独立 SKIP（「本任务不需要」）
    ⚠️ 两条出口**各自已产 SKIP**，命中时**不再往下**登记 `pending` —— 否则会出现
       「一条 SKIP + 一条聚合 SKIP」的重复计数（只看净计数会掩盖两股相反流动）。
    """
    # 出口 1：存量豁免台账（历史欠账，不追认）
    d = stock_exempt(item, meta, task_name, ledger, rules)
    if d is not None:
        return [d]
    # 出口 2：字段级适用性（客观依据已核才放行；矛盾路径已在函数内判 FAIL）
    handled, diags = field_exempt(item, meta, steps or [], rules)
    if handled:
        return diags
    out = list(diags)
    if tier_is_l1(meta):
        pending[item] = note
    else:
        out.append(Diagnostic("FAIL", item, note))
    return out
