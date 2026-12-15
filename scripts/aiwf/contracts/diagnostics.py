# -*- coding: utf-8 -*-
"""诊断收集器（v4.53.0 / 架构评估 P1-3）：判据返回诊断列表，入口统一排序与打印。

设计要点（与既有 `checks_core.results` 的关系）：
  · `checks_core.results` 仍是模块级累积列表（兼容既有调用与测试切片），
    本模块是**迁移中判据的返回值载体** —— entry / checkpoint / loop 等判据
    返回 `list[Diagnostic]` 而不是直接写全局；`checks_judges` 的同名包装把它们
    逐条转发回 core（转发顺序 = 迁移前登记顺序，规则执行顺序不变）。
  · `ordered()` 按登记序号升序返回（显式 sorted(key=序号)，不是集合/字典序）——
    保留规则执行顺序与异常时原有 FAIL / WARN 分级；不按级别重排。
  · 纯标准库、无外部依赖（contracts 层）。
"""
from __future__ import annotations

from dataclasses import dataclass

STATUSES = ("OK", "FAIL", "SKIP", "WARN")


@dataclass(frozen=True)
class Diagnostic:
    """一条诊断：(状态, 检查项, 说明)；状态只允许四态。"""

    status: str
    item: str
    note: str = ""

    def as_tuple(self) -> tuple[str, str, str]:
        return (self.status, self.item, self.note or "")


class DiagnosticCollector:
    """一次判据调用的诊断累积器（按登记顺序保存，可快照/计数/渲染）。"""

    def __init__(self, items=None) -> None:
        self._items: list[Diagnostic] = []
        if items:
            self.extend(items)

    def add(self, status: str, item: str, note: str = "") -> None:
        if status not in STATUSES:
            raise ValueError("未知诊断状态：%r（只允许 %s）" % (status, "/".join(STATUSES)))
        self._items.append(Diagnostic(status, str(item), "" if note is None else str(note)))

    def ok(self, item: str, note: str = "") -> None:
        self.add("OK", item, note)

    def fail(self, item: str, note: str = "") -> None:
        self.add("FAIL", item, note)

    def skip(self, item: str, note: str = "") -> None:
        self.add("SKIP", item, note)

    def warn(self, item: str, note: str = "") -> None:
        self.add("WARN", item, note)

    def extend(self, diags) -> None:
        for d in diags or ():
            if isinstance(d, Diagnostic):
                self.add(d.status, d.item, d.note)
            else:
                self.add(d[0], d[1], d[2] if len(d) > 2 else "")

    def ordered(self) -> list[Diagnostic]:
        """按登记序号升序（显式表达「入口统一排序」；稳定、不改既有执行顺序）。"""
        return [d for _i, d in sorted(enumerate(self._items), key=lambda t: t[0])]

    def snapshot(self) -> list[tuple[str, str, str]]:
        return [d.as_tuple() for d in self.ordered()]

    def counts(self) -> dict:
        out = {s: 0 for s in STATUSES}
        for d in self._items:
            out[d.status] += 1
        return out

    def render_lines(self, marks: dict) -> list[str]:
        return [f"{marks[d.status]} {d.item}" + (f" — {d.note}" if d.note else "")
                for d in self.ordered()]

    def __iter__(self):
        return iter(self.ordered())

    def __len__(self) -> int:
        return len(self._items)

    def __bool__(self) -> bool:
        return bool(self._items)
