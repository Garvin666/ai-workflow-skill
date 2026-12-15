# -*- coding: utf-8 -*-
"""[自研工具] aiwf.domain.category_decl —— 入口判定主类声明块的解析与疑似表扫描（v5.0.0 自 checks_parity 下沉）。

从 `checks_parity.py` 迁入 4 个纯函数（`_resolve_sources` / `_p_category_decl` /
`_scan_one_table` / `_scan_category_tables`）；`checks_parity` 保留兼容导入，
`aiwf/validation/skill_rules.check_category_decl` 是唯一判据编排者。

仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/domain/category_decl.py
"""
from __future__ import annotations

import re
from pathlib import Path

from aiwf.contracts.specs import _BARE_CELL, _DECL_BEGIN, _DECL_END, _SEP_CELL
from aiwf.domain.plan_helpers import _DeclError, _norm_cell, _norm_cell_full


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
