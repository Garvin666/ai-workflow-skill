# -*- coding: utf-8 -*-
"""checks 判据层：plan / skill 的各类 _check_* 判据

由 `scripts/checks.py` 拆分而来（v4.4.2 结构与可维护性优化，行为不变）。
依赖方向：core ← parity ← judges ← cmds ← entry（严格单向，无循环）。
"""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__))
if _HERE not in _sys.path:
    _sys.path.insert(0, _HERE)

import argparse
import ast
import hashlib
import json
import py_compile
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from checks_parity import (  # noqa: F401
    _p_category_decl,
    _resolve_sources,
    _scan_category_tables,
)
from checks_core import (  # noqa: F401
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
    CLEANUP_COUNT_KEYS,
    CLEANUP_KEY,
    CLEANUP_MANIFEST_KEY,
    CLEANUP_REQUIRED,
    CLEANUP_STATES,
    CATEGORY_SOURCES,
    KNOWREP_ARCHIVE_ROOT,
    KNOWREP_KEY,
    KNOWREP_PROJECT_KEY,
    KNOWREP_REASON_KEY,
    KNOWREP_REPORT_KEY,
    KNOWREP_REQUIRED,
    KNOWREP_STATES,
    DECISION_KEYS,
    ENTRY_DIMS,
    ENTRY_KEY,
    ENTRY_REQUIRED,
    FIELD_EXEMPT_BASIS_KEY,
    FIELD_EXEMPT_BLOCKED,
    FIELD_EXEMPT_KEY,
    FIELD_EXEMPT_VERDICT,
    FIELD_EXEMPTABLE,
    FUSE_REPORT,
    FUSE_SECTIONS,
    HOMEWORK_DIMS,
    HOMEWORK_KEY,
    HOMEWORK_MODES,
    HOMEWORK_REQUIRED,
    HOMEWORK_SAMPLE_BAND,
    HUMANIZE_DIMS,
    HUMANIZE_EXEMPT_PLACEHOLDER,
    HUMANIZE_KEY,
    HUMANIZE_REQUIRED,
    HUMANIZE_RUBRIC_DEFAULT,
    HUMANIZE_TEXT_EXT,
    HUMANIZE_TOOL,
    HUMANIZE_VERDICTS,
    INFRA_EXCEPTIONS,
    LEGACY_EXEMPT_BASIS_KEY,
    LEGACY_EXEMPT_DATE_KEY,
    LEGACY_EXEMPT_FIELDS_KEY,
    LEGACY_EXEMPT_FILE,
    LEGACY_EXEMPT_ITEM_NAMES,
    LEGACY_EXEMPT_LIST_KEY,
    IRREVERSIBLE_HINT,
    LEARNING_DIMS,
    LEARNING_KEY,
    LEARNING_KINDS,
    LEARNING_REQUIRED,
    LEARNING_SAMPLE_BAND,
    LOOP_AUTO_DEFAULTS,
    LOOP_AUTO_KEY,
    LOOP_EXEMPT_KEY,
    LOOP_EXEMPT_PLACEHOLDER,
    LOOP_KEY,
    LOOP_MAX_ROUNDS_DEFAULT,
    MAX_REVISIONS,
    METHOD_GAP_CLASSES,
    METHOD_KEY,
    METHOD_REQUIRED,
    METHOD_SAMPLE_BAND,
    PLAT_ALLOW_TOKEN,
    REVISION_KEYS,
    RETRIEVAL_KEY,
    RETRIEVAL_REQUIRED,
    RETRIEVAL_SAMPLE_BAND,
    RETRIEVAL_SOURCE_CLASSES,
    SCOPE_AUTH_KEY,
    SCOPE_HINT,
    SEDIMENT_TOKENS,
    SELFTOOL_KEYS,
    SELFTOOL_PENDING,
    SELFTOOL_PLACEHOLDER,
    STAGE2_SIGNAL_RE,
    STAGE2_STEP_RE,
    STAGE4_EXT,
    STAGE4_SIGNAL_RE,
    THINKING_AMEND_SIDES,
    THINKING_AXIS_EMPTY,
    THINKING_BANDS,
    THINKING_DIMS,
    THINKING_DIST_KEYS,
    THINKING_GOLD_MIN_ANNOTATED,
    THINKING_KEY,
    THINKING_LAYASTATUS,
    THINKING_MAIN_JUDGES,
    THINKING_NUOL_BAND,
    THINKING_PINNED_MODEL,
    THINKING_PROBE_KEYS,
    THINKING_REQUIRED,
    THINKING_SAMPLE_BAND,
    THINKING_VERDICTS,
    THINKING_VETO_AXES,
    VALID_CAPABILITY,
    VALID_CATEGORY,
    VALID_FUSE,
    VALID_MODEL_TIERS,
    VALID_REFLECT_TRIGGER,
    VALID_TERMINATION,
    VALID_TRIGGER,
    _DECL_BEGIN,
    _DECL_END,
    _DeclError,
    _PlatVisitor,
    _TRACE_HINT,
    _candidate_paths,
    _capability_ok,
    _frontmatter,
    _is_file_like,
    _norm_abs,
    _read_trace,
    _read_trace_records,
    _selftool_ledger,
    _selftool_marker_in,
    _selftool_registered,
    _selftool_scan_candidates,
    _sha256_file,
    _loop_auto_cfg,
    _loop_trigger_hits,
    _step_input_paths,
    _step_tokens,
    _task_dir,
    _under,
    _validate_loop_block,
    _validate_reflect_block,
    fail,
    ok,
    skip,
    warn,
)

# v4.53.0 / 架构评估 P1-3：判据分层迁移 —— 诊断收集器 / 内容工具子进程适配 /
#   缺省豁免与入口判定 / 检查点 / loop 的纯实现（本文件保留同名兼容包装并转发诊断）。
from aiwf.contracts.diagnostics import Diagnostic  # noqa: F401
from aiwf.adapters import tools as _atools  # noqa: E402
from aiwf.validation import absent as _vabsent  # noqa: E402
from aiwf.validation import checkpoint as _vcheckpoint  # noqa: E402
from aiwf.validation import entry as _ventry  # noqa: E402
from aiwf.validation import loop as _vloop  # noqa: E402
from aiwf.validation import content as _vcontent  # noqa: E402
from aiwf.validation import plan_rules as _vplanrules  # noqa: E402
from aiwf.validation import verdicts as _vverdicts  # noqa: E402
from aiwf.validation import skill_rules as _vskillrules  # noqa: E402
from aiwf.validation import context as _vcontext  # noqa: E402
from aiwf.validation import engine as _vengine  # noqa: E402

# v5.0.0：上下文/缺省出口/结果转发统一在 `aiwf.validation.engine`（状态归 context.state）
_ABSENT_RULES = _vengine.ABSENT_RULES
set_cleanup_phase = _vengine.set_cleanup_phase
set_exempt_context = _vengine.set_exempt_context
_legacy_ledger = _vengine.legacy_ledger
reset_exempt_caches = _vengine.reset_exempt_caches
reset_absent = _vengine.reset_absent
flush_absent = _vengine.flush_absent
_route_absent_diags = _vengine.route_absent

# ---------------------------------------------------------------------------
# v4.13.0：整段缺省的分档出口（降噪 + 报覆盖率）
# v4.14.0：口径变硬 —— L2/层级不明 ⇒ 整段缺省**直接 FAIL**（用户拍板）；L1 ⇒ 仍汇成一条 SKIP
# ---------------------------------------------------------------------------
ABSENT = _vcontext.state.absent   # v5.0.0 收进上下文对象（兼容别名：原模块级 dict，由 flush_absent 统一汇总）


def _tier_is_l1(meta):
    """本计划是否**已显式声明**为 L1（委托 `aiwf.validation.absent.tier_is_l1`）。

    ⚠️ 缺层级信息 ⇒ False（**按 L2 处理**）：v4.14.0 起 L2 的整段缺省**直接 FAIL**。
    """
    return _vabsent.tier_is_l1(meta)


# ---------------------------------------------------------------------------
# v4.21.0：豁免粒度矩阵 —— 两条**独立于 L1** 的豁免读点
#   背景见checks_core.py同批常量块的注释（方案 §1.2/§3.4/§3.5）。
#   ⚠️⚠️ **三条防滥用约束，缺任一即为 fail-open 缺陷**：
#     1. 必须**产出 SKIP**，不得静默 return —— 否则该字段既不 FAIL 也不 SKIP，
#        从报告里彻底消失，这正是 `_absent` docstring 警告的「不是沉默」的反面；
#     2. 必须**校验客观依据**，不能只认自述串（护栏 G1/G4）；
#     3. **不得并进 `flush_absent` 聚合** —— 汇进去就分不清「不适用」与「已登记欠账」。
# ---------------------------------------------------------------------------

# 台账按base 缓存（同一份 plan 在一次 check_plan 里会被问 8 次；且文件读多��不必要）
_LEGACY_CACHE = _vcontext.state.legacy_cache  # v5.0.0 收进上下文（兼容别名）

# v4.21.0：本次 check_plan 的上下文（任务名 + steps），供 `_absent` 内部的两条豁免出口取用。
#   ⚠️ **刻意用模块级上下文，而不是给 8 个 `_check_*` 逐个加参数** ——
#     理由与既有的 `ABSENT`/`reset_absent` 同源：**豁免是横切关注点**，
#     让 8 个检查器各自透传两个与自身无关的参数只会把签名撑爆、且极易在新增检查器时漏传
#     （漏传 ⇒ 静默按「无依据」fail-closed —— 虽不假绿，但会让正当豁免莫名判红）。
#   ⚠️ 显式入参仍优先于上下文（夹具可直接调 `_absent` 做纯函数级对照）。
_EXEMPT_CTX = _vcontext.state.exempt_ctx  # v5.0.0 收进上下文（兼容别名）

# v4.51.4 / 架构评估 P1-1：校验阶段上下文（`final` 默认保留完整要求；`pre-clean` 仅豁免
#   「尚未产生的 `meta.清理` 登记缺省」这一项，其余判据照常执行）。
#   清理器的 T3 门禁此前靠「同目录生成临时 plan 副本补入 `清理: {状态: 未完成}` 再跑一次」
#   绕开循环依赖 —— 本上下文字段让该豁免成为显式阶段语义，取消临时副本与对人读文本的解析。
VALID_PLAN_PHASES = ("final", "pre-clean")







_DIAG_FORWARD = {"OK": ok, "FAIL": fail, "SKIP": skip, "WARN": warn}


def _forward(diags) -> None:
    """把判据返回的诊断列表按原顺序转发回 `checks_core` 结果列表（v4.53.0 / P1-3）。"""
    for d in diags:
        _DIAG_FORWARD[d.status](d.item, d.note)






def _stock_exempt(item, meta, task_name):
    """存量台账豁免（委托 `aiwf.validation.absent.stock_exempt`；命中 ⇒ 转发一条独立 SKIP）。"""
    d = _vabsent.stock_exempt(item, meta, task_name, _legacy_ledger(), _ABSENT_RULES)
    if d is None:
        return False
    _forward([d])
    return True


def _item_to_semantic(item):
    """`_absent` 的 item 名 → 语义键（委托 `aiwf.validation.absent.item_to_semantic`）。"""
    return _vabsent.item_to_semantic(item, _ABSENT_RULES)


def _decl_matches_evidence(sem, decl, meta, steps):
    """字段级豁免的客观依据核对（委托 `aiwf.validation.absent.decl_matches_evidence`）。"""
    return _vabsent.decl_matches_evidence(sem, decl, meta, steps, _ABSENT_RULES)


def _retrieval_signal(steps):
    """从 `steps[].验证方式` 抽检索类信号（委托 `aiwf.validation.absent.retrieval_signal`）。"""
    return _vabsent.retrieval_signal(steps)


def _field_exempt(item, meta, steps):
    """字段级适用性豁免（委托 `aiwf.validation.absent.field_exempt`；诊断转发回 core）。"""
    handled, diags = _vabsent.field_exempt(item, meta, steps, _ABSENT_RULES)
    _forward(diags)
    return handled




def _absent(item, note, meta, steps=None, task_name=""):
    """整段缺省时的**分档出口**（委托 `aiwf.validation.absent.route_absent`；v4.53.0 / P1-3）。

    分档语义原样保留（v4.14.0 起 L2 / 层级不明直接 FAIL；L1 汇入 `ABSENT` 由 `flush_absent`
    输出一条 SKIP；v4.21.0 两条前置豁免出口：存量台账、字段级适用性）。本函数为兼容包装：
    转发诊断到 core 结果列表；新判据（entry）直接返回诊断列表由调用侧转发。
    """
    _forward(_route_absent_diags(item, note, meta, steps, task_name))






def _check_fuse(meta: dict, steps: list, plan_path: Path) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_fuse(meta, steps, plan_path))

def _check_autonomy(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_autonomy(meta))

def _check_selftools(meta: dict, steps: list | None=None, base: Path | None=None) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_selftools(meta, steps, base))

def _check_scope(meta: dict, steps: list, base: Path) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_scope(meta, steps, base))


def _aesthetic_invoke(tool: Path, rubric: Path, css: Path, product: str, geom: Path | None = None,
                      scale_from: list | None = None):
    """实跑校验器，返回 `(exit, payload_or_None, raw)`（v4.53.0 委托 `aiwf.adapters.tools`）。

    **fail-closed**：任何异常都不当作通过（payload=None 由判据侧如实报 SKIP / FAIL）。
    `geom` / `scale_from` 缺省时不传对应参数 —— R1-R3 / G12-G13 由 `_check_aesthetic` 报未检测。
    """
    return _atools.aesthetic_invoke(tool, rubric, css, product, geom=geom, scale_from=scale_from)


def _check_aesthetic(meta: dict, steps: list | None = None, base: Path | None = None) -> None:
    """审美判据门禁（v4.54.0 委托 `aiwf.validation.content.check_aesthetic`；P1-3 收尾迁移）。

    规则、分支顺序、文案与豁免口径原样保留在 validation 层（本文件只做诊断转发）；
    v4.9.0 检查项 22 / v1.2.1 渲染层 / v1.5.0 刻度层的详细口径见 `aiwf/validation/content.py`。
    """
    _forward(_vcontent.check_aesthetic(meta, steps, base))


_aesthetic_css_deliverables = _vcontent.aesthetic_css_deliverables


def _humanize_invoke(tool: Path, rubric: Path, text: Path | None = None,
                     gate: bool = False, diff: tuple | None = None):
    """实跑去 AI 味校验器，返回 `(exit, payload_or_None, raw)`（v4.53.0 委托 `aiwf.adapters.tools`）。

    **fail-closed**：任何异常都不当作通过；`diff=(before, after)` 时走 `--diff-fidelity`。
    """
    return _atools.humanize_invoke(tool, rubric, text=text, gate=gate, diff=diff)


def _check_humanize(meta: dict, steps: list | None = None, base: Path | None = None) -> None:
    """文风判据门禁（v4.54.0 委托 `aiwf.validation.content.check_humanize`；P1-3 收尾迁移）。

    规则、分支顺序、文案与豁免口径原样保留在 validation 层；整段缺省分档（L2 FAIL / L1 汇入
    SKIP / 存量与字段豁免）经 `_route_absent_diags` 注入，由调用侧按原顺序转发回 core。
    """
    _forward(_vcontent.check_humanize(
        meta, steps, base,
        route_absent=lambda item, note, m: _route_absent_diags(item, note, m)))


def _check_category_decl(skill_dir: Path) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vskillrules.check_category_decl(skill_dir))


def _check_cleanup(meta: dict, plan_path: Path | None=None) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_cleanup(meta, plan_path, phase=_vcontext.state.cleanup_phase, route=_route_absent_diags))


def _check_knowrep(meta: dict, plan_path: Path | None=None) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_knowrep(meta, plan_path))


def _check_stage_gates(steps: list) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_stage_gates(steps))

def _check_model_tiers(steps: list) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_model_tiers(steps))

#: 兼容导出：检查点常量已迁入 `aiwf.validation.checkpoint`（单一事实源）。
CHECKPOINT_KEYS = _vcheckpoint.CHECKPOINT_KEYS
CHECKPOINT_FP = _vcheckpoint.CHECKPOINT_FP
CHECKPOINT_TIME = _vcheckpoint.CHECKPOINT_TIME


def _check_checkpoint(steps: list, base: Path) -> None:
    """检查点判据（v4.53.0 迁至 `aiwf.validation.checkpoint.check_checkpoint`；本函数为兼容包装）。

    判据返回诊断列表，由 `_forward` 按原顺序转发回 `checks_core`（行为/文案/分级不变）。
    """
    _forward(_vcheckpoint.check_checkpoint(steps, base))


def _check_irreversible(meta: dict, steps: list) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_irreversible(meta, steps))

def _check_user_release(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_user_release(meta))

def _check_entry_verdict(meta: dict) -> None:
    """v4.2.0：meta.入口判定 —— **可选字段，填了就必须合法**（v4.53.0 迁至 `aiwf.validation.entry`）。

    口径与 `_check_user_release` / `_check_reflection_retry` 同源（v4.14.0 起缺省判据）：
      * 整段缺省 → **FAIL**（L2 / 层级不明；显式 `任务层级: L1` 时汇成一条 SKIP；
        存量豁免台账与字段级适用性见 `references/data-model.md` §2.3）
      * 非映射 / 缺必填项 / 取值越界 → **FAIL**

    ⚠️ **它不是门禁**：`confidence` 由模型自填，**校准无法被机器证明**。
    本函数只做"结构合法"这一层；"类别选对了没"不在此判据射程内（类型合法 ≠ 判断正确）。
    """
    diags = _ventry.check_entry_verdict(
        meta,
        route=lambda item, note, meta_, steps_: _route_absent_diags(item, note, meta_, steps_),
        entry_key=ENTRY_KEY,
        entry_required=ENTRY_REQUIRED,
        valid_category=VALID_CATEGORY,
        entry_dims=ENTRY_DIMS,
    )
    _forward(diags)


def _check_method_select(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_method_select(meta, route=_route_absent_diags))

def _check_method_select_sample(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_method_select_sample(meta))

def _check_retrieval_verdict(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_retrieval_verdict(meta, route=_route_absent_diags))

def _check_retrieval_sample(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_retrieval_sample(meta))

def _check_homework_verdict(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_homework_verdict(meta, route=_route_absent_diags))

def _check_homework_sample(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_homework_sample(meta))

def _check_learning_verdict(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_learning_verdict(meta, route=_route_absent_diags))

def _check_learning_sample(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_learning_sample(meta))

def _check_thinking_verdict(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_thinking_verdict(meta, route=_route_absent_diags))

def _check_thinking_sample(meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vverdicts.check_thinking_sample(meta))

def _check_reflection_retry(meta: dict, steps: list) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_reflection_retry(meta, steps))

def _check_loop(meta: dict, steps: list, plan_path: Path) -> None:
    """步骤级 loop 判据（v4.53.0 迁至 `aiwf.validation.loop.check_loop`；本函数为兼容包装）。

    判据返回诊断列表，按原顺序转发；v4.53.0 起合并步骤的 trace 事件只计覆盖并标归属不明，
    单步计量（retry / 连续失败 / 时长）只认**单步绑定**事件（P2-1，单一源见 `aiwf.domain.trace`）。
    """
    _forward(_vloop.check_loop(meta, steps, plan_path))


def _check_closure(steps: list[dict], plan_path: Path, meta: dict) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vplanrules.check_closure(steps, plan_path, meta))

def _check_platform(skill_dir: Path) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vskillrules.check_platform(skill_dir))

def _check_gate(skill_dir: Path) -> None:
    """委托 `aiwf.validation` 判据（v5.0.0 迁移；文案/顺序/分级与迁移前逐条一致）。"""
    _forward(_vskillrules.check_gate(skill_dir))

