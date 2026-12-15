# -*- coding: utf-8 -*-
"""aiwf 应用层：跨模块的命令编排与文档生成。

由 `scripts/checks.py` 调用；本包只允许依赖 `aiwf.contracts` / `aiwf.domain` / `aiwf.validation`，
**不得反向 import 顶层校验脚本**（保持单向依赖，见 `scripts/aiwf/__init__.py`）。
"""
