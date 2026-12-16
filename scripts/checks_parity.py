"""兼容 v5.0.1 的原导入路径。新代码请直接引用 aiwf.application.parity。"""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__))
if _HERE not in _sys.path:
    _sys.path.insert(0, _HERE)

import argparse
import ast
import py_compile
import tempfile
import time
from datetime import datetime
from aiwf.domain.plan_helpers import (  # noqa: F401
    _DeclError, _norm_cell, _norm_cell_full,
)
from aiwf.application.parity import (  # noqa: F401
    CLEANUP_STATES, CONTRACT_ENUM_CONSTANTS, ContractError, HOMEWORK_MODES,
    HUMANIZE_RUBRIC_DEFAULT, HUMANIZE_TOOL, HUMANIZE_VERDICTS, KNOWREP_STATES, LEARNING_KINDS,
    LEGACY_EXEMPT_ITEM_NAMES, PARITY_ITEMS, PLAN_META_REQUIRED, PLAN_STEP_REQUIRED, Path,
    RETRIEVAL_SOURCE_CLASSES, THINKING_NUOL_BAND, THINKING_VERDICTS, THINKING_VETO_AXES,
    VALID_CAPABILITY, VALID_CATEGORY, VALID_COMMIT_TYPES, VALID_FUSE, VALID_MODEL_TIERS,
    VALID_REFLECT_TRIGGER, VALID_STATUS, VALID_TERMINATION, VALID_TRACE_OUTCOMES,
    VALID_TRIGGER, _BARE_CELL, _DECL_BEGIN, _DECL_END, _SEP_CELL, _check_contract_rules,
    _check_humanize_parity, _check_parity, _check_thinking_band_source, _p_caps,
    _p_category_decl, _p_cleanup_states, _p_commit_types, _p_fuse, _p_homework_modes,
    _p_humanize_verdicts, _p_knowrep_states, _p_learning_kinds, _p_reflect_term,
    _p_reflect_trigger, _p_status, _p_thinking_axes, _p_thinking_verdicts, _p_tiers,
    _p_trace_outcomes, _p_triggers, _resolve_sources, _scan_category_tables, _scan_one_table,
    fail, json, load_contract, ok, re, subprocess, sys,
)
