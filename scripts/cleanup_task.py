#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""任务产物清理：任务成功后清掉中间产物，仅留必要输出（**默认 dry-run，删除是不可逆动作**）。

[自研工具] ai-workflow 任务产物清理器（cleanup_task.py）
名称：cleanup_task.py —— 任务成功收尾后的中间产物清理
用途：任务全部步骤成功后，清理 `tasks/<任务>/tmp/` 下的脚手架文件、临时目录与中间产物，
      仅保留必要的输出结果（交付物）与全部留痕/证据文件，使工作区保持干净整洁。
适用场景：L2 任务阶段 6 收尾（全部步骤完成 + 未熔断 + 交付物对账 FAIL=0）。
          不适用：任务未完成 / 已熔断 / 交付物对账未清零 / 任务目录之外的一切路径。
仓库：https://github.com/Garvin666/ai-workflow-tools

为什么需要它
------------
v3.4.0 / P7 已把「探针与夹具输出一律放 `tasks/<任务>/tmp/`」定为约定（当时从生产缓存根里
扫出 290.75 MB 残留），但此后**没有任何清理机制** —— `tmp/` 只进不出。实测技能自身
`tasks/*/tmp/` 已积累 152 文件 / 1.52 MB。`archive_tasks.py` 管的是「任务目录整体归档」，
管不到「目录内的中间产物」，两者互补而非替代。

本脚本与技能内四处 dry-run 先例同源（`archive_tasks.py` / `push_router.py` /
`push_ontology.py` / `kb_learn.py commit`）：**默认只打印计划，`--apply` 才动**。
理由不是谨慎，是红线①（用户确认前不执行）与「删改既有文件属高风险」这条硬规矩。

设计上刻意做的三件事
--------------------
1. **白名单容器式，不是黑名单**。「中间产物」无法机器判定，但「约定容器」可以 ——
   故只清 `tmp/` 一棵树，而不是「删掉所有非交付物」。后者会误删留痕与人审证据。
2. **保护清单优先于删除清单**。交付物、`plan.yaml`、`trace.jsonl`、`_metrics.jsonl`、
   各类报告、被 `SKILL.md`／`references/*.md` 引用的路径、**被本任务自身记录文件
   （任务根 `*.md`）引用**的路径 —— 即使它们出现在 `tmp/` 里也不删。
   （交付物优先于容器约定：约定说的是「tmp 是中间产物」，不是「tmp 里的都该删」。）
   ⚠️ **v4.14.1 补第二类引用面**：此前只扫技能自己的手册，于是**任务记录里引用的 tmp 证据会被清掉**，
   记录正文随即留下**悬空引用**（与「文档写着有、实际不在」同源）—— 实测本仓 25/30 个活跃任务目录
   都有这种引用。两类引用面合并为同一个保护判据，理由文案区分「技能手册」与「本任务记录」以便人核。
   **该面的诚实边界**：只扫任务根 `*.md`，**`plan.yaml` 里的 `tmp/` 引用不覆盖** ——
   若把 plan.yaml 一并纳入，就会与 `deliverable_paths()` 重叠，令 S4 阴性对照（"撤掉交付物保护后
   必须能删到"）**恒判假绿**，反而毁掉「交付物保护有牙齿」的唯一证据（详见 `referenced_in_task()` 注释）。
   故 `plan.yaml` 里**单独**引用的证据项仍会被清掉 —— 写记录时请把证据一并写进任务根的 `*.md`。
3. **删后不给结论、只给证据**。删完重跑一次交付物对账 —— 双条件：**删干净了** **且**
   **没删该留的**。只报前半句等于把「误删」读成「成功」。

触发条件（四条 AND，任一不满足即拒绝，退出码 2）
------------------------------------------------
T1 全部步骤 `状态 == 完成`      —— 有 待办/进行中/受阻 说明任务没完
T2 `熔断状态` ∈ {空, 正常}       —— 已熔断的任务须保留现场，绝不清理
T3 交付物对账 FAIL == 0          —— 清理必须在交付之后（"先落产物后对账"）
T4 用户放行（`--apply` 本身即放行动作；dry-run 不需要）

清理失败的处理
--------------
逐项容错、不静默；删前落 sha256 快照存档；失败项列出 + 退出码非零；
**绝不阻断已完成的交付**，但必须显式报「本次清理未完成：N 项」，不得报成功。

退出码：0 成功（含 dry-run 与"无待清理项"）／1 执行后校验失败／2 前置检查拒绝
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

try:  # Windows 控制台默认可能是 GBK，与调用方约定的 utf-8 不一致会产生乱码
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

SELF = Path(__file__).resolve()

# v4.51.4：交付物统一解析模块（同目录、随技能分发）。缺失时退回旧口径 —— 但主流程
# 仍必须拿到 `checks.py plan --json` 的 artifacts 清单，否则门禁 fail-closed 拒绝执行。
_LIB_DIR = SELF.parent
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))
try:
    import artifacts as _artifacts  # noqa: PLC0415
except Exception:  # noqa: BLE001
    _artifacts = None

# 结构化契约版本（与 checks.py / artifacts.py 同源；跨仓只认这两个协议常量）
GATE_PROTOCOL = "aiwf-result/1"
GATE_VERSION = 1
MANIFEST_PROTOCOL = "aiwf-artifacts/1"
MANIFEST_VERSION = 1

# 与 checks_core.py 同口径（那边是唯一事实源，此处只复刻判定规则，不另立一套）
REF_PATTERN = re.compile(r"`([A-Za-z0-9_./\u4e00-\u9fff-]+\.(?:md|yaml|py|ps1))`")
VALID_STATUS = ("待办", "进行中", "完成", "受阻", "熔断")
FUSE_OK = ("", "正常")

# ── 保护清单 ────────────────────────────────────────────────────────────────
# 刻意写成"可被 selftest 逐条撤掉"的形态：阴性对照要能证明**每一条都在起作用**。
PROTECT_NAMES = {"plan.yaml", "trace.jsonl", "_metrics.jsonl", "确认表.md", "熔断报告.md"}
PROTECT_SUFFIXES = ("报告.md",)
# ⚠️ 测试钩子：仅供 `selftest` 的阴性对照使用（把它改成 False 后必须能删到交付物）。
#    生产路径恒为 True —— 它不是开关，是"让保护机制可被证伪"的接口。
HONOR_DELIVERABLE_PROTECTION = True

_SPLIT = re.compile(r"[,;、\n]+")      # 交付物字段里可能一次写多个路径
_BRACKET = re.compile(r"[（(].*?[）)]")

# 同一物理量单一实现（v4.53.0 / P2-4）：sha256 与 archive_tasks 同源，实现收口在 domain 层。
from aiwf.domain.numeric import sha256  # noqa: E402


def _load_yaml():
    try:
        import yaml  # noqa: PLC0415
    except ImportError:
        print("[ERROR] 缺 pyyaml。请用技能 venv 运行："
              "~/.workbuddy/binaries/python/envs/ai-workflow/Scripts/python.exe", file=sys.stderr)
        return None
    return yaml


def resolve_plan(arg: str) -> Path | None:
    p = Path(arg)
    if p.is_dir():
        p = p / "plan.yaml"
    if not p.is_file():
        p = Path.cwd() / p
    return p if p.is_file() else None


def is_file_like(tok: str) -> bool:
    """交付物字段里的一段是否是路径（而非描述性文字）。口径参照 checks_core._is_file_like。"""
    tok = tok.strip()
    if not tok or len(tok) > 260:
        return False
    if "/" in tok or "\\" in tok:
        return True
    return bool(re.search(r"\.[A-Za-z0-9]{1,6}$", tok))


def legacy_deliverable_paths(data: dict, base: Path) -> set:
    """旧清理口径（v4.51.4 前）：不认 `；` / ` ／ ` / 花括号，按 `\n` 切分。

    ⚠️ 仅用于**保护并集**（多保护不会少留文件）与迁移对照；对账与主保护改走
    `artifacts.deliverable_paths`（唯一事实源）。保留函数是为让旧对照可复算 ——
    架构评估实测它对中文分号交付物只保护 0~1 个文件。
    """
    out = set()
    for s in data.get("steps") or []:
        raw = str(s.get("交付物", "") or "")
        for part in _SPLIT.split(raw):
            part = _BRACKET.sub("", part).strip().strip("`\"'")
            if not is_file_like(part):
                continue
            cand = Path(part)
            if not cand.is_absolute():
                cand = base / part
            try:
                out.add(cand.resolve())
            except OSError:
                continue
    return out


def deliverable_paths(data: dict, base: Path) -> set:
    """把 plan.yaml 所有步骤的 `交付物` 解析成绝对路径集合（保护清单的第一优先级）。

    v4.51.4 / 架构评估 P0-2 起委托 `artifacts.deliverable_paths` —— 与 `checks.py` 的
    交付物对账同一套切分口径（中文分号、带空格全角斜杠、花括号与对账一致）。
    模块不可用时退回旧口径（并受 HONOR_DELIVERABLE_PROTECTION 阴性对照钩子约束）。
    """
    if not HONOR_DELIVERABLE_PROTECTION:
        return set()
    if _artifacts is not None:
        return _artifacts.deliverable_paths(data, base)
    return legacy_deliverable_paths(data, base)


def manifest_protected(payload: dict) -> set:
    """从 `checks.py plan --json` 的 `artifacts` 清单取受保护文件（跨仓结构化契约）。"""
    out = set()
    arts = payload.get("artifacts") if isinstance(payload, dict) else None
    if not isinstance(arts, dict):
        return out
    for f in arts.get("files") or []:
        if not str(f).strip():
            continue
        try:
            out.add(Path(str(f)).resolve())
        except OSError:
            continue
    return out


def protected_paths(data: dict, base: Path, payload: dict | None = None) -> set:
    """清理保护集合：`checks.py plan --json` 的 artifacts 清单为主，本地解析仅兜底。

    v4.51.4 / 架构评估 P0-2：T3 门禁与清理保护**消费同一份结构化清单**
    （`payload["artifacts"]["files"]`），清理器不再自行二次解析 `交付物`。
    只有 payload 缺失或形态非法（直调 / 旧版 checks.py）才退回 `deliverable_paths()`。
    `HONOR_DELIVERABLE_PROTECTION` 阴性对照钩子必须同时作用在两条路上 ——
    撤掉后若仍能保住交付物，即假绿（S4 对照的判据）。
    """
    if not HONOR_DELIVERABLE_PROTECTION:
        return set()
    arts = payload.get("artifacts") if isinstance(payload, dict) else None
    if isinstance(arts, dict) and isinstance(arts.get("files"), list):
        return manifest_protected(payload)
    return deliverable_paths(data, base)

def referenced_paths(skill_root: Path) -> set:
    """被 SKILL.md / references/*.md 反引号引用、且指向 tasks/ 的路径（同 archive_tasks 口径）。"""
    out = set()
    docs = [skill_root / "SKILL.md", *sorted((skill_root / "references").glob("*.md"))]
    for doc in docs:
        if not doc.exists():
            continue
        try:
            text = doc.read_text(encoding="utf-8")
        except OSError:
            continue
        for ref in REF_PATTERN.findall(text):
            if ref.startswith("tasks/"):
                out.add((skill_root / ref).resolve())
    return out


# 「本任务记录文件引用的 tmp 路径」抽取口径（v4.14.1 新增）。
# 只认 `tmp/` 或 `tmp\` 起头、且不含空白/引号/括号/全角标点的连续片段 —— **刻意从宽**：
# 多保护一项的代价是「少删一个中间产物」（可重来），漏保护一项的代价是
# 「记录里出现悬空引用」（不可逆，且与「文档写着有、实际不在」同源）。
_TMP_REF_RE = re.compile(r"tmp[\\/][^\s`\"'()\[\]{}<>，,；;：:、）】]+")


def referenced_in_task(task_dir: Path) -> set:
    """被**本任务自身的记录文件**（任务根 `*.md`）引用、且落在本任务 `tmp/` 下的路径。

    v4.14.1 新增。此前 `referenced_paths()` 只扫**技能自己的** `SKILL.md`／`references/*.md` ——
    而最可能引用本任务 `tmp/` 证据的恰恰是任务自己的记录（`三件套记录.md`、`自检-*.md`…）。
    缺口后果：任务记录里的 `tmp/...` 引用在清理后全部变成**悬空引用**，
    且 `engine_v4130/`（旧版引擎对照副本）这类**可重放证据**会被一并清掉。
    """
    out = set()
    try:
        tmp_root = (task_dir / "tmp").resolve()
    except OSError:
        return out
    # ⚠️ 刻意**只扫任务根 `*.md`**：`plan.yaml` 的 `交付物` 字段已由 `deliverable_paths()` 单独覆盖，
    #    若再把它算作「记录引用」，两套保护就会**重叠** —— 撤掉交付物保护时该项仍被这套兜住，
    #    于是 S4 阴性对照（"撤掉后必须能删到"）**恒判假绿**，等于毁掉「交付物保护有牙齿」的唯一证据。
    #    （实测踩过：把 plan.yaml 一并纳入后 S4 立刻 FAIL。）结论：**新增保护面必须先查它与既有面的重叠**。
    for doc in sorted(task_dir.glob("*.md")):
        if not doc.is_file():
            continue
        try:
            text = doc.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for m in _TMP_REF_RE.findall(text):
            try:
                cand = (task_dir / m).resolve()
            except OSError:
                continue
            if cand == tmp_root or tmp_root in cand.parents:
                out.add(cand)
    return out


def check_triggers(data: dict, gate_runner) -> tuple[bool, list, list]:
    """T1/T2/T3 —— 三条机器可判定的前置条件。返回 (是否通过, 通过项, 拒绝理由)。"""
    okk, bad = [], []

    steps = data.get("steps") or []
    not_done = [str(s.get("id", "?")) for s in steps if str(s.get("状态", "")).strip() != "完成"]
    if not steps:
        bad.append("T1：plan.yaml 无 steps")
    elif not_done:
        bad.append(f"T1：仍有 {len(not_done)} 步未完成（步骤 {'/'.join(not_done)}）—— 任务未收尾")
    else:
        okk.append(f"T1：全部 {len(steps)} 步状态均为『完成』")

    meta = data.get("meta") or {}
    fuse = str(meta.get("熔断状态", "") or "").strip()
    if fuse not in FUSE_OK:
        bad.append(f"T2：熔断状态为『{fuse}』—— 已熔断任务须保留现场，清理被禁止")
    else:
        okk.append("T2：熔断状态正常（未熔断）")

    fused_steps = [str(s.get("id", "?")) for s in steps if str(s.get("状态", "")).strip() == "熔断"]
    if fused_steps:
        bad.append(f"T2：步骤 {'/'.join(fused_steps)} 状态为『熔断』—— 清理被禁止")

    if bad:
        return False, okk, bad

    passed, detail = gate_runner()
    if not passed:
        bad.append(f"T3：交付物对账未清零（{detail}）—— 清理必须在交付之后")
    else:
        okk.append(f"T3：交付物对账 FAIL=0（{detail}）")
    return (not bad), okk, bad


def _invoke_plan_json(plan_path: Path, base: Path, checks_py):
    """调 `checks.py plan --base <base> --phase pre-clean --json`，严格校验结构化协议。

    返回 `(payload | None, detail)`。任何不符一律 fail-closed：
      · checks.py 缺失 / 调用异常 / stdout 不是合法 JSON；
      · 协议不是 `aiwf-result/1` v1，或 command/phase 不符；
      · `summary` 四计数与 `diagnostics` 条数/FAIL 数不自洽，`blocking` 非非负整数；
      · `plan.sha256` 与调用前/后文件 sha256 不一致（校验期间计划被改动）；
      · `exit_code` 与进程真实退出码不一致；
      · `artifacts` 清单协议不是 `aiwf-artifacts/1` v1 或字段缺失。

    v4.51.4 / 架构评估 P1-1：取代旧实现「在 plan 同目录生成临时副本补 `meta.清理` 再跑
    一次 + 正则读人读输出 `FAIL=`」的兼容措施 —— 不再二次执行、不依赖文本格式、
    不在任务目录留下探针文件。`pre-clean` 阶段仅允许尚未产生的 `meta.清理` 缺省，
    其余阻断规则与 `final` 完全一致。
    """
    def bad(msg: str):
        return None, f"checks.py 契约不符：{msg} → fail-closed"

    if not checks_py or not Path(checks_py).is_file():
        return None, "checks.py 缺失 → 门禁不可用（不可逆动作 fail-closed）"
    try:
        before = sha256(plan_path)
    except OSError as e:  # noqa: BLE001
        return None, f"plan.yaml 不可读（{type(e).__name__}）→ fail-closed"
    cmd = [sys.executable, str(checks_py), "plan", str(plan_path), "--base", str(base),
           "--phase", "pre-clean", "--json"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=180)
    except (OSError, subprocess.SubprocessError) as e:  # noqa: BLE001
        return None, f"checks.py 调用失败（{type(e).__name__}）→ fail-closed"
    try:
        payload = json.loads((p.stdout or "").strip())
    except (json.JSONDecodeError, ValueError) as e:
        msg = getattr(e, "msg", str(e))
        return None, f"checks.py 未返回结构化 JSON（{msg}）→ fail-closed"
    if not isinstance(payload, dict):
        return bad("顶层非对象")
    if payload.get("protocol") != GATE_PROTOCOL or payload.get("version") != GATE_VERSION:
        return bad(f"结果协议 {payload.get('protocol')!r}/{payload.get('version')!r}")
    if payload.get("command") != "plan" or payload.get("phase") != "pre-clean":
        return bad(f"命令/阶段 {payload.get('command')!r}/{payload.get('phase')!r}")
    summary = payload.get("summary")
    diags = payload.get("diagnostics")
    if not isinstance(summary, dict) or not isinstance(diags, list):
        return bad("summary/diagnostics 形态不符")
    try:
        counts = {k: int(summary.get(k, -1)) for k in ("OK", "FAIL", "SKIP", "WARN")}
    except (TypeError, ValueError):
        return bad("summary 计数非整数")
    if any(v < 0 for v in counts.values()) or sum(counts.values()) != len(diags):
        return bad("summary 与 diagnostics 条数不一致")
    total = summary.get("total")
    if isinstance(total, bool) or not isinstance(total, int) or total != len(diags):
        return bad(f"summary.total={total!r} 与 diagnostics 条数 {len(diags)} 不一致")
    if counts["FAIL"] != sum(1 for d in diags if isinstance(d, dict) and d.get("level") == "FAIL"):
        return bad("summary.FAIL 与 diagnostics 不一致")
    blocking = payload.get("blocking")
    if isinstance(blocking, bool) or not isinstance(blocking, int) or blocking < 0:
        return bad("blocking 字段非法")
    plan_info = payload.get("plan")
    try:
        after = sha256(plan_path)
    except OSError as e:  # noqa: BLE001
        return None, f"plan.yaml 复核不可读（{type(e).__name__}）→ fail-closed"
    if not isinstance(plan_info, dict) or plan_info.get("sha256") != before or after != before:
        return bad("计划在校验期间发生变化（sha256 不一致）")
    if payload.get("exit_code") != p.returncode:
        return bad(f"exit_code={payload.get('exit_code')!r} 与进程 rc={p.returncode} 不一致")
    arts = payload.get("artifacts")
    if (not isinstance(arts, dict) or arts.get("protocol") != MANIFEST_PROTOCOL
            or arts.get("version") != MANIFEST_VERSION
            or not isinstance(arts.get("files"), list)
            or not isinstance(arts.get("steps"), list)):
        return bad("artifacts 清单协议缺失或版本不符")
    ok = (p.returncode == 0 and payload.get("ok") is True
          and counts["FAIL"] == 0 and blocking == 0)
    if ok:
        return payload, f"预清理校验通过（FAIL=0，{len(diags)} 项诊断）"
    fail_bits = [f"{d.get('item')}：{str(d.get('note', ''))[:80]}"
                 for d in diags if isinstance(d, dict) and d.get("level") == "FAIL"]
    detail = f"FAIL={counts['FAIL']}，blocking={blocking}"
    if fail_bits:
        detail += "；" + "；".join(fail_bits[:2])
    return None, detail


def _gate_checks_py(plan_path: Path, base: Path, checks_py):
    """T3 门禁：调用 `checks.py plan --phase pre-clean --json` 并按协议判定。

    返回 `runner()`；`runner.cache["payload"]` 保存本次结构化结果（保护清单从此取），
    使 T3 与后续保护集合消费**同一份**清单（消除重复解析与人读文本依赖）。
    """
    cache: dict = {}

    def runner():
        payload, detail = _invoke_plan_json(plan_path, base, checks_py)
        if payload is None:
            return False, detail
        cache["payload"] = payload
        return True, detail

    runner.cache = cache
    return runner


def trash_channel() -> tuple:
    """探测可恢复删除通道。返回 (通道名或 None, 说明)。

    ⚠️ 诚实边界：无法机器证明文件「确实进了回收站」。本函数只判断**通道是否存在**。
       本机实测：会话侧 `PYTHONPATH` 注入的 shim 会把 `shutil.rmtree` 导向回收站
       （见 checks_core.py v3.4.0/P1 的实测注释），但它**只劫持 rmtree，不劫持 unlink**。
       故本脚本目录删除可走回收站，而"精细模式"下的单文件删除不可恢复 —— 后者被单独标注。
    """
    try:
        import send2trash  # noqa: F401,PLC0415
        return "send2trash", "已安装 send2trash（文件与目录均可恢复）"
    except ImportError:
        pass
    pp = os.environ.get("PYTHONPATH", "")
    if "cli" in pp and "shim" in pp:
        return "shim-rmtree", "会话 shim 存在：**目录**删除走回收站；**单文件**删除不走（不可恢复）"
    return None, "未检测到可恢复删除通道（既无 send2trash，也无 shim）"


def collect(tmp_dir: Path, protected: set, task_dir: Path, skill_root: Path) -> tuple:
    """返回 (待删顶层项, 受保护而保留项)。仅扫 tmp_dir 一棵树；可删的整棵子树合并为一项。"""
    keep = []
    if not tmp_dir.is_dir():
        return [], keep
    refs = referenced_paths(skill_root) | referenced_in_task(task_dir)
    items = list(tmp_dir.rglob("*"))

    def why(p: Path):
        try:
            ap = p.resolve()
        except OSError:
            return None
        if ap in protected:
            return "交付物（`交付物` 字段登记）"
        if p.name in PROTECT_NAMES or any(p.name.endswith(s) for s in PROTECT_SUFFIXES):
            return "保护名单（留痕/证据文件）"
        if ap in refs:
            return "被技能手册或本任务记录引用"
        if ap == SELF or ap == task_dir:
            return "脚本自身或任务目录"
        return None

    prot = {p: w for p in items if (w := why(p))}
    prot_dirs = set()
    for p in prot:
        prot_dirs.update(a for a in p.parents if a != tmp_dir and tmp_dir in a.parents or a.parent == tmp_dir)

    kill = []

    def walk(p: Path):
        if p in prot:
            keep.append((p, prot[p]))
            return
        if p.is_dir():
            if p not in prot_dirs:
                kill.append(p)          # 整棵子树都可删 → 合并为一项
            else:
                for c in sorted(p.iterdir()):
                    walk(c)
            return
        kill.append(p)

    for c in sorted(tmp_dir.iterdir()):
        walk(c)
    return kill, keep


def measure(items: list) -> tuple:
    n = b = 0
    for p in items:
        try:
            if p.is_file():
                n += 1; b += p.stat().st_size
            elif p.is_dir():
                for q in p.rglob("*"):
                    if q.is_file():
                        n += 1; b += q.stat().st_size
        except OSError:
            pass
    return n, b


def remove_path(p: Path, channel, allow_hard: bool) -> tuple:
    """删除单项。占用类失败退避重试 1 次。返回 (成功, 走哪条通道)。"""
    if channel is None and not allow_hard and p.is_file():
        return False, "无可恢复通道且未加 --no-trash（fail-closed，未删除）"
    for attempt in (1, 2):
        try:
            if channel == "send2trash":
                from send2trash import send2trash  # noqa: PLC0415
                send2trash(str(p))
            elif p.is_dir():
                shutil.rmtree(p)            # shim 环境下属可恢复通道
            else:
                p.unlink()
            return True, channel or "unlink(不可恢复)"
        except OSError as e:
            if attempt == 2:
                return False, f"{type(e).__name__}: {e}"
            time.sleep(0.4)                 # 句柄未释放：退避一次再试
    return False, "未知失败"


def write_manifest(task_dir: Path, snaps: list) -> Path:
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = task_dir / f"清理清单-{ts}.txt"
    lines = [f"# 清理清单 —— {task_dir.name}",
             f"# 时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
             "# 用途：删除是不可逆动作，本清单是「删了什么」的永久证据（sha256 可复核）。",
             f"# 条目：{len(snaps)}", ""]
    lines += [f"{h}  {size:>9}  {rel}" for rel, size, h in snaps]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def gate_ok(plan_path: Path, base: Path, checks_py):
    return _gate_checks_py(plan_path, base, checks_py)()


def main_clean(args) -> int:
    yaml = _load_yaml()
    if yaml is None:
        return 2
    plan_path = resolve_plan(args.plan)
    if plan_path is None:
        print(f"[拒绝] 找不到 plan.yaml：{args.plan}")
        return 2
    try:
        data = yaml.safe_load(plan_path.read_text(encoding="utf-8")) or {}
    except Exception as e:  # noqa: BLE001
        print(f"[拒绝] plan.yaml 不可解析：{e}")
        return 2

    meta = data.get("meta") or {}
    task_dir = plan_path.parent
    skill_root = SELF.parent.parent
    base = Path(args.base).resolve() if args.base else Path(str(meta.get("工作区根", "") or Path.cwd())).resolve()
    tmp_dir = task_dir / "tmp"
    checks_py = Path(args.checks_py) if args.checks_py else (skill_root / "scripts" / "checks.py")

    print("任务产物清理报告    " + datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print(f"任务目录：{task_dir}")
    print(f"工作区根：{base}")
    print(f"模式：{'APPLY（真实删除）' if args.apply else 'DRY-RUN（仅打印计划）'}")
    print("=" * 72)

    gate_runner = _gate_checks_py(plan_path, base, checks_py)
    passed, okk, bad = check_triggers(data, gate_runner)
    print("---- 触发条件（四条 AND）----")
    for x in okk:
        print(f"  [ OK ] {x}")
    for x in bad:
        print(f"  [FAIL] {x}")
    print()
    if not passed:
        print("[拒绝] 触发条件不满足，未做任何改动（fail-closed）。")
        return 2

    channel, chan_note = trash_channel()
    print("---- 删除通道 ----")
    print(f"  通道：{channel or '无'}")
    print(f"  说明：{chan_note}")
    print()

    protected = protected_paths(data, base, gate_runner.cache.get("payload"))
    protected |= {task_dir.resolve(), plan_path.resolve()}
    kill, keep = collect(tmp_dir, protected, task_dir, skill_root)

    print("---- 待清理（仅 tasks/<任务>/tmp/ 一棵树）----")
    if not kill:
        print("  （无）")
    for p in kill[:200]:
        try:
            rel = p.relative_to(task_dir)
            kin = "目录" if p.is_dir() else f"{p.stat().st_size:,} 字节"
        except OSError:
            rel, kin = p.name, "?"
        print(f"  · {rel}    {kin}")
    if len(kill) > 200:
        print(f"  … 另有 {len(kill) - 200} 项")
    nf, nb = measure(kill)
    print(f"  合计：{len(kill)} 个顶层项 / {nf} 个文件 / {nb:,} 字节")
    print()

    if keep:
        print("---- 受保护而保留（保护清单优先于删除清单）----")
        for p, why in keep:
            try:
                rel = p.relative_to(task_dir)
            except ValueError:
                rel = p
            print(f"  ✗ 保留 {rel}    —— {why}")
        print()

    if not args.apply:
        print("（DRY-RUN 结束，未删除任何文件。加 --apply 执行。）")
        return 0

    if not kill:
        print("[无操作] 无待清理项（幂等）。")
        return 0

    if channel is None and not args.no_trash:
        print("[拒绝] 未检测到可恢复删除通道，且未加 --no-trash —— 不可逆动作 fail-closed。")
        print("       出路：① 安装 send2trash；② 若确认接受不可恢复删除，显式加 --no-trash。")
        return 2

    snaps = []
    for p in kill:
        if p.is_file():
            snaps.append((str(p.relative_to(task_dir)).replace("\\", "/"), p.stat().st_size, sha256(p)))
        elif p.is_dir():
            for q in p.rglob("*"):
                if q.is_file():
                    snaps.append((str(q.relative_to(task_dir)).replace("\\", "/"), q.stat().st_size, sha256(q)))
    snaps.sort()
    manifest = write_manifest(task_dir, snaps)
    print(f"---- 已落快照 ----\n  {manifest.name}（{len(snaps)} 条，sha256 可复核）\n")

    print("---- 执行删除 ----")
    failures, done = [], []
    for p in kill:
        good, note = remove_path(p, channel, args.no_trash)
        try:
            rel = p.relative_to(task_dir)
        except ValueError:
            rel = p
        if good:
            done.append(p)
            print(f"  [ OK ] {rel}    ({note})")
        else:
            failures.append((p, note))
            print(f"  [FAIL] {rel}    —— {note}")
    print()

    print("---- 删后复核（双条件：删干净了 且 没删该留的）----")
    n_left = [p for p in kill if p.exists()]
    missing = []
    for p in protected:
        if p == task_dir.resolve() or p == plan_path.resolve():
            continue
        if p.exists():
            continue
        if p.name in PROTECT_NAMES or any(p.name.endswith(s) for s in PROTECT_SUFFIXES):
            continue                        # 保护名单里的文件本就不存在于 tmp/ 时不算误删
        missing.append(p)
    g_ok, g_detail = gate_ok(plan_path, base, checks_py)
    print(f"  待删项残留：{len(n_left)} 个")
    print(f"  交付物对账：{'PASS' if g_ok else 'FAIL'}（{g_detail}）")
    print(f"  [{'FAIL' if missing else ' OK '}] 交付物与留痕文件{'被误删：' + str(missing) if missing else '均完好'}")
    print()

    all_ok = not failures and not n_left and g_ok and not missing
    print(f"==== 结论：{'PASS' if all_ok else 'FAIL（本次清理未完成）'} ====")
    print(f"  已清理：{len(done)}/{len(kill)} 个顶层项 / {nf} 个文件 / {nb:,} 字节")
    print(f"  清单：{manifest.name}")
    for p, note in failures:
        print(f"  失败：{p} —— {note}")
    print("  ⚠️ 清理未完成**不影响已完成交付的有效性**，但不得被读成「工作区已干净」。")
    if all_ok:
        print()
        print("---- 请回填的清理登记（复制到 plan.yaml 的 meta 下；『状态』由你确认）----")
        print("  清理:")
        print('    状态: "已清理"')
        print(f'    清单: "{manifest.name}"')
        print(f"    文件数: {nf}")
        print(f"    字节数: {nb}")
        print("  · 本脚本**不自动回填** —— checks_core 明写「状态由执行者填写、机器只校验结构」。")
    return 0 if all_ok else 1


# ── selftest（含阴性对照：证明触发门禁与保护清单**都有牙齿**）────────────────
TASK_NAME = "夹具任务-2026-01-01"


def _fixture(root: Path, *, status="完成", fuse="", with_deliv_in_tmp=True,
             deliv_raw=None, extra_tmp=()) -> Path:
    """构造一个自洽的夹具任务目录 —— 必须能通过 checks.py plan（否则 T3 会正确地拦下它）。"""
    task = root / "tasks" / TASK_NAME
    (task / "tmp" / "sub").mkdir(parents=True, exist_ok=True)
    (task / "out").mkdir(parents=True, exist_ok=True)
    (task / "out" / "result.txt").write_text("最终输出\n", encoding="utf-8")
    (task / "tmp" / "scratch.py").write_text("print(1)\n", encoding="utf-8")
    (task / "tmp" / "sub" / "probe.txt").write_text("中间产物\n", encoding="utf-8")
    (task / "tmp" / "确认表.md").write_text("留痕\n", encoding="utf-8")          # 测保护名单
    for name, body in extra_tmp:
        (task / "tmp" / name).write_text(body, encoding="utf-8")
    (task / "tmp" / "refed_evidence.txt").write_text("被任务记录引用的证据\n", encoding="utf-8")
    # v4.14.1：任务根记录**引用** tmp 证据 ⇒ 该证据必须被保护（否则清理会让记录出现悬空引用）。
    #   ⚠️ 记录里**只**引用这一个文件 —— 若一并引用 `tmp/sub/probe.txt`，`sub/` 整棵会被保护，
    #   下面「S2 tmp/ 子目录一并清除」的断言就会（正确地）失败。
    (task / "记录.md").write_text("证据见 `tmp/refed_evidence.txt`。\n", encoding="utf-8")
    if with_deliv_in_tmp:
        (task / "tmp" / "declared_deliverable.md").write_text("被登记为交付物\n", encoding="utf-8")
    # ⚠️ 任务根**不放** trace.jsonl：那会启用「步骤闭环不变量（trace 自证）」判据而 FAIL。
    #    保护名单的测试在 tmp/ 内同样成立，无需借任务根的文件来测。
    deliv = f"tasks/{TASK_NAME}/out/result.txt"
    if with_deliv_in_tmp:
        deliv += f", tasks/{TASK_NAME}/tmp/declared_deliverable.md"
    if deliv_raw is not None:                       # S10/S11：精确控制 `交付物` 原文形态
        deliv = deliv_raw.replace("TASK", TASK_NAME)
    plan = (
        "meta:\n"
        "  任务: \"selftest 夹具\"\n"
        f"  工作区根: \"{root.as_posix()}\"\n"
        "  创建时间: \"2026-01-01 00:00\"\n"
        "  验证信号: \"夹具：out/result.txt 存在\"\n"
        # ⚠️ v4.14.0 起必须**显式声明层级**：本夹具不含任何 L2 全流程字段，
        #    不声明即「层级不明」⇒ 按 fail-closed 判 7 条 FAIL ⇒ T3 门禁
        #    「只数 FAIL」会（正确地）拦下它，整个 selftest 连带红 10 项。
        #    声明 L1 后由 flush_absent 走 L1 出口 ⇒ 汇成 1 条 SKIP、FAIL=0。
        "  任务层级: \"L1\"\n"
        "  复盘沉淀: \"无沉淀：本目录只是 selftest 夹具，没有可沉淀内容\"\n"
        f"  熔断状态: \"{fuse}\"\n"
        "steps:\n"
        "  - id: 1\n"
        "    做什么: \"产出结果\"\n"
        "    输入: \"无\"\n"
        "    预期产出: \"result.txt\"\n"
        "    验证方式: \"文件存在\"\n"
        f"    状态: {status}\n"
        f"    交付物: \"{deliv}\"\n"
    )
    (task / "plan.yaml").write_text(plan, encoding="utf-8")
    return task


def _run(task: Path, root: Path, apply=False, extra=(), script=SELF):
    cmd = [sys.executable, str(script), "clean", "--plan", str(task / "plan.yaml"),
           "--base", str(root), "--checks-py", str(SELF.parent / "checks.py")]
    if apply:
        cmd.append("--apply")
    cmd += list(extra)
    # 阴性对照会把本脚本复制到临时目录再改一行（`_tamper`）：变体脚本不在 scripts/ 下，
    # 需由 PYTHONPATH 提供随技能分发的 aiwf 包（真实调用环境里脚本就在 scripts/ 内）。
    env = dict(os.environ)
    prev = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(SELF.parent) + (os.pathsep + prev if prev else "")
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300, env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _tamper(dst: Path, *, kill_names=False, kill_deliv=False, kill_taskref=False) -> Path:
    """复制本脚本并按需撤掉一处保护 —— 阴性对照的核心：**撤掉后必须能删到受保护项**。"""
    text = SELF.read_text(encoding="utf-8")
    if kill_names:
        text = text.replace(
            'PROTECT_NAMES = {"plan.yaml", "trace.jsonl", "_metrics.jsonl", "确认表.md", "熔断报告.md"}',
            "PROTECT_NAMES = set()").replace(
            'PROTECT_SUFFIXES = ("报告.md",)', "PROTECT_SUFFIXES = ()")
    if kill_deliv:
        text = text.replace("HONOR_DELIVERABLE_PROTECTION = True", "HONOR_DELIVERABLE_PROTECTION = False")
    if kill_taskref:
        # v4.14.1 新增保护面的阴性对照：只撤「本任务记录引用」这一半引用面。
        text = text.replace(
            "refs = referenced_paths(skill_root) | referenced_in_task(task_dir)",
            "refs = referenced_paths(skill_root)")
    dst.write_text(text, encoding="utf-8")
    return dst


def _seg(out: str, key: str) -> str:
    """取输出中 `---- <key>… ----` 到下一个 `----` 之间的正文。"""
    parts = out.split("----")
    for i, x in enumerate(parts):
        if key in x and i + 1 < len(parts):
            return parts[i + 1]
    return ""


def main_selftest() -> int:
    n_ok = n_bad = 0

    def case(name, cond, extra=""):
        nonlocal n_ok, n_bad
        if cond:
            n_ok += 1
            print(f"  [ OK ] {name}" + (f"  —— {extra}" if extra else ""))
        else:
            n_bad += 1
            print(f"  [FAIL] {name}" + (f"  —— {extra}" if extra else ""))

    with tempfile.TemporaryDirectory(prefix="aiwf_clean_") as td:
        R = Path(td)

        # ── S1/S2 正例：dry-run 不出手、--apply 真删且双条件成立、幂等
        r1 = R / "c1"; r1.mkdir()
        t1 = _fixture(r1)
        rc, out = _run(t1, r1)
        case("S1 dry-run 退出码 0", rc == 0, f"exit={rc}")
        case("S1 未删除任何文件", (t1 / "tmp" / "scratch.py").exists())
        case("S1 保护名单项不出现在待删清单", "确认表.md" not in _seg(out, "待清理"), "")
        case("S1 交付物不出现在待删清单", "declared_deliverable.md" not in _seg(out, "待清理"))
        case("S1 保护项被显式列出并说明理由",
             "确认表.md" in _seg(out, "受保护") and "交付物" in _seg(out, "受保护"))
        case("S1 本任务记录引用的 tmp 项不出现在待删清单",
             "refed_evidence.txt" not in _seg(out, "待清理"))

        r2 = R / "c2"; r2.mkdir()
        t2 = _fixture(r2)
        rc, out = _run(t2, r2, apply=True, extra=("--no-trash",))
        case("S2 --apply 退出码 0", rc == 0, f"exit={rc}")
        case("S2 tmp/ 中间产物已清除", not (t2 / "tmp" / "scratch.py").exists())
        case("S2 tmp/ 子目录一并清除", not (t2 / "tmp" / "sub").exists())
        case("S2 交付物仍在", (t2 / "out" / "result.txt").exists())
        case("S2 tmp 内的交付物仍在（交付物优先于容器约定）", (t2 / "tmp" / "declared_deliverable.md").exists())
        case("S2 tmp 内的保护名单项仍在", (t2 / "tmp" / "确认表.md").exists())
        case("S2 本任务记录引用的 tmp 项仍在（防记录悬空引用）",
             (t2 / "tmp" / "refed_evidence.txt").exists())
        case("S2 生成了清理清单", bool(list(t2.glob("清理清单-*.txt"))))
        rc2, out2 = _run(t2, r2, apply=True, extra=("--no-trash",))
        case("S2 幂等：重跑报无待清理项", rc2 == 0 and "无操作" in out2, f"exit={rc2}")

        # ── S3/S4 阴性对照：撤掉保护 → 必须能删到受保护项（否则保护是"假的"）
        r3 = R / "c3"; r3.mkdir()
        tp = _tamper(R / "tamper_names.py", kill_names=True)
        t3 = _fixture(r3)
        rc, out = _run(t3, r3, apply=True, extra=("--no-trash",), script=tp)
        gone3 = not (t3 / "tmp" / "确认表.md").exists()
        case("S3 阴性对照（撤掉 PROTECT_NAMES）→ 保护名单项被删除",
             gone3,
             "撤掉后已删掉 ⇒ 该保护确实由该名单实现（非假绿）" if gone3
             else "撤掉后仍删不掉 ⇒ 该保护不是它实现的（假绿）")

        r4 = R / "c4"; r4.mkdir()
        td2 = _tamper(R / "tamper_deliv.py", kill_deliv=True)
        t4 = _fixture(r4)
        rc, out = _run(t4, r4, apply=True, extra=("--no-trash",), script=td2)
        gone4 = not (t4 / "tmp" / "declared_deliverable.md").exists()
        case("S4 阴性对照（撤掉交付物保护）→ tmp 内的交付物被删除",
             gone4,
             "撤掉后已删掉 ⇒ 该保护确实由交付物清单实现（非假绿）" if gone4
             else "撤掉后仍删不掉 ⇒ 该保护不是它实现的（假绿）")

        r4b = R / "c4b"; r4b.mkdir()
        tt = _tamper(R / "tamper_taskref.py", kill_taskref=True)
        t4b = _fixture(r4b)
        rc, out = _run(t4b, r4b, apply=True, extra=("--no-trash",), script=tt)
        gone4b = not (t4b / "tmp" / "refed_evidence.txt").exists()
        case("S4b 阴性对照（撤掉任务记录引用保护）→ 被引用项被删除",
             gone4b,
             "撤掉后已删掉 ⇒ 该保护确实由本任务记录引用实现（非假绿）" if gone4b
             else "撤掉后仍删不掉 ⇒ 该保护不是它实现的（假绿）")

        # ── S5/S6 阴性对照：触发条件不满足 → 拒绝且不动手
        r5 = R / "c5"; r5.mkdir()
        t5 = _fixture(r5, status="进行中")
        rc, out = _run(t5, r5, apply=True, extra=("--no-trash",))
        case("S5 阴性对照（有步骤未完成）→ 拒绝 exit 2", rc == 2 and "T1" in out, f"exit={rc}")
        case("S5 拒绝时未删除任何文件", (t5 / "tmp" / "scratch.py").exists())

        r6 = R / "c6"; r6.mkdir()
        t6 = _fixture(r6, fuse="已熔断")
        rc, out = _run(t6, r6, apply=True, extra=("--no-trash",))
        case("S6 阴性对照（熔断状态=已熔断）→ 拒绝 exit 2", rc == 2 and "T2" in out, f"exit={rc}")
        case("S6 拒绝时未删除任何文件", (t6 / "tmp" / "scratch.py").exists())

        # ── S7 单元：T3 门禁的两种输入
        sys.path.insert(0, str(SELF.parent))
        try:
            import cleanup_task as _ct  # noqa: PLC0415
            data = {"meta": {"熔断状态": ""}, "steps": [{"id": 1, "状态": "完成"}]}
            ok1, _, bad1 = _ct.check_triggers(data, lambda: (False, "FAIL=1"))
            ok2, _, bad2 = _ct.check_triggers(data, lambda: (True, "FAIL=0"))
            case("S7 T3：对账未清零即拒绝", (not ok1) and any("T3" in b for b in bad1))
            case("S7 T3：对账清零才放行", ok2 and not bad2)
        except Exception as e:  # noqa: BLE001
            case("S7 T3 门禁可注入测试", False, f"{type(e).__name__}: {e}")
        finally:
            if str(SELF.parent) in sys.path:
                sys.path.remove(str(SELF.parent))

        # ── S8 幂等：tmp 目录整体不存在时 --apply 不报错
        r7 = R / "c7"; r7.mkdir()
        t7 = _fixture(r7, with_deliv_in_tmp=False)   # 交付物不在 tmp/ 里，删掉 tmp 不影响 T3
        shutil.rmtree(t7 / "tmp")
        rc, out = _run(t7, r7, apply=True, extra=("--no-trash",))
        case("S8 tmp 不存在时 --apply 幂等 exit 0", rc == 0 and "无操作" in out, f"exit={rc}")

        # ── S9 单元：结构化协议门禁（v4.51.4 / P1-1；取代旧的临时副本 + 文本 FAIL= 解析）
        #   用**桩脚本**模拟 checks.py 的各种返回形态，逐项证明协议校验 fail-closed。
        try:
            sys.path.insert(0, str(SELF.parent))
            import cleanup_task as _ct2  # noqa: PLC0415
            sd = R / "c_stub"; sd.mkdir(parents=True, exist_ok=True)
            stub = sd / "checks_stub.py"
            stub.write_text("""import hashlib, json, os, sys
from pathlib import Path

plan = Path(sys.argv[2])
mode = os.environ.get("STUB_MODE", "ok")
sha = hashlib.sha256(plan.read_bytes()).hexdigest()
if mode == "text":
    print("=== 结果：FAIL=0 ===")
    raise SystemExit(0)
fail = 1 if mode == "fail" else 0
rc = 1 if fail else 0
payload = {
    "protocol": "aiwf-result/1",
    "version": 1,
    "command": "plan",
    "phase": "pre-clean",
    "ok": fail == 0,
    "exit_code": rc,
    "summary": {"OK": 1 if fail == 0 else 0, "FAIL": fail, "SKIP": 0, "WARN": 0, "total": 1},
    "blocking": fail,
    "diagnostics": [{"seq": 1, "level": "FAIL" if fail else "OK",
                     "item": "meta.清理" if fail else "steps 非空",
                     "note": "清理登记缺省" if fail else "ok"}],
    "plan": {"path": str(plan), "sha256": sha, "task": "stub", "层级": "L2", "steps": 1},
    "artifacts": {"protocol": "aiwf-artifacts/1", "version": 1,
                  "base": str(plan.parent), "steps": [], "files": [],
                  "diagnostics": [], "blocking": []},
}
if mode == "proto":
    payload["protocol"] = "aiwf-result/0"
elif mode == "phase":
    payload["phase"] = "final"
elif mode == "sha":
    payload["plan"]["sha256"] = "0" * 64
elif mode == "sum":
    payload["summary"]["FAIL"] = 1
elif mode == "exit":
    payload["exit_code"] = 7
elif mode == "artifacts":
    payload["artifacts"]["protocol"] = "aiwf-artifacts/0"
elif mode == "escape":
    payload["summary"]["total"] = 5
print(json.dumps(payload, ensure_ascii=False))
raise SystemExit(rc)
""", encoding="utf-8")
            pl = sd / "plan.yaml"
            pl.write_text("meta:\n  任务层级: \"L2\"\n  熔断状态: \"\"\n"
                          "steps:\n  - id: 1\n    状态: 完成\n", encoding="utf-8")

            def _probe(mode):
                os.environ["STUB_MODE"] = mode
                runner = _ct2._gate_checks_py(pl, sd, stub)
                ok, detail = runner()
                return ok, detail, runner

            ok0, d0, r0 = _probe("ok")
            case("S9（阳性）结构化协议通过（FAIL=0）", ok0, d0)
            case("S9 通过时 cache 保存同一份 payload",
                 isinstance(r0.cache.get("payload"), dict)
                 and r0.cache["payload"].get("protocol") == "aiwf-result/1")
            bad_cases = [
                ("fail", "FAIL=1", "有 FAIL 即拒绝（T3 门禁未放宽）"),
                ("proto", "契约不符", "结果协议不符 → fail-closed"),
                ("phase", "命令/阶段", "阶段不符 → fail-closed"),
                ("sha", "sha256", "计划 sha 不符 → fail-closed"),
                ("sum", "summary", "summary.FAIL 与诊断不一致 → fail-closed"),
                ("exit", "exit_code", "退出码与进程实际 rc 不符 → fail-closed"),
                ("artifacts", "artifacts", "移交清单协议不符 → fail-closed"),
                ("escape", "summary", "汇总条数与诊断条数不符 → fail-closed"),
                ("text", "JSON", "仅人读文本输出 → 不再被接受"),
            ]
            for mode, needle, label in bad_cases:
                okb, db, rb = _probe(mode)
                case(f"S9（阴性）{label}", (not okb) and needle in db, f"{okb}/{db[:72]}")
                case(f"S9 {mode} 拒绝时不写 payload cache", "payload" not in rb.cache)
            os.environ.pop("STUB_MODE", None)

            fake = {"artifacts": {"protocol": "aiwf-artifacts/1", "version": 1, "steps": [],
                                  "files": [str(pl)], "diagnostics": [], "blocking": []}}
            got = _ct2.protected_paths({"steps": []}, sd, fake)
            case("S9 清理保护以 artifacts 清单为准（不二次解析 plan）",
                 pl.resolve() in got)
            got_fb = _ct2.protected_paths({"steps": [{"交付物": str(pl)}]}, sd, None)
            case("S9 payload 缺失时退回本地解析（兜底仍可用）",
                 got_fb == {pl.resolve()})
        except Exception as e:  # noqa: BLE001
            case("S9 协议门禁可注入测试", False, f"{type(e).__name__}: {e}")
        finally:
            if str(SELF.parent) in sys.path:
                sys.path.remove(str(SELF.parent))

        # ── S10 端到端回归：六种交付物分隔形态下，清理保护与对账必须同口径
        #   架构评估 2026-12-15 复现的 P0：旧清理器对 `；` / ` ／ ` / `{a,b}` 只保护 0~1 个，
        #   已登记交付物进了待清理清单；现保护清单取自 checks.py 的结构化 artifacts 清单。
        delim_variants = {
            "英文分号 ;": "tasks/TASK/out/result.txt; tasks/TASK/tmp/da.txt; tasks/TASK/tmp/db.txt",
            "中文顿号 、": "tasks/TASK/out/result.txt、tasks/TASK/tmp/da.txt、tasks/TASK/tmp/db.txt",
            "中文分号 ；": "tasks/TASK/out/result.txt；tasks/TASK/tmp/da.txt；tasks/TASK/tmp/db.txt",
            "带空格全角斜杠 ／": "tasks/TASK/out/result.txt ／ tasks/TASK/tmp/da.txt ／ tasks/TASK/tmp/db.txt",
            "花括号 {a,b}": "tasks/TASK/out/result.txt, tasks/TASK/tmp/d{a,b}.txt",
        }
        for idx, (label, raw) in enumerate(delim_variants.items()):
            rd = R / f"d{idx}"; rd.mkdir()
            td_ = _fixture(rd, with_deliv_in_tmp=False, deliv_raw=raw,
                           extra_tmp=(("da.txt", "a\n"), ("db.txt", "b\n")))
            rc, out = _run(td_, rd, apply=True, extra=("--no-trash",))
            keep_both = (td_ / "tmp" / "da.txt").exists() and (td_ / "tmp" / "db.txt").exists()
            case(f"S10 {label}：--apply 成功且两个交付物均保留", rc == 0 and keep_both,
                 f"exit={rc} keep={keep_both}")
            case(f"S10 {label}：普通中间文件仍被清除",
                 not (td_ / "tmp" / "scratch.py").exists())

        # ── S11 端到端：换行分隔未声明 ⇒ 解析层歧义阻断 ⇒ 清理必须拒绝（fail-closed）
        rn = R / "nl"; rn.mkdir()
        tn = _fixture(rn, with_deliv_in_tmp=False,
                      deliv_raw="tasks/TASK/tmp/da.txt\\ntasks/TASK/tmp/db.txt",
                      extra_tmp=(("da.txt", "a\n"), ("db.txt", "b\n")))
        rc, out = _run(tn, rn, apply=True, extra=("--no-trash",))
        case("S11 换行分隔交付物：歧义阻断 → 清理拒绝 exit 2", rc == 2, f"exit={rc}")
        case("S11 拒绝时未删除任何文件",
             (tn / "tmp" / "da.txt").exists() and (tn / "tmp" / "scratch.py").exists())

        # ── S12 真 checks.py：--json 协议字段与阶段上下文的判定分档
        r8 = R / "c8"; r8.mkdir()
        t8 = _fixture(r8)
        p_json = subprocess.run(
            [sys.executable, str(SELF.parent / "checks.py"), "plan", str(t8 / "plan.yaml"),
             "--base", str(r8), "--phase", "pre-clean", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        try:
            pay = json.loads(p_json.stdout)
        except (json.JSONDecodeError, ValueError):
            pay = {}
        file_set = set()
        if isinstance(pay.get("artifacts"), dict):
            for f in pay["artifacts"].get("files") or []:
                try:
                    file_set.add(Path(f).resolve())
                except OSError:
                    pass
        want_files = {(t8 / "out" / "result.txt").resolve(),
                      (t8 / "tmp" / "declared_deliverable.md").resolve()}
        case("S12 checks.py plan --json 协议与清单字段齐备",
             p_json.returncode == 0 and pay.get("protocol") == "aiwf-result/1"
             and pay.get("version") == 1 and pay.get("command") == "plan"
             and pay.get("phase") == "pre-clean" and pay.get("ok") is True
             and isinstance(pay.get("summary"), dict) and isinstance(pay.get("diagnostics"), list)
             and isinstance(pay.get("artifacts"), dict)
             and pay["artifacts"].get("protocol") == "aiwf-artifacts/1"
             and want_files <= file_set,
             f"exit={p_json.returncode} files={len(file_set)}")
        try:
            sys.path.insert(0, str(SELF.parent))
            import checks_core as _cc  # noqa: PLC0415
            import checks_judges as _cj  # noqa: PLC0415
            _cc.results.clear()
            _cj.reset_absent()
            _cj.set_exempt_context("selftest", [])
            _cj.set_cleanup_phase("final")
            _cj._check_cleanup({"任务层级": "L2"})
            fin_res = list(_cc.results)
            _cc.results.clear()
            _cj.set_cleanup_phase("pre-clean")
            _cj._check_cleanup({"任务层级": "L2"})
            pre_res = list(_cc.results)
            _cc.results.clear()
            _cj._check_cleanup({"任务层级": "L2", "清理": "非法值"})
            bad_res = list(_cc.results)
            case("S12 阶段上下文：final 下 L2 缺 meta.清理 → FAIL",
                 any(r[0] == "FAIL" for r in fin_res))
            case("S12 阶段上下文：pre-clean 下同输入 → SKIP（不判缺口）",
                 all(r[0] != "FAIL" for r in pre_res)
                 and any(r[0] == "SKIP" and "pre-clean" in r[2] for r in pre_res))
            case("S12 pre-clean 不放宽已填写清理登记的合法性校验",
                 any(r[0] == "FAIL" for r in bad_res))
            _cj.set_cleanup_phase("final")
            _cc.results.clear()
        except Exception as e:  # noqa: BLE001
            case("S12 阶段判据可单测", False, f"{type(e).__name__}: {e}")
        finally:
            if str(SELF.parent) in sys.path:
                sys.path.remove(str(SELF.parent))

    print()
    print(f"==== selftest：{n_ok}/{n_ok + n_bad} 通过，FAIL={n_bad} ====")
    return 0 if n_bad == 0 else 1


def main() -> None:
    ap = argparse.ArgumentParser(description="任务产物清理（默认 dry-run）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("clean", help="清理某任务的中间产物（默认 dry-run，--apply 才删）")
    p.add_argument("--plan", required=True, help="plan.yaml 路径或任务目录")
    p.add_argument("--base", default="", help="相对路径解析基准（默认取 plan 的 meta.工作区根）")
    p.add_argument("--apply", action="store_true", help="真正执行删除（默认只打印计划）")
    p.add_argument("--no-trash", action="store_true",
                   help="显式接受不可恢复删除（无回收站通道时的唯一出路；默认 fail-closed 拒绝）")
    p.add_argument("--checks-py", default="", help="checks.py 路径（默认取技能自带）")

    sub.add_parser("selftest", help="内置自检（含阴性对照）")

    args = ap.parse_args()
    if args.cmd == "selftest":
        raise SystemExit(main_selftest())
    raise SystemExit(main_clean(args))


if __name__ == "__main__":
    main()
