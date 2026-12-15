# -*- coding: utf-8 -*-
"""checks 口径守卫层：枚举解析与跨文件同源校验

由 `scripts/checks.py` 拆分而来（v4.4.2 结构与可维护性优化，行为不变）。
依赖方向：core ← parity ← judges ← cmds ← entry（严格单向，无循环）。
"""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__))
if _HERE not in _sys.path:
    _sys.path.insert(0, _HERE)

import argparse
import ast
import json
import py_compile
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from aiwf.contracts import ContractError, load as load_contract
from checks_core import (  # noqa: F401
    VALID_CAPABILITY,
    VALID_CATEGORY,
    VALID_FUSE,
    VALID_MODEL_TIERS,
    VALID_REFLECT_TRIGGER,
    VALID_STATUS,
    VALID_TERMINATION,
    VALID_COMMIT_TYPES,
    VALID_TRACE_OUTCOMES,
    VALID_TRIGGER,
    HOMEWORK_MODES,
    HUMANIZE_RUBRIC_DEFAULT,
    HUMANIZE_TOOL,
    HUMANIZE_VERDICTS,
    CLEANUP_STATES,
    KNOWREP_STATES,
    LEARNING_KINDS,
    RETRIEVAL_SOURCE_CLASSES,
    THINKING_VERDICTS,
    THINKING_VETO_AXES,
    THINKING_NUOL_BAND,
    PLAN_META_REQUIRED,
    PLAN_STEP_REQUIRED,
    LEGACY_EXEMPT_ITEM_NAMES,
    _BARE_CELL,
    _DECL_BEGIN,
    _DECL_END,
    _DeclError,
    _SEP_CELL,
    _norm_cell,
    _norm_cell_full,
    fail,
    ok,
)

#: `assets/contracts/plan-v1.json` 的枚举键 → `checks_core.py` 兼容常量名。
#: 契约与常量的同源关系由此映射比对（任一侧漂移即 FAIL）；新增枚举必须同时登记此处。
CONTRACT_ENUM_CONSTANTS = {
    "status": "VALID_STATUS",
    "fuse": "VALID_FUSE",
    "capability": "VALID_CAPABILITY",
    "trigger": "VALID_TRIGGER",
    "model_tiers": "VALID_MODEL_TIERS",
    "reflect_trigger": "VALID_REFLECT_TRIGGER",
    "termination": "VALID_TERMINATION",
    "category": "VALID_CATEGORY",
    "commit_types": "VALID_COMMIT_TYPES",
    "trace_outcomes": "VALID_TRACE_OUTCOMES",
    "homework_modes": "HOMEWORK_MODES",
    "learning_kinds": "LEARNING_KINDS",
    "retrieval_source_classes": "RETRIEVAL_SOURCE_CLASSES",
    "cleanup_states": "CLEANUP_STATES",
    "knowrep_states": "KNOWREP_STATES",
    "thinking_verdicts": "THINKING_VERDICTS",
    "thinking_veto_axes": "THINKING_VETO_AXES",
    "humanize_verdicts": "HUMANIZE_VERDICTS",
}


def _check_contract_rules(skill_dir: Path) -> None:
    """契约同源（v4.52.0 / P1-2）：`assets/contracts/plan-v1.json` ↔ 代码常量 ↔ 文档镜像。

    ⚠️ 不是新判据生态：本项只把「同一物理量」的**机器规则表**纳入已有守卫链。
    文档侧仍由 `_check_parity` 比对（docs ↔ 代码常量），本项补 contract ↔ 代码常量，
    传递得 contract ↔ docs；任一侧漂移即 FAIL（读不到契约同样 FAIL，不静默降级）。
    """
    try:
        data = load_contract("plan-v1.json")
    except ContractError as exc:
        fail("口径守卫：计划契约", str(exc))
        return

    problems: list[str] = []
    if data.get("protocol") != "aiwf-plan-contract/1" or data.get("version") != 1:
        problems.append(f"protocol/version={data.get('protocol')}/{data.get('version')}")
    if list(data.get("meta_required") or []) != list(PLAN_META_REQUIRED):
        problems.append(f"meta_required={data.get('meta_required')!r} ≠ {PLAN_META_REQUIRED!r}")
    if list(data.get("step_required") or []) != list(PLAN_STEP_REQUIRED):
        problems.append(f"step_required={data.get('step_required')!r} ≠ {PLAN_STEP_REQUIRED!r}")

    enums = data.get("enums") or {}
    if not isinstance(enums, dict):
        problems.append("enums 须为对象")
        enums = {}
    # 双向：契约枚举键与映射表必须一一对应（漏映射 = 契约新增枚举却没纳入守卫）
    if set(enums) != set(CONTRACT_ENUM_CONSTANTS):
        problems.append("枚举键集不一致：契约多 %s / 映射多 %s" % (
            sorted(set(enums) - set(CONTRACT_ENUM_CONSTANTS)) or "-",
            sorted(set(CONTRACT_ENUM_CONSTANTS) - set(enums)) or "-"))
    mod = sys.modules.get(__name__)
    for key, const_name in CONTRACT_ENUM_CONSTANTS.items():
        if key not in enums:
            continue
        want = set(getattr(mod, const_name, ()) or ())
        got = set(enums.get(key) or [])
        if not want:
            problems.append(f"{key} 对应常量 {const_name} 缺失或为空")
        elif got != want:
            problems.append(f"{key}: 契约 {sorted(got)} ≠ {const_name} {sorted(want)}")

    l2 = set((data.get("layered_required") or {}).get("L2") or [])
    code_l2 = set(LEGACY_EXEMPT_ITEM_NAMES)
    if l2 != code_l2:
        problems.append("L2 必填字段集不一致：契约多 %s / 代码多 %s" % (
            sorted(l2 - code_l2) or "-", sorted(code_l2 - l2) or "-"))

    if problems:
        fail("口径守卫：计划契约（contract ↔ code）", "；".join(problems[:4]))
    else:
        ok("口径守卫：计划契约（contract ↔ code）",
           f"enums {len(enums)} 组 + meta/step 必填 + L2 {len(l2)} 字段均与代码常量一致")


def _p_tiers(text: str) -> set:
    """routing-guide.md 档位表首列：`| **strong** | …`。"""
    return set(re.findall(r"^\|\s*\*\*([a-z]+)\*\*\s*\|", text, re.M))

def _p_status(text: str) -> set:
    """plan-template.yaml 注释行：`# status 取值: 待办 / 进行中 / …`。"""
    m = re.search(r"^#\s*status\s*取值\s*[:：]\s*(.+)$", text, re.M)
    return {x.strip() for x in re.split(r"[/／]", m.group(1)) if x.strip()} if m else set()

def _p_caps(text: str) -> set:
    """capability-routing.md 能力表首列：`| ① | **知识** | …` —— 剥掉『（隔离）』这类后辍。"""
    return {m.strip() for m in re.findall(r"^\|\s*[①②③④]\s*\|\s*\*\*([^*（(]+)", text, re.M)}

def _p_triggers(text: str) -> set:
    """adaptive-planning.md 触发表首列：`| **R1** | …`。"""
    return set(re.findall(r"^\|\s*\*\*(R\d)\*\*\s*\|", text, re.M))

def _p_fuse(text: str) -> set:
    """SKILL.md 熔断状态表：`| \\`正常\\` | 存储态 | …` —— 只取「存储态」行，
    刻意排除同表里「复位 = 迁移动作」那行（复位不是存储态，这正是该节反复强调的一点）。"""
    return set(re.findall(r"^\|\s*`([^`]+)`\s*\|\s*存储态\s*\|", text, re.M))

def _p_reflect_trigger(text: str) -> set:
    """reflection-retry.md §2 触发表首列：`| **T1** | …`。"""
    return set(re.findall(r"^\|\s*\*\*(T\d)\*\*\s*\|", text, re.M))

def _p_reflect_term(text: str) -> set:
    """reflection-retry.md §4 终止策略表首列：`| **升级返修复查**（默认，推荐） | …`
    —— 加粗后可能接「（默认，推荐）」而非直接竖线，故只锚定行首 `| **枚举**`，不要求紧邻竖线。"""
    return set(re.findall(r"^\|\s*\*\*(升级返修复查|触发熔断|升级用户决策|重规划R)\*\*", text, re.M))

def _p_commit_types(text: str) -> set:
    """Git 提交类型（v4.6.0）—— **一个物理量、两种载体、三处来源**：

      · **手册表格**（`references/git-conventions.md` §3.2 / `references/data-model.md` §2.2）：
        `| \\`feat\\` | 新增功能 |` —— 首格是**反引号包裹的小写词**；
      · **工具常量**（`scripts/git_check.py`）：`COMMIT_TYPES = ("feat", "fix", …)` ——
        该脚本要独立分发到 ai-workflow-tools，刻意不 import 技能本体，故成第二处代码常量。

    两种格式都读、取并集 —— 任一载体多写/写错一个取值，并集即变大 → FAIL。

    ⚠️ **并集模型的固有边界：多写会 FAIL，"少写"不会** —— 若某处**漏掉**一个合法类型
    （例如手册只剩 3 项、常量仍 4 项），并集仍为 4 项 → 判绿。这是本表与既有 7 项共有的
    覆盖边界，如实登记，**不声称"全向覆盖"**。

    ⚠️ **手册侧为什么锚定表头、而不像其他 7 项那样"全文件扫格式"**：反引号小写词在本源里
    **不唯一** —— `git-conventions.md` §2.1 的分支职责表首格同样是 `` `main` `` / `` `dev` `` /
    `` `exp-xxx` ``。首版（全文件扫）实测即把这三个分支名并进了提交类型集合：
    `解析得 dev/docs/exp-xxx/feat/fix/main/refactor ≠ 代码常量 docs/feat/fix/refactor`。
    修法取**结构性锚定**（表头 `| 类型 | 含义 |` 唯一），而不是"约定别处别用这种格式" ——
    后者是纪律，前者是判据。**这条首版缺陷由守卫自己在第一次运行中报出，未流到交付。**

    ⚠️ **为什么手册侧用反引号而非加粗**：`references/data-model.md` 同时是「模型档位」守卫的源，
    其解析器 `_p_tiers` 只认 `| **小写词** |`。提交类型表若沿用加粗，会把
    feat/fix/refactor/docs 并进**档位集合** → 假 FAIL。故本表自建立起就用反引号，与之正交。
    """
    vals: set = set()
    m = re.search(r"^\|\s*类型\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m:
        block: list[str] = []
        for ln in text[m.end():].splitlines():
            if ln.strip().startswith("|"):
                block.append(ln)
            elif block:
                break
        vals |= set(re.findall(r"^\|\s*`([a-z][a-z0-9-]*)`\s*\|", "\n".join(block), re.M))
    m2 = re.search(r"^COMMIT_TYPES\s*=\s*\(([^)]*)\)", text, re.M)
    if m2:
        vals |= {x.strip().strip("\"'") for x in m2.group(1).split(",") if x.strip()}
    return vals

def _p_homework_modes(text: str) -> set:
    """作业模式（v4.7.0）—— **一个物理量、三种载体**：

      · **手册表格**（`references/homework-judge.md` §1 与 `references/data-model.md` §2.2 镜像）：
        `| **作业题** | …` —— 首格是**加粗中文词**。
      · **模板 json**（`scripts/judges.json` 的 `homework_judge.mode.criteria`）：走 json 解析。

    ⚠️ **为什么必须锚定表头**：`| **中文加粗** |` 在 `data-model.md` 里**不唯一**
    （档位表 / 能力表 / 熔断表 / 作业模式表都用加粗首格）。沿用"全文件扫格式"会把**别的表**首格
    并进来 → 假 FAIL。这与 v4.6.0「提交类型」首版踩的坑**同型**（那边并进的是分支名 `main/dev/exp-xxx`），
    修法同取**结构性锚定**（表头 `| 模式 | 含义 |` 唯一），而不是"约定别处别用加粗"。

    ⚠️ **另一侧的陷阱（本节特意避开）**：本表与「模型档位」守卫同处 `data-model.md`，
    而 `_p_tiers` 只认 `| **小写英文词** |` —— 本表用**中文**加粗，与之**正交**，故不会互相污染。
    反之若把作业模式写成英文小写词，就会被并进档位集合（假 FAIL）。

    ⚠️ 并集模型固有边界（与既有 8 项共有，如实登记）：**"多写"会 FAIL，"少写"不会**。
    """
    vals: set = set()
    m = re.search(r"^\|\s*模式\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m:
        block: list[str] = []
        for ln in text[m.end():].splitlines():
            if ln.strip().startswith("|"):
                block.append(ln)
            elif block:
                break
        vals |= {x.strip() for x in re.findall(r"^\|\s*\*\*([^*|]+?)\*\*\s*\|", "\n".join(block), re.M)}
    # judges.json 分支：json 解析成功且含 homework_judge 才取值；md 文件解析失败 → 静默跳过
    # （源文件读不到由 _check_parity 的主循环兜，不在这里造第二个 FAIL 源）
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return vals
    if isinstance(data, dict) and isinstance(data.get("homework_judge"), dict):
        crit = (data["homework_judge"].get("mode") or {}).get("criteria") or {}
        vals |= set(crit)
    return vals

def _p_learning_kinds(text: str) -> set:
    """学习类型（v4.8.0）—— **一个物理量、三种载体**：

      · **手册表格**（`references/learning-judge.md` §1 与 `references/data-model.md` §2.2 镜像）：
        `| **偏好** | …` —— 首格是**加粗中文词**。
      · **模板 json**（`scripts/judges.json` 的 `learning_judge.kind.criteria`）：走 json 解析。

    ⚠️ **表头锚点刻意取 `| 学习类型 | 含义 |` 而非 `| 类型 | 含义 |`**：后者是「提交类型」
    守卫（`_p_commit_types`）的锚点，而两者同处 `data-model.md` —— 撞锚会让
    `_p_commit_types` 的 `re.search` 命中本表，把 `偏好/领域知识/…` 并进**提交类型**集合
    → 假 FAIL。这与 v4.6.0「提交类型」首版并进分支名、v4.7.0「作业模式」首版并进档位表
    **同型**，修法同取**结构性锚定**（起一个别处不用的表头），而不是"约定别处别用加粗"。

    ⚠️ 与「模型档位」守卫同处 `data-model.md`，而 `_p_tiers` 只认 `| **小写英文词** |` ——
    本表用**中文**加粗，与之**正交**，故不会互相污染。

    ⚠️ 并集模型固有边界（与既有 9 项共有，如实登记）：**"多写"会 FAIL，"少写"不会**。
    """
    vals: set = set()
    m = re.search(r"^\|\s*学习类型\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m:
        block: list[str] = []
        for ln in text[m.end():].splitlines():
            if ln.strip().startswith("|"):
                block.append(ln)
            elif block:
                break
        vals |= {x.strip() for x in re.findall(r"^\|\s*\*\*([^*|]+?)\*\*\s*\|", "\n".join(block), re.M)}
    # judges.json 分支：json 解析成功且含 learning_judge 才取值；md 文件解析失败 → 静默跳过
    # （源文件读不到由 _check_parity 的主循环兜，不在这里造第二个 FAIL 源）
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return vals
    if isinstance(data, dict) and isinstance(data.get("learning_judge"), dict):
        crit = (data["learning_judge"].get("kind") or {}).get("criteria") or {}
        vals |= set(crit)
    return vals

def _p_thinking_verdicts(text: str) -> set:
    """思考裁决四态（v4.11.0）—— **一个物理量、三种载体**：

      · **手册表格**（`references/thinking-panel.md` §1.1）：`| **接受** | 含义 | 后续动作 |`
        —— 首格是**加粗中文词**；表头 `| 裁决 | 含义 | 后续动作 |`（本文件唯一）。
      · **受守卫镜像**（`references/data-model.md` §2.2）：表头 `| 思考裁决 | 含义 |`。
      · **模板 json**（`scripts/judges.json` 的 `thinking_judge.verdict_probe.criteria`）：走 json 解析。

    ⚠️ **为什么手册侧锚定整条表头（含第 3 格）**：`| **中文加粗** |` 在 `thinking-panel.md` 里
    **不唯一**（§1.2 维度表、§3.2 `route_hint` 表首格同为加粗中文词）。若只锚前两格，
    会把 `维度`/`裁决` 混读 —— 故用**完整表头字面**（`| 裁决 | 含义 | 后续动作 |`）唯一锚定，
    与 `_p_homework_modes`/`_p_learning_kinds` 的「结构性锚定」同款思路。

    ⚠️ **镜像侧锚点唯一性**：本文件已有 `| 类型 | 含义 |`（提交类型）/`| 学习类型 | 含义 |`
    （学习类型）/`| 清理状态 | 含义 |`（清理状态）三张 `| X | 含义 |` 型表 —— 故本表表头
    必须**分别为唯一字符串**：`| 思考裁决 | 含义 |`。

    ⚠️ 并集模型固有边界（与既有各守卫共有，如实登记）：**"多写"会 FAIL，"少写"不会**。
    """
    vals: set = set()
    # 手册侧：锚定**整条表头**（含「后续动作」一列），避免与 §1.2 维度表撞锚
    m = re.search(r"^\|\s*裁决\s*\|\s*含义\s*\|\s*后续动作\s*\|\s*$", text, re.M)
    if m:
        block: list[str] = []
        for ln in text[m.end():].splitlines():
            if ln.strip().startswith("|"):
                block.append(ln)
            elif block:
                break
        vals |= {x.strip() for x in re.findall(r"^\|\s*\*\*([^*|]+?)\*\*\s*\|", "\n".join(block), re.M)}
    # 镜像侧：表头 `| 思考裁决 | 含义 |`（唯一）
    m2 = re.search(r"^\|\s*思考裁决\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m2:
        block2: list[str] = []
        for ln in text[m2.end():].splitlines():
            if ln.strip().startswith("|"):
                block2.append(ln)
            elif block2:
                break
        vals |= {x.strip() for x in re.findall(r"^\|\s*\*\*([^*|]+?)\*\*\s*\|", "\n".join(block2), re.M)}
    # judges.json 分支：json 解析成功且含 thinking_judge 才取值；md 文件解析失败 → 静默跳过
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return vals
    if isinstance(data, dict) and isinstance(data.get("thinking_judge"), dict):
        crit = (data["thinking_judge"].get("verdict_probe") or {}).get("criteria") or {}
        vals |= set(crit)
    return vals

def _p_thinking_axes(text: str) -> set:
    """思考否决轴 A1–A6（v4.11.0）—— **一个物理量、三种载体**（同 `_p_thinking_verdicts`）：

      · **手册表格**（`references/thinking-panel.md` §1.3）：表头
        `| 否决轴 | 内容 | 对应价值观 | 命中例 | 不该命中例 | 易混淆边界 |`，首格 `**A1**`。
      · **受守卫镜像**（`references/data-model.md` §2.2）：表头 `| 思考否决轴 | 含义 |`。
      · **模板 json**（`scripts/judges.json` 的 `thinking_judge.veto_axis.criteria`）。

    ⚠️ **json 侧为何必须按 `A\\d` 过滤**：`veto_axis.criteria` 的合法取值**含 `无`**
    （`veto.triggered == false` 时 axis 只允许 `""`/`无`，见 `THINKING_AXIS_EMPTY`）——
    但 `无` **不属于** `THINKING_VETO_AXES`（A1–A6），若整取键集会得 7 项 ⇒ 与常量 6 项比对**假 FAIL**。
    故 json 侧只收 `A\\d` 键（`无` 是「轴为空」的表示，不是第七根轴，由 `THINKING_AXIS_EMPTY` 单独登记）。
    ⚠️ 手册/镜像两侧表格本身只列 A1–A6（无「无」行），无需过滤 —— 但正则同样只认 `**A\\d**` 型首格。

    ⚠️ 并集模型固有边界（与既有各守卫共有，如实登记）：**"多写"会 FAIL，"少写"不会**。
    """
    vals: set = set()
    # 手册侧：表头 `| 否决轴 | 内容 | …`（本文件唯一）
    m = re.search(r"^\|\s*否决轴\s*\|\s*内容\s*\|", text, re.M)
    if m:
        block: list[str] = []
        for ln in text[m.end():].splitlines():
            if ln.strip().startswith("|"):
                block.append(ln)
            elif block:
                break
        vals |= {x.strip() for x in re.findall(r"^\|\s*\*\*(A\d)\*\*\s*\|", "\n".join(block), re.M)}
    # 镜像侧：表头 `| 思考否决轴 | 含义 |`（唯一）
    m2 = re.search(r"^\|\s*思考否决轴\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m2:
        block2: list[str] = []
        for ln in text[m2.end():].splitlines():
            if ln.strip().startswith("|"):
                block2.append(ln)
            elif block2:
                break
        vals |= {x.strip() for x in re.findall(r"^\|\s*\*\*(A\d)\*\*\s*\|", "\n".join(block2), re.M)}
    # judges.json 分支：只收 A\d 键（刻意排除「无」）
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return vals
    if isinstance(data, dict) and isinstance(data.get("thinking_judge"), dict):
        crit = (data["thinking_judge"].get("veto_axis") or {}).get("criteria") or {}
        vals |= {k for k in crit if re.fullmatch(r"A\d", str(k))}
    return vals

def _p_humanize_verdicts(text: str) -> set:
    """文风判定四态（v4.15.0）—— **一个物理量、三种载体**：

      · **手册表格**（`references/humanize-judge.md` §1）：`| **走去味** | …` —— 首格是**加粗中文词**；
        表头 `| 判定 | 含义 |`。⚠️ 该文件 §5 另有一张 `| 判定 | route_hint |`，故**必须锚两格**
        （`| 判定 | 含义 |`）—— 只锚首格 `| 判定 |` 会把 §5 的 `route_hint` 表也并进来 → 假 FAIL。
      · **受守卫镜像**（`references/data-model.md` §2.2）：表头 `| 文风判定 | 含义 |`。
      · **模板 json**（`scripts/judges.json` 的 `style_judge.verdict.criteria`）：走 json 解析。

    ⚠️ **镜像侧锚点唯一性**：本文件已有 `| 类型 | 含义 |`（提交类型）/`| 学习类型 | 含义 |`（学习类型）/
    `| 清理状态 | 含义 |`（清理状态）/`| 思考裁决 | 含义 |`（思考裁决）/`| 思考否决轴 | 含义 |`（思考否决轴）
    五张 `| X | 含义 |` 型表 —— 故本表表头必须**分别为唯一字符串**：`| 文风判定 | 含义 |`。

    ⚠️ 并集模型固有边界（与既有各守卫共有，如实登记）：**"多写"会 FAIL，"少写"不会**。
    """
    vals: set = set()
    # 手册侧：锚**两格**表头 `| 判定 | 含义 |`（避开同文件 §5 的 `| 判定 | route_hint |`）
    m = re.search(r"^\|\s*判定\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m:
        block: list[str] = []
        for ln in text[m.end():].splitlines():
            if ln.strip().startswith("|"):
                block.append(ln)
            elif block:
                break
        vals |= {x.strip() for x in re.findall(r"^\|\s*\*\*([^*|]+?)\*\*\s*\|", "\n".join(block), re.M)}
    # 镜像侧：表头 `| 文风判定 | 含义 |`（唯一）
    m2 = re.search(r"^\|\s*文风判定\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m2:
        block2: list[str] = []
        for ln in text[m2.end():].splitlines():
            if ln.strip().startswith("|"):
                block2.append(ln)
            elif block2:
                break
        vals |= {x.strip() for x in re.findall(r"^\|\s*\*\*([^*|]+?)\*\*\s*\|", "\n".join(block2), re.M)}
    # judges.json 分支：json 解析成功且含 style_judge 才取值；md 文件解析失败 → 静默跳过
    # （源文件读不到由 _check_parity 的主循环兜，不在这里造第二个 FAIL 源）
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return vals
    if isinstance(data, dict) and isinstance(data.get("style_judge"), dict):
        crit = (data["style_judge"].get("verdict") or {}).get("criteria") or {}
        vals |= set(crit)
    return vals

def _resolve_sources(skill_dir: Path, spec) -> list[Path]:
    '''把 PARITY_ITEMS 的「源规格」解析为文件列表（v4.2.0 返修轮：支持多源）。

    spec 三种形态（前 7 项沿用第一种，行为与本函数引入前一致）：
      · str 单路径（无通配）→ 精确单文件；
      · str 含通配（星号/问号/方括号）→ 在技能根下展开，**不递归**（防命中 _backup-*/ 里的历史副本）；
      · tuple/list[str, ...] → 多源，逐项按上述规则解析后合并去重（v4.2.0 返修轮为
        「入口判定主类」引入：源 = SKILL.md + references/*.md，源规格面内表行取并集）。

    存在意义：单源时守卫看不到「手册侧别处新增/改名取值」—— 该缺口由独立复现审核实测发现
    （往 SKILL.md 插一行主类表行，仍报「3 项一致」），属**单向覆盖**，本函数即为此修复。
    '''
    items = spec if isinstance(spec, (tuple, list)) else (spec,)
    out: list[Path] = []
    for it in items:
        if any(ch in it for ch in "*?["):
            out.extend(sorted(skill_dir.glob(it)))
        else:
            out.append(skill_dir / it)
    seen: set = set()
    uniq: list[Path] = []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq

def _p_category_decl(text: str) -> set:
    """从**标记块**取主类枚举（确定性）。块形不合法即抛 `_DeclError`（调用方转 FAIL）。

    只认**整行等于标记**的行 —— 文档里用反引号引用标记（`` `<!-- … -->` ``）不算，
    故可以在别处讨论本机制而不破坏「源规格面内恰一处」。

    **块形契约（改块形就须同步改本判据）**：① 表头行；② 分隔行；③ ≥1 数据行；
    ④ 每个数据行的**首格整格一个裸词**（去加粗/反引号后须匹配 `_BARE_CELL`；**空首格**与
    中文说明文字都不算）。④ 分两半补：连写/多值那半由第二轮复核 c13 实测后补，**空首格**
    那半由第三轮复核 N4 实测后补 —— 两半都是「此前静默放过」。
    """
    ls = [l.strip() for l in text.splitlines()]
    b = [i for i, l in enumerate(ls) if l == _DECL_BEGIN]
    e = [i for i, l in enumerate(ls) if l == _DECL_END]
    if len(b) != 1 or len(e) != 1:
        raise _DeclError(f"标记须各恰 1 处（begin={len(b)}，end={len(e)}）")
    if e[0] < b[0]:
        raise _DeclError("标记顺序颠倒（end 在 begin 之前）")
    body = [l for l in ls[b[0] + 1:e[0]] if l.startswith("|")]
    if len(body) < 3:
        raise _DeclError(f"块内表格行 {len(body)} 行（需 表头 + 分隔 + ≥1 数据行）")
    sep = body[1].strip().strip("|").split("|")
    if not sep or not all(_SEP_CELL.match(c.strip()) for c in sep):
        raise _DeclError("块内第 2 行不是表格分隔行")
    vals = set()
    for r in body[2:]:
        cells = r.strip().strip("|").split("|")
        whole = _norm_cell_full(cells[0]) if cells else ""
        # ⚠️ 首格必须**整格一个裸词**。块内写成 `**chat** / **image**`、`**chat**（说明）`、
        # `chat,code` 这类连写/多值/带后缀时，`_norm_cell` 只在空白处截断 → 只读回 `chat`，
        # 多出来的取值**静默消失**（独立复核 c13 实测：块内声明 `image` 却不被罚）。
        # 块是本判据的机器接口、格式自定，故这类写法按「块形不合法」FAIL，而不是漏判。
        # ⚠️ **不跳过空首格**（第三轮独立复核 N4）：此前写成 `if whole and …`，于是空首格行
        # （如 `|  | **image** |`）被静默放过；空首格不是裸词，同样按块形不合法 FAIL。
        if not _BARE_CELL.fullmatch(whole):
            raise _DeclError(
                f"块内首格 {whole!r} 不是「整格一个裸词」—— 每个取值须单独占首格，"
                "说明文字放第 2 格；连写/多值会让解析器只读到首个 token 而静默漏判")
        t = _norm_cell(cells[0]) if cells else ""
        if t:
            vals.add(t)
    if not vals:
        raise _DeclError("块内未解析到任何取值")
    return vals

def _scan_one_table(rows: list, expected: set, tag: str) -> list[str]:
    """单张表：找「主类列」，回报其中的可疑裸词。`rows` = [(行号, 行文本), …]。

    两条并列判据 —— 都**只看真表头行**或**按列占比**，刻意不认「任意一行里出现主类」：
    那正是前四轮的哑雷（§10 描述射程的那一行格内含 `| 主类 |`，切分后产生恰为 `主类`
    的碎片格，于是**数据行被当成表头**，列号=1）。
      ① 真表头（第 1 行）前 3 格里有格恰为「主类」→ 该格即主类列（覆盖"块外新写一张主类表"）；
      ② 否则按**列**判：某列裸词 ≥3 个且其中属于本枚举者过半 → 认该列为疑似列。
         ⚠️ 阈值取「≥3 且过半数」而非「≥2」是**实测调出来的**：§4 输出字段表的类型列恰有
         `chat`（Choice 类型）与 `number` 两个裸词 → ≥2 时会假警；≥3 后该列只剩 2 个裸词，静默。
    ⚠️ **前置闸门：只判「行列整齐」的表**（各行列数一致）。实测依据：`self-judge.md` §4 字段表
    用 `\\|` 转义把类型写成 `\\`chat\\` \\| \\`code\\` \\| \\`content\\`` → 该行 6 格、别行 4 格、
    末行 7 格；按列取格必然错位（实测假警 `第4列 'Noul'` —— 其实是把类型行的 `content`
    当成了说明列的取值）。列数不齐 → 整表跳过：**宁漏不误**（启发式只提示，漏了也只是少一条线索）。
     ⚠️ **已声明盲区（三条，均实测）**：
       ① **斜杠连写式重述**（整格 `chat / code / content`）不是裸词 → 不判（`assets/` 里正是这么写的）；
          token 化拆格试过，在真文档上**成片误报**（`Bug`／`secondary`／`ambiguity`／`true`／`LLM`／
          `fail-closed`／日期串……，处数随扫描面变动、不可复现为定值）→ 按**宁漏不误**退回。
       ② 行列不齐的表整表跳过（上一段）。
       ③ **紧跟另一张表（中间不留空行）时会被并成一张表** → 真表头成了前一张表的表头、
          列占比不过半 → **静默**。故块外新写主类表请**与前一张表空一行**。
    """
    if len(rows) < 2:
        return []
    numbered = [(no, s.strip().strip("|").split("|")) for no, s in rows]
    if len({len(c) for _n, c in numbered}) != 1:
        return []
    width = min(len(c) for _n, c in numbered)
    if width < 1:
        return []
    cat_cols = {j for j, c in enumerate(numbered[0][1][:3]) if _norm_cell(c) == "主类"}
    body = numbered[1:]
    if body and body[0][1] and all(_SEP_CELL.match(c.strip()) for c in body[0][1]):
        body = body[1:]                      # 跳分隔行
    if not body:
        return []
    hits: list[str] = []
    for j in range(width):
        pairs = [(no, _norm_cell(c[j])) for no, c in body if j < len(c)]
        bare = [(n, b) for n, b in pairs if _BARE_CELL.match(b) and b != "主类"]
        if j not in cat_cols:
            if len(bare) < 3:
                continue
            if sum(1 for _n, b in bare if b in expected) / len(bare) < 0.5:
                continue
        for n, b in bare:
            if b not in expected:
                hits.append(f"{tag}:{n} 第{j + 1}列 '{b}'")
    return hits

def _scan_category_tables(text: str, expected: set, tag: str) -> list[str]:
    """启发式：源规格面内"看着像主类清单"的表，其可疑裸词（**只用于 WARN**）。

    用**按列占比**而不是"表头文字"：后者正是前四轮踩的坑（表头缩进／加粗／带序号列／
    带括号后缀／写在第四格……每修一种就冒出下一种）。占比判据**不依赖表头怎么写**，
    故对同一批夹具的实际检出**强于**被判为"已加固"的旧解析器。
    """
    out: list[str] = []
    rows: list = []
    for no, ln in enumerate(text.splitlines(), 1):
        s = ln.strip()
        if s.startswith("|") and s.endswith("|") and len(s) > 1:
            rows.append((no, s))
            continue
        out += _scan_one_table(rows, expected, tag)
        rows = []
    out += _scan_one_table(rows, expected, tag)
    return out

def _check_parity(skill_dir: Path) -> None:
    """口径守卫（v3.5.0 / P0-3）：断言「手册/模板里写的取值 == 代码内常量」。

    存在意义：`VALID_MODEL_TIERS` 的旧注释写着"与 routing-guide.md 的 enum **同源**"，但
    **同源是靠注释声明的、不是靠测试保证的** —— 改一处忘一处不会抛异常，只会静默分叉。
    本条把该声明变成可机器判定的断言（技能库卫生第 4 条"同一物理量的判据必须跨模块同源
    + 配守卫测试"的落地；该条自 v3.3.0 起已扩展到全流程适用）。

    解析不到即 FAIL：**守着一条读不到的规则等于没有规则**，且"读不到"必须显式，不能静默降级成 OK。
    阴性对照（验收用）：`routing-guide.md` 的 `cheap` → `cheapx` → 第 1 项必须红（路径未被改坏）。
    ⚠️ 主类那项的阴性对照已随第五轮换口径**搬到 `_check_category_decl` 的 docstring** ——
    **判据换了，夹具必须重做**：夹具与被测判据同生共死，沿用旧夹具的阳性对照会静默退化成空转。
    """
    cache: dict[Path, str] = {}
    for label, spec, parser, expected in PARITY_ITEMS:
        paths = _resolve_sources(skill_dir, spec)
        label_src = spec if isinstance(spec, str) else " + ".join(spec)
        is_single = isinstance(spec, str) and not any(ch in spec for ch in "*?[")
        want = set(expected)
        got: set = set()
        missing: list[str] = []
        for p in paths:
            if p not in cache:
                try:
                    cache[p] = p.read_text(encoding="utf-8") if p.exists() else ""
                except OSError:
                    cache[p] = ""
            text = cache[p]
            if not text:
                try:
                    missing.append(p.relative_to(skill_dir).as_posix())
                except ValueError:
                    missing.append(str(p))
            else:
                got |= parser(text)
        if is_single and missing:
            fail(f"口径守卫：{label}", f"源文件缺失或读不到：{label_src}（守卫读不到规则 = 没有规则）")
            continue
        if not paths or len(missing) == len(paths):
            fail(f"口径守卫：{label}", f"源全部缺失或读不到：{label_src}（守卫读不到规则 = 没有规则）")
            continue
        got_s = "/".join(sorted(got))
        want_s = "/".join(sorted(want))
        if not got:
            fail(f"口径守卫：{label}", f"在 {label_src} 中解析不到取值定义（格式可能已变；守卫读不到规则 = 没有规则）")
        elif got != want:
            fail(f"口径守卫：{label}", f"{label_src} 解析得 {got_s} ≠ 代码常量 {want_s}"
                                      f"（同一物理量两处不同源 —— 要么统一，要么显式声明二者关系）")
        else:
            scope = f"{label_src}（读得 {len(paths) - len(missing)} 个文件，取并集）" if len(paths) > 1 else label_src
            ok(f"口径守卫：{label}", f"{scope} ↔ {want_s}（{len(want)} 项一致）")


def _check_thinking_band_source(skill_dir: Path) -> None:
    """跨格式阈值同源判据（v4.11.0，§10.2 第 6 项**案 C**）—— 断言
    `judges.json` 的 `thinking_judge.thresholds.ambiguity_band` == `checks_core.THINKING_NUOL_BAND` 逐值相等。

    **存在意义**：该带宽的**唯一取值载体**在 JSON（Laya 侧 questions 模板）里，而
    `guard_constants.py` 走 `ast.parse` 取模块级常量，**结构上够不到 JSON 字段** ⇒
    「跨格式同源」此前**没有任何机制承担**。本条即为此缺口补的判据（三案中唯一能"防"的案 C）。

    ⚠️ **为什么不并入 `PARITY_ITEMS`**：`PARITY_ITEMS` 的模型是「若干文档 → 一个解析器 → 一个集合」，
    比的是**字符串集合**；本条比的是**浮点数组逐值相等**，且需另查「每个 question 都含 `type`/`instructions`」
    —— 语义不同，塞进并集模型会把数值退化成字符串比对（`[0.35, 0.65]` 的 repr 差异即假 FAIL）。

    ⚠️ **附带校验（§7.2）**：`thinking_judge` 模板的**每个 question（有 `type` 的项）都必须含
    `instructions`** —— 实测缺 `instructions` 会被 Laya 服务端 **HTTP 400** 拒绝，影子对照**静默失效**。

    阴性对照（验收用）：把 `judges.json` 的 `ambiguity_band` 改成 `[0.35, 0.66]` → 本条必须 FAIL；
    复原 → PASS。另把任一 question 的 `instructions` 删掉 → 也必须 FAIL。
    """
    label = "跨格式阈值同源（思考）"
    try:
        jpath = skill_dir / "scripts" / "judges.json"
        raw = jpath.read_text(encoding="utf-8") if jpath.exists() else ""
    except OSError:
        raw = ""
    if not raw:
        fail(label, "judges.json 缺失或读不到（守卫读不到规则 = 没有规则）")
        return
    try:
        data = json.loads(raw)
    except ValueError as exc:
        fail(label, f"judges.json 解析失败：{str(exc)[:80]}")
        return
    tpl = data.get("thinking_judge") if isinstance(data, dict) else None
    if not isinstance(tpl, dict):
        fail(label, "judges.json 缺 thinking_judge 模板")
        return
    got = (tpl.get("thresholds") or {}).get("ambiguity_band")
    want = list(THINKING_NUOL_BAND)
    ok_band = False
    if isinstance(got, list) and len(got) == len(want):
        try:
            ok_band = all(abs(float(a) - float(b)) <= 1e-9 for a, b in zip(got, want))
        except (TypeError, ValueError):
            ok_band = False
    if not ok_band:
        fail(label, f"judges.json thinking_judge.thresholds.ambiguity_band = {got!r} "
                    f"≠ checks_core.THINKING_NUOL_BAND = {want!r}（跨格式不同源）")
        return
    bad = [k for k, q in tpl.items() if isinstance(q, dict) and "type" in q and "instructions" not in q]
    if bad:
        fail(label, f"thinking_judge 模板 question 缺 instructions：{'/'.join(sorted(bad))}"
                    f"（服务端会 400 拒绝 ⇒ 影子静默失效）")
        return
    n_q = sum(1 for q in tpl.values() if isinstance(q, dict) and "type" in q)
    ok(label, f"ambiguity_band={want!r} 与 checks_core.THINKING_NUOL_BAND 逐值相等；"
              f"{n_q} 个 question 均含 type/instructions")


def _check_humanize_parity(skill_dir: Path) -> None:
    """跨格式同源判据（v4.15.0）—— 断言 `references/humanize-rubric.yaml` 的 **machine 档规则 id 集合**
    == `scripts/humanize_scan.py` 的**实现集合**（RULES + DENSITY），**双向比对**，多一处或少一处即 FAIL。

    **存在意义**：rubric 是判据的**语义源**，scan.py 是它的**可执行副本** —— 两者分居 YAML 与 Python。
    而 `PARITY_ITEMS` 的模型是「若干文本源 → 一个解析器 → 一个集合」，**表达不了跨格式**（YAML 里的
    `- id: H01` + `judgeability: machine` 与 Python 里的 `RULES = [...]` 不是同一种解析）；
    `guard_constants.py` 走 `ast.parse` 同样够不到 YAML 字段。⇒ 这正是「同一物理量两处不同源」的经典缺口，
    且**本工作区最痛的就是这类漂移**（`Ledger.md` 为此留过多次更正记录）。

    ⚠️ **不重复实现**：比对逻辑归校验器自己（`humanize_scan.py --audit`），本条只负责**调用它并读退出码**
    —— 若在门禁里再写一份解析，就成了"三处同源"，反而多一个漂移面（同 `_check_thinking_band_source`
    把 `thinking_model.py` 当唯一口径源的处置）。

    ⚠️ **fail-closed**：校验器缺失 / 跑不起来 / 输出读不到 → **FAIL**（不得静默降级为跳过 ——
    "守卫读不到规则 = 没有规则"）。

    阴性对照（验收用，**判据换了必须重做夹具**）：
      (a) 把 rubric 里任一条 machine 档（如 H01）的 `judgeability` 改成 `manual` → 本条必须红
          （"判据集 machine 档有、实现无"方向）；
      (b) 在 scan.py 的 `RULES` 里加一条 rubric 没有的 id（如 `H99`）→ 本条必须红
          （"实现有、判据集 machine 档无"方向）；
      (c) 把 scan.py 的 `--audit` 分支删掉 → 本条必须红（**不得因工具缺能力而变绿**）。
    """
    label = "口径守卫：文风判据同源（rubric ↔ 实现）"
    tool = skill_dir / "scripts" / HUMANIZE_TOOL
    rubric = skill_dir / HUMANIZE_RUBRIC_DEFAULT
    if not tool.is_file():
        fail(label, f"校验器缺失：{tool}（守卫读不到规则 = 没有规则）")
        return
    if not rubric.is_file():
        fail(label, f"判据集缺失：{rubric}（守卫读不到规则 = 没有规则）")
        return
    try:
        p = subprocess.run([sys.executable, str(tool), "--audit", "--rubric", str(rubric)],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        fail(label, f"校验器跑不起来：{type(exc).__name__}: {exc}（fail-closed：不当作通过）")
        return
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    if p.returncode == 0:
        first = out.splitlines()[0][:90] if out else "audit 退出码 0"
        ok(label, f"`{HUMANIZE_RUBRIC_DEFAULT}` 的 machine 档 ↔ `scripts/{HUMANIZE_TOOL}` 实现集合"
                  f"双向一致（{first}）")
    else:
        fail(label, f"同源被破坏（exit={p.returncode}）：{out[:300]}")


def _p_cleanup_states(text: str) -> set:
    """清理状态（v4.10.0）—— **一个物理量、两种载体**：

      · **模板注释行**（`assets/plan-template.yaml`）：`· 状态(必填)：已清理 / 无待清理项 / 未完成 / 已拒绝`
        —— 这是**可执行副本**（执行者照着它填）；
      · **受守卫镜像**（`references/data-model.md` §2.2）：`| 清理状态 | 含义 |` 表。

    ⚠️ 刻意**不复用** `_p_status`：后者锚定 `# status 取值:` 那一行（待办/进行中/完成/受阻/熔断）。
      「清理状态」与「步骤状态」字形相近但语义无关（同「学习类型 vs 主类」的分界），
      共用解析路径会让两者互相污染。
    """
    vals: set = set()
    m = re.search(r"状态\(必填\)\s*[:：]\s*(.+)$", text, re.M)
    if m:
        vals |= {x.strip() for x in re.split(r"[/／]", m.group(1)) if x.strip()}
    m2 = re.search(r"^\|\s*清理状态\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m2:
        block: list[str] = []
        for ln in text[m2.end():].splitlines():
            if ln.strip().startswith("|"):
                block.append(ln)
            elif block:
                break
        for cell in re.findall(r"^\|\s*([^|]+?)\s*\|", "\n".join(block), re.M):
            c = cell.strip().strip("`*")
            if c and not re.fullmatch(r"[-:\s]+", c):
                vals.add(c)
    return vals


def _p_knowrep_states(text: str) -> set:
    """知识报告状态（v4.19.0）—— **一个物理量、两种载体**：

      · **模板注释行**（`assets/plan-template.yaml`）：`· 知识报告状态取值：已出 / 无知识点 / 未完成 / 已拒绝`
        —— 这是**可执行副本**（执行者照着它填）；
      · **受守卫镜像**（`references/data-model.md` §2.2）：`| 知识报告状态 | 含义 |` 表。

    ⚠️ 刻意**不复用** `_p_cleanup_states`：后者锚 `状态(必填)：…`，而 `re.search` **取首个匹配** ——
      若两处都用同一锚点，先出现的那个会被另一个解析器吃掉（撞锚 → 假 FAIL）。故本项用
      **唯一锚点 `知识报告状态取值`**（不与「状态(必填)」/「status 取值」/「清理状态」重叠）。
    """
    vals: set = set()
    m = re.search(r"知识报告状态取值\s*[:：]\s*(.+)$", text, re.M)
    if m:
        vals |= {x.strip() for x in re.split(r"[/／]", m.group(1)) if x.strip()}
    m2 = re.search(r"^\|\s*知识报告状态\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m2:
        block: list[str] = []
        for ln in text[m2.end():].splitlines():
            if ln.strip().startswith("|"):
                block.append(ln)
            elif block:
                break
        for cell in re.findall(r"^\|\s*([^|]+?)\s*\|", "\n".join(block), re.M):
            c = cell.strip().strip("`*")
            if c and not re.fullmatch(r"[-:\s]+", c):
                vals.add(c)
    return vals

def _p_trace_outcomes(text: str) -> set:
    """执行结果（v4.47.0 / P2）—— **一个物理量、两种载体**：

      · **手册侧**（`references/ops.md`）：`执行结果取值：ok / fail / blocked / skip`
        —— 这是**可执行副本**（执行者照着它填 `--outcome`）；
      · **受守卫镜像**（`references/data-model.md` §2.2）：`| 执行结果 | 含义 |` 表。

    ⚠️ 锚点唯一性：本项**不复用** `status 取值`（步骤状态）与 `清理状态`/`知识报告状态` 的锚点 ——
      `re.search` 取首个匹配，同锚点会互相吃掉（撞锚 → 假 FAIL）。故手册侧锚唯一串
      `执行结果取值`，镜像侧锚表头 `| 执行结果 | 含义 |`（本文件已有七张 `| X | 含义 |` 表）。
    """
    vals: set = set()
    # ⚠️ 必须锚行首（`^…$`, re.M）：`references/data-model.md` §2.1 的索引行里也会出现
    #   「`执行结果取值：` 行」这种**引用式**写法，不锚行首会被它先吃掉（实测撞锚 → 假 FAIL）。
    m = re.search(r"^执行结果取值\s*[:：]\s*(.+)$", text, re.M)
    if m:
        vals |= {x.strip() for x in re.split(r"[/／]", m.group(1)) if x.strip()}
    m2 = re.search(r"^\|\s*执行结果\s*\|\s*含义\s*\|\s*$", text, re.M)
    if m2:
        block: list[str] = []
        for ln in text[m2.end():].splitlines():
            if ln.strip().startswith("|"):
                block.append(ln)
            elif block:
                break
        for cell in re.findall(r"^\|\s*([^|]+?)\s*\|", "\n".join(block), re.M):
            c = cell.strip().strip("`*")
            if c and not re.fullmatch(r"[-:\s]+", c):
                vals.add(c)
    return vals


PARITY_ITEMS = (    # v4.4.0+（P0-1，2026-09-21）：每项源规格**追加 `references/data-model.md`** ——
    # 把该文件作为各枚举的**受守卫镜像**（中心注册表）。多源取并集比对，故 data-model.md
    # 里多写/写错一个取值 → 并集变大 → FAIL；这是「枚举集中 + 可机检」的落地。
    # ⚠️ 多源（tuple）时 is_single=False，单个文件缺失不单独 FAIL（只由"全部缺失"分支兜底），
    #    这与 v4.2.0 为「入口判定主类」引入多源的语义一致。
    ("模型档位", ("references/routing-guide.md", "references/data-model.md"), _p_tiers, VALID_MODEL_TIERS),
    ("步骤状态", ("assets/plan-template.yaml", "references/data-model.md"), _p_status, VALID_STATUS),
    ("能力类", ("references/capability-routing.md", "references/data-model.md"), _p_caps, VALID_CAPABILITY),
    ("重规划触发", ("references/adaptive-planning.md", "references/data-model.md"), _p_triggers, VALID_TRIGGER),
    ("熔断状态", ("SKILL.md", "references/data-model.md"), _p_fuse, VALID_FUSE),
    ("反思触发", ("references/reflection-retry.md", "references/data-model.md"), _p_reflect_trigger, VALID_REFLECT_TRIGGER),
    ("终止策略", ("references/reflection-retry.md", "references/data-model.md"), _p_reflect_term, VALID_TERMINATION),
    # v4.6.0 新增「提交类型」：**三源**（含工具侧脚本常量）—— 因 `git_check.py` 要独立分发到
    #   ai-workflow-tools，刻意不 import checks_core，于是「提交类型」在代码里存在**两处常量**。
    #   三源并集比对把该漂移纳入射程：任一处多写/写错一个取值 → 并集变大 → FAIL。
    ("提交类型", ("references/git-conventions.md", "references/data-model.md", "scripts/git_check.py"),
     _p_commit_types, VALID_COMMIT_TYPES),
    # v4.7.0 新增「作业模式」：**三源**（手册 + 受守卫镜像 + 模板 json）——
    #   `judges.json` 是 Laya 侧 questions 模板，其 `mode.criteria` 的键就是该枚举的**可执行副本**；
    #   不纳入源，则"改手册忘改模板"不会报错（而模板错了会让 Laya 判出枚举外取值）。
    ("作业模式", ("references/homework-judge.md", "references/data-model.md", "scripts/judges.json"),
     _p_homework_modes, HOMEWORK_MODES),
    # v4.8.0 新增「学习类型」：**三源**（手册 + 受守卫镜像 + 模板 json）—— 与「作业模式」同型。
    #   ⚠️ 解析器锚定表头 `| 学习类型 | 含义 |`（**刻意不用** `| 类型 | 含义 |`，
    #   后者是「提交类型」的表头锚点；同处 data-model.md 会撞锚 → 假 FAIL）。
    ("学习类型", ("references/learning-judge.md", "references/data-model.md", "scripts/judges.json"),
     _p_learning_kinds, LEARNING_KINDS),
    # v4.10.0 新增「清理状态」：**两源**（模板注释行 + 受守卫镜像）—— 与「步骤状态」同型但**刻意分家**。
    #   ⚠️ 模板侧才是**可执行副本**（执行者照着填），故解析器锚 `· 状态(必填)：A / B / C / D`；
    #      镜像侧锚表头 `| 清理状态 | 含义 |`（避开 `| 类型 |` 与 `| 学习类型 |` 两处已占用锚点）。
    ("清理状态", ("assets/plan-template.yaml", "references/data-model.md"),
     _p_cleanup_states, CLEANUP_STATES),
    # v4.19.0 新增「知识报告状态」：**两源**（模板注释行 + 受守卫镜像）—— 与「清理状态」同型,
    #   但**锚点刻意分家**：模板侧锚 `知识报告状态取值：…`（不复用 `状态(必填)` —— `re.search`
    #   取首个匹配,同锚点会互相吃掉 → 假 FAIL）；镜像侧锚表头 `| 知识报告状态 | 含义 |`。
    #   ⚠️ 它是「知识报告」登记的四态，与「清理状态」「步骤状态」是**不同物理量**,
    #      不得合并、不得互推。
    ("知识报告状态", ("assets/plan-template.yaml", "references/data-model.md"),
     _p_knowrep_states, KNOWREP_STATES),
    # v4.11.0 新增「思考裁决」（thinking-judge）：**三源**（手册 + 受守卫镜像 + 模板 json）——
    #   与「学习类型」同型。⚠️ 手册侧锚点取**整条表头** `| 裁决 | 含义 | 后续动作 |`（该文件 §1.2
    #   维度表首格同为加粗中文词，只锚前两格会撞锚 → 假 FAIL）。
    ("思考裁决", ("references/thinking-panel.md", "references/data-model.md", "scripts/judges.json"),
     _p_thinking_verdicts, THINKING_VERDICTS),
    # v4.11.0 新增「思考否决轴」（A1–A6 价值观否决轴）：**三源**同上。
    #   ⚠️ json 侧必须按 `A\d` 过滤 —— `veto_axis.criteria` 合法含 `无`，而 `无` 不在 THINKING_VETO_AXES。
    ("思考否决轴", ("references/thinking-panel.md", "references/data-model.md", "scripts/judges.json"),
     _p_thinking_axes, THINKING_VETO_AXES),
    # v4.15.0 新增「文风判定」（style-judge）：**三源**（手册 + 受守卫镜像 + 模板 json）——
    #   与「思考裁决」同型。⚠️ 手册侧锚点取**两格** `| 判定 | 含义 |`（`humanize-judge.md` §5 另有
    #   `| 判定 | route_hint |`，只锚首格会撞锚 → 假 FAIL）；镜像侧锚 `| 文风判定 | 含义 |`（唯一）。
    #   ⚠️ 与「文风判据同源」（rubric ↔ 实现，另由 _check_humanize_parity 判）是**两道不同守卫**：
    #      本项锁「四态取值」跨手册/镜像/json 同源，那道锁「判据集 machine 档 id ↔ 实现集合」。
    ("文风判定", ("references/humanize-judge.md", "references/data-model.md", "scripts/judges.json"),
     _p_humanize_verdicts, HUMANIZE_VERDICTS),
    # v4.47.0 新增「执行结果」：**两源**（手册行 + 受守卫镜像）—— 与「清理状态」同型。
    #   ⚠️ 它答的是"这一次执行的结果"，与「步骤状态」答的"计划里的步骤停在哪儿"是**不同物理量**
    #      （`blocked` 不是 `受阻` 的同义改写）—— 不得合并、不得互推。
    #   ⚠️ 手册侧锚唯一串 `执行结果取值`（不复用 `status 取值`）；镜像侧锚 `| 执行结果 | 含义 |`。
    #   ⚠️ **并集模型的已知边界**（本项与其余 15 项同）：只抓「多写/写错」，抓不到「某一源漏写一个取值」
    #      —— 另一源补齐后并集不变。实测：删掉 ops.md 的 `skip` 仍 91/91 全绿，改成 `skip / done`
    #      则 90/91 红。所以「漏写」只能靠人审，别把它当成这道守卫能管的事。
    ("执行结果", ("references/ops.md", "references/data-model.md"),
     _p_trace_outcomes, VALID_TRACE_OUTCOMES),
    # ⚠️「入口判定主类」**不在本表内**（v4.2.0 第五轮换口径后由 `_check_category_decl` 单独判）：
    # 本表的模型是「若干源 → 一个解析器 → 一个集合」，多源时取并集比对；而主类那项需要
    # **跨文件的唯一性判定（源规格面内）**（声明块须恰一处），并集模型表达不了它 ——
    # 两个文件各写一份相同集合时并集仍然相等，于是「重复声明」这一错法会漏判。
)
