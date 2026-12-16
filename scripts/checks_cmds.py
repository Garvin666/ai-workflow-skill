"""兼容 v5.0.1 的原导入路径。新代码请直接引用 aiwf.application.commands。"""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__))
if _HERE not in _sys.path:
    _sys.path.insert(0, _HERE)

import argparse
import ast
import py_compile
import subprocess
import tempfile
from aiwf.application.commands import (  # noqa: F401
    MAX_REVISIONS, METHOD_KEY, Path, VALID_CAPABILITY, VALID_FUSE, VALID_STATUS,
    VALID_TRACE_OUTCOMES, VALID_TRIGGER, _append_mark_trace, _append_meta_list,
    _capability_ok, _count_fuse_events, _jsonl_append, _last_trace_epoch, _load_batch,
    _metrics_upsert, _pad, _require_yaml, _set_meta_fuse, _sha256_file, _step_input_paths,
    _task_dir, _trace, _yaml_scalar, audit_step, cmd_checkpoint, cmd_decide, cmd_mark,
    cmd_metrics, cmd_revise, cmd_selftool, cmd_status, cmd_trace, datetime, fail, hashlib,
    json, load_plan, ok, re, sys, time, warn,
)
