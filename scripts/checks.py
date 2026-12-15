# -*- coding: utf-8 -*-
"""ai-workflow 校验器（CLI 入口，v5.0.0 起为薄入口）。

分层：`contracts ← domain ← validation ← application ← 本文件`。
  · `scripts/aiwf/contracts/specs.py`     —— 判据常量单一事实源
  · `scripts/aiwf/validation/*`           —— 判据（返回 `list[Diagnostic]`）与运行态（context/engine）
  · `scripts/aiwf/application/check_plan` —— `plan` 校验编排
  · `scripts/aiwf/application/check_skill`—— `skill` 自检编排
  · `scripts/aiwf/application/lifecycle`  —— 参数树 / 结果输出 / `gendocs` / `plan --json`
本文件只做：sys.path 引导 → 子命令分派（调用 `checks_cmds` 的 status/mark/decide/revise/selftool/trace/
checkpoint/metrics）→ 结果输出裁决；并保留 `from checks_core import *` 与全部既有名字的兼容转出
（`gate.py` / `guard_constants.py` / 夹具 / 外部脚本按路径加载本文件取常量或判据函数）。

**CLI 用法与输出与拆分前完全一致**（已由新旧逐字对比验证）。
"""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__))
if _HERE not in _sys.path:
    _sys.path.insert(0, _HERE)

import argparse  # noqa: F401
import contextlib  # noqa: F401
import hashlib  # noqa: F401
import io  # noqa: F401
import json  # noqa: F401
from pathlib import Path

import artifacts  # noqa: E402,F401 —— 交付物统一解析（v4.51.4；与 checks_core/cleanup × CLI 共享）
from aiwf.contracts import ContractError  # noqa: E402,F401 —— 契约缺失/坏 JSON（调用方 fail-closed）
from aiwf.contracts.diagnostics import DiagnosticCollector  # noqa: E402,F401 —— 诊断统一排序/渲染（v4.53.0 / P1-3）
from aiwf.application import docgen as _docgen  # noqa: E402,F401 —— 契约表 → 文档生成块（v4.52.0 / P1-2）
from aiwf.validation import context as _vctx  # noqa: E402,F401 —— 单次运行上下文（v4.52.0 / P1-3）
from aiwf.validation import package as _vpackage  # noqa: E402,F401 —— 包模块清单对账（v4.53.0 / P1-3）

# v5.0.0：三类编排出 application 层（本文件只保留分派与兼容转出）
from aiwf.application.check_plan import (  # noqa: E402
    PLAN_RESULT_PROTOCOL,
    PLAN_RESULT_VERSION,
    _check_plan_body,
    check_plan,
    plan_result_payload as _plan_result_payload,
)
from aiwf.application.check_skill import (  # noqa: E402
    MODE_CONTRACT_PROTOCOL,
    MODE_CONTRACT_VERSION,
    CARD_REQUIRED_FIELDS,
    CARDS_DOC_REL,
    VIS_CLOSED_VALUE,
    VIS_FM_KEY,
    _check_aiwf_package,
    _check_docgen_sync,
    _check_entry_budget,
    _check_metrics_idempotent,
    _check_mode_contracts,
    _check_result_contract,
    _check_version_alignment,
    _check_visibility,
    _vis_configured,
    _vis_has_fm_flag,
    _vis_homes,
    _vis_label,
    _vis_overrides,
    _vis_states,
    check_skill,
)
from aiwf.application.lifecycle import (  # noqa: E402
    build_parser,
    cmd_gendocs,
    emit_results as _emit_results,
    run_plan_json,
)

from checks_core import *          # noqa: F401,F403 —— 常量与通用工具（含 INFRA_EXCEPTIONS / CODE_EXT / SELFTOOL_KEYS）
from checks_core import (          # noqa: F401 —— 下划线开头的模块级变量，`import *` 不导出，显式补齐
    _BARE_CELL,
    _DECL_BEGIN,
    _DECL_END,
    _SELFTOOL_LEDGER_CACHE,
    _SEP_CELL,
    _TRACE_HINT,
)
from checks_parity import (  # noqa: F401
    _check_contract_rules,
    _check_humanize_parity,
    _check_parity,
    _check_thinking_band_source,
)
from checks_judges import (  # noqa: F401
    _check_aesthetic,
    _check_autonomy,
    _check_category_decl,
    _check_checkpoint,
    _check_cleanup,
    _check_closure,
    _check_knowrep,
    _check_entry_verdict,
    _check_fuse,
    _check_gate,
    _check_homework_sample,
    _check_homework_verdict,
    _check_humanize,
    _check_irreversible,
    _check_learning_sample,
    _check_learning_verdict,
    _check_loop,
    _check_method_select,
    _check_method_select_sample,
    _check_model_tiers,
    _check_platform,
    _check_reflection_retry,
    _check_retrieval_sample,
    _check_retrieval_verdict,
    _check_scope,
    _check_selftools,
    _check_stage_gates,
    _check_thinking_sample,
    _check_thinking_verdict,
    _check_user_release,
    flush_absent,
    reset_absent,
    reset_exempt_caches,
    set_cleanup_phase,
    set_exempt_context,
)
from checks_cmds import (  # noqa: F401
    cmd_checkpoint,
    cmd_decide,
    cmd_mark,
    cmd_metrics,
    cmd_revise,
    cmd_selftool,
    cmd_status,
    cmd_trace,
)
from checks_core import (  # noqa: F401
    DEFAULT_SKILL_DIR,
    MARKS,
    PLAN_META_REQUIRED,
    PLAN_STEP_REQUIRED,
    REF_EXTERNAL_PREFIXES,
    REF_PATTERN,
    REF_PLACEHOLDER,
    REF_WHITELIST,
    TEMPLATE_FIELDS,
    VALID_FUSE,
    VALID_STATUS,
    VALID_TRACE_OUTCOMES,
    VALID_TRIGGER,
    _frontmatter,
    _require_yaml,
    _resolve,
    audit_step,
    fail,
    ok,
    result_line,
    results,
    skip,
    warn,
)


def _check_skill(skill_dir: Path) -> int:
    """入口注入：把 `checks_parity` 四组口径守卫与 `cmd_metrics` 交给 application 层编排。"""
    return check_skill(
        skill_dir,
        parity=_check_parity,
        contract_rules=_check_contract_rules,
        thinking_band=_check_thinking_band_source,
        humanize_parity=_check_humanize_parity,
        metrics_cmd=cmd_metrics,
    )


def main() -> None:
    ap = build_parser()
    args = ap.parse_args()
    if args.cmd == "skill":
        code = _check_skill(Path(args.skill_dir))
        name = "技能自检"
    elif args.cmd == "gendocs":
        code = cmd_gendocs(Path(args.skill_dir), args.check)
        name = "文档生成"
    elif args.cmd == "visibility":
        _check_visibility(Path(args.skills_dir), [Path(h) for h in args.home] if args.home else None)
        code = 0
        name = "可见性比对"
    elif args.cmd == "plan":
        if args.json:
            return run_plan_json(Path(args.target), Path(args.base), args.phase)
        code = check_plan(Path(args.target), Path(args.base), args.phase)
        name = "计划对账"
    elif args.cmd == "status":
        code = cmd_status(Path(args.workspace), args.archive_days, args.max_tasks, args.light)
        name = "任务总览"
    elif args.cmd == "mark":
        code = cmd_mark(Path(args.plan), args.step_id, args.status, args.fuse,
                        args.batch, args.no_trace)
        name = "状态更新"
    elif args.cmd == "decide":
        code = cmd_decide(Path(args.plan), args.point, args.basis, args.capability, args.choice, args.from_method_select)
        name = "决策留痕"
    elif args.cmd == "revise":
        code = cmd_revise(Path(args.plan), args.trigger, args.change, args.unchanged)
        name = "计划修订"
    elif args.cmd == "selftool":
        code = cmd_selftool(Path(args.plan), args.name, args.purpose, args.scenario, args.repo)
        name = "自研工具登记"
    elif args.cmd == "trace":
        code = cmd_trace(Path(args.plan), args.step, args.action, args.command,
                         args.result, args.elapsed, args.replay, args.note, args.attempt,
                         args.duration_ms, args.outcome, args.retries, args.tokens,
                         args.round_no)
        name = "执行 trace"
    elif args.cmd == "checkpoint":
        code = cmd_checkpoint(Path(args.plan), args.step_id, args.note,
                              args.no_resume, Path(args.base))
        name = "检查点"
    else:  # metrics
        code = cmd_metrics(Path(args.plan), args.finalize)
        name = "指标沉淀"

    if args.cmd in ("skill", "plan", "visibility", "gendocs"):
        return _emit_results(f"=== ai-workflow {name} ===", summary=True, code=code)
    else:  # status / mark：表格/明细已即时打印，这里只回显结果行（status 的熔断汇总行在此可见）
        return _emit_results(None, summary=False, code=code)


if __name__ == "__main__":
    raise SystemExit(main())
