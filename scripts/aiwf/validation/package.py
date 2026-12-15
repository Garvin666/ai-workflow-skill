# -*- coding: utf-8 -*-
"""包文件清单对账（v4.53.0 / 架构评估 P1-3 收尾：已知缺口兜底）。

**要解决的问题**：`scripts/aiwf/` 包里有**不被任何模块 import** 的文件（`__init__.py` 占位、
以及仅在异常处理或字符串里引用的模块）。这类文件被误删时，`py_compile` 递归编译与运行期
`import` 都**不会报错**（2026-12-15 实测：删 `aiwf/domain/__init__.py` 后 `checks.py skill`
仍 rc=0）。所以用 `assets/contracts/aiwf-package.json` 做**文件集合双向对账**：
实际 `scripts/aiwf/**/*.py` ↔ 契约 `modules`，漏一个或多一个即 FAIL（契约读不到同样 FAIL）。

判据只比路径集合（不比内容哈希）：内容正确性由 `py_compile` / 导入 / 各自自检负责。
"""
from __future__ import annotations

from pathlib import Path

from aiwf.contracts import ContractError, load
from aiwf.contracts.diagnostics import Diagnostic, DiagnosticCollector

CONTRACT_PATH = "aiwf-package.json"


def check_package(skill_dir: Path) -> list[Diagnostic]:
    """`scripts/aiwf/**/*.py` 与 `assets/contracts/aiwf-package.json` 的双向对账。"""
    c = DiagnosticCollector()
    try:
        data = load(CONTRACT_PATH)
    except ContractError as exc:
        c.fail("包模块清单对账", f"契约不可读：{exc}（fail-closed，不得静默跳过）")
        return c.ordered()

    problems: list[str] = []
    if data.get("protocol") != "aiwf-package/1" or data.get("version") != 1:
        problems.append(f"protocol/version={data.get('protocol')}/{data.get('version')} 须为 aiwf-package/1 / 1")
    if data.get("root") != "scripts" or data.get("package") != "aiwf":
        problems.append(f"root/package={data.get('root')}/{data.get('package')} 须为 scripts / aiwf")

    mods = data.get("modules")
    if not isinstance(mods, list) or not mods:
        problems.append("modules 须为非空列表")
        mods = []
    want = [str(m).replace("\\", "/") for m in mods]
    if len(set(want)) != len(want):
        dup = sorted({m for m in want if want.count(m) > 1})
        problems.append("modules 有重复项：" + "、".join(dup))

    pkg_dir = skill_dir / "scripts" / "aiwf"
    if not pkg_dir.is_dir():
        problems.append("目录缺失：scripts/aiwf")
        actual: list[str] = []
    else:
        actual = sorted(p.relative_to(pkg_dir).as_posix() for p in pkg_dir.rglob("*.py")
                        if p.is_file())

    missing = sorted(set(want) - set(actual))
    extra = sorted(set(actual) - set(want))
    if missing:
        problems.append("清单有而磁盘缺：" + "、".join(missing))
    if extra:
        problems.append("磁盘有而清单缺（未登记模块）：" + "、".join(extra))

    if problems:
        c.fail("包模块清单对账", "；".join(problems[:4])
               + "（同步更新 assets/contracts/aiwf-package.json）")
    else:
        c.ok("包模块清单对账",
             f"{len(actual)} 个脚本模块与 assets/contracts/{CONTRACT_PATH} 双向一致"
             "（含未被 import 的占位 __init__.py）")
    return c.ordered()
