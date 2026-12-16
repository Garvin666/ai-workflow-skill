# AI Workflow（ai-workflow）

AI 标准化多阶段工作方法论 —— 一套「流程编排 + 机器可校验门禁」的自研技能（当前版本 **v5.0.2**）。

它不只是一个提示词模板：每个阶段都有对应的**机器判据**（自检、口径守卫、出站扫描、独立验收），流程产物（计划、决策、履历）全部落盘留痕，可审计、可回归。

- 本体仓：`https://github.com/Garvin666/ai-workflow-skill`（本仓）
- 自研工具公开留痕仓：`https://github.com/Garvin666/ai-workflow-tools`

## 项目简介

`ai-workflow` 为多阶段任务提供标准化流程：**入口分型 → 任务分层 → 计划先行 → 编排执行 → 独立审核 → 测试交付 → 核验归档**，末梢设**熔断机制**（触发即冻结并升级，机器可判定）。

适用于：产出文件 / 代码 / 报告、多步且步骤间有依赖、数据分析、跨文件改造、调研查重、方案评审等场景。
不适用于：纯问答 / 查询 / 翻译 / 单文件读取。

内置七种快判（judge），与主流程同构、可独立调用：

| 快判 | 回答的问题 | 契约 |
| --- | --- | --- |
| self-judge | 这条消息该进流程还是直接答（chat / code / content 三态） | `references/self-judge.md` |
| method-judge | 这一步该选哪个工具 / 方法 | `references/method-judge.md` |
| retrieval-judge | 该不该查、查哪类源、能否断言「不存在」 | `references/retrieval-judge.md` |
| homework-judge | 是否叠加**作业模式**（精简解题结构 S0–S2） | `references/homework-judge.md` |
| learning-judge | 这次有什么值得学（偏好 / 领域知识 / 流程坑 / 事实 / 无） | `references/learning-judge.md` |
| thinking-judge | **这个任务该不该按原样做**（接受 / 修正 / 澄清 / 拒绝 四态 + 否决轴 A1–A6） | `references/thinking-panel.md` |
| style-judge | **本次产出要不要去 AI 味改写**（走去味 / 只登记 / 已达标 / 不适用 四态） | `references/humanize-judge.md` |

七块判据的问题模板集中在 `scripts/judges.json`，聚合模型为 `scripts/*_model.py`。

## 功能说明

- **流程编排**：入口分型（消息 / 正式需求 / Bug）、任务分层（轻操作豁免 / 快速通道 / 全流程）、自适应计划与重规划、决策留痕（能力决策 + 计划修订，机器校验）。
- **步骤级循环节点**（v4.50.0；**v4.51.0 加自动启用**）：阶段 3 的**外层迭代壳** —— 按轮重复「执行 → 跑验证信号 → 留痕」，直到该步**外部可执行的** `达标信号` 达标（**不采信 `达标: true` 这类自报布尔**）。它与反思重试（`attempt`）／返修复查／R1–R6 重规划**分界明确**：loop 治「**收敛困难**」，不治「耗时长」—— 后者走**检查点**断点续跑（`checks.py checkpoint` 落输入指纹，v4.47.0）。**自动启用**由判据从 trace 硬事实（`retries` ≥ 2，或连续 `outcome=fail` ≥ 2）发现「该开没开」：计划步数达门槛时，某步已表现出多轮收敛特征却既无 `循环` 块又无 `循环豁免` ⇒ **WARN，首版不阻断**（存量零启用是普遍现状，软启动先量影响面），单步可用 `循环豁免` 写理由逃生；`scripts/loop_auto.py` 只读 trace 产可粘贴片段，**不做 `--apply`**（脚本改计划会绕过人审）。门禁自测 **20 例**：两个失败分支各用「只满足该分支」的夹具隔断，并验 `|| true` / `; exit 0` 恒真拦截。契约见 `references/loop-node.md`。
- **检查点与断点续跑**（v4.47.0）：给某一步落「输入指纹 + 检查点」，长任务中断后据此判断「能否从该步续跑」，而不是从头重来；与 loop 是两条独立规则 —— **耗时长走检查点，收敛困难走 loop**。
- **思考板块**（v4.11.0）：阶段 0 **第 0 步**的任务审计快判 —— 判「该不该按原样做」，产出四态裁决（接受 / 修正 / 澄清 / 拒绝）落 `meta.思考判定`；否决轴 A1–A6 命中即拒绝（**审计不产生授权、不替代红线**），配 Laya 影子对照。
- **前提审计子块**（v4.22.0）：`meta.思考判定` 下新增**生成面子块** `前提审计`（`前提` / `来源核实` / `遗漏提醒`）—— 把「回复口径」里**既有面未覆盖**的三项落成可机检字段，配跨字段判据 **D20–D22**（D20：`接受` 却登记着未消解前提；D21：`需要核实=true` 却已/未核实均空；D22：结构非法）。**缺省只 WARN**（软启动，兼容存量 plan）、**填写则非法即 FAIL**；② 不迎合·独立判断与 ④ 直陈依据**由既有面覆盖、不重复登记**（前者无机器 oracle）。契约见 `references/thinking-panel.md` §5.6。
- **文风判别**（v4.15.0）：阶段 0 第 1.5 步的第七块快判 —— 判「本次产出要不要去 AI 味改写、命中哪几组模式」，四态落 `meta.文风判定`；触发面收敛到 `content` 类的散文正文（对代码 / JSON / YAML 判「不适用」）。判据集 `references/humanize-rubric.yaml`（31 条模式 A–F），校验器 `scripts/humanize_scan.py`（`--gate` 实跑 + `--diff-fidelity` 事实保真比对），验收为双条件（FAIL 命中数下降 且 保真零丢失）。它**不判作者身份、不保证过任何 AI 检测器**。
- **作业模式**（v4.10.1）：面向课程作业 / 习题的精简解题结构 S0–S2（简要已知 → 解题过程（验证内联）→ 答案），配数学计算 / 编程实现 / 论述写作三类题型骨架。
- **学习模型**（v4.8.0）：阶段 6 收尾的持续优化回路 —— 采集既有留痕 → 抽取四类知识（偏好 / 领域知识 / 流程坑 / 事实）→ 蒸馏去重 → 证据门槛校验 → 两段式并入个人知识库，使后续任务经 KB-First 检索直接吃到历史经验。入库由 `scripts/kb_learn.py` 的六条门槛裁决。
- **文献阅读模式**（v4.17.0；**v4.23.0 起亦为科研模式的 R2「文献精读」子阶段**）：以**严苛审稿人**视角审阅一篇文献的产出结构 —— 角色契约 P1–P4（默认怀疑 / 判断可回溯 / 作者声称≠实际做到 / 不越界评价）＋ 四问结构 Q1–Q4（研究问题 / 创新点 / 可质疑点 / 精读略读分区），**四问按论证角色归入主张层（Q1/Q2，可在原文核对）/ 证据层（Q3，须审稿人构造）/ 结构层（Q4，阅读策略）三域**，配证据分级 A/B/C/D（直引 / 归纳 / 推断 / 无法确认）与位置锚（章节号或页码）要求。**不新增 plan 字段、judge 与机器判据**（识别是启发式），手册见 `references/literature-reading-mode.md`。**双轨**：独立入口保留（直呼「读这篇文献」即走本模式），或在科研活动中作 R2 使用。
- **科研模式**（v4.23.0；**v4.35.0 增第三通道**）：面向**一次完整科研活动**（从选题到投稿，或其中任一阶段）的产出结构 —— **研究者本人**角色契约 R-a–R-d（结论强度 ≤ 证据强度 / 主张与证据分离 / 阴性结果如实登记 / gap 有出处）＋ **七阶段结构 R0–R6**（选题与创新点 → 调研与查重 → **文献精读** → 实验与数据 → 分析与结论 → 撰写与绘图 → 自审与投稿），核心是**「两层 + 三域」双轴分界**，配产出义务 N1–N6 与自检 10 项（承 R2 的 6 项 ＋ 全链新增 4 项）。**R2「文献精读」即原文献阅读模式**（完整契约仍在 `references/literature-reading-mode.md`，本模式**只引用不重述**），并**把证据档 A/B/C/D 升格为贯穿全链的全局纪律**（定义仍以该文件 §5 为**唯一口径源**）；**R5 的图走三条通道**（分界＝**编码方式**）：**数据图**＝轴编码数值、**示意图**＝结构编码关系，两者走**已接入的**外部技能 `diagram-design`（示意图**另叠** `diagram-mode` 的 P0–P4）；**v4.35.0 新增第三通道「方法原理卡片」**＝**讲解编码理解** —— 把「某方法一步怎么算」讲成一页（五区版式 ＋ 装配/导出/几何自检三件套），**不是一张图而是一页讲解**，与数据图/示意图相邻但不相交，契约见 `references/method-card-mode.md`。配图规范见手册 §7.11，**不新造流程**。**不新增 plan 字段、judge 与机器判据**（识别是启发式），手册见 `references/research-mode.md`。
- **PPT 模式**（v4.25.0）：面向**演示文稿产出**（生成 / 美化 / 填原生模板 / 改原生 pptx / 造可复用模板 / 导出演示视频）的**产出结构与验收契约** —— **演示作者**角色契约 Y-a–Y-d ＋ **五段结构 Y0–Y4**（定需求 → 选路由 → 定盘 → 出页 → 机器门与交付），核心是**可验层 / 判断层分界**，配产出义务 E1–E6、**设计原则 27 条**（4 组：版式基底 / 信息结构 / **图形技法（14 条 —— 指向「画面更美观更饱满」）** / 演示与交付，判断层工作标准）与自检 9 项；**PPT 文案**走本仓同一去味口径（第七物理量），改写手法可参考外部技能 `humanizer`。⚠️ **它不承担执行过程**：执行整体交第三方技能 `ppt-master`（其自身即完整路由工作流），本仓**逐段映射、不复刻其步骤**；机器验收**借用其自带校验器**（只要求「跑并出示」），**不新增 plan 字段、judge 与机器判据**（识别是启发式）。手册见 `references/ppt-mode.md`；其来源 / 许可 / 安装形态 / 账本见 `references/external-skills.md`（**两侧不重述**）。
- **讨论模式**（v4.51.3）：动手前的**人机共同收敛通道** —— **讨论者**角色契约 ＋ **五段结构 DM0–DM4**（定题 → 立事实 → 展开候选 → 对比裁决 → 结论交接），核心是**六个独立模式中唯一带「暂停执行」语义**：进入期间只讨论、只写讨论类文档，**不得改代码 / 配置 / 既有文件，不得跑改变仓库状态的命令**。三条触发判据 T-a（需求含糊）/ T-b（方案实质分歧）/ T-c（高代价或不可逆岔路）＋ 显式口令；**命中即自动进入**但须报入口并给逃生门。边界为三条硬义务 DM-N1–N3，机器兜底 `scripts/discussion_guard.py`（只判路径与形态，四码退出，判不出「把实现写进 .md」）。退出走 E1–E3（结论达成 / 用户中止 / 触界转出），**退后不得自行续跑**、须回阶段 1 出确认表。**不新增 plan 字段、不新增 judge、不改任务分层判据**；契约见 `references/discussion-mode.md`。
- **v5.0.2** 为脚本和位置参数补齐命令帮助，C3b 缺失即失败。命令、计划读写与口径校验迁入 `aiwf.application`。之前的 Python 导入路径继续可用。
- **v5.0.1** 将入口细则拆到 `references/workflow-*.md`，按阶段读取。脚本登记见 `references/workflow-index.md`。新增代码直接引用 `aiwf`，旧入口限兼容。外围回归随 `python tests/run_all.py` 执行。
- **五层架构收口与仓内测试**（v5.0.0 / 架构评估 V5）：`aiwf/` 分层包 30 模块定稿 —— `contracts`（契约/诊断/常量 `specs.py`）← `domain`（`artifacts` / `category_decl` / `numeric` / `plan_helpers` / `scope` / `trace`）← `validation`（`absent` / `checkpoint` / `content` / `context` / `engine` / `entry` / `loop` / `package` / `plan_rules` / `skill_rules` / `verdicts`：判据统一返回 `list[Diagnostic]`，`engine` 是诊断落地/渲染唯一出口）← `application`（`docgen` / `check_plan` / `check_skill` / `lifecycle`）← 薄入口 `checks.py`（仅分派 + 兼容转出；`check_skill` 的跨层回调由入口注入，缺省 `TypeError` fail-closed）。`scripts/artifacts.py` 统一解析实现在 `aiwf.domain.artifacts`；全局运行态（`results` 等）收进 `validation.context.RunState` 单例；`checks_core` 保留全部旧名兼容导出。新增仓内 `tests/`（`unit/` 单元＋`distribution/` 分发级，`tests/run_all.py`，60 用例；不在分发白名单）；干净安装目录逐个子命令可运行；工具仓独立运行配套（`scripts/aiwf/{contracts/specs,domain/{numeric,scope}}.py`、`scripts/judges.json`、`assets/thinking-gold.yaml`）使 `gate.py` / `homework_model.py` / `thinking_model.py` 可脱离母本自证；最小 venv 分组实测 core/office/data/graphics 全通过。
- **内容判据进 validation ＋ 干净安装收口**（v4.54.0 / P1-3 收尾）：新增 `scripts/aiwf/validation/content.py`，把审美判据（检查项 22）与文风判据（检查项 26）的编排主体（含 `aesthetic_css_deliverables` 与缺省分档注入点）从 `checks_judges.py` 迁入 validation 层并返回 `list[Diagnostic]`；`checks_judges._check_aesthetic` / `_check_humanize` 保留同名委托包装（规则、分支顺序、文案与迁移前逐字一致），子进程调用直走 `aiwf.adapters.tools`；包模块清单 18 → 19 模块。**干净安装验收**（按分发器白名单构造目录、在目录外跑 CLI）：暴露 4 条 `tasks/`、`_archive/` 历史档案引用在分发集外解析不到（103/104），在 `checks_core.REF_WHITELIST` 精确登记（不加 `tasks/` 前缀）后干净安装目录达 **104/104**；删包内嵌套模块后自检必须失败（rc=1）。
- **架构评估续作**（v4.53.0 / P1-3 其余 + P2）：`checks_judges.py` 按 `validation/` 拆分（`aiwf.validation.{absent,entry,checkpoint,loop}` 判据返回诊断列表，`DiagnosticCollector` 按序收集并转发；审美/文风子进程工具入 `aiwf.adapters.tools`）；`aiwf.domain.trace` 统一 trace 归属语义（合并步骤事件只计覆盖，`retry/loop` 单步计量只认单步绑定；旧合并计量事件 WARN「归属不明」，写入侧 `checks.py trace --action retry|loop` 拒绝多步 rc=2）；`gate.py` 改从零依赖小模块 `scripts/aiwf/domain/scope.py` 加载范围常量（不再加载整个 `checks.py`）；`setup_env.ps1` 依赖分四组（`-Group core|office|data|graphics|all`，`-DryRun` 只打印不落盘）；跨文件同 AST 算法函数去重（`softmax` / `sha256` 收口 `scripts/aiwf/domain/numeric.py`）；新增包模块清单判据（`assets/contracts/aiwf-package.json` 双向对账，占位 __init__.py 缺失也 FAIL）。
- **机器契约表与入口瘦身**（v4.52.0 / 架构评估 P1-2）：`assets/contracts/{plan-v1,modes,result-v1}.json` 成为枚举／必填分层／模式登记／结果协议的**唯一机器源**，`checks_core.py` 常量降为兼容导出并由 `_check_contract_rules` 逐组对账（`checks.py skill` 新增 4 项判据）；新增 `checks.py gendocs` 自契约渲染 SKILL.md 模式索引与 `references/data-model.md` §〇 契约摘要（幂等，漂移即 FAIL）；阶段 3 的 8 节执行细则外迁 `references/stage3-details.md`、6 张模式接口卡外迁 `references/mode-cards.md`，`SKILL.md` 由 139,703 B 降至 ~110 KB（软预算 77%）；模式计数统一口径为「6 独立模式 + 2 科研附属子阶段」；`scripts/aiwf/` 包骨架（contracts → domain → validation → application → adapters 分层约定）。**P1-3 第一步**：编译口径三分（`scripts/**/*.py` 递归编译含嵌套包模块 / 顶层 `*.py` 仅公开 CLI / `fixtures/` 仅测试夹具），平台门控同步递归；新增 `aiwf.validation.context` 单次运行上下文并由 `check_plan` 包裹（同进程先失败再成功 / 反序与各自新进程结果一致，`py_compile：嵌套包模块` 汇总为一条）。
- **交付物统一解析与结构化校验**（v4.51.4）：`scripts/artifacts.py` 成为 `交付物` 字段唯一解析源与 `aiwf-artifacts/1` 清单出口，对账、取词与清理保护共用同一份清单；`checks.py plan` 新增 `--phase pre-clean|final` 与 `--json`（`aiwf-result/1`），清理器 T3 门禁改读结构化结果（不再生成临时计划副本），六种交付物分隔形态在保护侧与对账侧同口径，换行歧义显式阻断。
- **知识报告**（v4.18.1）：阶段 6 收尾**每个 L2 任务都调用****独立技能** `knowledge-report` —— 把本次任务真正学到的东西抽出来、去重、讲人话，渲染成带公式与自测题的 PDF，按项目名归档并排下次复习日（含 FSRS 形状的复习调度与索引台账）。触发边界：L1 / L0 不触发；**每个 L2 收尾都跑一遍抽取**，确无「可迁移 + 可解释」知识点时不产出（**必出 = 必跑这一遍**，不是硬凑）。本技能**不属本体**，源码留痕在 `ai-workflow-tools` 仓 `skills/knowledge-report/`。
- 项目 Git 开发规范：`main` 只放稳定可运行版，新功能与新增模块走 `dev`，并行实验各建 `exp-xxx`；commit 注释类型取自手册枚举，机器校验 `scripts/git_check.py`。
- **外部技能簇**（v4.16.0 建；**v4.26.0 起「四上游」、v4.30.0 起五上游、v4.33.0 起六上游**）：**上游一** 技能库根下 mattpocock vendored 的 24 个第三方 MIT 技能（扁平外挂、不属本体），其 User-invoked / Model-invoked 分类与「何时该调」见 `references/external-skills.md`；**上游二** `ppt-master`（AI 演示文稿生成路由工作流，**目录联接、零拷贝、不打补丁**）；**上游三** `humanizer`（去 AI 味的**改写手法**资源，**扁平外挂、复制安装**；⚠️ 判定仍在本仓第七物理量，不另立判据）；**上游四** `hairline-create`（等距线稿**风格的产物生成器**，**扁平外挂、复制安装、零补丁**；其**原则侧已分档折进审美判据集的 H 层**，不另立判定）；**上游五** `archify`（单文件 HTML **图示渲染器**：架构／工作流／时序／数据流／状态机五类，**扁平外挂、复制安装、零补丁**；只作**产物层的一个实现**、不引判据；其产物链在本机**会话内受阻、会话外可绕**，图类任务产 HTML 走该手册 §二「默认豁免（图示例外）」）；**上游六** `diagram-design`（自包含 HTML ＋ 内联 SVG 的**编辑型图表技能**，45 类型；**扁平外挂、复制安装、零补丁**；只作**产物层的一个实现**、不引判据，与 `diagram-mode` 是「**契约层 ↔ 引擎层**」关系）。机器检查用 `scripts/external_skill_lint.py`（缺省遍历 `.vendor/*.lock.json`），不走本体的 `checks.py skill`。
- 机器门禁：
  - `checks.py`：技能自检 / 计划校验 / Anti-drop 对账 / 熔断门禁（直接调用 aiwf，checks 系列旧名供兼容导入）
  - `gate.py`：删改既有文件**之前**的运行时闸门，范围判定与风险判定分离，fail-closed
  - `guard_constants.py`：跨模块常量同源守卫
  - `outbound_scan.py`：外发内容脱敏扫描
  - `humanize_scan.py` / `check_aesthetics.py`：文风判据（31 条）与审美判据（36 条）的校验器
  - `external_skill_lint.py`：外部技能簇检查
  - `cleanup_task.py`：任务产物清理（删前 sha256 快照，删后复核）
- 双仓推送体系：本体 → `ai-workflow-skill`，自研工具 → `ai-workflow-tools`；`push_router.py` 分流路由（默认 dry-run），`push_ontology.py` 走 Git Data API 增量，`publish_tools.py` 单文件推送，`verify_push.py` 推送后独立验收（与推送通道零代码共享）。
- 效率工具：`ai_call.py`（AI 调用 / 批量并发）、`http_fetch.py`（GitHub 搜索 / 抓取缓存 / 链接探活）、`data_query.py`（DuckDB 大目录检索）、`office_io.py`（Excel / Word / PDF 读写）。

## 安装与使用

### 安装

```bash
# 1. 克隆到技能目录（路径按你的技能 home 调整）
git clone https://github.com/Garvin666/ai-workflow-skill.git ~/.workbuddy/skills/ai-workflow

# 2. 初始化 Python venv 并安装依赖（Windows / PowerShell）
powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1
# 依赖：requests / openpyxl / python-docx / pypdf / pyyaml / duckdb / ast-grep-cli
```

> ⚠️ **`setup_env.ps1` 内含硬编码路径**（`$managedPython` 与 `$venvDir` 指向作者本机的 `C:\Users\<用户名>\.workbuddy\...`）。
> 在别人的机器上直接跑会以 `[FAIL] managed python not found` 退出。**克隆后请先改这两个变量**，
> 再执行安装。README 里「路径按你的技能 home 调整」那句话覆盖的是 `git clone`，**不覆盖**该脚本。

最小自检（不依赖安装脚本）：

```bash
PY="$HOME/.workbuddy/binaries/python/envs/ai-workflow/Scripts/python.exe"
"$PY" scripts/checks.py skill
```

### 使用

- **作为技能调用**：在支持的宿主里用触发词唤起，主入口为 `SKILL.md`。常见触发词：`AI 工作流` / `按流程干活` / `标准流程` / `工作方法论` / `ai-workflow` / `作业模式` / `解题` / `做作业` / `习题` / `Git 开发规范` / `分支规范` / `commit 注释规范` / `学习模型` / `归纳偏好` / `复盘学习` / `清理中间产物` / `任务收尾清理` / `cleanup_task` / `思考板块` / `该不该这么做` / `任务审计` / `拒绝这个任务` / `去 AI 味` / `文风` / `humanize` / `去味改写` / `别这么写` / `外部技能` / `第三方技能` / `文献阅读` / `读文献` / `论文审阅` / `审稿意见` / `科研` / `做研究` / `选题` / `创新点` / `实验设计` / `投稿` / `论文写作` / `方法卡片` / `算法卡片` / `步骤级循环` / `循环节点` / `loop`。
- **直接跑工具**（进入技能目录后）：

```bash
PY="$HOME/.workbuddy/binaries/python/envs/ai-workflow/Scripts/python.exe"

# 技能自检（frontmatter / 文档引用完整性 / 模板 schema / py_compile / 口径守卫）
"$PY" scripts/checks.py skill

# 计划校验 + Anti-drop 对账 + 熔断门禁
# ⚠️ target 必须给**绝对路径** —— 它不参与 --base 拼接，按 **CWD** 解析。
#    给相对路径会报 [FAIL] plan.yaml 存在（文件其实存在），且报错只回显你给的那串路径。
"$PY" scripts/checks.py plan "/abs/path/to/tasks/<任务目录>/plan.yaml" --base "/abs/path/to/工作区根"

# 工作区任务总览（层级 / 步骤完成度 / 交付物完成度 / 陈旧任务归档建议）
"$PY" scripts/checks.py status --workspace "/abs/path/to/工作区根"

# 删改既有文件前过运行时闸门
"$PY" scripts/gate.py check <路径> --base <工作区根> --intent write

# 历史任务目录归档（只移动不删除，默认 dry-run）
"$PY" scripts/archive_tasks.py --root . --older-than 2026-09-23
```

`checks.py` 共 11 个子命令：`skill` / `visibility` / `plan` / `status` / `mark` / `decide` / `revise` / `selftool` / `trace` / `checkpoint` / `metrics`。
其中 `mark` 支持 `--batch <文件>`（每行 `<step_id> <状态>`）一次落盘，避免 N 步 N 次重写；
步骤状态枚举为 `待办 / 进行中 / 完成 / 受阻 / 熔断`（**没有「待执行」**）。
`trace` 用 `--action` / `--outcome` / `--retries` / `--attempt` / `--round` 结构化落时序 —— **请写动作码与四态结果，不要写一句话描述**：步骤级循环的自动启用判据读的就是这些字段，写自由文本等于没有证据。

各脚本详细参数见 `references/ops.md` 速查表，或加 `--help`。

## 配置项

| 配置 | 位置 | 说明 |
| --- | --- | --- |
| `AI_API_KEY` | 环境变量 | AI 调用（`ai_call.py`）所需的密钥。未设置时安装脚本只提示 `[INFO]`，不报错；只有真正发起 AI 调用才需要 |
| `AI_API_BASE` | 环境变量 | `strong` / `mid` 档的端点覆盖项；缺省取 `scripts/model_tiers.json` 里的 `base` |
| `OLLAMA_BASE` | 环境变量 | `cheap` 档的端点覆盖项；缺省 `http://localhost:11434/v1` |
| `GH_TOKEN` / `GITHUB_TOKEN` | 环境变量 | 推送通道（`push_ontology.py` / `publish_tools.py`）鉴权用。⚠️ `gh auth token` 在 shell 里可用，但**脚本子进程读不到登录态**，需先 `export GH_TOKEN=$(gh auth token)` 注入（只在内存，不落盘） |
| 模型档位 | `scripts/model_tiers.json` | 三档 `strong` / `mid` / `cheap`，各自定义 `model` / `base` / `base_env` / `key_env` / `price_in` / `price_out`。`ai_call.py --tier <档位>` 按此解析。档位名与 `references/routing-guide.md`（**唯一口径源**）一致；计划里另有第四值 `default`＝按阶段默认档位，不在本文件里映射到具体模型 |
| 依赖清单 | `scripts/setup_env.ps1` 的 `$depGroups` | 分组：`core`（`requests` / `pyyaml` / `ast-grep-cli` / `send2trash`）、`office`（`openpyxl` / `python-docx` / `pypdf`）、`data`（`duckdb`）、`graphics`（`playwright`）；`-Group` 缺省 `all`，`-DryRun` 只打印选中依赖不落盘 |
| 运行时闸门范围 | `scripts/aiwf/domain/scope.py` 的 `INFRA_EXCEPTIONS` | 判定「是否落在工作区根之外」时的基础设施例外清单（`/.workbuddy/skills/`、`/.workbuddy/binaries/python/envs/ai-workflow/`、`/.workbuddy/cache/ai-workflow/`）。`gate.py` 按文件路径加载该零依赖常量小模块（失败 fail-closed）；`checks_core` / `checks.py` 继续兼容导出旧名 |
| 提交过滤 | `.gitignore` | 凭据类（项目 Git 开发规范 §4.1 第⑤类）共 9 条规则：`.env` / `.env.*` / `!.env.example` / `*.pem` / `*.key` / `*.p12` / `*.pfx` / `secrets.*` / `credentials.json` |

## 目录结构

```
ai-workflow/
├── SKILL.md                  # 技能入口（红线、阶段路由、模式索引与熔断）
├── Ledger.md                 # 版本台账（版本链与逐条变更登记）
├── README.md
├── .gitattributes
├── .gitignore
├── scripts/                  # 48 个可执行脚本（45 .py + 1 .js + 2 .ps1）+ 3 个 JSON 数据文件 + fixtures/
│   ├── checks.py             # 自检入口（命令行运行无需 checks_* 兼容模块）
│   ├── gate.py               # 运行时闸门（范围判定 × 风险判定，fail-closed）
│   ├── guard_constants.py    # 跨模块常量同源守卫
│   ├── outbound_scan.py      # 出站脱敏扫描（含用户名路径 → FAIL）
│   ├── humanize_scan.py      # 文风判据校验器（--gate / --diff-fidelity / --selftest）
│   ├── discussion_guard.py   # 讨论模式写操作校验器（只判路径与形态，四码退出，--selftest，v4.51.3）
│   ├── check_aesthetics.py   # 审美判据校验器（设计类产物，36 条 rubric）
│   ├── external_skill_lint.py# 外部技能簇检查（不走 checks.py skill）
│   ├── cleanup_task.py       # 任务产物清理（删前 sha256 快照；保护清单取自 plan --json，v4.51.4）
│   ├── artifacts.py          # 交付物统一解析与 aiwf-artifacts/1 清单（v4.51.4）
│   ├── aiwf/                 # 分层包（v5.0.2，33 模块）：contracts（契约/诊断/specs 常量源）/ domain（artifacts/category_decl/numeric/plan_helpers/scope/trace）/ validation（absent/checkpoint/content/context/engine/entry/loop/package/plan_rules/skill_rules/verdicts）/ application（docgen/check_plan/check_skill/lifecycle/commands/plan_io/parity）/ adapters（tools）
│   ├── diagram_export.py     # 图表三通道导出（svg 走上游 / pdf-png 本器，v4.34.0）
│   ├── check_vector_export.py# 投稿级矢量件检查（零 Type3 / 字体嵌入 / 单页，v4.34.0）
│   ├── methodcard_lib.py     # 方法原理卡片·零件库（令牌＋10 副图＋公式转路径，v4.35.0）
│   ├── methodcard_build.py   # 方法原理卡片·装配导出（五区→HTML→PNG/PDF，v4.35.0）
│   ├── methodcard_check.py   # 方法原理卡片·几何自检（出框/溢出/尺寸，v4.35.0）
│   ├── kb_learn.py           # 知识库入库（六条门槛）
│   ├── push_router.py        # 双仓分流推送路由（默认 dry-run）
│   ├── push_ontology.py      # 本体通道（Git Data API 增量，支持删除）
│   ├── publish_tools.py      # 工具通道（单文件公开留痕）
│   ├── verify_push.py        # 推送后独立验收器
│   ├── ai_call.py / http_fetch.py / data_query.py / office_io.py
│   ├── laya_client.py        # 离线决策服务客户端（影子期只作对照）
│   ├── laya_ensure.py / laya_record.py   # Laya 服务就位与记录
│   ├── homework_model.py     # 作业模式聚合模型（Realization A）
│   ├── thinking_model.py     # 思考板块聚合模型（Realization A，v4.11.0）
│   ├── archive_tasks.py      # 任务目录归档（只移动不删除）
│   ├── gen_skill_index.py / perf_baseline.py / git_check.py
│   ├── loop_auto.py          # 步骤级循环·自动启用建议器（只读 trace，不改 plan，v4.51.0）
│   ├── loop_selftest.py      # 步骤级循环·门禁自测（正控 + 阴性对照 20 例）
│   ├── checkpoint_selftest.py# 检查点判据可复跑用例（28 例，v4.47.0）
│   ├── geom-probe.js         # 页面侧几何取数（CDP 注入，审美判据渲染层用）
│   ├── judges.json           # 七块快判的问题模板
│   ├── model_tiers.json      # 模型档位配置（strong / mid / cheap）
│   ├── fixtures/             # 校验器测试夹具（humanize）
│   └── setup_env.ps1 / run_stage.ps1
├── tests/                    # 仓内测试（v5.0.0：unit/ 分层与契约单测 + distribution/ 干净安装、CLI 契约、工具仓独立运行；run_all.py 汇总；**不在分发白名单**）
├── references/               # 45 份下沉手册（= 43 .md + 2 .yaml；judge 契约 / 流程模型 / 门禁口径 / 推送路由…）
├── assets/                   # 根下 6 份（plan / report / ledger 模板 ＋ .gitignore 模板 ＋ thinking-gold.yaml ＋ 熔断报告模板.md）+ templates/ 项目模板库（12 份 .yaml）
├── tasks/                    # 活跃任务档案（plan.yaml / 报告 / 交付物）
│   └── _archive/             # 历史任务归档（仅本地保留，不入版本控制）
└── _archive/                 # 本地归档
    ├── changelog.md          # 演进台账（只追加，勿整篇读）
    └── backups/              # 备份（不入版本控制）
```

## 注意事项

- **凭据安全**：`AI_API_KEY`、`GH_TOKEN`、`GITHUB_TOKEN` 等一律走环境变量，不落盘、不进日志；`.gitignore` 已过滤凭据类（项目 Git 开发规范 §4.1 第⑤类）共 9 条规则。
- **出站纪律**：外发文件不得含本机用户名主目录路径（`outbound_scan.py` 强制，命中即阻塞推送）；文档中路径请用 `~/.workbuddy/...` 或 `<用户名>` 占位。
- **本地归档不入库**：`tasks/_archive/` 与 `_archive/backups/` 在 `.gitignore` 中，克隆者侧不会拿到历史归档；依赖旧快照对照的脚本（如 `perf_baseline.py`）对此有优雅降级。
- **推送三原则**：默认 dry-run、`--apply` 才写远端；删除远端文件必须显式 `--allow-delete`；推送后用 `verify_push.py` 独立验收，不自证。
- **推送不是 `git push`**：技能仓推的是**文件内容**（`push_ontology.py` 走 `api.github.com` Git Data API + `base_tree` 增量），不是提交历史，故本地 `dev` 与远端 `main` 的历史分叉不构成障碍，也不需要 force push。
  ⚠️ **由此产生的必然现象（别当成缺陷）**：同一条改动会在两边各留一个**提交号不同**的 commit —— 本地 `git commit` 用你的 git 身份（作者邮箱 `…@users.noreply.github.com`），远端那条由 API 以 token 账号身份**新建**（邮箱不同、晚数十秒、parent 是远端上一条），message 相同而 `sha` 必然不等。实测：本地 `9b9450a` ↔ 远端 `c99e772`，同一条 `chore(privacy)`，**内容完全相同、sha 不同**。因此 `git log` 条数与 GitHub 网页对不上（如 `dev` 101 条 vs 远端 139 条）**属正常** —— 同一件活儿记了两套账，不是谁落后谁。**判断两边是否同步只看内容**（`verify_push.py` 的逐文件 blob sha 比对），不看提交号；本地历史也**不是**远端历史的超集，别拿它做 `blame` 或「回滚到某个远端版本」。
- **分支约定**：`main` 只放稳定可运行版；新功能走 `dev`，并行实验各建 `exp-xxx`；commit 注释类型取自 `references/git-conventions.md` 枚举，机器校验见 `scripts/git_check.py`。
- **门禁口径**：`checks.py skill` 的计数与阈值是**版本相关的状态量**，跨版本不可直接相减；改判据须先量影响面，**不为消 FAIL 改判据、更不为消红改口径**。历史 v5.0.0 基线为 **通过 104/104，FAIL=0，SKIP=0，WARN=0**（`checks.py skill` 末行自报；v5.0.0 未增判据数：本轮为架构收口与测试化，新旧判据输出与既有 117 份存量计划回归逐字一致；较 v4.52.0 的 103/103 多 1 项包模块清单对账，于 v4.53.0 加入）。计数随判据增减而变（每新增一个脚本通常 +1 项），**横比无意义、纵比须同版本**。
- **平台限制**：技能面向 Windows / Git Bash 环境；`setup_env.ps1` 依赖 Windows PowerShell 5.1（脚本注释为 ASCII-only，因为 5.1 按 ANSI/cp936 读文件，非 ASCII 注释会吞掉下一行代码）。
