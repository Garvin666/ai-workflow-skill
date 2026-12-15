# -*- coding: utf-8 -*-
"""[自研工具] aiwf.validation.skill_rules —— 技能自检判据：入口判定主类声明块/平台门控/运行时闸门（v5.0.0 自 checks_judges 迁入）。

判据返回 `list[Diagnostic]`（不写全局），缺省分档经调用侧注入的 `route(item, note, meta, steps)`；
`checks_judges` 保留同名 `_check_*` 委托包装（`_forward` 按原顺序转发回 core）。
本模块不 import 任何 `checks_*`（依赖方向：contracts/domain ← validation ← application/入口）。
仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/validation/skill_rules.py
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

from aiwf.contracts.diagnostics import Diagnostic, DiagnosticCollector
from aiwf.contracts.specs import (
    CATEGORY_SOURCES,
    PLAT_ALLOW_TOKEN,
    VALID_CATEGORY,
    _DECL_BEGIN,
    _DECL_END,
)
from aiwf.domain.plan_helpers import (
    _DeclError,
    _PlatVisitor,
    _frontmatter,
    _norm_cell,
)
from aiwf.domain.category_decl import (
    _p_category_decl,
    _resolve_sources,
    _scan_category_tables,
)


def check_category_decl(skill_dir: Path):
    """入口判定主类：① 声明块（确定性 → FAIL）② 疑似列扫描（启发式 → WARN）。

    阴性对照（验收用，**判据换了必须重做夹具** —— 旧的"表头/绕过"夹具对本案无效）：
      (a) 块内 `code` → `codex`，或 `**chat**` → `**Chat**`（大小写）→ 必须 FAIL；
      (b) 块内**新增一行** `| **image** | … |` → 必须 FAIL 且文案含 `image`；
      (c) 删掉 `end` 标记（或让标记出现两次）→ 必须 FAIL（"读不到块"不得静默降级为绿）；
      (d) **块外**（如 `SKILL.md`）新插一张含 `image` 的主类表 → 确定性项**必须仍绿**、
          启发式项**必须出 WARN** —— 这是"两半各司其职"的证明，**别再宣称块外能 FAIL**；
      (e) 块内无取值 / 第 2 行不是分隔行 → 必须 FAIL（块形是本判据的机器接口）；
      (f) 块内**首格连写/多值**（`| **chat** / **image** |`）→ 必须 FAIL（"块形不合法"）；
      (g) 块内**首格为空**（`|  | **image** |`）→ 必须 FAIL（空首格不是裸词）。
          这是**本轮补的**：此前该写法只被 `_norm_cell` 读到 `chat`、第二个取值静默丢失
          （独立复核 c13 实测）。**阴性对照**：撤掉 `_p_category_decl` 的裸词约束，(f) 必须
          转绿 —— 否则说明该夹具空转。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    label = "口径守卫：入口判定主类"
    item_scan = "口径守卫：入口判定主类扫描（启发式·WARN）"
    want = set(VALID_CATEGORY)
    texts: list[tuple[str, str]] = []
    for p in _resolve_sources(skill_dir, CATEGORY_SOURCES):
        try:
            if p.exists():
                texts.append((p.name, p.read_text(encoding="utf-8")))
        except OSError:
            pass
    if not texts:
        fail(label, "源集合一个文件都读不到（守卫读不到规则 = 没有规则）")
        return _diag.ordered()
    per = []
    for name, t in texts:
        ls = [l.strip() for l in t.splitlines()]
        per.append((name, ls.count(_DECL_BEGIN), ls.count(_DECL_END)))
    nb = sum(x[1] for x in per)
    ne = sum(x[2] for x in per)
    if nb != 1 or ne != 1:
        where = "、".join(f"{n}(begin {b}/end {e})" for n, b, e in per if b or e) or "无"
        fail(label, f"声明块标记须在**源规格面内各恰 1 处**（源规格＝`CATEGORY_SOURCES`，不递归）：实测 begin={nb}、end={ne}｜出现处：{where}"
                    "｜（第二处声明应改成「引用」：用反引号把标记包起来，不要让它单独成行）")
    else:
        holder = next(n for n, b, _e in per if b)
        src = next(t for n, t in texts if n == holder)
        try:
            got = _p_category_decl(src)
        except _DeclError as exc:
            fail(label, f"声明块解析失败：{exc}｜块形是本判据的机器接口，改块形须同步改判据")
        else:
            if got != want:
                fail(label, f"声明块（{holder}）取值得 {sorted(got)} ≠ 代码常量 {sorted(want)}"
                            "（同一物理量两处不同源 —— 要么统一，要么显式声明二者关系）")
            else:
                ok(label, f"声明块（{holder}，源规格面内须恰 1 处）↔ 代码常量 "
                          f"{'/'.join(sorted(want))}（{len(want)} 项一致）")
    hits: list[str] = []
    for name, t in texts:
        hits += _scan_category_tables(t, want, name)
    if hits:
        warn(item_scan, f"疑似未登记的取值 {len(hits)} 处 —— **只提示不阻断**，请人审："
                        + "；".join(hits[:8]) + ("…" if len(hits) > 8 else ""))
    else:
        ok(item_scan, f"源集合 {len(texts)} 个文件未见「主类疑似列」含未登记取值"
                      "（启发式按列裸词占比判定，会漏会误，**不作门禁**）")
    return _diag.ordered()


def check_platform(skill_dir: Path):
    """B：脚本用了单平台能力 vs frontmatter 是否声明 `platforms:`。"""
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    skill_md = skill_dir / "SKILL.md"
    head = _frontmatter(skill_md.read_text(encoding="utf-8")) if skill_md.exists() else ""
    declared = bool(re.search(r"^\s*platforms\s*[:\-]", head, re.M))

    hits: list[tuple[str, str, str, str, int]] = []  # (文件, 类别, 名称, 平台, 行号)
    allowed: list[str] = []
    # v4.52.0 / P1-3：递归口径 —— scripts/**/*.py（含 `scripts/aiwf/**` 嵌套包模块；
    #   跳过 `__pycache__` 与 `fixtures/`「仅测试夹具」档）
    plat_files = sorted(p for p in (skill_dir / "scripts").rglob("*.py")
                        if "__pycache__" not in p.parts and "fixtures" not in p.relative_to(skill_dir / "scripts").parts)
    for py in plat_files:
        try:
            src = py.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(src, filename=str(py))
        except (SyntaxError, ValueError, OSError):
            continue  # 语法不合法由「py_compile」判据负责，这里不重复报错
        lines = src.splitlines()
        v = _PlatVisitor()
        v.visit(tree)
        for cat, name, plat, ln in v.hits:
            if 0 < ln <= len(lines) and PLAT_ALLOW_TOKEN in lines[ln - 1]:
                allowed.append(f"{py.name}:{name}@{ln}")
                continue
            hits.append((py.name, cat, name, plat, ln))

    if allowed:
        # 豁免不是逃生门 —— 它必须被**看见**（列出文件名与行号），否则就成了"悄悄地放行"。
        ok("平台门控：行内豁免", f"{len(allowed)} 处（{'; '.join(allowed[:5])}"
                                f"{'…' if len(allowed) > 5 else ''}）—— 合法用途仅限判据自身规则表与文档示范")

    if not hits:
        ok("平台门控 vs 真实 import", f"scripts/**/*.py 无单平台 API 依赖（AST 口径，扫 {len(plat_files)} 个模块）")
        return _diag.ordered()
    detail = "；".join(f"{f}:{nm}@{ln}[{pl}]" for f, _c, nm, pl, ln in hits[:6])
    if len(hits) > 6:
        detail += f"…（共 {len(hits)} 处）"
    pol = "/".join(sorted({pl for _, _, _, pl, _ in hits}))
    if declared:
        ok("平台门控 vs 真实 import",
           f"frontmatter 已声明 platforms；命中 {len(hits)} 处 {pol} 依赖 —— {detail}。"
           f"⚠️ **声明与实际是否一致本判据不代您核对**（它能发现『未声明』，无法发现『声明得不对』）。")
    else:
        fail("平台门控 vs 真实 import",
             f"用了 {pol} 专属能力却未在 frontmatter 声明 `platforms:` —— {detail}。"
             f"补声明，或改用跨平台实现（如 `tempfile`/`pathlib` 替代硬编码路径）。")
    return _diag.ordered()


def check_gate(skill_dir: Path):
    """C-1 常驻判据：运行时闸门 `gate.py` 的可用性 + 同源性 + fail-closed 行为。

    三级判据，缺一不可 ——
      ① **存在性/语法**：文件在且能 AST 解析（不靠 py_compile 代劳，独立判定）；
      ② **同源性**：`INFRA_EXCEPTIONS` 必须**从 checks.py 加载**（技能库卫生第 4 条：
         同一物理量单一事实源）。**自建副本 → FAIL** —— 那正是「复制粘贴」的复发形态；
      ③ **行为**：跑 `--selftest`，要求退出码 0（含决策层 × 意图对照）。
    ⚠️ 本判据**不复制** `INFRA_EXCEPTIONS` 的取值，只断言「它是被加载来的」——
    否则判据自己就成了第三个副本。
    """
    _diag = DiagnosticCollector()
    ok, fail, skip, warn = _diag.ok, _diag.fail, _diag.skip, _diag.warn
    NAME = "运行时闸门（gate.py 可用性与同源）"
    gate = skill_dir / "scripts" / "gate.py"
    if not gate.exists():
        fail(NAME, "scripts/gate.py 缺失 —— 红线③在**运行时**无收口："
                   "阶段 3 的删改既有文件动作失去前置拦截（事后对账拦不住已发生的事）")
        return _diag.ordered()
    try:
        src = gate.read_text(encoding="utf-8", errors="ignore")
        ast.parse(src, filename=str(gate))
    except SyntaxError as e:
        fail(NAME, f"gate.py 语法错误（L{e.lineno}）：{e.msg}")
        return _diag.ordered()
    except (ValueError, OSError) as e:
        fail(NAME, f"gate.py 不可读：{type(e).__name__}: {e}")
        return _diag.ordered()
    # ② 同源性：不得自建 INFRA_EXCEPTIONS 副本；必须从无外部依赖的范围常量模块
    #    `aiwf/domain/scope.py` 加载（v4.53.0 / P2-2：不再动态加载整个 checks.py CLI）
    self_def = bool(re.search(r"^INFRA_EXCEPTIONS\s*[:=]", src, re.M))
    loads_it = (bool(re.search(r"spec_from_file_location|importlib", src))
                and "INFRA_EXCEPTIONS" in src
                and bool(re.search(r"aiwf/domain/scope\.py", src)))
    if self_def:
        fail(NAME, "gate.py **自行定义**了 INFRA_EXCEPTIONS —— 违反技能库卫生第 4 条"
                   "（同一物理量必须单一事实源）。改为从 checks.py 加载，不要复制取值。")
        return _diag.ordered()
    if not loads_it:
        fail(NAME, "gate.py 未见从 `aiwf/domain/scope.py` 加载 INFRA_EXCEPTIONS 的代码 —— 同源性无法证明"
                   "（口径来源不可验证即随时可能漂移；也不得再动态加载整个 checks.py CLI）")
        return _diag.ordered()
    # ③ 行为：阴性对照。第一版假绿正出在「只测范围不测决策」，故这里要求整组退出码 0。
    try:
        r = subprocess.run([sys.executable, str(gate), "--selftest"],
                           capture_output=True, text=True, errors="replace", timeout=120)
    except subprocess.TimeoutExpired:
        fail(NAME, "--selftest 超时（120s）—— 闸门自身可能死锁")
        return _diag.ordered()
    except OSError as e:
        fail(NAME, f"--selftest 无法启动：{type(e).__name__}: {e}")
        return _diag.ordered()
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0:
        bad = [l.strip() for l in out.splitlines() if "[XX " in l]
        extra = f"：{'；'.join(bad[:3])}" if bad else ""
        fail(NAME, f"--selftest 退出码 {r.returncode}（{len(bad)} 项不符预期）{extra}")
        return _diag.ordered()
    n_ok = out.count("[OK ]")
    ok(NAME, f"gate.py 就位；INFRA_EXCEPTIONS 由 `aiwf/domain/scope.py` 同源加载（未自建副本）；"
             f"--selftest 退出码 0（{n_ok} 项对照全绿）")
    return _diag.ordered()
