# -*- coding: utf-8 -*-
"""单次运行上下文（v4.52.0 / 架构评估 P1-3 第一步）。

**要解决的问题**：`checks.py plan` 此前把「本次校验」的可变状态散在模块级全局量里
（`_CLEANUP_PHASE`、`_EXEMPT_CTX`、`ABSENT`、`_LEGACY_CACHE`），靠 `check_plan` 中部的
多处顺序重置维持隔离；提前 `return` 的路径（plan 不可解析 / steps 为空）会绕过部分重置，
同进程连续调用时上一轮的残留可能串进下一轮。

**本模块的职责**：只做**上下文对象 + 进入/退出钩子**的纯编排（标量状态快照 + 异常安全退出），
不 import 任何 `checks_*` 模块（保持 contracts ← domain ← validation ← application 的单向依赖），
具体重置动作由调用方以回调传入（`enter` / `exit`）。入口 `checks.check_plan` 用 `scoped`
包裹整个校验体，使「同进程先失败再成功 / 反序运行」与各自新进程结果一致。

**诚实边界**：本模块只保证「一次 scoped 调用内的上下文隔离」；`checks_core.results`
（诊断累积列表）仍按既有约定由调用方切片/清空，不在本模块接管范围内。
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

VALID_PHASES = ("final", "pre-clean")


@dataclass(frozen=True)
class RunContext:
    """一次校验运行不可变快照：任务目录、计划路径、阶段、步骤与 trace 快照。"""

    plan_path: Path
    phase: str = "final"
    task_name: str = ""
    steps: tuple = ()
    trace_snapshot: tuple = field(default_factory=tuple)

    @property
    def task_dir(self) -> Path:
        return self.plan_path.parent

    @property
    def root(self) -> Path:
        """工作区/技能根：计划所在任务目录的上一级 `tasks/` 目录的父级。"""
        p = self.task_dir
        return p.parent.parent if p.parent.name == "tasks" else p.parent


def make_plan_context(plan_path: Path, steps=None, phase: str = "final",
                      trace_snapshot=None) -> RunContext:
    """构造计划校验上下文（`phase` 越界归一为 `final`，与 `set_cleanup_phase` 同口径）。"""
    pp = Path(plan_path)
    if pp.is_dir():
        pp = pp / "plan.yaml"
    ph = str(phase or "final").strip()
    if ph not in VALID_PHASES:
        ph = "final"
    return RunContext(
        plan_path=pp,
        phase=ph,
        task_name=pp.parent.name,
        steps=tuple(steps or ()),
        trace_snapshot=tuple(trace_snapshot or ()),
    )


@contextlib.contextmanager
def scoped(ctx: RunContext, *, enter: Callable[[RunContext], None],
           exit: Callable[[RunContext], None]) -> Iterator[RunContext]:
    """进入前调用 `enter(ctx)`，退出（**含异常**）后调用 `exit(ctx)`。

    `exit` 抛出的异常不掩盖 `enter`/主体异常（同 `contextlib` 约定：主体异常优先）。
    """
    enter(ctx)
    try:
        yield ctx
    finally:
        exit(ctx)

@dataclass
class RunState:
    """跨判据共享的可变运行状态（v5.0.0：收拢原 checks_core/checks_judges 的模块级全局）。

    字段：
      · results —— `checks_core` 诊断累积列表（`from checks_core import results` 仍是同一对象）
      · absent —— 整段缺省与豁免登记的待汇总字典（原 `checks_judges.ABSENT`）
      · exempt_ctx —— 本次校验的任务名与 steps（原 `_EXEMPT_CTX`）
      · cleanup_phase —— 校验阶段 `final`/`pre-clean`（原 `_CLEANUP_PHASE`）
      · legacy_cache —— 存量豁免台账读取缓存（原 `_LEGACY_CACHE`）
    """

    results: list = field(default_factory=list)
    absent: dict = field(default_factory=dict)
    exempt_ctx: dict = field(default_factory=dict)
    cleanup_phase: str = "final"
    legacy_cache: dict = field(default_factory=dict)


#: 进程级单例（与既有模块级全局的跨判据共享语义一致；只在 `scoped` 进入/退出处复位）。
state = RunState()
