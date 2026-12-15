# -*- coding: utf-8 -*-
"""checks 核心层：import、常量、通用工具（不依赖任何其他 checks_* 模块）

由 `scripts/checks.py` 拆分而来（v4.4.2 结构与可维护性优化，行为不变）。
依赖方向：core ← parity ← judges ← cmds ← entry（严格单向，无循环）。
"""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__))
if _HERE not in _sys.path:
    _sys.path.insert(0, _HERE)

import argparse
import ast
import hashlib
import json
import py_compile
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

# v4.51.4 / 架构评估 P0-2：交付物解析统一到 `artifacts.py`（唯一事实源）。
#   本模块保留旧名作为兼容导出（`audit_step` / `_step_tokens` / `_candidate_paths` /
#   `_is_file_like` / `_expand_braces` / `_clean_token`），`checks.py` 的 `from checks_core import *`
#   与 `checks_judges` / `checks_cmds` 的显式导入面因此保持不变。
from artifacts import (  # noqa: F401
    audit_step,
    candidate_paths as _candidate_paths,
    clean_token as _clean_token,
    deliverable_paths,
    expand_braces as _expand_braces,
    is_file_like as _is_file_like,
    legacy_deliverable_paths,
    protected_paths,
    split_tokens as _split_tokens,
    step_tokens as _step_tokens,
)

# v4.53.0 / 架构评估 P2-2：范围常量定义处迁至 `aiwf/domain/scope.py`（零外部依赖小模块，
#   `gate.py` 按路径直接加载该文件而不再加载整个 CLI）；本模块保留旧名导出，
#   `checks.py` 的 `from checks_core import *` 与 `guard_constants.py` 口径不变。
from aiwf.domain.scope import INFRA_EXCEPTIONS, SCOPE_AUTH_KEY  # noqa: F401
# v4.53.0 / P1-3 + P2-1：trace 语义统一到 `aiwf/domain/trace.py`（覆盖 vs 单步绑定）；
#   `_read_trace` / `_read_trace_records` / `_loop_trigger_hits` 旧函数保留为委托壳。
from aiwf.domain import trace as _aiwf_trace

VALID_TRACE_OUTCOMES = _aiwf_trace.TRACE_OUTCOMES   # 单一源：aiwf.domain.trace.TRACE_OUTCOMES
# v5.0.0：诊断累积列表收进 `aiwf.validation.context.state`（RunState），此处为兼容别名（同一 list 对象）。
from aiwf.validation.context import state as _run_state  # noqa: E402
results: list[tuple[str, str, str]] = _run_state.results  # (状态, 检查项, 说明)
from aiwf.contracts.specs import *          # noqa: F401,F403 —— 判据常量（v5.0.0 下沉，checks_core 兼容转出）
from aiwf.contracts.specs import (  # noqa: F401 —— 下划线名不随 `import *` 导出，显式转出
    _BARE_CELL,
    _DECL_BEGIN,
    _DECL_END,
    _SEP_CELL,
    _TRACE_HINT,
)
from aiwf.domain.plan_helpers import (  # noqa: F401 —— 通用 helper 下沉 aiwf.domain（v5.0.0）
    _resolve,
    _task_dir,
    _capability_ok,
    _frontmatter,
    _norm_abs,
    _under,
    _sha256_file,
    _step_input_paths,
    _validate_reflect_block,
    _validate_loop_block,
    _loop_auto_cfg,
    _selftool_marker_in,
    _selftool_scan_candidates,
    _selftool_ledger,
    _selftool_registered,
    _attr_chain,
    _PlatVisitor,
    _norm_cell,
    _norm_cell_full,
    _DeclError,
    _require_yaml,
    _SELFTOOL_LEDGER_CACHE,
)


"""checks.py - ai-workflow 自检工具（子命令式）。

子命令:
    skill [--skill-dir DIR]      技能自身完整性自检（开发/改造后用）
    plan <plan.yaml|任务目录>     任务执行计划校验 + Anti-drop 交付物对账（阶段 3/5 用）
    status [--workspace DIR]     工作区任务总览：层级/步骤完成/交付物完成度/陈旧任务归档建议（阶段 0/6 用）
    mark <plan.yaml> <id> <状态>  安全更新某步骤状态（替代手工编辑，保留文件其余内容）
    decide <plan.yaml> --point …  追加一条能力决策记录到 meta.决策记录（自主决策层留痕，v3.0.0）
    revise <plan.yaml> --trigger … 追加一条计划修订到 meta.计划修订（重规划留痕，v3.0.0）
    selftool <plan.yaml> --name …  追加一条自研工具/技能登记到 meta.自研工具（公开留痕，v3.1.0）

用法:
    python checks.py skill
    python checks.py plan "E:/ChatGPT/工作流/tasks/xxx/plan.yaml" --base "E:/ChatGPT/工作流"
    python checks.py status --workspace "E:/ChatGPT/工作流"
    python checks.py mark "E:/ChatGPT/工作流/tasks/xxx/plan.yaml" 3 完成
    python checks.py decide "…/plan.yaml" --point "缺什么" --basis "一句话判据" --capability 事实 --choice "gh api …"
    python checks.py revise "…/plan.yaml" --trigger R1 --change "新增步骤 3b"
    python checks.py selftool "…/plan.yaml" --name "publish_tools.py" --purpose "推送自研工具到 public 仓" \
        --scenario "产生自研脚本/技能时用；复用第三方或改既有文件时不用" \
        --repo "https://github.com/Garvin666/ai-workflow-tools/blob/main/scripts/publish_tools.py"

skill 子命令检查项:
    1. SKILL.md 存在且 frontmatter 含 name / description / agent_created
    2. 文档间引用完整性（SKILL.md 与 references/*.md 中 `路径.ext` 引用是否真实存在）
    3. assets/templates/*.yaml 统一 schema 字段齐全（9 字段，含 workspace 工作区根）
    4. assets/plan-template.yaml 必填键存在
    5. scripts/*.py 语法编译通过（py_compile；`.pyc` 输出到**系统临时目录**，不产生 __pycache__）
    6. 口径守卫（v3.5.0 / P0-3）：**解析手册与模板**里定义的取值，断言其与下方代码常量为同一集合 ——
       消灭"同源只靠注释声明、不靠测试保证"。覆盖 8 个物理量：模型档位 / 步骤状态 / 能力类 /
       重规划触发 / 熔断状态 / 反思触发 / 终止策略 / 提交类型（v4.6.0 新增，三源含工具侧常量）。
       **解析不到即 FAIL**（守着一条读不到的规则等于没有规则）。
    7. 入口判定主类（v4.2.0）：**两半分开，各自的声明与各自的能力对齐** ——
       ① 确定性（FAIL）：`references/self-judge.md` §1 的「机器可读声明块」（一对 ASCII 标记圈定）
          须在**源规格面内恰一处**（源规格见 `CATEGORY_SOURCES`：`SKILL.md`＋`references/*.md`＋`assets/*.md`＋`assets/*.yaml`，**不递归**；技能根目录、`scripts/`、`references/` 子目录、`assets/*.txt`／`assets/templates/` **不在扫描面内**），块形合法（含「首格整格一个裸词」），块内取值集合须恰好等于 `VALID_CATEGORY`；
       ② 启发式（**WARN，不作门禁**）：源规格面内「主类疑似列」扫描，可疑取值只提示并附文件名+行号。
       ⚠️ v4.2.0 前四轮曾在①的位置用「全手册找表头 `| 主类 |`」的解析，被独立复核（未参与实现者）
          实测出 14 种假绿 + 2 种误报（含 §10 那一行被误判成表头）→ **前提不成立，改口径而非再加固正则**。

plan 子命令检查项:
    1. YAML 可解析（需 pyyaml：setup_env.ps1 已纳入依赖）
    2. meta 必填（任务 / 验证信号 / 工作区根）；steps 必填（做什么 / 验证方式 / 状态 / 交付物）
    3. 状态取值合法（待办 / 进行中 / 完成 / 受阻 / 熔断）
    4. Anti-drop 对账：状态=完成的步骤，其「交付物」必须真实存在（不接受"应该生成了"）
       —— 非文件型交付物（如「本次对话记录」）标记为 SKIP，需人工确认
    5. 熔断门禁（v2.5.2）：meta「熔断状态」取值合法（正常 / 已熔断，留空视为正常）；
       已熔断（或存在状态为「熔断」的步骤）时——必须存在《熔断报告》且含 5 个必填字段，
       并直接判 FAIL：**已熔断的任务不得作为可交付物**（见 SKILL.md 熔断机制）
    6. 交付物路径解析口径（v2.5.2）：相对路径**只**以 --base（工作区根）为基准；
       工作区根之外的文件必须写绝对路径（旧的跨目录兜底通道已移除）
    7. 自研工具留痕（v3.1.0）：meta「自研工具」可选，一旦填写每项必含
       名称/用途/适用场景/仓库链接（空值或占位符链接判 FAIL；『待推送』判 SKIP 需人工确认）
    8. 模型档位合法（v3.4.0 / P9-c）：steps[].「模型档位」可选，留空即跳过；
       一旦填写必须在 strong/mid/cheap/default 内（取值定义见 references/routing-guide.md）
    9. 交付物越界（v3.5.0 / P0-1，红线③机器化）：交付物解析后落在 `meta.工作区根` 之外 →
       FAIL；`meta.越界授权` 登记的路径作白名单，基础设施例外路径（技能目录 / venv / 缓存）自动豁免。
       ⚠️ **旧模板兼容**：plan 里**没有**「越界授权」键（早于 v3.3.0 的产物）时只出 WARN 不阻断 ——
       不为一个新判据去追认历史计划（那等于拿新规则改写旧证据）。
    10. 自研工具漏登记（v3.5.0 / P1-1）：本任务交付物中带 `[自研工具]`/`[自研技能]` 标注头、
       却未登记进 `meta.自研工具` → **WARN**（不是 FAIL：标注头只是充分线索，登记才是判据）。
    11. 阶段门禁（v3.5.0 / P2-2）：阶段 2「方案评审」与阶段 4「数值口径」各一条最低成本门禁，
       **只出 WARN**（首版刻意不设 FAIL，避免造出随机 FAIL 源）。
    12. 反思重试配置（v4.1.0）：meta「反思重试配置」可选，缺省即 SKIP（向后兼容旧 plan）；
        一旦填写必须结构合法（最大重试次数整数 ≥1 / 触发条件为 T1–T3 子集 /
        终止策略在枚举内），步骤级覆盖同口径；语义（重试是否真改了）不机器判定，靠抽查。
    13. 入口判定（v4.2.0）：meta「入口判定」可选 —— 阶段 0 第 1 步 self-judge 的产出，
        完整契约见 references/self-judge.md。**L2／层级不明 ⇒ 整段缺省判 FAIL**（v4.14.0 起，用户 2026-09-28 拍板）；**L1 出口**：显式声明 `meta.任务层级: L1` ⇒ 汇总为**一条 SKIP**（「不算缺口」）。
        一旦填写须结构合法（category ∈ chat/code/content、
        distribution 恰含三键且和=1、confidence ∈ [0,1]、dimensions 含 D1–D5、
        route_hint 非空、ambiguity 为 bool、secondary 留空或在枚举内），非法即 FAIL。
        ⚠️ **它仍不是准确率门禁**：升格判的是「有没有落盘」；confidence 由模型自填、校准无法被机器证明。
    14. 方法选用（v4.4.0）：meta「方法选用」可选 —— 阶段 3 第②步 method-judge 的产出，
        完整契约见 references/method-judge.md。**L2／层级不明 ⇒ 整段缺省判 FAIL**（v4.14.0 起，用户 2026-09-28 拍板）；**L1 出口**：显式声明 `meta.任务层级: L1` ⇒ 汇总为**一条 SKIP**（「不算缺口」）。
        ⭐ **v4.14.0 同批契约变更**：L2 **每步都要落盘**，**含显式否定结论**（`needs_tool: false` 也要写 ——
        「这一步不必引入工具」是**结论**，不是免写理由）；否则「该记未记」与「本就无需记」机器不可区分
        （v4.13.0 曾因此只报 SKIP）。一旦填写须结构合法（gap_class ∈ 知识/算力/事实/手脚 及其 '+' 组合、
        candidates 为含 tool/fit_score 的列表、needs_tool 为 bool、confidence ∈ [0,1]、
        route_hint 非空），非法即 FAIL。
        ⚠️ **它仍不是准确率门禁**：升格判的是「有没有落盘」；confidence 由模型自填、校准无法被机器证明。
    15. 方法选用抽样人审（v4.4.0）：**非门禁，只指路** —— 当 `meta.方法选用` 存在
        `needs_tool=true` 或 `confidence < 0.95` 的条目时，WARN 列出建议抽样的条目；
        均不满足则 OK。契约 §10 把「工具选用↔人工复核**一致率**」列为**人审**信号，本项
        只把**抽样池**指出来，**判定靠人**（机器无法判"选得对不对"）；未证实前只报
        **一致率**、**不声称准确率**。

    16. 检索判定（v4.5.0）：meta「检索判定」可选 —— 阶段 3 第 5 条之前由 `retrieval-judge` 产出，
        完整契约见 references/retrieval-judge.md。**L2／层级不明 ⇒ 整段缺省判 FAIL**（v4.14.0 起，用户 2026-09-28 拍板）；**L1 出口**：显式声明 `meta.任务层级: L1` ⇒ 汇总为**一条 SKIP**（「不算缺口」）。
        ⭐ **v4.14.0 同批契约变更**：L2 每次动手查之前都要落盘，**含否定结论**（`needs_retrieval: false`／
        「本任务无需检索」也要写）。一旦填写须结构合法（source_class ∈ 本地资产/历史留痕/知识库/
        技能手册/联网 及其 '+' 组合、candidates 为含 tool/fit_score 的列表、needs_retrieval 为 bool、
        confidence ∈ [0,1]、route_hint 非空），非法即 FAIL。
        ⚠️ **它仍不是准确率门禁**：升格判的是「有没有落盘」；confidence 由模型自填、校准无法被机器证明。
    17. 检索判定抽样人审（v4.5.0）：**非门禁，只指路** —— 当 `meta.检索判定` 存在
        `needs_retrieval=true` 或 `confidence < 0.95` 的条目时，WARN 列出建议抽样的条目；
        均不满足则 OK。口径与检查项 15 逐条相同：只把**抽样池**指出来、**判定靠人**；
        未证实前只报**一致率**、**不声称准确率**。
    18. 作业判定（v4.7.0）：meta「作业判定」可选 —— 阶段 0 作业识别由 `homework-judge` 产出，
        完整契约见 references/homework-judge.md、模式语义见 references/homework-mode.md。
**L2／层级不明 ⇒ 整段缺省判 FAIL**（v4.14.0 起，用户 2026-09-28 拍板）；**L1 出口**：显式声明 `meta.任务层级: L1` ⇒ 汇总为**一条 SKIP**（「不算缺口」）。一旦填写须结构合法
        （mode ∈ 作业题/讲解题/非作业、distribution 恰含三键且和=1、confidence ∈ [0,1]、
        dimensions 含 W1–W5、ambiguity 为 bool、route_hint 非空），且 **`needs_homework` 派生值
        必须 = `mode ≠ 非作业`**（不等即 FAIL —— 这是确定性判据，不采信模型自报），非法即 FAIL。
        ⚠️ **它仍不是准确率门禁**：升格判的是「有没有落盘」；confidence 由模型自填、校准无法被机器证明。
    19. 作业判定抽样人审（v4.7.0）：**非门禁，只指路** —— 口径与检查项 15/17 逐条相同。
    20. 学习判定（v4.8.0）：meta「学习判定」可选 —— 阶段 6 收尾由 `learning-judge` 产出，
        完整契约见 references/learning-judge.md、管线与门槛见 references/learning-model.md。
**L2／层级不明 ⇒ 整段缺省判 FAIL**（v4.14.0 起，用户 2026-09-28 拍板）；**L1 出口**：显式声明 `meta.任务层级: L1` ⇒ 汇总为**一条 SKIP**（「不算缺口」）。一旦填写须结构合法
        （kind ∈ 偏好/领域知识/流程坑/事实/无、distribution 恰含五键且和=1、confidence ∈ [0,1]、
        dimensions 含 V1–V5、ambiguity 为 bool、route_hint 非空），并有两条**确定性判据**：
        `needs_learning` 必须 = `kind ≠ 无`；`kind` 含『无』又含其它类型 → FAIL（"没有"与"有"并列无意义）。
        ⚠️ **它仍不是准确率门禁**：confidence 由模型自填；且**结构合法不代表"学对了"**（判得准不准靠抽查）。
    21. 学习判定抽样人审（v4.8.0）：**非门禁，只指路** —— 口径与检查项 15/17/19 逐条相同。

    22. 审美判据（v4.9.0）：meta「审美判据」可选 —— 设计类产物（交付物含 `.css`）的机器验收。
        判据集：`references/aesthetic-rubric.yaml`（36 条）；校验器：`scripts/check_aesthetics.py`。
        **触发信号 = 交付物里出现 `.css`**（确定性信号，不看 category）。**整段缺省 → 只 WARN**
        （向后兼容旧 plan、不追认历史计划；且仅在确实有 `.css` 交付物时才提示，非设计类任务判 SKIP）。
        一旦填写须结构合法（`产物类型` ∈ ui/ppt/chart/image、`产物` 为非空的真实存在 `.css` 列表、
        `判据集` 存在或省略取默认），且 **checks.py 实跑校验器**：
        —— 实跑命中 FAIL 且未被 `豁免` 覆盖 → **FAIL**（阻断交付）；
        —— `豁免` 是唯一出口，**必须写理由**并逐条留痕；「豁免了却本次并没有 FAIL」→ WARN（防橡皮图章）。
        **渲染层**（v1.2.1 / P3）：`产物` 每项可为 `{路径, 渲染色}`；登记 `渲染色` 即把 `--geom`
        传给校验器，R1-R4 才实跑；未登记则这几条判 SKIP 并出 WARN 明说「**未检测**，不是通过」。
        取数器 `scripts/geom-probe.js`（页面侧、只读 DOM，由 CDP 驱动注入；**v3 起节点带
        `bgAlpha`**，R4 几何重叠依赖它，缺则 R4 判 SKIP「结构性不适用」）。
        ⚠️ v1.2.2：**「登记了渲染色」也不等于「R 组跑起来了」** —— geom 存在但作用域没命中 /
        nodes 为空时 R 组仍全 SKIP，此时渲染层注记**照样是 WARN**（开关存在 ≠ 干预生效）。
        故暴露率按**校验器实际产出的 R 组状态**计数，不按"带没带 geom"。
        ⚠️ 同理，判据集里凡 source 讲「**画面内**」的（G1/G6/R1-R4）**必须吃渲染结果**：
        拿令牌清单顶该口径会造出成片假 FAIL（实测 21/21），故无 `--geom` 时这几条判 SKIP。
        ⚠️ **不采信 plan 里自报的 FAIL 数** —— 判据只有一条：「我实跑出来是什么」。

    23. 任务产物清理（v4.10.0）：meta「清理」可选 —— 阶段 6 第 7 条 `scripts/cleanup_task.py`
        的登记。**L2／层级不明 ⇒ 整段缺省判 FAIL**（v4.14.0 起，用户 2026-09-28 拍板）；**L1 出口**：显式声明 `meta.任务层级: L1` ⇒ 汇总为**一条 SKIP**（「不算缺口」）。
        一旦填写须结构合法（`状态` ∈ 已清理/无待清理项/未完成/已拒绝、`清单` 若填则必须
        解析到位、`文件数`/`字节数` 若填则须为非负整数），非法即 FAIL。
        ⚠️ **状态由执行者填写、机器只校验结构** —— 「确实安全清过」靠抽查，
        **不得把本字段读成「工作区已干净」**（清理有失败项时只报「未完成」，见阶段 6 第 7 条）。

    26. 文风判据（v4.15.0）：meta「文风判定」可选 —— 面向人阅读的散文正文的机器验收（style-judge 的验收层）。
        判据集：`references/humanize-rubric.yaml`（31 条，A–F 六组）；校验器：`scripts/humanize_scan.py`；
        契约：`references/humanize-judge.md`。
        **L2／层级不明 ⇒ 整段缺省判 FAIL**（与检查项 13/14/16/18/20/23/24 同口径）；**L1 出口**：显式声明
        `meta.任务层级: L1` ⇒ 汇总为**一条 SKIP**（「不算缺口」）。
        一旦填写须结构合法（`verdict` ∈ 走去味/只登记/已达标/不适用、`distribution` 恰含四键且和=1、
        `confidence` ∈ [0,1] 且 = max(distribution)、`dimensions` 含 S1–S5、`ambiguity` 为 bool、
        `route_hint` 非空、`needs_humanize` 为 bool 且 =（verdict == 走去味）、`适用范围` 非空），非法即 FAIL。
        且 **checks.py 实跑校验器**（与检查项 22 同口径，**登记里的数字一概不采信**）：
        —— `产物` 每项须为真实存在的文本产物（.md/.txt/.docx），逐项跑 `humanize_scan.py --gate`；
           实跑命中 FAIL 且未被 `豁免` 覆盖 → **FAIL**（阻断交付）；
        —— `改写前`/`改写后` 同时登记时，跑 `--diff-fidelity`：**零丢失、零新增**才算过；
           任一类目有差异 → **FAIL**（这是本工作区核心痛点「描述与实现不符」的机器化）。
        `豁免` 是唯一出口，**必须写理由**并逐条留痕；「豁免了却本次并没有 FAIL」→ WARN（防橡皮图章）。
        ⚠️ **它不是 AI 检测器**：不判作者身份、不保证过任何检测器（契约 §10）；模式命中 ≠ AI 生成；
        machine 档只覆盖可枚举的表层特征，17 条 SKIP 档只能人审 —— **不得宣称已全覆盖**。
        ⚠️ **`已达标` ≠ 没问题**：SKIP 档是**未检测**，不是通过。
        ⚠️ **触发信号与审美判据不同**：本项不用「交付物后缀」做确定性触发（散文正文可内嵌在别的产物里，
        靠后缀会漏），改由 style-judge 自报。**代价：漏报（该登记没登记）机器抓不到** —— 如实登记此边界。

状态取值: OK / FAIL / SKIP / **WARN**（WARN 只提示、不计入 FAIL，也不改变退出码）

退出码: 0 = 全部通过；1 = 有 FAIL（不可交付）；2 = 用法错误
"""
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

# v5.0.0：ok/fail/skip/warn/result_line 的单一实现在 `aiwf.validation.engine`（写 `state.results`）；
#   此处为兼容转出（`checks_core.ok` 等旧导入面不变，`results` 仍是同一 list 对象）。
from aiwf.validation.engine import ok, fail, skip, warn, result_line  # noqa: E402,F401

# v4.51.4：`_expand_braces` / `_candidate_paths` / `_is_file_like` 已迁至 `artifacts.py`，
#   顶部 import 仍导出旧名（`checks_judges` / `checks_cmds` 的导入面不变）。
#   `_candidate_paths` 的唯一候选口径（相对路径只以 --base 为基准，v2.5.2 收窄）随迁，
#   旧两条兜底通道已移除的理由见 `artifacts.candidate_paths` docstring。

def load_plan(path: Path) -> dict:
    yaml = _require_yaml()

    if path.is_dir():
        path = path / "plan.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}

# v4.51.4：`_clean_token` / `audit_step` 已迁至 `artifacts.py`（顶部 import 兼容导出）。
#   `audit_step` 的返回结构（id/状态/交付物总数/存在数/缺失/非文件型）保持不变。

def _pad(text: str, width: int) -> str:
    """按显示宽度补齐（中文/全角算 2 列）。"""
    disp = sum(2 if ord(ch) > 0x2E80 else 1 for ch in text)
    return text + " " * max(1, width - disp)

def _set_meta_fuse(plan_path: Path, value: str) -> bool:
    """在 `meta` 块内设置 `熔断状态` 键（已存在则就地替换，缺失则插入到 meta 末尾；幂等）。

    存在的意义：熔断**复位**要求「meta 改回正常」+「熔断步骤改回非熔断」两步。
    若第一步只能手改 YAML，复位链路就留了个易错的人工口子（且与 `mark` 替代手工编辑的
    设计目标不一致）。本函数让两步都能被工具完成：`mark <plan> <step> <status> --fuse 正常`。
    """
    lines = plan_path.read_text(encoding="utf-8").splitlines(keepends=True)
    key_re = re.compile(r"^\s{2}熔断状态\s*:")
    in_meta, last_meta = False, None
    for i, ln in enumerate(lines):
        if re.match(r"^meta\s*:\s*$", ln):
            in_meta = True
            continue
        if not in_meta:
            continue
        if re.match(r"^\S", ln):  # 顶层键 → meta 块结束
            in_meta = False
            continue
        if key_re.match(ln):
            lines[i] = f"  熔断状态: {value}\n"
            plan_path.write_text("".join(lines), encoding="utf-8")
            return True
        if ln.strip():
            last_meta = i
    if last_meta is None:  # 没有 meta 块，不擅自新建
        return False
    lines.insert(last_meta + 1, f"  熔断状态: {value}\n")
    plan_path.write_text("".join(lines), encoding="utf-8")
    return True

def _load_batch(path: str) -> list[tuple[str, str]]:
    """解析批量文件：每行 `<step_id> <status>`（空白分隔），# 开头或空行忽略。"""
    p = Path(path)
    if not p.exists():
        fail("批量文件存在", str(p))
        raise SystemExit(1)
    pairs = []
    # utf-8-sig: Windows 侧用 Out-File/记事本写出的文件常带 BOM，带 BOM 时首个 step_id 会变成
    # 『\ufeff1』而恒匹配不上（v2.5.3 实测：`mark --batch` 报「找到该步骤的『状态』行 — id=1」）。
    for ln in p.read_text(encoding="utf-8-sig").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        if len(parts) < 2:
            fail("批量文件行格式", f"『{s}』应为『<step_id> <status>』")
            raise SystemExit(1)
        sid, st = parts[0], parts[1]
        if st not in VALID_STATUS:
            fail("状态合法", f"『{st}』不在 {VALID_STATUS}")
            raise SystemExit(1)
        pairs.append((sid, st))
    if not pairs:
        fail("批量文件非空", str(p))
        raise SystemExit(1)
    return pairs

def _yaml_scalar(s: str) -> str:
    """把任意字符串写成安全的 YAML 双引号标量（JSON 字符串即合法 YAML flow 标量）。"""
    return json.dumps(s, ensure_ascii=False)

def _append_meta_list(plan_path: Path, key: str, item_lines: list[str]) -> bool:
    """向 meta.<key> 追加列表项（块式 YAML），保留文件其余内容与注释。

    走**就地行操作**而非 yaml.dump —— 与 `_set_meta_fuse` / `cmd_mark` 同一风格：
    整份 dump 会吃掉 plan.yaml 里所有注释与键序，那才是真正的信息损失。
    """
    lines = plan_path.read_text(encoding="utf-8").splitlines(keepends=True)
    key_re = re.compile(rf"^  {re.escape(key)}\s*:(.*)$")
    in_meta, key_idx, meta_end = False, None, None
    for i, ln in enumerate(lines):
        if re.match(r"^meta\s*:\s*$", ln):
            in_meta = True
            continue
        if not in_meta:
            continue
        if re.match(r"^\S", ln):  # 顶层键 → meta 块结束
            meta_end = i
            break
        if key_re.match(ln):
            key_idx = i
    if meta_end is None:
        meta_end = len(lines)

    if key_idx is None:  # meta 内无该键 → 插到 meta 末尾
        lines[meta_end:meta_end] = [f"  {key}:\n"] + item_lines
        plan_path.write_text("".join(lines), encoding="utf-8")
        return True

    # 已有该键：识别 `[]` 占位（可能带行尾注释），并跳到列表块末尾
    val = lines[key_idx].split(":", 1)[1].split("#", 1)[0].strip()
    if val == "[]":
        # 只移除 `[]` 占位，保留该行注释
        lines[key_idx] = re.sub(r"(:\s*)\[\]", r"\1", lines[key_idx], count=1)
        insert_at = key_idx + 1
    else:
        insert_at = key_idx + 1
        while insert_at < meta_end and (not lines[insert_at].strip()
                                        or lines[insert_at].startswith("    ")):
            insert_at += 1
    lines[insert_at:insert_at] = item_lines
    plan_path.write_text("".join(lines), encoding="utf-8")
    return True

# v4.51.4：`_step_tokens` 已迁至 `artifacts.step_tokens`（顶部 import 兼容导出）。

def _loop_trigger_hits(recs: list, sid: str, auto: dict, n_steps: int) -> list:
    """委托 `aiwf.domain.trace.loop_trigger_hits`（v4.53.0 / P2-1：只认**单步绑定**事件）。

    旧签名保留（`checks_judges` / 既有调用面不变）。合并事件不归属任何单步
    （只计覆盖并标归属不明，见 `aiwf.domain.trace.attribution_unknown`）。
    """
    return _aiwf_trace.loop_trigger_hits(recs, sid, auto, n_steps)


def _jsonl_append(path: Path, rec: dict) -> None:
    """追加一行 jsonl，目录不存在则建。**追加不覆盖**（与 mark/decide/revise 同风格）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _read_trace(path: Path) -> tuple[set[str], list[str]]:
    """委托 `aiwf.domain.trace.read_steps_actions`（v4.53.0 / P1-3）。

    覆盖语义保留：合并步骤 `step="1,2"` 切分后计入所有覆盖的 id（v4.51.2 起的切分口径
    已收口到 domain 层唯一实现；与单步计量口径的分界见 `aiwf/domain/trace.py`）。
    """
    return _aiwf_trace.read_steps_actions(path)


def _read_trace_records(path: Path) -> list[dict]:
    """委托 `aiwf.domain.trace.read_records`（坏行/空行跳过，与 `_read_trace` 同纪律）。"""
    return _aiwf_trace.read_records(path)


