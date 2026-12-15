# -*- coding: utf-8 -*-
"""[自研工具] aiwf.domain.plan_helpers —— 判据/入口共用的纯工具与校验辅助（v5.0.0 自 checks_core 下沉）。

包含：能力类校验 / frontmatter 解析 / 路径归一与越界判断 / 文件 sha256 / 步骤输入路径 /
反思重试与 loop 配置块校验 / 自研工具标注扫描与登记总账 / 平台依赖 AST 访问器 /
声明块单元格归一 / YAML 依赖提示。

零反向依赖：只 `from aiwf.contracts.specs import …` 与 `aiwf.domain.artifacts`，
`checks_core.py` 仅做兼容转出（`from checks_core import …` 的既有调用面不变）。

仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/domain/plan_helpers.py
"""
from __future__ import annotations

import ast
import hashlib
import re
import sys
from pathlib import Path

from aiwf.contracts.specs import (
    CODE_EXT,
    LOOP_AUTO_DEFAULTS,
    LOOP_AUTO_KEY,
    LOOP_AUTO_RANGES,
    LOOP_MAX_ROUNDS_CAP,
    LOOP_MAX_ROUNDS_DEFAULT,
    LOOP_META_KEY,
    LOOP_TAUTOLOGIES,
    LOOP_TAUTOLOGY_RE,
    PLAT_ABS_PATHS,
    PLAT_ATTRS,
    PLAT_MODULES,
    SELFTOOL_MARKERS,
    VALID_CAPABILITY,
    VALID_REFLECT_TRIGGER,
    VALID_TERMINATION,
)
from aiwf.domain.artifacts import (
    candidate_paths as _candidate_paths,
    is_file_like as _is_file_like,
    step_tokens as _step_tokens,
)

#: 自研工具登记总账缓存（原 checks_core._SELFTOOL_LEDGER_CACHE；按 base 归一化路径缓存）。
_SELFTOOL_LEDGER_CACHE: dict[str, list] = {}


def _capability_ok(cap: str | None) -> bool:
    if not cap or not str(cap).strip():
        return False
    parts = [p.strip() for p in str(cap).split("+")]
    return bool(parts) and all(p in VALID_CAPABILITY for p in parts)


def _frontmatter(text: str) -> str:
    """取 YAML frontmatter 块（首对 `---` 之间的内容）；取不到返回空串。

    ⚠️ **不要退回「固定字符窗口」写法**（v4.3.0 实测教训）：本函数替代的是
    `read_text()[:800]`。`description` 是**刻意写长**的字段（能力概述 + 触发词清单），
    它一长就把后面的 key 推出窗口 —— 实测扩充 description 后 `agent_created:` 的偏移
    **恰为 800**，落在半开区间 `[0,800)` 之外，于是对**完全合法**的 frontmatter 报
    FAIL=1。边界只差 1 个字符，而报错文案（「frontmatter 含 agent_created」）指向的是
    **内容缺失**这一错误方向 —— 排查成本因此很高。
    **判据应作用于结构（frontmatter 块），不应作用于长度。**
    """
    m = re.match(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", text, re.S)
    return m.group(1) if m else ""


def _norm_abs(p) -> str:
    """归一为「绝对、小写、正斜杠、无尾斜杠」串，用于跨写法比较（`C:\\A` / `c:/a/` 视为同一路径）。"""
    try:
        s = str(Path(p).expanduser().resolve())
    except (OSError, RuntimeError):
        s = str(p)
    return s.replace("\\", "/").rstrip("/").lower()


def _under(child: str, parent: str) -> bool:
    return bool(parent) and (child == parent or child.startswith(parent + "/"))


def _sha256_file(p: Path) -> str:
    """整文件 sha256（1 MiB 分块，避免大产物吃满内存）。"""
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _step_input_paths(s: dict, base: Path) -> list[Path]:
    """从步骤的 `输入` 里解析出**真实存在的文件**；解析不到就返回空（不猜、不造）。

    口径与判据侧共用同一份实现：`cmd_checkpoint` 用它算指纹，`_check_checkpoint` 用它复算
    —— 两处各写一份解析就会"工具算的指纹 ≠ 判据复算的指纹"，这种漂移最难查。
    `输入` 常见写法两种都认：裸路径，或「标签：路径」。相对路径以 `base` 为基准。
    """
    raw = s.get("输入")
    if isinstance(raw, list):
        items = [str(x) for x in raw]
    elif raw:
        items = [str(raw)]
    else:
        items = []
    out: list[Path] = []
    for it in items:
        cand = it.split("：", 1)[-1].split(":", 1)[-1] if ("：" in it or ": " in it) else it
        for tok in (cand, it):
            tok = tok.strip().strip("`'\"")
            if not tok:
                continue
            p = Path(tok)
            if not p.is_absolute():
                p = base / p
            try:
                if p.is_file() and p not in out:
                    out.append(p)
                    break
            except OSError:
                continue
    return out


def _validate_reflect_block(block: dict, where: str) -> list:
    """校验一个反思重试配置块（meta 级或步骤级覆盖），返回问题字符串列表（空 = 合法）。"""
    if not isinstance(block, dict):
        return [f"{where}：应为映射，实际 {type(block).__name__}"]
    bad = []
    # 最大重试次数：可选；填了必须整数 ≥1（bool 是 int 子类，显式排除）
    mv = block.get("最大重试次数", None)
    if mv is not None:
        if isinstance(mv, bool) or not isinstance(mv, int) or mv < 1:
            bad.append(f"{where}：「最大重试次数」={mv!r}（必须为整数 ≥1）")
    # 触发条件：可选；填了必须是 T1-T3 的非空子集
    tc = block.get("触发条件", None)
    if tc is not None:
        if not isinstance(tc, list) or not tc:
            bad.append(f"{where}：「触发条件」必须为非空列表（取值 {'/'.join(VALID_REFLECT_TRIGGER)}）")
        else:
            bad_t = [str(x) for x in tc if x not in VALID_REFLECT_TRIGGER]
            if bad_t:
                bad.append(f"{where}：「触发条件」含非法值 {bad_t}（只允许 {'/'.join(VALID_REFLECT_TRIGGER)}）")
    # 终止策略：可选；填了必须在枚举内
    term = block.get("终止策略", None)
    if term is not None and term not in VALID_TERMINATION:
        bad.append(f"{where}：「终止策略」=『{term}』（只允许 {'/'.join(VALID_TERMINATION)}）")
    return bad


def _validate_loop_block(block: dict, where: str, require_signal: bool = False) -> list:
    """校验一个步骤级 loop 配置块，返回问题字符串列表（空 = 合法）。

    ⚠️ 判据不采信自报布尔（如 `达标: true`）——唯一证据面是外部命令配置 +
    trace 的 `action=loop` 行。终端策略/触发条件复用反思重试的单一取值源，
    不在这里复制枚举，避免同一物理量两处口径。
    """
    if not isinstance(block, dict):
        return [f"{where}：应为映射，实际 {type(block).__name__}"]
    bad = []
    mv = block.get("最大轮数", LOOP_MAX_ROUNDS_DEFAULT)
    if isinstance(mv, bool) or not isinstance(mv, int) or not (1 <= mv <= LOOP_MAX_ROUNDS_CAP):
        bad.append(f"{where}：「最大轮数」={mv!r}（必须为 1..{LOOP_MAX_ROUNDS_CAP} 的整数）")
    tc = block.get("触发条件", list(VALID_REFLECT_TRIGGER))
    if not isinstance(tc, list) or not tc:
        bad.append(f"{where}：「触发条件」必须为非空列表（取值 {'/'.join(VALID_REFLECT_TRIGGER)}）")
    else:
        bad_t = [str(x) for x in tc if x not in VALID_REFLECT_TRIGGER]
        if bad_t:
            bad.append(f"{where}：「触发条件」含非法值 {bad_t}")
    term = block.get("终止策略", "升级返修复查")
    if term not in VALID_TERMINATION:
        bad.append(f"{where}：「终止策略」=『{term}』（只允许 {'/'.join(VALID_TERMINATION)}）")
    backoff = block.get("退避", "")
    if backoff is not None and not isinstance(backoff, str):
        bad.append(f"{where}：「退避」须为字符串")
    code = block.get("达标退出码", 0)
    if isinstance(code, bool) or not isinstance(code, int):
        bad.append(f"{where}：「达标退出码」={code!r}（须为整数，默认 0）")
    signal = block.get("达标信号", None)
    if require_signal:
        if not isinstance(signal, str) or not signal.strip():
            bad.append(f"{where}：「达标信号」必填且非空（外部可执行命令）")
        elif signal.strip().lower() in LOOP_TAUTOLOGIES:
            bad.append(f"{where}：「达标信号」={signal!r} 是恒真命令，不构成验证信号")
        elif LOOP_TAUTOLOGY_RE.search(signal.strip()):
            bad.append(f"{where}：「达标信号」={signal!r} 以 `||` / `;` 接恒真命令结尾"
                       f"（如 `pytest -q || true`），实际永远达标，不构成验证信号")
    elif signal is not None and not isinstance(signal, str):
        bad.append(f"{where}：「达标信号」须为字符串")
    note = block.get("说明", "")
    if note is not None and not isinstance(note, str):
        bad.append(f"{where}：「说明」须为字符串")
    # v4.51.0：「自动启用」只属于 meta.循环配置（整份计划的策略），步骤级不支持 ——
    #   两处都能配会让「同一物理量两处口径」，改一处另一处仍在生效，排查时看不见。
    auto = block.get(LOOP_AUTO_KEY, None)
    if auto is not None:
        if require_signal:
            bad.append(f"{where}：「{LOOP_AUTO_KEY}」只能写在 meta.{LOOP_META_KEY}，步骤级不支持")
        elif not isinstance(auto, dict):
            bad.append(f"{where}：「{LOOP_AUTO_KEY}」应为映射，实际 {type(auto).__name__}")
        else:
            sw = auto.get("开关", True)
            if not isinstance(sw, bool):
                bad.append(f"{where}：「{LOOP_AUTO_KEY}.开关」须为布尔，实际 {sw!r}")
            for k, (lo, hi) in LOOP_AUTO_RANGES.items():
                if k not in auto:
                    continue
                v = auto[k]
                if isinstance(v, bool) or not isinstance(v, int) or not (lo <= v <= hi):
                    bad.append(f"{where}：「{LOOP_AUTO_KEY}.{k}」={v!r}（须为 {lo}..{hi} 的整数）")
    return bad


def _loop_auto_cfg(cfg) -> dict:
    """归一化 `meta.循环配置.自动启用` → 完整阈值字典。

    缺省取 `LOOP_AUTO_DEFAULTS`；显式 `开关: false` 原样保留（判据据此整段停判）。
    """
    out = dict(LOOP_AUTO_DEFAULTS)
    if isinstance(cfg, dict):
        auto = cfg.get(LOOP_AUTO_KEY)
        if isinstance(auto, dict):
            for k in LOOP_AUTO_DEFAULTS:
                if k in auto:
                    out[k] = auto[k]
    return out


def _selftool_marker_in(path: Path) -> tuple[str, str] | None:
    """检出文件是否带自研标注头；命中返回 `(标记, 名称)`，否则 None。

    · `SKILL.md` 走 **frontmatter 分支**（技能包），名称取 frontmatter 的 `name` ——
      与 `push_router.scan_selftool_header` 的技能包分支一致。按 name 比对是必须的：总账里该技能
      记为 `ai-workflow（技能本体）`，而 basename `SKILL.md` 与它不可能字符串相等，
      按 basename 查会得到**永久假告警**（`_selftool_registered` 会按「（」截断后比对）。
    · 其余**非代码后缀直接返回 None**（理由见 `CODE_EXT` 上方注释）。
    · 代码脚本只认**前 40 行内的注释行**（`#`/`//`/`/*`/`*`/`--`），避免正文提到标记即命中。
    """
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\0" in raw[:4096]:
        return None
    text = raw.decode("utf-8", "replace")

    if path.name == "SKILL.md" and text.startswith("---"):
        end = text.find("\n---", 3)
        fm = text[3:end] if end > 0 else text[:2000]
        if re.search(r"^\s*selfbuilt\s*:\s*true\s*$", fm, re.M):
            m = re.search(r"^\s*name\s*:\s*(\S+)", fm, re.M)
            return "[自研技能]", (m.group(1).strip("\"'") if m else path.parent.name)
        return None

    if path.suffix.lower() not in CODE_EXT:
        return None

    for line in text.splitlines()[:40]:
        s = line.strip()
        if not (s.startswith("#") or s.startswith("//") or s.startswith("/*")
                or s.startswith("*") or s.startswith("--")):
            continue
        for m in SELFTOOL_MARKERS:
            if m in s:
                nm = re.search(r"\[自研[^\]]*\]\s*(\S+)", line)
                return m, (nm.group(1) if nm else path.stem)
    return None


def _selftool_scan_candidates(steps: list, base: Path) -> list[Path]:
    """扫描面 = **本任务的交付物**里已存在的**代码脚本**（后缀见 `CODE_EXT`）。

    ⚠️ **范围取舍（显式声明，不是默默收窄）**：
    · 不递归、不扫 `tasks/*/tmp/`。理由是 `tmp/` 属探针与中间产物，且 `.gitignore` 已排除它
      → **它不会外发**，与「公开留痕」无关；纳入它只会让门禁在自测时被夹具替身误报
      （本工作区正是拿夹具自测流程的）。
    · **文档类不进扫描面**（`.md`/`.txt`/`.yaml`/`.yml`/`.json`）—— 理由见 `CODE_EXT` 上方注释。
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
                if "/tmp/" in rel or rel in seen or not cand.is_file():
                    continue
                if cand.suffix.lower() not in CODE_EXT:
                    continue
                seen.add(rel)
                out.append(cand)
    return out


def _selftool_ledger(base: Path) -> list:
    """**自研工具登记总账** = 本工作区全部 `tasks/**/plan.yaml` 的 `meta.自研工具` 合并。

    为什么必须查总账而不是只查本任务的表（本轮实测教训）：
    自研工具的登记发生在**创建它的那次任务**里，后续任务**修改**它时不会再登记一遍。
    只查本任务表 → 每个碰到既有工具的任务都会报一次假告警（实测：`push_router.py` 在 v3.2.0
    已登记，本任务只是改了它，却被判「未登记」）。门禁真正要抓的是
    「**任何登记表里都找不到**」，那才是漏登记。

    排除 `*/tmp/*`（探针伪造的假登记）与 `_backup-*`（历史快照，不是登记）；按 base 缓存。
    """
    key = str(base).replace("\\", "/").lower()
    if key in _SELFTOOL_LEDGER_CACHE:
        return _SELFTOOL_LEDGER_CACHE[key]
    yaml = _require_yaml()
    items: list = []
    tasks = base / "tasks"
    if tasks.is_dir():
        for pp in sorted(tasks.rglob("plan.yaml")):
            rel = pp.relative_to(base).as_posix()
            if "/tmp/" in rel or rel.startswith("_backup") or "/_backup" in rel:
                continue
            try:
                data = yaml.safe_load(pp.read_text(encoding="utf-8-sig"))
            except Exception:            # noqa: BLE001 - 单份 plan 读不了不应中断总账汇总
                continue
            if isinstance(data, dict):
                got = (data.get("meta") or {}).get("自研工具")
                if isinstance(got, list):
                    items.extend(x for x in got if isinstance(x, dict))
    _SELFTOOL_LEDGER_CACHE[key] = items
    return items


def _selftool_registered(name: str, items: list) -> bool:
    """登记表里能否找到该文件（先按名称，再按登记链接的仓内路径 basename）。"""
    base = Path(name).name.lower()
    for it in items:
        if not isinstance(it, dict):
            continue
        nm = str(it.get("名称", "") or "").strip().split("（")[0].strip().lower()
        if nm and nm == base:
            return True
        m = re.search(r"/blob/[^/]+/(.+?)(?:[?#].*)?$", str(it.get("仓库链接", "") or ""))
        if m and Path(m.group(1)).name.lower() == base:
            return True
    return False


def _attr_chain(node: ast.AST) -> str:
    """把 `a.b.c` 的属性链还原成字符串；非纯 Name/Attribute 链返回空串。"""
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


class _PlatVisitor(ast.NodeVisitor):
    """收集单平台依赖。只记录确定命中的形态，宁可不报也不误报。"""

    def __init__(self) -> None:
        self.hits: list[tuple[str, str, str, int]] = []  # (类别, 名称, 平台, 行号)
        self.aliases: dict[str, str] = {}

    def visit_Import(self, node: ast.Import) -> None:
        for al in node.names:
            top = al.name.split(".")[0]
            if top in PLAT_MODULES:
                self.hits.append(("模块", al.name, PLAT_MODULES[top], node.lineno))
            self.aliases[al.asname or top] = top
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        top = (node.module or "").split(".")[0]
        if top in PLAT_MODULES:
            self.hits.append(("模块", node.module or "", PLAT_MODULES[top], node.lineno))
        for al in node.names:
            self.aliases[al.asname or al.name] = f"{top}.{al.name}"
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        chain = _attr_chain(node)
        if chain:
            top = chain.split(".")[0]
            full = self.aliases.get(top, top) + chain[len(top):]
            plat = PLAT_ATTRS.get(full)
            if plat:
                self.hits.append(("成员", full, plat, node.lineno))
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str):
            for pref in PLAT_ABS_PATHS:
                if node.value.startswith(pref):
                    self.hits.append(("绝对路径", node.value[:40], "POSIX", node.lineno))
                    break
        self.generic_visit(node)


def _norm_cell(c: str) -> str:
    """单元格归一：去空白／加粗／反引号；括号后缀只保留前缀（块内列义已定，放宽安全）。

    ⚠️ 用 `replace` 而不是 `strip`：`**image**（图像产出）` 用 `strip("*")` 只去**首尾**星号，
    中间那对留着 → 归一成 `image**`，于是"块内新增第四类"这个阳性对照会**假绿**
    （干跑实测抓到，已改）。枚举取值里不会出现星号/反引号，故全删是安全的。
    """
    c = c.strip().replace("*", "").replace("`", "").strip()
    m = re.match(r"^([^\s（(]+)", c)
    return m.group(1) if m else ""


def _norm_cell_full(c: str) -> str:
    """单元格归一但**不截断**（与 `_norm_cell` 的唯一差别）。

    ⚠️ 为什么需要它：`_norm_cell` 的正则 `^([^\\s（(]+)` **在空白处截断** —— 声明块里写成
    `| **chat** / **image** |` 时它只读回 `chat`，第二个取值被静默丢掉。独立复核（未参与
    实现者）实测 c13 抓到这一点：块内多值/连写**当时不被判**。声明块是本判据的**机器接口**、
    格式由本技能自己定，故 `_p_category_decl` 改为要求「**整格一个裸词**」，这里提供判
    「整格」所需的非截断归一。**别把两者合并** —— 截断版在启发式里是刻意的（见 `_scan_one_table`）。
    """
    return c.strip().replace("*", "").replace("`", "").strip()


class _DeclError(Exception):
    """声明块形不合法。**抛异常而不是返回空集** —— 静默回落空集会让判据变成"永远全绿"。"""


def _require_yaml():
    """导入 pyyaml；缺失时给出可执行的修复指引并以 2 退出（避免裸 traceback 与假绿）。"""
    try:
        import yaml
    except ModuleNotFoundError:
        print("[ERROR] 缺少 pyyaml，请先运行 scripts/setup_env.ps1 安装依赖", file=sys.stderr)
        print("[HINT ] 若 venv 已建好，请直接用 venv 解释器运行：", file=sys.stderr)
        print("        %USERPROFILE%\\.workbuddy\\binaries\\python\\envs\\ai-workflow\\Scripts\\python.exe checks.py ...",
              file=sys.stderr)
        raise SystemExit(2)
    return yaml


def _task_dir(plan_path: Path) -> Path:
    return plan_path if plan_path.is_dir() else plan_path.parent


def _resolve(ref: str, skill_dir: Path) -> Path | None:
    """在技能目录常见位置查找引用文件（v5.0.0 自 checks_core 下沉，供 check_skill 使用）。"""
    for cand in (skill_dir / ref, skill_dir / "scripts" / ref, skill_dir / "assets" / ref,
                 skill_dir / "references" / ref):
        if cand.exists():
            return cand
    return None
