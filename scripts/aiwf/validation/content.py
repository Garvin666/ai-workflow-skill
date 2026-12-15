# -*- coding: utf-8 -*-
"""内容判据编排：审美（检查项 22）与文风（检查项 26）门禁 —— 返回诊断列表。

v4.54.0 / 架构评估 P1-3 收尾：从 `checks_judges.py` 迁入（原 `_check_aesthetic` / `_check_humanize`
及其 `_aesthetic_css_deliverables` 辅助）。**规则、分支顺序、文案与阈值不变**，只把全局
`ok/fail/skip/warn` 调用改为写入 `DiagnosticCollector`，由入口按登记顺序统一转发/打印。

依赖口径（迁移期与 `validation/checkpoint.py` 同源）：
  · 字段常量与路径解析辅助取自 `checks_core`（不反向 import 判据层）；
  · 外部校验器子进程调用走 `aiwf.adapters.tools`（`aesthetic_invoke` / `humanize_invoke`）；
  · 文风判据的**整段缺省分档**（L2 FAIL / L1 汇入 SKIP / 存量与字段豁免）由调用方注入
    `route_absent(item, note, meta)`（`checks_judges` 装配 `aiwf.validation.absent` + 运行上下文）。
"""
from __future__ import annotations

from pathlib import Path

from aiwf.adapters.tools import aesthetic_invoke, humanize_invoke
from aiwf.contracts.diagnostics import Diagnostic, DiagnosticCollector
from aiwf.contracts.specs import (
    AESTHETIC_DESIGN_EXT,
    AESTHETIC_EXEMPT_PLACEHOLDER,
    AESTHETIC_GEOM_EXT,
    AESTHETIC_GEOM_KEY,
    AESTHETIC_KEY,
    AESTHETIC_PRODUCTS,
    AESTHETIC_PROBE,
    AESTHETIC_REQUIRED,
    AESTHETIC_RUBRIC_DEFAULT,
    AESTHETIC_SCALE_IDS,
    AESTHETIC_SCALE_KEY,
    AESTHETIC_TOOL,
    HUMANIZE_DIMS,
    HUMANIZE_EXEMPT_PLACEHOLDER,
    HUMANIZE_KEY,
    HUMANIZE_REQUIRED,
    HUMANIZE_RUBRIC_DEFAULT,
    HUMANIZE_TEXT_EXT,
    HUMANIZE_TOOL,
    HUMANIZE_VERDICTS,
)
from aiwf.domain.artifacts import (
    candidate_paths as _candidate_paths,
    is_file_like as _is_file_like,
    step_tokens as _step_tokens,
)

#: 相对技能安装包的固定位置（原 checks_judges 里用 `Path(__file__).resolve().parent` 推导；
#: 迁入 `scripts/aiwf/validation/` 后按 `__file__` 回溯到 scripts/ 与技能根）。
SCRIPTS_DIR = Path(__file__).resolve().parents[2]
SKILL_ROOT = SCRIPTS_DIR.parent



def aesthetic_css_deliverables(steps: list, base: Path) -> list[Path]:
    """设计类产物的**机器可判信号** = 本 plan 交付物里的 `.css`（v4.9.0 检查项 22）。

    范围口径与 `_selftool_scan_candidates` 一致并**同样显式声明**：不递归、不扫 `tasks/*/tmp/`
    （中间产物不入库、不外发，纳入只会让门禁被探针夹具误触）；**不要求文件已存在** ——
    「声明了 .css 却还没生成」由检查项 4（Anti-drop）负责，本判据只回答
    「这个任务是不是设计类任务」。后缀匹配走 `AESTHETIC_DESIGN_EXT`，不看 category。
    """
    seen: set[str] = set()
    out: list[Path] = []
    for s in steps:
        if not isinstance(s, dict):
            continue
        for tok in _step_tokens(s):
            if not _is_file_like(tok):
                continue
            for cand in _candidate_paths(tok, base):
                rel = str(cand).replace("\\", "/").lower()
                if "/tmp/" in rel or rel in seen:
                    continue
                if cand.suffix.lower() not in AESTHETIC_DESIGN_EXT:
                    continue
                seen.add(rel)
                out.append(cand)
    return out


def check_aesthetic(meta: dict, steps: list | None = None, base: Path | None = None) -> list[Diagnostic]:
    """审美判据门禁（v4.9.0 / 检查项 22）：**设计类产物的验收，不是识别**。

    与四块快判的**分界**（一句话）：快判让模型自报置信度、机器只能校结构；
    本项**没有任何模型自填量** —— 判据是「登记了哪些产物 → 我把校验器跑一遍 → 跑出几个 FAIL」。
    故本条可以实现技能一直想要的那件事：**登记里的数字一概不采信**。

    ⚠️ 三条刻意的不对称，都在注释里说明理由而不是默默实现：
      · **缺省只 WARN**：技能既有口径 —— 新判据首版不上 FAIL（避免造出随机 FAIL 源），
        且向后兼容旧 plan（拿新规则追认历史计划 = 为新判据篡改证据）。
        但 WARN **只在真有 `.css` 交付物时**才出：非设计类任务判 SKIP，而不是把它也喊一遍。
      · **`豁免` 必须写理由**：口径不适用（例如判据的计量单位是「画面内」而产物是调色板）
        确实需要一个出口，但出口一旦无声就会变成橡皮图章 —— 故逐条打印、理由必填、
        并且「豁免了却本次没 FAIL」会 WARN（豁免项被长期闲置 = 该收回了）。
      · **渲染层单独报暴露率**（v1.2.1 / P3）：R1-R3 要渲染色才跑得起来。0 个产物带渲染色时
        不能只说「FAIL 已清零」—— 那会把「渲染层没测」读成「渲染层没问题」。故另出一条
        渲染层注记，明说 SKIP = **未检测**。（"an enabled setting does not show that the
        intervention was used" —— 开关存在 ≠ 干预生效。）
    """
    c = DiagnosticCollector()
    blk = meta.get(AESTHETIC_KEY)
    css_deliv = aesthetic_css_deliverables(steps or [], base) if (steps and base) else []

    if blk is None:
        if css_deliv:
            c.warn("审美判据", f"交付物里有 {len(css_deliv)} 个 `.css`（设计类产物信号），"
                             f"但 `meta.{AESTHETIC_KEY}` 未登记 → **本次没跑过审美判据**"
                             f"（这不是「没问题」，是「未检测」）。登记后本项升级为 FAIL 级门禁；"
                             f"缺省只 WARN（不追认历史计划）。示例：\n"
                             f"    {AESTHETIC_KEY}:\n      产物类型: ppt\n      产物: [\n"
                             f"        - <交付物路径>.css\n      ]")
        else:
            c.skip("审美判据", "未登记，且交付物无 `.css` —— 非设计类任务（是「未涉及」，不是「已通过」）")
        return c.ordered()

    if not isinstance(blk, dict):
        c.fail("审美判据", f"应为映射（含 {'/'.join(AESTHETIC_REQUIRED)}）")
        return c.ordered()

    bad: list[str] = []
    for k in AESTHETIC_REQUIRED:
        if not blk.get(k):
            bad.append(f"缺 `{k}`")
    if bad:
        c.fail("审美判据", "；".join(bad))
        return c.ordered()

    product = str(blk.get("产物类型", "") or "").strip()
    if product not in AESTHETIC_PRODUCTS:
        c.fail("审美判据", f"`产物类型`『{product}』非法：须在 {'/'.join(AESTHETIC_PRODUCTS)} 内"
                         f"（与校验器 `--product` 同源；用于消费判据集的 `applies_to`）")
        return c.ordered()

    raw_targets = blk.get("产物")
    if not isinstance(raw_targets, list) or not raw_targets:
        c.fail("审美判据", "`产物` 须为非空列表（每项为一个 `.css` 产物路径）")
        return c.ordered()

    skill_root = SKILL_ROOT
    tool = SCRIPTS_DIR / AESTHETIC_TOOL
    if not tool.is_file():
        c.fail("审美判据", f"校验器缺失：{tool} —— fail-closed（工具不在即判 FAIL，不降级为跳过）")
        return c.ordered()

    rubric_txt = str(blk.get("判据集", "") or "").strip() or AESTHETIC_RUBRIC_DEFAULT
    rp_cands = _candidate_paths(rubric_txt, base) if base else [Path(rubric_txt)]
    rubric = next((c for c in rp_cands if c.is_file()), None)
    if rubric is None:
        # 只在「用的是缺省值」时才回落到技能自带副本；自定义路径解析不到就是不存在，
        # 必须走 FAIL。⚠️ 此处曾写成 `rubric = skill_root / ...` 后直接 `rubric.is_file()`
        # —— 自定义路径分支下 `rubric` 仍是 None，会抛 AttributeError 把整个 checks.py 打崩
        # （既不是 FAIL 也不是 SKIP，且前面的检查项输出一起丢）。fail-closed 的反面教材，
        # 由 c6 夹具实测暴露并修掉（v4.9.0）。
        if rubric_txt == AESTHETIC_RUBRIC_DEFAULT:
            fallback = skill_root / AESTHETIC_RUBRIC_DEFAULT
            rubric = fallback if fallback.is_file() else None
    if rubric is None:
        c.fail("审美判据", f"判据集不存在：{rubric_txt}（相对路径以 --base 为基准解析；"
                         f"省略该键时取技能自带 `{AESTHETIC_RUBRIC_DEFAULT}`）")
        return c.ordered()

    # v1.5.0：**声明刻度源** —— G12/G13 的声明侧令牌 CSS。
    #   支持**两级登记**：`产物` 项里写 `声明刻度源: [...]`（该项专用），或在本块级写一份
    #   （块内所有产物共用）；**项级优先**。解析失败**不得**静默退回「未检测」——
    #   声明了就必须到位，否则 R 组的同类坑（`渲染色` 解析不到即 FAIL）会原样复现。
    def _resolve_scale(raw, where: str) -> tuple:
        out, bad = [], []
        for _j, _st in enumerate(raw or [], 1):
            _stxt = str(_st or "").strip()
            if not _stxt:
                bad.append(f"{where}第{_j}项为空")
                continue
            _cands = _candidate_paths(_stxt, base) if base else [Path(_stxt)]
            _sh = next((c for c in _cands if c.is_file()), None)
            if _sh is None:
                bad.append(f"{where}『{_stxt}』不存在（声明了就必须解析到位："
                           f"解析不到即 FAIL，不静默退回「未检测」）")
                continue
            out.append(_sh)
        return out, bad

    targets: list = []
    miss_t = []
    raw_scale = blk.get(AESTHETIC_SCALE_KEY)
    base_scale: list = []
    if raw_scale is not None:
        if not isinstance(raw_scale, list):
            c.fail("审美判据", f"`{AESTHETIC_SCALE_KEY}` 须为列表（每项为一个声明源 `.css` 路径）")
            return c.ordered()
        base_scale, _bad_bs = _resolve_scale(raw_scale, f"`{AESTHETIC_SCALE_KEY}` ")
        miss_t.extend(_bad_bs)
    for i, it in enumerate(raw_targets, 1):
        if isinstance(it, dict):
            txt = str(it.get("路径", "") or "").strip()
            gtxt = str(it.get(AESTHETIC_GEOM_KEY, "") or "").strip()
        else:
            txt, gtxt = str(it or "").strip(), ""
        if not txt:
            miss_t.append(f"第{i}项为空")
            continue
        cands = _candidate_paths(txt, base) if base else [Path(txt)]
        hit = next((c for c in cands if c.is_file()), None)
        if hit is None:
            miss_t.append(f"第{i}项『{txt}』不存在")
            continue
        if hit.suffix.lower() not in AESTHETIC_DESIGN_EXT:
            miss_t.append(f"第{i}项『{txt}』后缀非 {'/'.join(AESTHETIC_DESIGN_EXT)}"
                          f"（校验器以 CSS 为输入）")
            continue
        geom = None
        if gtxt:
            # 声明了渲染色就必须能解析到：解析不到**不得**静默退回「未检测」，
            # 否则 R 组会从「我登记了」悄悄变成「没测」，而调用方看不出差别。
            gc = _candidate_paths(gtxt, base) if base else [Path(gtxt)]
            gh = next((c for c in gc if c.is_file()), None)
            if gh is None:
                miss_t.append(f"第{i}项声明的 `{AESTHETIC_GEOM_KEY}`『{gtxt}』不存在"
                              f"（用 `{AESTHETIC_PROBE}` 取数后登记其输出路径）")
                continue
            if gh.suffix.lower() not in AESTHETIC_GEOM_EXT:
                miss_t.append(f"第{i}项 `{AESTHETIC_GEOM_KEY}`『{gtxt}』后缀非 "
                              f"{'/'.join(AESTHETIC_GEOM_EXT)}（校验器以 JSON 消费渲染色）")
                continue
            geom = gh
        # v1.5.0：项级 `声明刻度源` 覆盖块级；未写则继承块级（可为空 = 该产物不跑刻度层）
        s_scale = base_scale
        _raw_i = it.get(AESTHETIC_SCALE_KEY) if isinstance(it, dict) else None
        if _raw_i is not None:
            if not isinstance(_raw_i, list):
                miss_t.append(f"第{i}项 `{AESTHETIC_SCALE_KEY}` 须为列表")
                continue
            s_scale, _bad_i = _resolve_scale(_raw_i, f"第{i}项 `{AESTHETIC_SCALE_KEY}` ")
            miss_t.extend(_bad_i)
        targets.append((hit, geom, s_scale))
    if miss_t:
        c.fail("审美判据", "；".join(miss_t) + "（相对路径以 `--base` 为基准；工作区根之外须写绝对路径）")
        return c.ordered()

    # 豁免：{id, 理由} —— 出口唯一，且必须留痕
    exempt: dict[str, str] = {}
    raw_ex = blk.get("豁免") or []
    if not isinstance(raw_ex, list):
        c.fail("审美判据", "`豁免` 须为列表（每项 `{id, 理由}`）")
        return c.ordered()
    for i, it in enumerate(raw_ex, 1):
        if not isinstance(it, dict):
            c.fail("审美判据", f"豁免第{i}项非映射（应为 `{{id, 理由}}`）")
            return c.ordered()
        eid = str(it.get("id", "") or "").strip()
        why = str(it.get("理由", "") or "").strip()
        if not eid:
            c.fail("审美判据", f"豁免第{i}项缺 `id`")
            return c.ordered()
        if not why or why.lower() in AESTHETIC_EXEMPT_PLACEHOLDER:
            c.fail("审美判据", f"豁免 `{eid}` 的理由为空或为占位符（『{why}』）—— "
                             f"覆盖必须留痕：写清「为什么不适用」，否则不得豁免")
            return c.ordered()
        exempt[eid] = why

    all_fails: dict[str, list[str]] = {}
    tool_err: list[str] = []
    r_stat = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    s_stat = {"PASS": 0, "FAIL": 0, "SKIP": 0}   # v1.5.0：G12/G13 的**实测**状态
    for t, geom, s_scale in targets:
        rc, payload, raw = aesthetic_invoke(tool, rubric, t, product, geom, s_scale)
        if payload is None:
            tool_err.append(f"{t.name} → 校验器未产出可解析 JSON（exit={rc}）：{raw.strip()[:120]}")
            continue
        # v1.5.0 修一处真缺陷（由门禁夹具 c4 暴露）：**`override_problems` 原先被丢掉**。
        #   校验器对「刻度源与被检文件同源 / 覆盖键非法」等情形会把问题写进
        #   `override_problems` 并**以非零码退出**，但这里只看 results 里有没有 FAIL
        #   ⇒ 那些问题被静默吞掉，门禁报「FAIL 已清零」。这正是 fail-closed 的反面：
        #   **进程已经说「有问题」，调用方却读成绿色**。改为与 FAIL 同级的阻断项。
        _ovp = payload.get("override_problems") or []
        if _ovp:
            tool_err.append(f"{t.name} → 覆盖/刻度源问题："
                            + "；".join(str(x) for x in _ovp[:2]))
            continue
        if rc not in (0, None) and not any(r.get("status") == "FAIL"
                                           for r in payload.get("results") or []):
            # 退出码非零却既无 FAIL 也无 problems：说明校验器自己认为有问题而无处可读，
            # 按 fail-closed 处理，不得当作通过。
            tool_err.append(f"{t.name} → 校验器 exit={rc}，但输出既无 FAIL 也无 problems"
                            f"（fail-closed：不当作通过）")
            continue
        for r in payload.get("results") or []:
            if str(r.get("id", "")).startswith("R") and r.get("status") in r_stat:
                r_stat[r["status"]] += 1
            if str(r.get("id", "")) in AESTHETIC_SCALE_IDS and r.get("status") in s_stat:
                s_stat[r["status"]] += 1
            if r.get("status") == "FAIL":
                all_fails.setdefault(str(r.get("id")), []).append(f"{t.name}: {r.get('detail', '')}")

    if tool_err:
        c.fail("审美判据", "；".join(tool_err))
        return c.ordered()

    blocked = {k: v for k, v in all_fails.items() if k not in exempt}
    stale = [k for k in exempt if k not in all_fails]

    if blocked:
        items = "；".join(f"{k}（{len(v)} 个产物）" for k, v in sorted(blocked.items()))
        detail = "；".join(v[0] for _, v in sorted(blocked.items()))
        c.fail("审美判据", f"实跑 FAIL={sum(len(v) for v in blocked.values())} 处，未清零不得交付：{items}。"
                         f"样例：{detail[:200]}")
    else:
        note = (f"实跑 {len(targets)} 个产物 / 判据集 {rubric.name} / 产物类型 {product}；FAIL 已清零"
                + (f"；豁免 {len(exempt)} 条已放行" if exempt else ""))
        c.ok("审美判据", note)

    # 渲染层暴露率（v1.2.1 / P3）——「没测」必须与「通过」可区分，不许并进同一个绿。
    # v1.2.2：**再进一步** —— 「登记了渲染色」也不等于「R 组真跑起来了」。
    #   实测暴露的形态：geom 文件存在但作用域选择器没命中 / nodes 为空 ⇒ R1-R3 全 SKIP，
    #   若只看「带没带 geom」，注记会写「已实跑」——那是**开关存在冒充干预生效**。
    #   故改为按**校验器实际产出的 R 组状态**计数，并单独报 PAL。
    n_geom = sum(1 for _, g, _ in targets if g is not None)
    r_ran = r_stat["PASS"] + r_stat["FAIL"]
    if n_geom == 0:
        c.warn("审美判据渲染层", f"0/{len(targets)} 个产物登记 `{AESTHETIC_GEOM_KEY}` —— "
                                f"R1-R3（近乎对齐 / 兄弟尺寸 / 垂直韵律）本次判 SKIP，**渲染层未检测**，"
                                f"不是通过。要覆盖该层：按 references/aesthetic-rubric.yaml 渲染层段用 "
                                f"`scripts/{AESTHETIC_PROBE}` 取数，再在 `产物` 项里写 "
                                f"`{AESTHETIC_GEOM_KEY}: <geom.json 路径>`。")
    elif n_geom < len(targets):
        c.warn("审美判据渲染层", f"{n_geom}/{len(targets)} 个产物带渲染色 —— 其余产物的 R1-R3 仍是 SKIP"
                                f"（**未检测**，不是通过）。")
    elif r_ran == 0:
        c.warn("审美判据渲染层", f"{n_geom}/{len(targets)} 个产物**登记了**渲染色，但 R 组实跑后"
                                f"**全部 SKIP**（PASS 0 / FAIL 0 / SKIP {r_stat['SKIP']}）—— "
                                f"渲染色里没有可判的输入（作用域选择器未命中 / nodes 为空 / "
                                f"韵律网格未声明等）。**仍未检测，不是通过。**")
    else:
        c.ok("审美判据渲染层", f"{n_geom}/{len(targets)} 个产物带渲染色 → R 组实跑"
                             f"（PASS {r_stat['PASS']} / FAIL {r_stat['FAIL']} / SKIP {r_stat['SKIP']}）")

    # v1.5.0：**刻度层暴露率**（与渲染层注记同构）。G12/G13 要「声明刻度源」才跑得起来；
    #   0 个产物登记时不能只说「FAIL 已清零」——那会把「刻度层没测」读成「刻度层没问题」。
    #   且**登记了 ≠ 真跑起来了**（产物无时长 ⇒ G13 仍 SKIP），故按**实跑状态**计数，
    #   不用「带没带开关」冒充干预生效（与 v1.2.2 渲染层那条同源）。
    n_scale = sum(1 for _, _, s in targets if s)
    s_ran = s_stat["PASS"] + s_stat["FAIL"]
    if n_scale == 0:
        c.warn("审美判据刻度层", f"0/{len(targets)} 个产物登记 `{AESTHETIC_SCALE_KEY}` —— "
                                f"G12/G13（字号/时长刻度一致性）本次判 SKIP，**刻度层未检测**，"
                                f"不是通过。要覆盖该层：在 `{AESTHETIC_KEY}` 块（或单个产物项）里写"
                                f"『{AESTHETIC_SCALE_KEY}』，列出该产物依赖的**声明侧**令牌 CSS"
                                f"（ui kit 类产物通常为 `src/styles/tokens.css` + 所用主题的令牌 CSS；"
                                f"相对路径以 `--base` 为基准；**不得填被检的那份 CSS**）。")
    elif s_ran == 0:
        c.warn("审美判据刻度层", f"{n_scale}/{len(targets)} 个产物**登记了** `{AESTHETIC_SCALE_KEY}`，"
                                f"但 G12/G13 实跑后**全部 SKIP**（PASS 0 / FAIL 0 / SKIP {s_stat['SKIP']}）"
                                f"—— 仍**未检测，不是通过**（常见因：声明源里没有对应维度的令牌，"
                                f"或产物本身不含该维度，如版式层无时长）。")
    else:
        c.ok("审美判据刻度层", f"{n_scale}/{len(targets)} 个产物带声明刻度源 → G12/G13 实跑"
                             f"（PASS {s_stat['PASS']} / FAIL {s_stat['FAIL']} / SKIP {s_stat['SKIP']}）")

    if exempt:
        trace = "；".join(f"{k}=『{v}』" for k, v in exempt.items())
        if stale:
            c.warn("审美判据豁免", f"本次实跑并未 FAIL、却被豁免的判据：{'、'.join(stale)} —— "
                                 f"豁免项长期闲置应收回（否则它会从「有理由的例外」退化成橡皮图章）。"
                                 f"现存豁免：{trace}")
        else:
            c.ok("审美判据豁免", f"{len(exempt)} 条（留痕：{trace}）")
    return c.ordered()


def check_humanize(meta: dict, steps: list | None = None, base: Path | None = None, *,
                   route_absent=None) -> list[Diagnostic]:
    """文风判据门禁（v4.15.0 / 检查项 26）：**面向人阅读的散文正文的验收，不是识别**。

    与七块快判的分界（一句话）：快判让模型自报置信度、机器只能校结构；本项**除结构校验外还有一层实跑** ——
    判据是「登记了哪些产物 → 我把校验器跑一遍 → 跑出几个 FAIL」。故本条实现技能一直想要的那件事：
    **登记里的数字一概不采信**。

    ⚠️ 与审美判据（检查项 22）的关系：同族、同一套三档纪律（PASS/FAIL/SKIP 严格分开、`source` 字段、
    `豁免` 出口、阴性对照），但**输入不同**（审美吃 `.css`，本项吃散文正文），且**触发信号不同** ——
    审美用「交付物后缀含 `.css`」做确定性触发；本项**不用后缀**（散文正文可以是 `.md/.txt/.docx`，
    也可内嵌在别的产物里，靠后缀会漏），改由 style-judge 自报。**代价如实登记：漏报（该登记没登记）
    机器抓不到** —— 这是本项诚实边界的一部分，不得含糊成"已全覆盖"。

    ⚠️ 四条刻意的不对称，都在注释里说明理由而不是默默实现：
      · **整段缺省按 L2 FAIL / L1 SKIP 分档**（与检查项 13/14/16/18/20/23/24 同口径）。
        与审美判据的「缺省只 WARN」**不同**：审美缺省只 WARN 是因为它的触发信号是交付物后缀、
        可能对非设计类任务误报；本项由 style-judge 自报，**缺省即"该判没判"**，故从严。
      · **`豁免` 必须写理由**：口径不适用确实需要一个出口，但出口一旦无声就会变成橡皮图章 ——
        故逐条打印、理由必填、并且「豁免了却本次没 FAIL」会 WARN（闲置的豁免该收回）。
      · **事实保真不可豁免**：`--diff-fidelity` 出的差异是**硬约束**（去味不得改动任何数字/否定/限定/归因），
        与 rubric 的风格类 FAIL **不是一回事** —— 它是「改坏了」，故**不给豁免出口**（同 §7.1 双条件）。
      · **保真层单独报暴露率**（与审美判据的渲染层/刻度层注记同构）：未登记 `改写前`/`改写后` 时
        不能只说「FAIL 已清零」—— 那会把「保真没测」读成「保真没问题」。
    """
    c = DiagnosticCollector()
    blk = meta.get(HUMANIZE_KEY)

    if blk is None:
        c.extend(route_absent(HUMANIZE_KEY,
                "**L2 必填**：v4.15.0 起整段缺省判 FAIL（L1 出口见同批变更）。本项是面向人阅读"
                "散文正文的机器验收 —— 交付物含报告/方案/文档类正文时，阶段 0 第 1.5 步的 style-judge "
                "应产出本字段（判定为「不适用」也要写下来）。示例：\n"
                "    %s:\n      verdict: 走去味\n"
                "      distribution: {走去味: 0.8, 只登记: 0.1, 已达标: 0.05, 不适用: 0.05}\n"
                "      confidence: 0.8\n      dimensions: {S1: 0.9, S2: 0.8, S3: 0.7, S4: 0.6, S5: 0.1}\n"
                "      ambiguity: false\n      route_hint: 阶段 3 展开改写＋保真核对\n"
                "      needs_humanize: true\n      适用范围: 报告正文（.md）\n"
                "      产物: [tasks/<任务>/报告.md]\n"
                "      改写前: tasks/<任务>/tmp/初稿.md\n      改写后: tasks/<任务>/报告.md"
                % HUMANIZE_KEY,
                meta))
        return c.ordered()

    if not isinstance(blk, dict):
        c.fail(HUMANIZE_KEY, f"应为映射（含 {'/'.join(HUMANIZE_REQUIRED)}）")
        return c.ordered()

    bad = [f"缺 `{k}`" for k in HUMANIZE_REQUIRED if blk.get(k) in (None, "", [])]
    if bad:
        c.fail(HUMANIZE_KEY, "；".join(bad))
        return c.ordered()

    verdict = str(blk.get("verdict", "") or "").strip()
    if verdict not in HUMANIZE_VERDICTS:
        c.fail(HUMANIZE_KEY, f"`verdict`『{verdict}』非法：须在 {'/'.join(HUMANIZE_VERDICTS)} 内"
                           f"（取值域唯一源见 references/humanize-judge.md §1）")
        return c.ordered()

    dist = blk.get("distribution")
    if not isinstance(dist, dict) or set(dist) != set(HUMANIZE_VERDICTS):
        c.fail(HUMANIZE_KEY, f"`distribution` 须恰含四键 {sorted(HUMANIZE_VERDICTS)}（与 verdict 同源）")
        return c.ordered()
    try:
        dvals = {k: float(v) for k, v in dist.items()}
    except (TypeError, ValueError):
        c.fail(HUMANIZE_KEY, "`distribution` 各项须为数值")
        return c.ordered()
    if any(v < 0 or v > 1 for v in dvals.values()):
        c.fail(HUMANIZE_KEY, "`distribution` 各项须 ∈ [0,1]")
        return c.ordered()
    if abs(sum(dvals.values()) - 1.0) > 1e-3:
        c.fail(HUMANIZE_KEY, f"`distribution` 四键之和须 = 1（实测 {sum(dvals.values()):.4f}）")
        return c.ordered()

    try:
        conf = float(blk.get("confidence"))
    except (TypeError, ValueError):
        c.fail(HUMANIZE_KEY, f"`confidence` 须为数值（实测『{blk.get('confidence')}』）")
        return c.ordered()
    if not (0.0 <= conf <= 1.0):
        c.fail(HUMANIZE_KEY, f"`confidence` 须 ∈ [0,1]（实测 {conf}）")
        return c.ordered()
    if abs(conf - max(dvals.values())) > 1e-3:
        c.fail(HUMANIZE_KEY, f"`confidence` 须 = max(distribution) = {max(dvals.values()):.4f}"
                           f"（实测 {conf:.4f}）—— 派生自洽，不采信自报")
        return c.ordered()

    dims = blk.get("dimensions")
    if not isinstance(dims, dict) or set(dims) != set(HUMANIZE_DIMS):
        c.fail(HUMANIZE_KEY, f"`dimensions` 须恰含 {list(HUMANIZE_DIMS)}（不含其它键）")
        return c.ordered()
    try:
        dvs = {k: float(v) for k, v in dims.items()}
    except (TypeError, ValueError):
        c.fail(HUMANIZE_KEY, "`dimensions` 各项须为数值")
        return c.ordered()
    if any(v < 0 or v > 1 for v in dvs.values()):
        c.fail(HUMANIZE_KEY, "`dimensions` 各项须 ∈ [0,1]")
        return c.ordered()

    amb = blk.get("ambiguity")
    if not isinstance(amb, bool):
        c.fail(HUMANIZE_KEY, f"`ambiguity` 须为 bool（实测『{amb}』）")
        return c.ordered()

    nh = blk.get("needs_humanize")
    if not isinstance(nh, bool):
        c.fail(HUMANIZE_KEY, f"`needs_humanize` 须为 bool（实测『{nh}』）")
        return c.ordered()
    if nh != (verdict == "走去味"):
        c.fail(HUMANIZE_KEY, f"`needs_humanize`={nh} 与 `verdict`『{verdict}』矛盾"
                           f"（派生值必须 =（verdict == 走去味））—— 这是确定性判据，不采信自报")
        return c.ordered()

    scope = str(blk.get("适用范围", "") or "").strip()
    if not scope:
        c.fail(HUMANIZE_KEY, "`适用范围` 须非空（人审信号：写明产物范围与体裁，供核对「未对代码/JSON 跑去味」）")
        return c.ordered()

    skill_root = SKILL_ROOT
    tool = SCRIPTS_DIR / HUMANIZE_TOOL
    if not tool.is_file():
        c.fail(HUMANIZE_KEY, f"校验器缺失：{tool} —— fail-closed（工具不在即判 FAIL，不降级为跳过）")
        return c.ordered()

    rubric_txt = str(blk.get("判据集", "") or "").strip() or HUMANIZE_RUBRIC_DEFAULT
    rp_cands = _candidate_paths(rubric_txt, base) if base else [Path(rubric_txt)]
    rubric = next((c for c in rp_cands if c.is_file()), None)
    if rubric is None and rubric_txt == HUMANIZE_RUBRIC_DEFAULT:
        fallback = skill_root / HUMANIZE_RUBRIC_DEFAULT
        rubric = fallback if fallback.is_file() else None
    if rubric is None:
        c.fail(HUMANIZE_KEY, f"判据集不存在：{rubric_txt}（相对路径以 --base 为基准解析；"
                           f"省略该键时取技能自带 `{HUMANIZE_RUBRIC_DEFAULT}`）")
        return c.ordered()

    # 豁免：{id, 理由} —— 出口唯一，且必须留痕（**不适用于事实保真**）
    exempt: dict[str, str] = {}
    raw_ex = blk.get("豁免") or []
    if not isinstance(raw_ex, list):
        c.fail(HUMANIZE_KEY, "`豁免` 须为列表（每项 `{id, 理由}`）")
        return c.ordered()
    for i, it in enumerate(raw_ex, 1):
        if not isinstance(it, dict):
            c.fail(HUMANIZE_KEY, f"豁免第{i}项非映射（应为 `{{id, 理由}}`）")
            return c.ordered()
        eid = str(it.get("id", "") or "").strip()
        why = str(it.get("理由", "") or "").strip()
        if not eid:
            c.fail(HUMANIZE_KEY, f"豁免第{i}项缺 `id`")
            return c.ordered()
        if not why or why.lower() in HUMANIZE_EXEMPT_PLACEHOLDER:
            c.fail(HUMANIZE_KEY, f"豁免 `{eid}` 的理由为空或为占位符（『{why}』）—— "
                               f"覆盖必须留痕：写清「为什么不适用」，否则不得豁免")
            return c.ordered()
        exempt[eid] = why

    # 产物：逐项解析到位（声明了就必须能解析 —— 不静默退回「未检测」）
    raw_targets = blk.get("产物")
    targets: list = []
    miss_t: list[str] = []
    if raw_targets is not None:
        if not isinstance(raw_targets, list):
            c.fail(HUMANIZE_KEY, "`产物` 须为列表（每项为一个文本产物路径）")
            return c.ordered()
        for i, it in enumerate(raw_targets, 1):
            txt = str(it or "").strip()
            if not txt:
                miss_t.append(f"第{i}项为空")
                continue
            cands = _candidate_paths(txt, base) if base else [Path(txt)]
            hit = next((c for c in cands if c.is_file()), None)
            if hit is None:
                miss_t.append(f"第{i}项『{txt}』不存在")
                continue
            if hit.suffix.lower() not in HUMANIZE_TEXT_EXT:
                miss_t.append(f"第{i}项『{txt}』后缀非 {'/'.join(HUMANIZE_TEXT_EXT)}"
                              f"（本项以散文正文为输入；代码/JSON/YAML 不应登记）")
                continue
            targets.append(hit)
    if miss_t:
        c.fail(HUMANIZE_KEY, "；".join(miss_t) + "（相对路径以 `--base` 为基准；工作区根之外须写绝对路径）")
        return c.ordered()

    # 改写前/改写后：成对登记，供 --diff-fidelity
    diff_pair = None
    b_raw = str(blk.get("改写前", "") or "").strip()
    a_raw = str(blk.get("改写后", "") or "").strip()
    if b_raw or a_raw:
        if not (b_raw and a_raw):
            c.fail(HUMANIZE_KEY, "`改写前`/`改写后` 须**成对**登记（只填一个无法比对）")
            return c.ordered()
        bp = next((c for c in (_candidate_paths(b_raw, base) if base else [Path(b_raw)]) if c.is_file()), None)
        ap = next((c for c in (_candidate_paths(a_raw, base) if base else [Path(a_raw)]) if c.is_file()), None)
        if bp is None or ap is None:
            c.fail(HUMANIZE_KEY, f"`改写前`/`改写后` 声明的路径解析不到（『{b_raw}』/『{a_raw}』）—— "
                               f"声明了就必须到位，**不静默退回「未检测」**")
            return c.ordered()
        diff_pair = (bp, ap)

    if verdict == "走去味" and not targets and diff_pair is None:
        c.fail(HUMANIZE_KEY, "`verdict` = 走去味，但既未登记 `产物` 也未登记 `改写前/改写后` —— "
                           "**声称要去味却没有实跑入口**（登记里的数字一概不采信；无入口即无法验证）")
        return c.ordered()
    if verdict == "不适用" and (targets or diff_pair):
        c.warn(HUMANIZE_KEY, "`verdict` = 不适用，却登记了 `产物`/`改写前/改写后` —— "
                           "判定与登记自相矛盾，请核对（仍会实跑，结果照报）")

    all_fails: dict[str, list[str]] = {}
    tool_err: list[str] = []
    ran = 0
    for t in targets:
        rc, payload, raw = humanize_invoke(tool, rubric, t, gate=True)
        if payload is None:
            tool_err.append(f"{t.name} → 校验器未产出可解析 JSON（exit={rc}）：{raw.strip()[:120]}")
            continue
        ran += 1
        for h in payload.get("fail") or []:
            all_fails.setdefault(str(h.get("id")), []).append(
                f"{t.name}:L{h.get('line')} {h.get('snippet', '')}")
    if tool_err:
        c.fail(HUMANIZE_KEY, "；".join(tool_err))
        return c.ordered()

    fidelity_fail: dict = {}
    if diff_pair is not None:
        rc, payload, raw = humanize_invoke(tool, rubric, None, diff=diff_pair)
        if payload is None:
            c.fail(HUMANIZE_KEY, f"保真比对未产出可解析 JSON（exit={rc}）：{raw.strip()[:120]}")
            return c.ordered()
        fidelity_fail = payload or {}

    blocked = {k: v for k, v in all_fails.items() if k not in exempt}
    stale = [k for k in exempt if k not in all_fails]

    msgs: list[str] = []
    if blocked:
        items = "；".join(f"{k}（{len(v)} 处）" for k, v in sorted(blocked.items()))
        sample = "；".join(v[0] for _, v in sorted(blocked.items()))
        msgs.append(f"实跑 FAIL={sum(len(v) for v in blocked.values())} 处，未清零不得交付：{items}。"
                    f"样例：{sample[:200]}")
    if fidelity_fail:
        cats = "；".join(f"{c} 缺失={d.get('缺失')} 新增={d.get('新增')}"
                        for c, d in fidelity_fail.items())
        msgs.append(f"**事实保真 FAIL**（硬约束、**不可豁免**）：{cats}")
    if msgs:
        c.fail(HUMANIZE_KEY, "｜".join(msgs)[:400])
    else:
        note = (f"verdict={verdict}；实跑 {ran} 个产物 / 判据集 {rubric.name} / 适用范围『{scope[:40]}』"
                + (f"；豁免 {len(exempt)} 条已放行" if exempt else ""))
        c.ok(HUMANIZE_KEY, note)

    # 保真层暴露率（与审美判据的渲染层/刻度层注记同构）——「没测」必须与「通过」可区分。
    if diff_pair is None:
        c.warn("文风判据保真层", "未登记 `改写前`/`改写后` —— **事实保真本次未检测**，不是通过。"
                               "去味改写的双条件之一是「保真零丢失」，它需要两份文本才能机器判。"
                               "要覆盖该层：把改写前的稿与本轮定稿各存一份，在块内写 "
                               "`改写前: <路径>` / `改写后: <路径>`。")
    else:
        c.ok("文风判据保真层", "已登记改写前后 → `--diff-fidelity` 实跑"
                             + ("（零丢失、零新增）" if not fidelity_fail else "（有差异，见上）"))

    if exempt:
        trace = "；".join(f"{k}=『{v}』" for k, v in exempt.items())
        if stale:
            c.warn("文风判据豁免", f"本次实跑并未 FAIL、却被豁免的判据：{'、'.join(stale)} —— "
                                 f"豁免项长期闲置应收回（否则它会从「有理由的例外」退化成橡皮图章）。"
                                 f"现存豁免：{trace}")
        else:
            c.ok("文风判据豁免", f"{len(exempt)} 条（留痕：{trace}）")
    return c.ordered()
