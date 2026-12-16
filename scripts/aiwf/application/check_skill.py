# -*- coding: utf-8 -*-
"""[自研工具] aiwf.application.check_skill —— 技能自检编排（`checks.py skill` 的校验体，v5.0.0）。

从 `scripts/checks.py` 迁出：SKILL.md/frontmatter/引用/模板/编译/可见性/体量/模式契约/版本对齐
等全部编排与检查函数（规则、文案、顺序与退出码与迁移前逐条一致）。
跨层依赖（`parity` 四组口径守卫、`commands.cmd_metrics`）由入口 `checks.py` 注入回调。

仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/application/check_skill.py
"""
from __future__ import annotations

import json
import os as _os
import py_compile
import re
import tempfile
from pathlib import Path

from aiwf.application import docgen as _docgen
from aiwf.application.check_plan import (
    PLAN_RESULT_PROTOCOL,
    PLAN_RESULT_VERSION,
    plan_result_payload,
)
from aiwf.contracts import ContractError
from aiwf.contracts.specs import (
    REF_EXTERNAL_PREFIXES,
    REF_PATTERN,
    REF_PLACEHOLDER,
    REF_WHITELIST,
    SKILL_MD_BUDGET_BYTES,
    SKILL_MD_HARD_BYTES,
    REFERENCES_BUDGET_BYTES,
    REFERENCES_HARD_BYTES,
    SKILL_DESCRIPTION_LIMIT,
    SKILL_LINE_LIMIT,
    TEMPLATE_FIELDS,
)
from aiwf.domain.plan_helpers import _frontmatter, _resolve
from aiwf.validation import engine as _vengine
from aiwf.validation import package as _vpackage
from aiwf.validation import skill_rules as _vskillrules

ok = _vengine.ok
fail = _vengine.fail
skip = _vengine.skip
warn = _vengine.warn
_forward = _vengine.forward


def _check_metrics_idempotent(skill_dir: Path, metrics_cmd=None) -> None:
    """幂等**行为**守卫（v4.10.1）：`metrics --finalize` 必须使 `_metrics.jsonl` 恰好一行。

    为什么必须做「行为级」而不是再加一句文档：`SKILL.md` 阶段 6 第 3 条写「**每任务一行**」，
    而落点按任务分文件 ⇒ 同一物理量的两处表述。旧实现无条件追加、**实测**产生 2~3 行（受控
    复现 + 真实工作区各一例），说明纯文档口径约束不住，必须真跑命令数行数。

    三个场景，**每个都可失败**（故不是恒真断言）：
      A 空目录连跑 2 次           → 恒 1 行（首次写入后必须是覆盖，不是追加）
      B 预置 2 行（造缺陷现场）   → 跑 1 次收敛为 1 行（自愈历史脏数据）
      C 预置 1 行                 → 行数仍 1，且内容刷新为最新终值（幂等 + 内容不陈旧）

    ⚠️ **本守卫的射程**：它只证「重复调用不增行」。不证「指标项统计得对」—— 那是
    `cmd_metrics` 的字段口径问题，本项不作判据。**不得**读成「metrics 已全部正确」。
    阴性对照（人工执行、留档，不入自检）：把 `cmd_metrics` 退回 `_jsonl_append` → 场景 A
    得 2 行、B 得 3 行 ⇒ 本守卫 FAIL。
    """
    import contextlib
    import io
    import json as _json

    with tempfile.TemporaryDirectory(prefix="aiwf_metrics_") as td:
        d = Path(td)
        plan = d / "plan.yaml"
        plan.write_text(
            'meta:\n  任务: "幂等守卫用例"\n  任务层级: L2\n  熔断状态: "正常"\n'
            '  计划修订: []\n  用户放行: []\n  不可逆副作用: []\n'
            'steps:\n  - id: 1\n    状态: 完成\n',
            encoding="utf-8")
        tf = d / "_metrics.jsonl"

        def _run() -> None:
            with contextlib.redirect_stdout(io.StringIO()):
                metrics_cmd(plan, True)

        def _lines() -> list:
            return [x for x in tf.read_text(encoding="utf-8-sig").splitlines() if x.strip()]

        # A 空目录连跑 2 次
        _run()
        _run()
        n_a = len(_lines())
        (ok if n_a == 1 else fail)("metrics 幂等：空目录连跑 2 次恒 1 行", "实测 %d 行" % n_a)

        # B 预置 2 行 → 一次调用收敛
        tf.write_text('{"task": "旧1"}\n{"task": "旧2"}\n', encoding="utf-8")
        _run()
        n_b = len(_lines())
        (ok if n_b == 1 else fail)("metrics 幂等：预置 2 行收敛为 1 行", "实测 %d 行" % n_b)

        # C 预置 1 行 → 幂等且内容为最新终值
        tf.write_text('{"task": "旧", "done": 0}\n', encoding="utf-8")
        _run()
        ls = _lines()
        detail = "实测 %d 行" % len(ls)
        good = len(ls) == 1
        if good:
            try:
                rec = _json.loads(ls[0])
            except ValueError:
                rec, good = {}, False
            good = good and rec.get("done") == 1 and rec.get("superseded") == 1
            detail = "内容=%s" % (ls[0][:80] if ls else "")
        (ok if good else fail)("metrics 幂等：预置 1 行时刷新内容且不增行", detail)


def _check_entry_budget(skill_dir: Path) -> None:
    """入口总字节、常驻描述、单行长度与按需分册的双向可达性。"""
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        return  # 存在性由上游判据负责，此处不重复判（重复判会让同一缺陷报两次）
    n = skill_md.stat().st_size
    refs = sorted((skill_dir / "references").glob("*.md"))
    ref_bytes = sum(p.stat().st_size for p in refs)
    text = skill_md.read_text(encoding="utf-8")
    front = _frontmatter(text)
    # Include indented continuations so folding YAML cannot bypass the budget.
    desc = re.search(r"^description:[ \t]*([^\n]*(?:\n[ \t]+[^\n]*)*)", front, re.M)
    issues = []
    if not desc or not desc[1].strip() or len(desc[1]) > SKILL_DESCRIPTION_LIMIT:
        issues.append(f"description 缺失或超出 {SKILL_DESCRIPTION_LIMIT} 字符")
    if max(map(len, text.splitlines()), default=0) > SKILL_LINE_LIMIT:
        issues.append(f"入口存在超过 {SKILL_LINE_LIMIT} 字符的行")
    routes = set(re.findall(r"`references/(workflow-[a-z0-9-]+[.]md)`", text))
    manuals = {p.name for p in refs if p.name.startswith("workflow-")}
    if not routes or routes != manuals:
        issues.append("分册索引为空或与磁盘不一致 " + ", ".join(sorted(routes ^ manuals)))
    if issues:
        fail("入口描述与分册索引", "；".join(issues))
    else:
        ok("入口描述与分册索引", f"描述 {len(desc[1])} 字符，{len(routes)} 份分册")
    budget = SKILL_MD_BUDGET_BYTES
    hard = SKILL_MD_HARD_BYTES
    detail = ("SKILL.md %d B / 软预算 %d B（%.0f%%）/ 硬上限 %d B；references/ %d 个文件共 %d B"
              % (n, budget, 100.0 * n / budget, hard, len(refs), ref_bytes))
    if n > hard:
        fail("入口手册体量预算",
             "%s —— 超出硬上限 %d B：必须先外迁 references 再交付，不接受「先合入再瘦身」"
             "（口径见 aiwf.contracts.specs.SKILL_MD_HARD_BYTES 注释）" % (detail, n - hard))
    elif n > budget:
        warn("入口手册体量预算",
             "%s —— 超出软预算 %d B：优先把细则外迁 references 并更新手册索引表，不要继续往入口堆"
             "（软预算只 WARN，不阻断交付）" % (detail, n - budget))
    else:
        ok("入口手册体量预算", detail)
    # 按需分册总字节预算：软预算 WARN、硬上限 FAIL（只作用于 references/ 全部文件，含 yaml 判据集）
    ref_files = [p for p in (skill_dir / "references").rglob("*") if p.is_file()]
    ref_total = sum(p.stat().st_size for p in ref_files)
    ref_detail = ("references/ %d 个文件共 %d B / 软预算 %d B（%.0f%%）/ 硬上限 %d B"
                  % (len(ref_files), ref_total, REFERENCES_BUDGET_BYTES,
                     100.0 * ref_total / REFERENCES_BUDGET_BYTES, REFERENCES_HARD_BYTES))
    if ref_total > REFERENCES_HARD_BYTES:
        fail("参考资料体量预算",
             "%s —— 超出硬上限：分册只准增删改，禁止无限膨胀；先合并/精简再交付" % ref_detail)
    elif ref_total > REFERENCES_BUDGET_BYTES:
        warn("参考资料体量预算",
             "%s —— 超出软预算：请评估是否拆分或合并重复手册（软预算只 WARN，不阻断交付）"
             % ref_detail)
    else:
        ok("参考资料体量预算", ref_detail)


# ---- 模式接口卡契约（v4.42.0；v4.52.0 / P1-2 改为契约表驱动）----
# 唯一登记表：`assets/contracts/modes.json`（协议 aiwf-modes/1）。
# 本文件只保留**兼容导出**常量（按契约派生），不再手写清单 —— 同一物理量不在两处定义。
MODE_CONTRACT_PROTOCOL = "aiwf-modes/1"
MODE_CONTRACT_VERSION = 1
CARD_REQUIRED_FIELDS = ("触发", "前置路由", "验收")
CARDS_DOC_REL = "references/mode-cards.md"

try:
    MODE_CARDS = _docgen.mode_cards_from_contract()          # {名称: (手册文件名, 编号元组)}
    MODE_DOC_EXEMPT = _docgen.attached_docs_from_contract()  # 附属登记手册文件名集合
except ContractError as _exc:                                 # 契约缺失/坏 JSON：由判据 FAIL，不阻断导入
    MODE_CARDS, MODE_DOC_EXEMPT = {}, set()
    _MODE_CONTRACT_ERR = f"{type(_exc).__name__}: {_exc}"
else:
    _MODE_CONTRACT_ERR = ""


def _check_mode_contracts(skill_dir: Path) -> None:
    """模式接口卡契约（v4.42.0；v4.52.0 起契约表驱动：`assets/contracts/modes.json`）。

    **存在意义**：接口卡把模式从入口正文降为「登记表 + 卡片明细（`references/mode-cards.md`）+ 手册实现」
    之后，声明侧与实现侧之间必须有机器约束 —— 卡片可以声明 N1–N6 而手册里删掉 N4，
    也可以新增一份 `*-mode.md` 却没有对应卡片，两种都不会被既有判据发现。

    **判据**：① 登记表自洽（协议/版本/名称与手册唯一/编号跨登记唯一/附属 layer 合法且 parent 已登记）
    ② 清单双向一致（独立卡 ↔ 登记表 ↔ 磁盘手册；未登记 `*-mode.md` 即 FAIL）③ 卡片字段完整
    ④ 细则指针可达 ⑤ 编号可追溯（独立模式与附属子阶段都查）⑥ 入口章节存在。

    **诚实边界**：只判**结构对齐**，不判内容质量、不判编号语义是否合理、不判卡片写得对不对。
    """
    if _MODE_CONTRACT_ERR:
        fail("模式契约：登记表可读", _MODE_CONTRACT_ERR)
        return
    try:
        modes = _docgen.load_modes()
    except ContractError as exc:
        fail("模式契约：登记表可读", str(exc))
        return

    indep = modes.get("independent_modes") or []
    attached = modes.get("attached_substages") or []
    probs: list[str] = []
    if modes.get("protocol") != MODE_CONTRACT_PROTOCOL or modes.get("version") != MODE_CONTRACT_VERSION:
        probs.append("protocol/version=%s/%s" % (modes.get("protocol"), modes.get("version")))
    names = [str(m.get("name", "") or "") for m in indep]
    if any(not n for n in names) or len(names) != len(set(names)):
        probs.append("独立模式名缺失或重复")
    docs_all = [str(m.get("manual", "") or "").rsplit("/", 1)[-1] for m in indep + attached]
    if any(not d for d in docs_all) or len(docs_all) != len(set(docs_all)):
        probs.append("手册路径缺失或重复登记")
    ids_all: list[str] = []
    for m in indep + attached:
        ids_all += [str(x) for x in (m.get("ids") or [])]
    if len(ids_all) != len(set(ids_all)):
        dup = sorted({x for x in ids_all if ids_all.count(x) > 1})
        probs.append("编号跨登记重复：" + ",".join(dup))
    for m in attached:
        layer = str(m.get("layer", "") or "")
        if layer not in _docgen.ATTACHED_LAYERS:
            probs.append("%s 的 layer=%r 不在 %s" % (m.get("name"), layer, "/".join(_docgen.ATTACHED_LAYERS)))
    parents = {str(m.get("parent", "") or "") for m in attached if m.get("parent")}
    if parents - set(names):
        probs.append("parent 未登记：" + ",".join(sorted(parents - set(names))))
    if probs:
        fail("模式契约：登记表自洽", "；".join(probs[:4]))
    else:
        ok("模式契约：登记表自洽",
           "独立 %d + 附属 %d（编号 %d 项，来源 assets/contracts/modes.json）"
           % (len(indep), len(attached), len(ids_all)))

    sm_text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    if not re.search(r"^## 模式接口卡", sm_text, re.M):
        fail("模式契约：接口卡章节存在", "入口未找到 `## 模式接口卡` 章节（最短约束 + 生成索引）")
    else:
        ok("模式契约：接口卡章节存在", "入口保留最短约束与生成索引")

    refdir = skill_dir / "references"
    cards_path = skill_dir / CARDS_DOC_REL
    if not cards_path.is_file():
        fail("模式契约：卡片明细存在", f"缺 {CARDS_DOC_REL}（卡片全文外迁位置）")
        return
    cards_text = cards_path.read_text(encoding="utf-8")
    declared = re.findall(r"^### ([^（\n]+?)（", cards_text, re.M)
    on_disk = {p.name for p in refdir.glob("*-mode.md")}
    expected_map = {str(m.get("name", "")): str(m.get("manual", "")).rsplit("/", 1)[-1] for m in indep}
    expected_docs = set(expected_map.values()) | {str(m.get("manual", "")).rsplit("/", 1)[-1] for m in attached}

    # ① 清单双向一致：卡片集合 ↔ 登记表 ↔ 磁盘手册，三方差集为空
    bad = []
    if set(declared) != set(expected_map):
        bad.append("卡片=%s 登记表=%s" % (sorted(set(expected_map) - set(declared)) or "-",
                                          sorted(set(declared) - set(expected_map)) or "-"))
    if expected_docs - on_disk:
        bad.append("手册缺失：" + ",".join(sorted(expected_docs - on_disk)))
    extra = on_disk - expected_docs
    if extra:
        bad.append("有手册无卡片且未豁免：" + ",".join(sorted(extra)))
    if bad:
        fail("模式契约：清单双向一致", "；".join(bad))
    else:
        attached_docs = {str(m.get("manual", "")).rsplit("/", 1)[-1] for m in attached}
        ok("模式契约：清单双向一致",
           "%d 张卡 ↔ %d 份独立手册，另 %d 份附属子阶段手册（%s）"
           % (len(declared), len(expected_map), len(attached_docs), ",".join(sorted(attached_docs))))

    parts = re.split(r"^### ", cards_text, flags=re.M)[1:]

    # ② 字段完整：每张卡必须自带触发/前置路由/验收，且至少含义务或结构
    incomplete = []
    for part in parts:
        name = part.split("（", 1)[0].strip() or "?"
        lack = [f for f in CARD_REQUIRED_FIELDS if f not in part]
        if "义务" not in part and "结构" not in part:
            lack.append("义务|结构")
        if lack:
            incomplete.append("%s 缺 %s" % (name, "/".join(lack)))
    if incomplete:
        fail("模式契约：卡片字段完整", "；".join(incomplete))
    else:
        ok("模式契约：卡片字段完整",
           "%d 张卡均含 %s + 义务|结构" % (len(parts), "/".join(CARD_REQUIRED_FIELDS)))

    # ③ 细则指针可达：每张卡必须指向**自己的**手册（防止错挂到别人的手册上）
    wrong = []
    for part in parts:
        name = part.split("（", 1)[0].strip() or "?"
        want = expected_map.get(name)
        ptrs = re.findall(r"references/([\w\-]+-mode\.md)", part)
        if not ptrs:
            wrong.append("%s 无详情指针" % name)
        elif want not in ptrs:
            wrong.append("%s 未指向 %s（实为 %s）" % (name, want, ",".join(ptrs)))
    if wrong:
        fail("模式契约：细则指针可达", "；".join(wrong))
    else:
        ok("模式契约：细则指针可达", "每张卡均指向自己的手册")

    # ④ 编号可追溯：登记表声明的阶段/义务编号必须能在对应手册里检到（独立 + 附属全查）
    untraceable = []
    total_ids = 0
    for m in indep + attached:
        mname = str(m.get("name", ""))
        doc = str(m.get("manual", "")).rsplit("/", 1)[-1]
        ids = [str(x) for x in (m.get("ids") or [])]
        d = refdir / doc
        total_ids += len(ids)
        if not d.is_file():
            untraceable.append("%s:%s 不存在" % (mname, doc))
            continue
        dt = d.read_text(encoding="utf-8")
        miss = [i for i in ids if i not in dt]
        if miss:
            untraceable.append("%s 的 %s 在 %s 中检不到" % (mname, ",".join(miss), doc))
    if untraceable:
        fail("模式契约：编号可追溯", "；".join(untraceable))
    else:
        ok("模式契约：编号可追溯",
           "%d 组编号共 %d 项，全部在手册中有定义" % (len(indep) + len(attached), total_ids))


def _check_docgen_sync(skill_dir: Path) -> None:
    """生成块同步（v4.52.0 / P1-2）：`gen:mode-index`（SKILL.md）与 `gen:plan-contract`（data-model.md）。

    与 `checks.py gendocs` 同一渲染函数（`aiwf.application.docgen`）：文档里的数量/索引/必填摘要
    不再手写，契约改动后忘跑生成 = FAIL（提示跑 gendocs）。
    """
    try:
        items = [
            ("SKILL.md", _docgen.MODE_INDEX_BEGIN, _docgen.MODE_INDEX_END, _docgen.render_mode_index()),
            ("references/data-model.md", _docgen.PLAN_SUMMARY_BEGIN, _docgen.PLAN_SUMMARY_END,
             _docgen.render_plan_summary()),
        ]
    except ContractError as exc:
        fail("口径守卫：生成块同步", f"契约不可读：{exc}")
        return
    missing, stale = [], []
    for rel, b, e, want in items:
        p = skill_dir / rel
        if not p.is_file():
            missing.append(rel)
            continue
        t = p.read_text(encoding="utf-8")
        i, j = t.find(b), t.find(e)
        if i < 0 or j < 0 or j < i:
            missing.append(rel)
            continue
        if t[i + len(b):j].strip("\n") != want.strip("\n"):
            stale.append(rel)
    if missing:
        fail("口径守卫：生成块标记存在",
             "缺标记：" + ",".join(missing) + "（保留 gen 标记并跑 `python scripts/checks.py gendocs`）")
    elif stale:
        fail("口径守卫：生成块同步",
             "漂移：" + ",".join(stale) + "（跑 `python scripts/checks.py gendocs` 重生成）")
    else:
        ok("口径守卫：生成块同步", "mode-index 与 plan-contract 两处均与契约渲染一致（%d 块）" % len(items))


def _check_result_contract(skill_dir: Path) -> None:
    """结果协议同源（v4.52.0 / P1-2）：`assets/contracts/result-v1.json` ↔ `plan --json` payload。

    不碰真实计划：用一个合成诊断调 `_plan_result_payload`，断言 `required_*` 列出的键全部在；
    `protocol` / `version` 常量与契约一致（契约缺失/坏 JSON = FAIL，不静默降级）。
    """
    try:
        contract = _docgen.load("result-v1.json")
    except ContractError as exc:
        fail("口径守卫：结果协议契约", str(exc))
        return
    probs: list[str] = []
    if contract.get("protocol") != PLAN_RESULT_PROTOCOL or contract.get("version") != PLAN_RESULT_VERSION:
        probs.append("protocol/version=%s/%s ≠ %s/%s" % (
            contract.get("protocol"), contract.get("version"),
            PLAN_RESULT_PROTOCOL, PLAN_RESULT_VERSION))
    sample = plan_result_payload(Path("<selftest>/plan.yaml"), Path("<selftest>"), "final", 0,
                                  [("OK", "样例项", "说明"), ("FAIL", "阻断项", "")],
                                  {"protocol": "aiwf-artifacts/1", "version": 1}, {"meta": {"任务": "t", "任务层级": "L2"}, "steps": []})
    checks = [
        ("required_top_level", set(contract.get("required_top_level") or []), set(sample)),
        ("required_summary", set(contract.get("required_summary") or []), set(sample["summary"])),
        ("required_diagnostic", set(contract.get("required_diagnostic") or []),
         {k for d in sample["diagnostics"] for k in d}),
        ("required_plan", set(contract.get("required_plan") or []), set(sample["plan"])),
    ]
    for label, want, got in checks:
        if not want:
            probs.append(f"{label} 为空（契约缺声明）")
        elif want - got:
            probs.append(f"{label} 缺键：{','.join(sorted(want - got))}")
    inv = contract.get("invariants") or {}
    if inv:
        # 合成样例：1 OK + 1 FAIL，code=0 —— 校验几条可在此核的恒等式
        if sample["blocking"] != sample["summary"]["FAIL"]:
            probs.append("invariant blocking==FAIL 不成立")
        if sample["summary"]["total"] != len(sample["diagnostics"]):
            probs.append("invariant total==len(diagnostics) 不成立")
        if sample["diagnostics"] and [d["seq"] for d in sample["diagnostics"]] != list(range(1, len(sample["diagnostics"]) + 1)):
            probs.append("invariant seq 连续不成立")
    if probs:
        fail("口径守卫：结果协议契约（contract ↔ payload）", "；".join(probs[:4]))
    else:
        ok("口径守卫：结果协议契约（contract ↔ payload）",
           f"协议 {PLAN_RESULT_PROTOCOL} v{PLAN_RESULT_VERSION}；顶层/汇总/诊断/计划摘要键集齐全")


def _check_aiwf_package(skill_dir: Path) -> None:
    """包模块清单对账（v4.53.0 / P1-3 收尾）：未被 import 的占位文件缺失也要被发现。

    判据实现与契约读取在 `aiwf.validation.package.check_package`（诊断列表；本函数只转发）。
    """
    for d in _vpackage.check_package(skill_dir):
        {"OK": ok, "FAIL": fail, "SKIP": skip, "WARN": warn}[d.status](d.item, d.note)


# ---- 技能可见性双开关（v4.43.0）----
# 为什么单独成子命令、不并进 `skill`：本项判的是**主机配置漂移**，不是技能本体质量。
# 并进 `skill` 会把"主机把技能关了"报成技能 FAIL，指错排查方向（且会让技能本体永远红）。
VIS_CLOSED_VALUE = "user-invocable-only"   # settings.skillOverrides 的关闭态取值
VIS_FM_KEY = "disable-model-invocation"    # SKILL.md frontmatter 的关闭态字段


def _vis_homes(explicit=None):
    """候选数据家：显式 `--home` > `$CODEBUDDY_CONFIG_DIR` > `~/.workbuddy`，再加同族兄弟。

    ⚠️ 不做 `Path.home()` 单点推断：本机 `~/.workbuddy` 是**母本**，而会话实际跑在
    `E:\\WBHomes\\{A,B,C}\\.workbuddy` 之一 —— 只认 `~` 会去检查一个"没人用"的家，
    恒判一致（假绿）。故：以环境变量为准，再把**同父目录下**的 `*/.workbuddy` 一并纳入，
    用来做"跨家是否一致"的比对。
    """
    cands = []
    for p in (explicit or []):
        cands.append(Path(p))
    env = _os.environ.get("CODEBUDDY_CONFIG_DIR")
    if env:
        cands.append(Path(env))
    cands.append(Path.home() / ".workbuddy")
    seen, out = set(), []
    for p in cands:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp in seen or not (rp / "settings.json").is_file():
            continue
        seen.add(rp)
        out.append(rp)
    # 同族兄弟：只取目录名恰为 `.workbuddy` 的（不含 `.workbuddy-*` 退役家）
    # ⚠️ 要往上看**两级**：本机 `Path.home()` 就是数据家本身（`E:\WBHomes\B`），
    # 数据家目录是 `E:\WBHomes\B\.workbuddy`，因此族根在 `home.parent.parent`。
    roots = []
    for h in list(out):
        for r in (h.parent, h.parent.parent):
            if r.is_dir() and r not in roots:
                roots.append(r)
    for container in roots:
        try:
            entries = sorted(container.iterdir())
        except OSError:
            continue
        # 两种布局都要：① `<族根>/X/.workbuddy`（本机 E:\WBHomes\{A,B,C}）
        # ② `<族根>/.workbuddy`（X 直接就是家）
        cands2 = [c / ".workbuddy" for c in entries if c.is_dir()]
        cands2 += [c for c in entries if c.name == ".workbuddy"]
        for s in cands2:
            if not (s / "settings.json").is_file():
                continue
            rp = s.resolve()
            if rp not in seen:
                seen.add(rp)
                out.append(rp)
    return out


def _vis_label(home: Path) -> str:
    """家的可读标签：`<父目录名>/.workbuddy`（各家目录名都叫 .workbuddy，光看 name 分不清）。"""
    try:
        return "%s/%s" % (home.parent.name or str(home.parent), home.name)
    except (AttributeError, IndexError):
        return str(home)


def _vis_overrides(home: Path) -> dict:
    """读 `<home>/settings.json` 的 skillOverrides；缺失/坏 JSON 一律返回 {}（不抛）。"""
    try:
        data = json.loads((home / "settings.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    so = data.get("skillOverrides") or {}
    return so if isinstance(so, dict) else {}


def _vis_configured(home: Path) -> bool:
    """该家是否**做过可见性决策**（settings.json 里出现过 `skillOverrides` 键，哪怕值为空）。

    ⚠️ 为什么必须区分「无键」与「空字典」：本机预建了 D/E/F/G 等从未配置过的空数据家，
    它们没有这个键 ⇒ 技能全放（110 个双开）。把这种"从没配过"的家纳入跨家比对，
    会报出上百条**并非漂移**的分歧，把真实漂移（A/B/C 之间的几十条）淹掉。
    """
    try:
        data = json.loads((home / "settings.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return "skillOverrides" in data


def _vis_has_fm_flag(skill_md: Path) -> bool:
    try:
        fm = _frontmatter(skill_md.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return False
    return bool(re.search(r"^%s:\s*true\s*$" % re.escape(VIS_FM_KEY), fm, re.M | re.I))


def _vis_states(skills_dir: Path, home: Path):
    """返回 (state_by_skill, unknown_values, closed_by_settings, closed_by_fm)。

    四态：双关（两处都关）/ 仅覆盖（只 settings 关）/ 仅frontmatter（只 frontmatter 关）/ 双开（可见）。
    """
    so = _vis_overrides(home)
    unknown = {k: v for k, v in so.items() if v != VIS_CLOSED_VALUE}
    st, by_s, by_f = {}, [], []
    for d in sorted(skills_dir.iterdir()):
        if not d.is_dir() or d.name.startswith((".", "_")):
            continue
        sm = d / "SKILL.md"
        if not sm.is_file():
            continue
        s_off = so.get(d.name) == VIS_CLOSED_VALUE
        f_off = _vis_has_fm_flag(sm)
        st[d.name] = ("双关" if (s_off and f_off) else
                      "仅覆盖" if s_off else
                      "仅frontmatter" if f_off else "双开")
        if s_off:
            by_s.append(d.name)
        if f_off:
            by_f.append(d.name)
    return st, unknown, by_s, by_f


def _check_version_alignment(skill_dir: Path) -> None:
    """版本三处对齐（v4.44.0）：frontmatter / H1 / README 的版本号必须同源。

    **存在意义**（2026-10-20 实测）：`SKILL.md` 已到 4.43.0，而 `README.md` 仍写着
    「当前版本 **v4.35.0**」—— 漂移 **8 个版本且无任何信号**。根因是「版本三处对齐」
    在 `skill-hygiene.md` 里只是**纪律项**，没有机器判据；而本仓同类结论早就写过：
    无机器判据的纪律项必然漂移（同一形态见 v4.44.0 之前的 `gen_skill_index --check` 口径）。

    **射程**：只判三处**字面版本号相等**。不判版本号该不该 bump、不判 `changelog` 是否
    有对应条目、不判版本语义（major/minor 该不该动）—— 那三项无客观 oracle。
    任一处**解析不到**也判 FAIL：声明缺失与声明不一致同样是「无法核对」，不能静默放行。
    """
    label = "版本三处对齐"
    sm = skill_dir / "SKILL.md"
    rd = skill_dir / "README.md"
    if not sm.exists():
        fail(label, "SKILL.md 不存在：%s" % sm)
        return
    try:
        sm_text = sm.read_text(encoding="utf-8")
    except OSError as exc:
        fail(label, "SKILL.md 读取失败：%s" % exc)
        return

    found: dict[str, str] = {}
    m = re.search(r"^version:\s*v?([0-9]+(?:\.[0-9]+)*)\s*$", sm_text, re.M)
    if m:
        found["frontmatter"] = m.group(1)
    m = re.search(r"^#\s+.*?\bv([0-9]+(?:\.[0-9]+)*)", sm_text, re.M)
    if m:
        found["H1"] = m.group(1)
    if rd.exists():
        try:
            m = re.search(r"当前版本\s*\*\*v?([0-9]+(?:\.[0-9]+)*)\*\*",
                          rd.read_text(encoding="utf-8"))
        except OSError as exc:
            fail(label, "README.md 读取失败：%s" % exc)
            return
        if m:
            found["README"] = m.group(1)

    missing = [k for k in ("frontmatter", "H1", "README") if k not in found]
    if missing:
        detail = "、".join("%s=%s" % (k, found[k]) for k in ("frontmatter", "H1", "README") if k in found)
        fail(label, "以下位置版本号解析不到：%s（已解析到：%s）"
                    % ("、".join(missing), detail or "无"))
        return

    if len(set(found.values())) == 1:
        ok(label, "%s（frontmatter / H1 / README 三处一致）" % found["frontmatter"])
    else:
        fail(label, "版本号不一致：frontmatter=%s ｜ H1=%s ｜ README=%s"
                    % (found["frontmatter"], found["H1"], found["README"]))


def _check_visibility(skills_dir: Path, homes=None) -> None:
    """技能可见性双开关比对（v4.43.0）：防「假复位」与「跨家不一致」。

    **存在意义**（2026-10-20 实测）：技能可见性由**两处**独立开关决定 ——
    `settings.json` 的 `skillOverrides` 与 `SKILL.md` 的 `disable-model-invocation`。
    两处同时关闭时，只清一处**不会**让技能重新可见，而**没有任何信号**提示；
    另外本机三个数据家各自一份 settings（覆盖条数互不相同），同一技能在不同家里
    可见性不同 ⇒ 在 A 家"放开"了、回 B 家发现"不生效"。这两类故障都属
    「改了没生效」，靠人眼比对两份文件发现不了。

    **射程**：只比对**开关状态**。不判该不该可见、不判可见性是否合理、不判技能质量。
    **分级**：两条判据均只 WARN（配置漂移是维护性问题，不是正确性问题）。
    **阴性对照**（人工执行、留档于 tasks/可见性判据与台账口径修复-2026-10-20/fixtures/）：
    ① 夹具里某技能两处都关 ⇒ 本项必须 WARN；② 只关一处 ⇒ 必须不报；
    ③ 两家可见集不同 ⇒ 跨家项必须 WARN；④ 两家相同 ⇒ 必须 OK。
    """
    if not skills_dir.is_dir():
        fail("可见性：技能库可读", str(skills_dir))
        return
    homes = [h for h in (homes or _vis_homes()) if (h / "settings.json").is_file()]
    if not homes:
        skip("可见性：数据家可定位", "未找到任何含 settings.json 的数据家（--home 可显式指定）")
        return
    # 只比对**做过可见性决策**的家（见 _vis_configured：预建但从未配置的家会把分歧淹没）
    homes = [h for h in homes if _vis_configured(h)]
    if not homes:
        skip("可见性：数据家可定位", "所有数据家的 settings.json 都无 skillOverrides 键（从未配置过）")
        return

    per_home = {}
    for h in homes:
        st, unknown, by_s, by_f = _vis_states(skills_dir, h)
        per_home[h] = (st, unknown, by_s, by_f)

    # ① 双关：同一家内两处同时关闭 —— 复位时最容易踩空
    both = {}
    for h, (st, unknown, _, _) in per_home.items():
        names = [n for n, s in st.items() if s == "双关"]
        if names:
            both[h] = names
    unknown_all = {h: u for h, (_, u, _, _) in per_home.items() if u}
    if both:
        detail = "；".join("%s：%s" % (_vis_label(h), ",".join(ns[:8]) + ("…" if len(ns) > 8 else ""))
                          for h, ns in both.items())
        warn("可见性：单家双关（复位须清两处）", detail)
    elif unknown_all:
        warn("可见性：单家双关（复位须清两处）",
             "未发现双关，但有未知取值未纳入判定：" +
             "；".join("%s：%s" % (_vis_label(h), u) for h, u in unknown_all.items()))
    else:
        ok("可见性：单家双关（复位须清两处）", "%d 家均无两处同时关闭的技能" % len(homes))

    # ② 跨家一致：同一技能在不同数据家的可见性必须相同
    base_home = homes[0]
    base_vis = {n for n, s in per_home[base_home][0].items() if s == "双开"}
    diffs, notes = {}, []
    for h in homes[1:]:
        vis = {n for n, s in per_home[h][0].items() if s == "双开"}
        d = base_vis ^ vis
        notes.append("%s 可见 %d" % (_vis_label(h), len(vis)))
        if d:
            diffs[h] = sorted(d)
    if len(homes) == 1:
        skip("可见性：跨家一致", "只定位到 1 家，无从比对")
    elif diffs:
        n_all = len(set().union(*diffs.values()))
        sample = sorted(set().union(*diffs.values()))[:6]
        warn("可见性：跨家一致",
             "基准 %s 可见 %d；%s；分歧 %d 个（%s%s）——在分歧家放开/关闭对另一家无效"
             % (_vis_label(base_home), len(base_vis), "，".join(notes), n_all,
                ",".join(sample), "…" if n_all > len(sample) else ""))
    else:
        ok("可见性：跨家一致", "%d 家可见集完全相同（%d 个）" % (len(homes), len(base_vis)))

    # ③ 矩阵（信息行）
    cells = []
    for h in homes:
        st = per_home[h][0]
        c = {k: 0 for k in ("双开", "仅覆盖", "仅frontmatter", "双关")}
        for s in st.values():
            c[s] += 1
        cells.append("%s 双开%d/仅覆盖%d/仅fm%d/双关%d"
                     % (_vis_label(h), c["双开"], c["仅覆盖"], c["仅frontmatter"], c["双关"]))
    ok("可见性：矩阵（双开=模型可见）", "；".join(cells))


def check_skill(skill_dir: Path, *, parity=None, contract_rules=None, thinking_band=None,
                humanize_parity=None, metrics_cmd=None) -> int:
    """技能自检编排（v5.0.0 自 `checks.py` 迁入 application 层）。

    跨层依赖（`parity` 的四组口径守卫与 `commands.cmd_metrics`）由入口
    `checks.py` 以关键字注入；缺失即抛 TypeError（fail-closed，不静默少跑几项）。
    """
    _hooks = {"parity": parity, "contract_rules": contract_rules, "thinking_band": thinking_band,
              "humanize_parity": humanize_parity, "metrics_cmd": metrics_cmd}
    _missing = [k for k, v in _hooks.items() if not callable(v)]
    if _missing:
        raise TypeError("check_skill 缺少注入回调：%s（入口 checks.py 传入 checks_parity 判据与 cmd_metrics）"
                        % ",".join(_missing))
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        fail("SKILL.md 存在", str(skill_md))
        return 1
    ok("SKILL.md 存在")

    fm = _frontmatter(skill_md.read_text(encoding="utf-8"))
    if not fm:
        fail("frontmatter 可解析",
             "未找到以 `---` 包裹的 frontmatter 块（首行须为 `---`，末行须为 `---`）")
    else:
        ok("frontmatter 可解析",
           f"{len(fm)} 字符 / {fm.count(chr(10)) + 1} 行（结构化取块，非字符窗口）")
        for key in ("name:", "description:", "agent_created:"):
            (ok if key in fm else fail)(f"frontmatter 含 {key.rstrip(':')}")

    docs = [p for p in [skill_md, *sorted((skill_dir / "references").glob("*.md"))] if p.exists()]
    missing = []
    seen = set()
    for doc in docs:
        for ref in REF_PATTERN.findall(doc.read_text(encoding="utf-8")):
            if ref in seen or REF_PLACEHOLDER.search(ref):
                continue
            seen.add(ref)
            if _resolve(ref, skill_dir) is not None:
                continue  # 技能内文件，已确认存在
            # 走到这里说明按技能内四个位置都找不到。若不是已知的跨根引用，就是真断链。
            # ⚠️ 顺序要紧：**先解析、后判前缀/白名单** —— 反过来会让技能内同名路径被前缀规则误放行。
            if ref in REF_WHITELIST or ref.startswith(REF_EXTERNAL_PREFIXES):
                continue
            missing.append(f"{ref}（来自 {doc.name}）")
    if missing:
        fail("文档引用完整性", "缺失：" + "；".join(missing))
    else:
        ok("文档引用完整性", f"检查 {len(seen)} 条引用")

    tmpl_dir = skill_dir / "assets" / "templates"
    tmpls = [p for p in sorted(tmpl_dir.glob("*.yaml"))]
    if not tmpls:
        fail("模板 schema", "未找到 assets/templates/*.yaml")
    for t in tmpls:
        text = t.read_text(encoding="utf-8")
        miss = [f for f in TEMPLATE_FIELDS if not re.search(rf"^{f}:", text, re.M)]
        (ok if not miss else fail)(f"模板 schema：{t.name}", ("缺 " + ",".join(miss)) if miss else f"{len(TEMPLATE_FIELDS) - len(miss)}/{len(TEMPLATE_FIELDS)}")

    pt = skill_dir / "assets" / "plan-template.yaml"
    if pt.exists():
        text = pt.read_text(encoding="utf-8")
        miss = [k for k in ("任务", "验证信号", "步骤", "交付物") if k not in text]
        (ok if not miss else fail)("plan-template 必填键", ("缺 " + ",".join(miss)) if miss else "齐全")
    else:
        fail("plan-template.yaml 存在")

    scripts_dir = skill_dir / "scripts"
    pyfiles = sorted(scripts_dir.glob("*.py"))
    # v4.52.0 / P1-3：编译口径分三档 ——「需编译的全部模块」= scripts/**/*.py（含嵌套包，递归）；
    #   「公开 CLI」= 顶层 scripts/*.py（iface_lint C1–C5 与 ops/SKILL 登记表只判这一档）；
    #   「仅测试夹具」= fixtures/ 内脚本（不编译、不登记）。
    nested_py = sorted(p for p in scripts_dir.rglob("*.py")
                       if p.parent != scripts_dir and "__pycache__" not in p.parts
                       and "fixtures" not in p.relative_to(scripts_dir).parts)
    if not pyfiles and not nested_py:
        fail("脚本存在", "scripts/**/*.py 为空")
    # ⭐ v3.4.0 / P1：**不要"为了清理而先产生"** —— 把 .pyc 写到**系统临时目录**，
    # 从根上不产生 `scripts/__pycache__`，原先的清理逻辑随之取消。
    #   为什么必须改：`py_compile.compile(str(py))` 默认把 .pyc 写进脚本同目录的
    #   `__pycache__`，于是自检每轮都"先造 10 个文件、再 rmtree 删掉它们"。而本机
    #   `PYTHONPATH` 注入的 shim（`…\cli\vendor\shim`）会把**非临时目录**的 rmtree
    #   改走回收站（spawn 子进程）—— 受控实验：同一个 rmtree 删 8 个 4KB 文件，按父目录
    #   分别为 19.5 / 564.2 / 855.8 ms（43.9×）。实测本机 legacy 路径 = 产生 121 ms +
    #   清理 708 ms = 829 ms；改 `cfile` 后 87 ms 且零残留（原始数据见
    #   `.workbuddy/tmp/perf_baseline_*.json` 与 `rm.txt`）。
    #   诚实标注：该收益**依环境而变**（裸终端里同一个 rmtree 只要 ≈19 ms），
    #   但"不产生"在任何环境下都只有好处、没有坏处。
    with tempfile.TemporaryDirectory(prefix="aiwf_pyc_") as pyc_dir:
        for py in pyfiles:
            try:
                py_compile.compile(str(py), cfile=str(Path(pyc_dir) / (py.stem + ".pyc")), doraise=True)
                ok(f"py_compile：{py.name}")
            except py_compile.PyCompileError as e:
                fail(f"py_compile：{py.name}", str(e).splitlines()[0][:120])
        # 嵌套包模块（scripts/aiwf/**）：递归编译但汇总为一条，避免每增一个内部模块就多占一项
        # （计数口径见 ops.md）；漏编一个即 FAIL（分发测试：删掉副本中的嵌套文件 → py_compile 失败）。
        if nested_py:
            nfail = 0
            for py in nested_py:
                rel = py.relative_to(skill_dir).as_posix()
                try:
                    py_compile.compile(str(py),
                                       cfile=str(Path(pyc_dir) / (rel.replace("/", "_") + ".pyc")),
                                       doraise=True)
                except py_compile.PyCompileError as e:
                    nfail += 1
                    fail(f"py_compile：{rel}", str(e).splitlines()[0][:120])
            if not nfail:
                rels = [p.relative_to(scripts_dir).as_posix() for p in nested_py]
                ok("py_compile：嵌套包模块（递归口径）", f"{len(rels)} 个：{', '.join(rels)}")
    # 兜底：清掉**历史遗留**的 `__pycache__`（本版不主动造，但旧版本可能已经留下）。
    # 用逐文件 unlink 而非递归 rmtree —— ① shim 只劫持 `shutil.rmtree`，unlink 不受影响；
    # ② 目标只是"别留下垃圾"，**扩大删除面与优化目标相反**。
    cache = skill_dir / "scripts" / "__pycache__"
    if cache.exists():
        for f in sorted(cache.iterdir(), reverse=True):
            try:
                f.rmdir() if f.is_dir() else f.unlink()
            except OSError:
                pass
        try:
            cache.rmdir()
        except OSError:
            pass

    # v3.5.0 / P0-3：口径守卫 —— 手册/模板里写的取值必须与代码常量同源。放在最后，
    # 因为前面几项都是"代码自身"的完整性判据，这一项是"文档 ↔ 代码"的一致性判据。
    parity(skill_dir)
    # v4.52.0 / P1-2：机器契约 ↔ 代码常量（文档侧由上面的 _check_parity 负责，传递得三向同源）
    contract_rules(skill_dir)
    # v4.52.0 / P1-2：生成块同步（SKILL.md 模式索引 + data-model 契约摘要）与结果协议契约
    _check_docgen_sync(skill_dir)
    _check_result_contract(skill_dir)
    # v4.53.0 / P1-3 收尾：包模块清单对账（补「未被 import 的文件缺失自检不报错」缺口）
    _check_aiwf_package(skill_dir)
    # v4.11.0：跨格式阈值同源判据（思考模块的 ambiguity_band 在 judges.json 里，guard_constants 走 AST
    # 够不到 JSON）—— 单列，不并入 PARITY_ITEMS（后者比字符串集合，本条比浮点数组 + question 结构）。
    thinking_band(skill_dir)
    # v4.15.0：跨格式同源判据（文风判据的 rubric 在 YAML、可执行副本在 Python）—— 单列理由同 v4.11.0，
    #   且比对逻辑归校验器自己（`humanize_scan.py --audit`），本条只读它的退出码，不重复实现。
    humanize_parity(skill_dir)
    # v4.2.0 第五轮：主类枚举单独判（声明块 FAIL + 启发式 WARN）—— 它的模型是「跨文件唯一性（源规格面内）」，塞不进 PARITY_ITEMS 的并集模型
    _forward(_vskillrules.check_category_decl(skill_dir))
    # v4.3.0 / 批次 B：平台门控 vs 真实 import（AST 口径，不认注释与字符串里的同名字面量）
    _forward(_vskillrules.check_platform(skill_dir))
    # v4.3.0 / 批次 C：运行时闸门可用性与同源（gate.py 缺失、或口径另存一份副本，均 FAIL）
    _forward(_vskillrules.check_gate(skill_dir))
    # v4.10.1：`metrics --finalize` 的幂等**行为**守卫（SKILL.md 六「每任务一行」↔ 实现）
    _check_metrics_idempotent(skill_dir, metrics_cmd)
    # v4.19.0：入口手册体量预算（超软预算 WARN，超硬上限 FAIL）—— 补上「入口此前无任何体量约束」这一缺口
    _check_entry_budget(skill_dir)
    # v4.42.0：模式接口卡契约四条 —— 补上「主干声明 ↔ 手册实现」此前无任何机器约束的缺口
    _check_mode_contracts(skill_dir)
    # v4.44.0：版本三处对齐 —— 把「改了内容就 bump version」这条纪律项升格为门禁。
    #   实测缺口：README 停在 v4.35.0 而 SKILL.md 已 4.43.0，漂移 8 个版本无人发现。
    _check_version_alignment(skill_dir)
    return 0
