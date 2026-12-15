# -*- coding: utf-8 -*-
"""aiwf 适配器层（v4.53.0 / 架构评估 P1-3）：外部进程 / 工具调用的 I/O 适配。

职责边界：只负责**发起子进程并解析 JSON 输出**（fail-closed：任何异常都不当作通过），
**不做判据、不 import checks_***。判据侧（`checks_judges`）消费本层返回的
`(exit, payload_or_None, raw)` 并自行解释结果。
"""
