---
name: ai-workflow
description: AI 标准化多阶段工作流。用于跨文件开发、缺陷修复、数据分析、量化研究、电商选品、技术调研、内容写作、作业、科研与文献阅读、逆向拆解、图示、PPT 和讨论。支持任务分层、方案评审、计划执行、门禁校验与交付复盘。触发词：步骤级循环、loop、工作流、按流程走、标准化流程、任务编排、先出计划、落 plan、多阶段任务、做 PPT、幻灯片、演示文稿、美化 PPT、拆解 PPT、方法卡片、算法卡片、学习资料、复盘沉淀、先讨论、只讨论、讨论模块、先别动手、方案对比、我们聊聊思路。
agent_created: true
selfbuilt: true
repo: https://github.com/Garvin666/ai-workflow-skill
version: 5.0.2
---

# AI 工作流 v5.0.2

> **[自研技能]** `ai-workflow` 用于编排多步任务，核验代码、文件与报告。适用场景：跨文件开发、缺陷修复、数据分析、技术调研、内容写作等多阶段任务；轻量单次查询走 L0。仓库见页首 repo。
> 路径均相对技能根目录。只读当前阶段和命中条件的分册。跳转到下个阶段时再读对应细则。

## 开工前

1. 先做 thinking-judge 任务审计，再做 self-judge 意图判定。需要澄清或拒绝时停止后续工作。修正条件须留痕。判定不授予权限。
2. 区分消息、正式需求与 Bug。消息先补上下文，正式需求做方案评审，Bug 依次复现、定位根因、修复和回归。
3. **先确认再执行，计划先行，遵守工作区边界**。用户明确授权可代替确认。工作区默认当前目录，任务放在工作区的 `tasks/` 下。处理前落盘 plan.yaml，按下表裁剪。
4. 删除或改写已有文件前运行 `scripts/gate.py` 检查范围和意图。越界须当次按路径、用途和读写权限获批。开工核对 `references/workflow-scope.md` 的例外与限制。
5. 以效率、质量、信息安全为取舍依据。复用结果，确保同一判据只有一个来源，最小化外发。分层与升级见 `references/workflow-principles.md`。

## 任务分层

| 层级 | 判定与执行 |
| --- | --- |
| L0 | 纯问答、查询、翻译、单文件读取或轻操作直接处理，免建任务目录和计划。命中模式仍按其结构输出。 |
| L1 | 阶段 0 查到适用模板且无实质差异，经确认走快速通道。模板失配、规模超预期或跨文件改造，升级 L2，补计划并留痕。 |
| L2 | 多步、跨文件、数据分析、方案评审及其他未获豁免的产出任务走全流程。存疑默认 L2。 |

## 阶段与按需加载

| 阶段 | 进入该阶段时读取 | 关键动作 |
| --- | --- | --- |
| 0 入口 | `references/workflow-intake.md` | 审计前提、判意图、按规则检索知识库、判文风与来源。 |
| 0 路由 | `references/workflow-routing.md` | 识别模式，按索引查技能和模板，核对工作区状态。 |
| 1–2 确认与评审 | `references/workflow-planning.md` | 补齐目标、输入、范围与验收信号，追问最多两轮。查重并核对证据。 |
| 3 执行 | `references/workflow-execution.md` | 先写计划与验证方式，逐步执行和核验，记录决策。按风险独立审核，返修后复查。 |
| 4–5 交付 | `references/workflow-delivery.md` | Office 产出按需处理。运行测试与交付物对账，核验后交付，说明限制。 |
| 6 收尾 | `references/workflow-closeout.md` | 核验结果、脱敏归档、复盘与清理。L2 默认执行，L1 可跳过。 |

- 选择工具、检索方式、路由或重规划时读 `references/workflow-decisions.md`。学习与复盘读 `references/workflow-learning.md`。
- 写代码、改技能或涉及自研工具时读 `references/workflow-maintenance.md`。公开推送前核对授权和 `references/push-routing.md`。
- 查具体手册或命令时读 `references/workflow-index.md`，运行示例与排障见 `references/ops.md`。历史见 `_archive/changelog.md`。

## 模式接口卡（产出结构轴 · 6 独立模式 + 2 附属子阶段）

> **登记表唯一机器源：`assets/contracts/modes.json`**；**卡片全文（共性说明 + 各模式触发／前置路由／结构／义务／验收／分界）见 `references/mode-cards.md`**（按命中模式读，勿通读）。下方索引与数量由 `scripts/checks.py gendocs` 自登记表生成，勿手改。
> **最短约束**：命中任一触发即**叠加**该模式的产出结构（不替代阶段流程）；模式间**正交**，与 self-judge（认知轴）、入口分型（来源轴）叠加；**不设 judge**（图示 F5 复用既有几何判据；讨论模式的 `discussion_guard.py` 只判路径与形态）；L0 单次也照此组织但不建任务目录、不落 plan；标「纪律项」者**不得宣称已自动拦截**。

<!-- gen:mode-index:begin -->
> 登记数量：独立模式 6 个 · 可单独触发的子阶段 1 个 · 附属输出 1 个（由 `scripts/checks.py gendocs` 自 `assets/contracts/modes.json` 生成，勿手改）

| # | 模式 | 层级 | 编号 | 手册 |
| --- | --- | --- | --- | --- |
| 1 | 作业模式 | 独立模式 | S0–S2 | `references/homework-mode.md` |
| 2 | 科研模式 | 独立模式 | R0–R6、N1–N6 | `references/research-mode.md` |
| 3 | 逆向拆解模式 | 独立模式 | D0–D5、T1–T4 | `references/teardown-mode.md` |
| 4 | 图示设计模式 | 独立模式 | P0–P4、F1–F8 | `references/diagram-mode.md` |
| 5 | PPT 模式 | 独立模式 | Y0–Y4、E1–E6 | `references/ppt-mode.md` |
| 6 | 讨论模式 | 独立模式 | DM0–DM4、DM-N1–DM-N3 | `references/discussion-mode.md` |
| 辅1 | 方法原理卡片 | 附属输出（科研模式） | — | `references/method-card-mode.md` |
| 辅2 | 文献阅读 | 可单独触发的子阶段（科研模式） | Q1–Q4 | `references/literature-reading-mode.md` |
<!-- gen:mode-index:end -->

**讨论模式暂停执行**，仅讨论并写讨论文档。文献阅读可单独触发或作为科研 R2。PPT 执行交给 ppt-master。其余按表中手册执行。

## 信息安全与门禁

凭据不得落盘或进入日志。敏感信息先分级，留痕脱敏。外发前列明内容、目标、可见性、留存和回滚方式，完成扫描并获确认。
发现泄露立即停止外发，按 secret-leak-response 处置。门禁不可用时阻止不可逆动作并升级，只读操作须披露未校验项。
涉及敏感信息、外部动作或门禁异常，先读 `references/workflow-safety.md`。

## 熔断机制

| 状态 | 类型 | 含义 | 谁可进入 |
| --- | --- | --- | --- |
| `正常` | 存储态 | 正常流转（Closed）；`plan.yaml` 留空即视为正常 | — |
| `已熔断` | 存储态 | 自动化已停止，等待用户决策（Open） | 主代理，命中任一触发条件时 |
| 复位 | **迁移动作**（Half-Open） | 由 `已熔断` 迁回 `正常`，仅放行**一次**针对性重试 | **只有用户明示**，主代理不得自行解除 |

两轮返修且互审仍未通过、同类缺陷第三次复发、验证信号不可得、越界未授权或配额硬阻断时，按 `references/workflow-fuse.md` 核实证据并冻结、留痕、升级。
元数据或步骤任一熔断都阻断交付。用户明确复位后须同时处理两处状态。状态迁移见 `references/state-model.md`。
