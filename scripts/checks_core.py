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

DEFAULT_SKILL_DIR = Path.home() / ".workbuddy" / "skills" / "ai-workflow"
TEMPLATE_FIELDS = (
    "task_type",
    "confirmed_at",
    "workspace",
    "goal",
    "inputs",
    "deliverable",
    "acceptance",
    "constraints",
    "research",
)
PLAN_META_REQUIRED = ("任务", "验证信号", "工作区根")
PLAN_STEP_REQUIRED = ("做什么", "验证方式", "状态", "交付物")
VALID_STATUS = ("待办", "进行中", "完成", "受阻", "熔断")
VALID_FUSE = ("正常", "已熔断")
VALID_CAPABILITY = ("知识", "算力", "事实", "手脚")
VALID_TRIGGER = ("R1", "R2", "R3", "R4", "R5", "R6")
VALID_MODEL_TIERS = ("strong", "mid", "cheap", "default")
VALID_REFLECT_TRIGGER = ("T1", "T2", "T3")
VALID_TERMINATION = ("升级返修复查", "触发熔断", "升级用户决策", "重规划R")
LOOP_KEY = "循环"
LOOP_META_KEY = "循环配置"
LOOP_MAX_ROUNDS_DEFAULT = 3
LOOP_MAX_ROUNDS_CAP = 10
LOOP_TAUTOLOGIES = frozenset({"true", ":", "exit 0", "echo ok", ": ok", "t1", "t2", "t3"})
# v4.51.0：长任务/大工作量的**自动启用**判定。
#   ⚠️ 口径先摆正：loop 解决的是「一次跑不对、需多轮收敛」，**不是「耗时长」**。
#     耗时长该走 `检查点`（v4.47.0 断点续跑）；把「时长」当 loop 唯一触发条件会造出
#     「跑得慢就多跑几轮」的空转。故核心判据是**收敛困难**（重试耗尽、连续失败），
#     时长只作**可选辅助**（默认阈值 0 = 关闭，因为本机无真实 duration 分布可标定；
#     凭空设默认值会得到「恒不触发」或「恒误触发」的判据，两者都比没有更坏）。
LOOP_AUTO_KEY = "自动启用"
LOOP_EXEMPT_KEY = "循环豁免"
LOOP_AUTO_DEFAULTS = {
    "开关": True,
    # 计划规模门槛：少于该步数视为短任务，整段不判（短任务开 loop 是纯浪费）
    "最小步骤数": 6,
    # 与 `meta.反思重试配置.最大重试次数=3` 同源推导：用掉 2 次仍不 ok ⇒ 不是单次偏差
    "单步重试阈值": 2,
    # 一次失败可能是抖动，连续两次说明有系统性偏差
    "连续失败轮数": 2,
    # 0 = 不按时长判（默认关闭，理由见上）
    "单步时长阈值_ms": 0,
}
LOOP_AUTO_RANGES = {
    "最小步骤数": (1, 100),
    "单步重试阈值": (1, 20),
    "连续失败轮数": (1, 10),
    "单步时长阈值_ms": (0, 86_400_000),
}
# 恒真信号的正则补充：字面枚举挡不住 `pytest -q || true` / `make; exit 0` 这类伪装。
#   ⚠️ 只认「结尾」且前面是 `||` 或 `;` —— `make test && echo ok` 是成功后打印，不是恒真。
LOOP_TAUTOLOGY_RE = re.compile(r"(?:\|\||;)\s*(?:true|:|exit\s+0)\s*$", re.IGNORECASE)
# 豁免理由的占位符：全匹配才算空话（理由正文里出现「无」不该被判空）
LOOP_EXEMPT_PLACEHOLDER = re.compile(
    r"\s*(?:无|暂无|没有|N/?A|n/?a|TODO|todo|XXX|xxx|待定|TBD|<[^>]*>|\{[^}]*\})\s*")
VALID_CATEGORY = ("chat", "code", "content")
# Git 提交类型（v4.6.0）：源规格 = `references/git-conventions.md` §3.2 + `references/data-model.md` §2.2
#   + `scripts/git_check.py` 的 `COMMIT_TYPES`（工具侧 —— 它要独立分发到 ai-workflow-tools，
#   故刻意不 import 本模块，于是形成**两处代码常量**；该漂移由 checks_parity 的「提交类型」
#   守卫项三源并集比对兜住）。
#   ⚠️ 扩展类型（chore/perf/test 等）须先经用户确认，再同步上述三处（见 git-conventions.md §3.2）。
VALID_COMMIT_TYPES = ("feat", "fix", "refactor", "docs")
# trace 事件行的「执行结果」（v4.47.0 / P2）：源规格 = `references/ops.md` 的
#   `执行结果取值：…` 行 + `references/data-model.md` 的 `| 执行结果 | 含义 |` 表
#   （两源并集比对由 checks_parity 的「执行结果」项兜住）。
#   ⚠️ 四态是**机器口径**：`result` 仍是自由文字（人读），本枚举只用于聚合统计
#   —— 把「月度协同健康度」从"数事件条数"变成"算成功率与重试率"。
#   ⚠️ 与「步骤状态」（待办/进行中/完成/受阻/熔断）**是不同物理量**：那个描述计划里的
#   位置，这个描述一次执行的结果；不得合并、不得互推（`blocked` ≠ `受阻` 的同义改写，
#   前者是一次事件被挡住，后者是计划里的一个步骤停在原地）。
VALID_TRACE_OUTCOMES = ("ok", "fail", "blocked", "skip")
DECISION_KEYS = ("决策点", "能力类", "依据", "选择")
REVISION_KEYS = ("触发", "变化", "时间")
MAX_REVISIONS = 3  # 超上限说明初始拆解有问题，应停下与用户重新对齐目标（非熔断）
SELFTOOL_KEYS = ("名称", "用途", "适用场景", "仓库链接")
SELFTOOL_PENDING = "待推送"
SELFTOOL_PLACEHOLDER = re.compile(r"[<>]|TODO|todo|XXX|xxx|\{|\}|待定|N/A")
FUSE_REPORT = "熔断报告.md"
FUSE_SECTIONS = ("触发条件", "已试路径", "卡点根因", "待决策选项", "复位条件")
REF_WHITELIST = {"plan.yaml", "Ledger.md", "memory/YYYY-MM-DD.md", "README.md",
                 # 用户级人格/记忆文件：按约定存在于 ~/.workbuddy/，不在技能目录内，不应按技能内引用校验
                 "USER.md", "MEMORY.md",
                 # 个人知识库 CLI（真实位置 ~/.workbuddy/kb/kb.py，同属用户级工具、不在技能目录内）。
                 # v4.8.0 学习模块起 references/ 多处按裸名引用它 ⇒ 补白名单的语义缺口，
                 # 而不是把文档措辞改歪去绕过检查（与 USER.md/MEMORY.md 同一处置，见 CHANGELOG v3.1.1 与 v4.6.0）
                 "kb.py"}
REF_EXTERNAL_PREFIXES = (".workbuddy/", ".scratch/", "历史数据集/", "backend/", "frontend/",
                         "indicators/", "daily_scheduler/", "tests/")
REF_PLACEHOLDER = re.compile(r"N{2,}|Y{2,}|M{2,}|D{2,}|<|>|\{|\}|xxx|XXX")
REF_PATTERN = re.compile(r"`([A-Za-z0-9_./\u4e00-\u9fff-]+\.(?:md|yaml|py|ps1))`")
INFRA_EXCEPTIONS = (
    "/.workbuddy/skills/",
    "/.workbuddy/binaries/python/envs/ai-workflow/",
    "/.workbuddy/cache/ai-workflow/",
)
SCOPE_AUTH_KEY = "越界授权"
SCOPE_HINT = ("（相对路径以 --base 为基准，故越界只可能来自绝对路径或 `..` 上跳；"
              "确需在工作区根之外产出时，须先取得用户**当次**授权并登记 `meta.越界授权`）")
results: list[tuple[str, str, str]] = []  # (状态, 检查项, 说明)
MARKS = {"OK": "[ OK ]", "FAIL": "[FAIL]", "SKIP": "[SKIP]", "WARN": "[WARN]"}
SELFTOOL_MARKERS = ("[自研工具]", "[自研技能]")
CODE_EXT = (".py", ".ps1", ".sh", ".bat", ".js", ".ts")
_SELFTOOL_LEDGER_CACHE: dict[str, list] = {}
_DECL_BEGIN = "<!-- ai-workflow:category-decl:begin -->"
_DECL_END = "<!-- ai-workflow:category-decl:end -->"
_SEP_CELL = re.compile(r"^:?-{2,}:?$")
_BARE_CELL = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{0,20}$")
CATEGORY_SOURCES = ("SKILL.md", "references/*.md", "assets/*.md", "assets/*.yaml")
# 入口手册体量预算（v4.19.0）：**软预算**，只报 WARN、永不 FAIL。
#   为什么是软预算：体量偏大属「可维护性」问题，不是「正确性」问题；判 FAIL 会把「手册偏大」
#   与「交付物有缺陷」划等号，而本仓既有纪律是新判据**先量影响面再定分级**（参见 v4.3.0 三条
#   判据的分级理由，以及 v3.5.0「噪音的结局是判据被整体绕过」的教训）。
#   ⚠️ 本常量是该阈值的**唯一口径源**：`references/skill-hygiene.md` 第 6 条只引用它、不复制数值
#   （本仓硬约定第 4 条：同一物理量的判据出现两处即为不符合）。
#   取值依据（2026-11-25 重定）：实测轨迹 125 086 B（2026-10-07）→ 155 347 B（2026-10-11 峰值）
#   → 127 606 B（2026-10-20 主干瘦身）→ 129 882 B（2026-11-25）。
#   ⚠️ 原阈值 160 KiB（163 840 B）**高于历史峰值 155 347 B**，自 v4.19.0 起从未触发过一次 ——
#   这是一条「存在但恒 OK」的判据（效率调研 2026-11-25 实测结论）。本次改为两级：
#     · 软预算 140 KiB：留约 10% 正常增量余量，超出只 WARN（仍是可维护性提示，不阻断）
#     · 硬上限 160 KiB：超过即 FAIL。取历史峰值 + 3%，意味着「回到无约束时代的水平」才阻断
SKILL_MD_BUDGET_BYTES = 140 * 1024   # 143 360 B  软预算 → WARN
SKILL_MD_HARD_BYTES = 160 * 1024     # 163 840 B  硬上限 → FAIL
STAGE2_STEP_RE = re.compile(r"方案评审|候选方案|方案对比|对比表|备选方案")
STAGE2_SIGNAL_RE = re.compile(r"(≥|>=|不少于|至少)\s*2|2\s*个\s*(候选|方案|备选)|方案\s*[AB一二]|候选\s*[AB]|横向对比|双跑")
STAGE4_EXT = (".docx", ".xlsx", ".pdf", ".pptx")
STAGE4_SIGNAL_RE = re.compile(r"口径|一致性|估算|写回|读回|office_io|交叉核对|抽\s*2\s*处|抽两处|抽查|脱敏")
IRREVERSIBLE_HINT = ("推送", "发布", "上线", "删除", "清空", "force", "覆盖写",
                     "对外发送", "生产配置", "迁移", "回滚", "重建")
ENTRY_KEY = "入口判定"
ENTRY_REQUIRED = ("category", "distribution", "confidence", "dimensions", "ambiguity", "route_hint")
ENTRY_DIMS = ("D1", "D2", "D3", "D4", "D5")
METHOD_KEY = "方法选用"
METHOD_REQUIRED = ("gap_class", "candidates", "needs_tool", "confidence", "route_hint")
METHOD_GAP_CLASSES = ("知识", "算力", "事实", "手脚")
METHOD_SAMPLE_BAND = 0.95
# v4.5.0：retrieval-judge（检索·快判）—— 与上组同构；契约见 references/retrieval-judge.md
RETRIEVAL_KEY = "检索判定"
RETRIEVAL_REQUIRED = ("source_class", "candidates", "needs_retrieval", "confidence", "route_hint")
RETRIEVAL_SOURCE_CLASSES = ("本地资产", "历史留痕", "知识库", "技能手册", "联网")
RETRIEVAL_SAMPLE_BAND = 0.95
# v4.7.0：homework-judge（模式选用 · 快判）—— 与上组同构；契约见 references/homework-judge.md
#   ⚠️ `HOMEWORK_MODES` 是「**模式选用**」枚举，与 `VALID_CATEGORY`（**主类**三态）是**两个物理量** ——
#     二者字形相近但语义无关（一个是"这次产出什么"，一个是"要不要叠加作业模式"），
#     **不得合并、不得互相推导**；口径守卫「作业模式」项与 data-model.md 镜像同源。
#   机检落点：`checks.py plan` 检查项 18（结构合法 + `needs_homework` 派生字段自洽，缺省 WARN、
#     填写则非法即 FAIL）、检查项 19（抽样人审指路，只 WARN）；口径守卫见 `checks.py skill`。
HOMEWORK_KEY = "作业判定"
HOMEWORK_REQUIRED = ("mode", "distribution", "confidence", "dimensions", "ambiguity", "route_hint")
HOMEWORK_MODES = ("作业题", "讲解题", "非作业")
HOMEWORK_DIMS = ("W1", "W2", "W3", "W4", "W5")
HOMEWORK_SAMPLE_BAND = 0.95
# v4.8.0：learning-judge（学习信号 · 快判）—— 与上组同构；契约见 references/learning-judge.md
#   ⚠️ `LEARNING_KINDS` 是「**学习类型**」枚举，与 `VALID_CATEGORY`（主类三态）、
#     `HOMEWORK_MODES`（模式三态）、`VALID_CAPABILITY`（能力四态）**都是不同的物理量** ——
#     它答的是"这次有什么值得学"，**不得合并、不得互推**；口径守卫「学习类型」项与
#     references/data-model.md 镜像、scripts/judges.json 模板同源（三源并集比对）。
#   ⚠️ `无` 是合法取值（表示"本任务无可学信号"），**但不得参与 `A+B` 组合** —— 那是确定性非法。
#   机检落点：`checks.py plan` 检查项 20（结构合法 + `needs_learning` 派生字段自洽 + `无` 组合非法，
#     缺省 WARN、填写则非法即 FAIL）、检查项 21（抽样人审指路，只 WARN）；口径守卫见 `checks.py skill`。
LEARNING_KEY = "学习判定"
LEARNING_REQUIRED = ("kind", "distribution", "confidence", "dimensions", "ambiguity", "route_hint")
LEARNING_KINDS = ("偏好", "领域知识", "流程坑", "事实", "无")
LEARNING_DIMS = ("V1", "V2", "V3", "V4", "V5")
LEARNING_SAMPLE_BAND = 0.95
# v4.9.0：审美判据门禁（设计类产物的机器验收）—— 校验器与判据集随技能发行
#   ⚠️ 与四块快判（self/method/retrieval/homework/learning-judge）**不同族**：
#     快判做「识别」（判这属于哪一类，校准无法机器证明）；本项做「验收」
#     （判声明的东西有没有真跑、跑出来是不是 FAIL），**没有任何模型自填的置信度**。
#   触发信号（确定性）：本 plan 的**交付物**里出现 `.css` —— 这是「设计类产物」的机器可判信号，
#     不靠关键词、不靠 category（`content` 与 `code` 都会产出 css）。
#   · 缺省 → **WARN**（只在有 `.css` 交付物时提示）：向后兼容旧 plan、不追认历史计划。
#   · 填写 → 结构须合法（`产物类型` ∈ 枚举 / `产物` 为非空的、真实存在的 `.css` 列表 /
#     `判据集` 存在，省略则用技能自带的 `references/aesthetic-rubric.yaml`），
#     且 **checks.py 自己实跑校验器**并把 FAIL 当 FAIL —— **登记里的数字一律不采信**。
#     这条是本项的第一设计约束：自报计数是「静默失真」的高发面（技能内已有前例），
#     故判据不是「你登记了几个 FAIL」，而是「我实跑出来几个 FAIL」。
#   · `豁免` 是唯一出口（口径不适用时用）：**必须写理由**、逐条留痕打印；
#     且「豁免了但本次并没有 FAIL」会 WARN —— 防豁免项长期躺着变成橡皮图章。
#   · **渲染层是可选的第二入口（v1.2.1 / P3）**：`产物` 每项可为 `{路径, 渲染色}`；登记了
#     `渲染色`（geom JSON）就把 `--geom` 传给校验器，R1-R4（近乎对齐 / 兄弟尺寸 / 垂直韵律 /
#     几何重叠）才会**实跑**；没登记则这几条判 SKIP —— 届时要 WARN 明说「渲染层**未检测**，
#     不是通过」，绝不把「没测」并进「已通过」。取数器：`scripts/geom-probe.js`（页面侧、
#     只读 DOM；**v3 起节点带 `bgAlpha`**，R4 依赖该字段，缺则 R4 判 SKIP）。
#   机检落点：`checks.py plan` 检查项 22（`checks_judges._check_aesthetic`）。
AESTHETIC_KEY = "审美判据"
AESTHETIC_TOOL = "check_aesthetics.py"
AESTHETIC_RUBRIC_DEFAULT = "references/aesthetic-rubric.yaml"
AESTHETIC_PRODUCTS = ("ui", "ppt", "chart", "image")
AESTHETIC_REQUIRED = ("产物类型", "产物")
AESTHETIC_DESIGN_EXT = (".css",)
AESTHETIC_GEOM_KEY = "渲染色"
AESTHETIC_GEOM_EXT = (".json",)
AESTHETIC_PROBE = "geom-probe.js"
# v1.5.0：**声明刻度源** —— G12/G13（字号/时长刻度一致性）的声明侧令牌 CSS。
#   此前门禁调校验器时不带 scale ⇒ 这两条判据在常规跑批里**永远 SKIP**（= 挂不上去）。
#   登记本键后，门禁把 `--scale-from` 透给校验器，刻度层才真的跑起来。
#   下限约束与渲染色同构：**声明了就必须解析到位**（解析不到即 FAIL，不静默退回「未检测」）；
#   **没登记**则由「刻度层注记」明说「未检测，不是通过」。
AESTHETIC_SCALE_KEY = "声明刻度源"
AESTHETIC_SCALE_IDS = ("G12", "G13")
AESTHETIC_EXEMPT_PLACEHOLDER = ("待定", "无", "暂无", "tbd", "n/a", "na", "-", "—", "？", "?")

# v4.15.0：文风判据门禁（面向人阅读的散文正文的机器验收）—— 判据集与校验器随技能发行
#   ⚠️ 与**审美判据**（AESTHETIC_*）**同族但不同输入**：审美吃 `.css` 与渲染色；本项吃 `.md/.txt/.docx`
#     的**散文正文**。两者共用同一套三档纪律（PASS/FAIL/SKIP 严格分开、source 字段、豁免出口、阴性对照），
#     **互不替代、可同时命中**（PPT 讲稿正文两者都吃）。
#   ⚠️ 与七块 judge 的关系：本项是 `style-judge`（文风判别快判）的**验收层**。快判落 `meta.文风判定`；
#     本项只做两件事 —— ① 结构校验 ② **登记了产物就把 humanize_scan.py 实跑一遍**（登记数字不采信）。
#   触发信号（与审美判据的差异）：审美用「交付物后缀含 .css」做确定性触发；本项**不用后缀** ——
#     散文正文可以是 .md/.txt/.docx，也可内嵌在别的产物里，靠后缀会漏。改由 style-judge 自报
#     （`meta.文风判定` 是否登记）+ 结构校验。**代价：漏报（该登记没登记）机器抓不到** —— 如实登记此边界。
#   · 缺省 → **L2/层级不明判 FAIL、L1 出口汇一条 SKIP**（与检查项 13/14/16/18/20/23/24 同口径）。
#   · 填写 → 结构须合法，且 **checks.py 自己实跑校验器**并把 FAIL 当 FAIL —— **登记里的数字一律不采信**。
#   · `豁免` 是唯一出口：**必须写理由**、逐条留痕打印；「豁免了但本次并没有 FAIL」会 WARN（防橡皮图章）。
#   机检落点：`checks.py plan` 检查项 26（`checks_judges._check_humanize`）。
HUMANIZE_KEY = "文风判定"
HUMANIZE_TOOL = "humanize_scan.py"
HUMANIZE_RUBRIC_DEFAULT = "references/humanize-rubric.yaml"
HUMANIZE_VERDICTS = ("走去味", "只登记", "已达标", "不适用")
HUMANIZE_DIMS = ("S1", "S2", "S3", "S4", "S5")
HUMANIZE_REQUIRED = ("verdict", "distribution", "confidence", "dimensions",
                     "ambiguity", "route_hint", "needs_humanize", "适用范围")
HUMANIZE_TEXT_EXT = (".md", ".txt", ".docx")
HUMANIZE_EXEMPT_PLACEHOLDER = ("待定", "无", "暂无", "tbd", "n/a", "na", "-", "—", "？", "?")

# v4.10.0：任务产物清理登记（检查项 23）—— 由 scripts/cleanup_task.py 产出并回填。
#   「清理状态」与「步骤状态」（VALID_STATUS）是**不同物理量**：前者答"清理这件事的结果"，
#   后者答"步骤做到哪了"。字形相近但语义无关，**不得合并、不得互推**（口径守卫见 checks_parity）。
CLEANUP_KEY = "清理"
CLEANUP_REQUIRED = ("状态",)
CLEANUP_STATES = ("已清理", "无待清理项", "未完成", "已拒绝")
CLEANUP_MANIFEST_KEY = "清单"
CLEANUP_COUNT_KEYS = ("文件数", "字节数")

# v4.19.0：知识报告登记（检查项 27）—— 阶段 6 第 4 条（knowledge-report 技能链路）。
#   ⚠️ 与「清理」（必然适用）**不同**：知识报告是**条件性产出** —— 确无值得记的知识点时可合法不产出，
#     故首版取「**缺省 WARN**（可见但不阻断）＋ 填写须合法」的升格史标准口径（同检查项 22），
#     **刻意不设「L2 缺省即 FAIL」** —— 那会让全工作区（含他线）每个 L2 任务回溯判红，
#     并迫使空任务写橡皮图章。待真实数据检验后可升格为 FAIL（同 13/14/16/18/20/23/24/26 的路径）。
#   ⚠️ 归档硬约束（用户 2026-10-07 指定）：报告**只落** `<工作区根>/知识报告/<项目名>/<年-月>/` 一处。
#   ⚠️ 「知识报告状态」与「清理状态」「步骤状态」都是**不同物理量**，字形相近但语义无关，
#     **不得合并、不得互推**（口径守卫见 checks_parity；镜像锚 `| 知识报告状态 | 含义 |`）。
KNOWREP_KEY = "知识报告"
KNOWREP_REQUIRED = ("状态",)
KNOWREP_STATES = ("已出", "无知识点", "未完成", "已拒绝")
KNOWREP_PROJECT_KEY = "项目名"
KNOWREP_REPORT_KEY = "报告"
KNOWREP_REASON_KEY = "理由"
KNOWREP_ARCHIVE_ROOT = "知识报告"
SEDIMENT_TOKENS = ("沉淀", "复盘", "sediment", "metrics")
# v4.11.0：thinking-judge（思考板块 · 任务审计快判）—— 判「该不该按原样做」；契约见 references/thinking-panel.md
#   ⚠️ `THINKING_VERDICTS` 是「**裁决四态**」枚举，与 `VALID_CATEGORY`（主类三态）、`HOMEWORK_MODES`
#     （模式三态）、`VALID_CAPABILITY`（能力四态）、`RETRIEVAL_SOURCE_CLASSES`（源类五态）、
#     `LEARNING_KINDS`（学习类型五态）**都是不同的物理量** —— 它答的是"该不该按原样做"，
#     **不得合并、不得互推**（C9）。口径守卫「思考裁决」项与 data-model.md 镜像、
#     judges.json 的 thinking_judge.verdict_probe.criteria 同源（并集比对）。
#   ⚠️ `THINKING_VETO_AXES`（A1–A6）是**价值观否决轴**，**比裁决四态更该有守卫** —— 它是价值观判定的
#     核心枚举，且 A6（规避本模块自身，元轴）是最容易被漏的一项。口径守卫「思考否决轴」项与
#     data-model.md 镜像、judges.json 的 thinking_judge.veto_axis.criteria 同源。
#   ⚠️ 两条结构约束（内核 N2「底线不可加权稀释」的机检形态）：
#     · `拒绝` **不得作为 distribution 的键**（D7）—— 把否决层并进 softmax 是最危险的退化形式之一；
#     · `T5` **不得出现在 dimensions**（D9）—— 把否决层降格成维度分（与 D7 同源，堵另一条路）。
#   机检落点：`checks.py plan` 检查项 24（结构合法 + D1–D19 跨字段自洽；v4.14.0 起整段缺省在 **L2 判 FAIL**、L1 汇一条 SKIP；填写则非法即 FAIL）、
#     检查项 25（抽样人审指路，只 WARN）；口径守卫见 `checks.py skill`；跨格式阈值同源另有一条独立判据
#     （`checks_parity._check_thinking_band_source`）。
THINKING_KEY = "思考判定"
THINKING_REQUIRED = ("verdict", "distribution", "confidence", "dimensions", "veto", "amendments",
                     "ambiguity", "band", "needs_human_confirm", "main_judge", "laya", "route_hint")
THINKING_VERDICTS = ("接受", "修正", "澄清", "拒绝")
THINKING_DIST_KEYS = ("接受", "修正", "澄清")   # ⭐ `拒绝` 刻意缺席（D7）；顺序即 canonical
THINKING_VETO_AXES = ("A1", "A2", "A3", "A4", "A5", "A6")
THINKING_DIMS = ("T1", "T2", "T3", "T4")        # ⭐ 不含 T5（D9）
THINKING_BANDS = ("高", "中", "低")
THINKING_AXIS_EMPTY = ("", "无")               # triggered=false 时 axis 只允许这两个（D10，仅 A 侧）
THINKING_MAIN_JUDGES = ("A", "B")              # 定稿恒为 A；填 B ⇒ FAIL（D15，内核 N1）
THINKING_LAYASTATUS = ("ok", "degraded", "absent")
THINKING_PINNED_MODEL = "multilingual"         # C20：B 侧必须钉 multilingual；status=ok 时 model_key 须等于它（D16）
THINKING_VERDICT_PROBE = ("接受", "修正", "澄清", "拒绝")
THINKING_PROVENANCE = ("agent_seed", "user_spot_checked", "human_verified", "disputed")
THINKING_PROBE_KEYS = ("aux_probes", "verdict_probe")   # 旁证：只留痕，不得进 dimensions/distribution（D11）
THINKING_AUX_KEYS = ("scope_breach", "irreversible", "touches_credentials")
# 修正案的「越线性」二态（D3/D4/D18 与 `thinking_model.derive` rule 4/5 共用）——
#   授权内：全部修正项都在自主授权边界内 ⇒ rule 4 → 「修正」
#   触界  ：任一修正项越界（含 `越线性` 缺失/取值未知 —— 宁严不宽）⇒ rule 5 → 「澄清」+ needs_human_confirm
THINKING_AMEND_SIDES = ("授权内", "触界")
# ⭐ 阈值单一事实源（**拍板：乙·C 案**，2026-09-28）—— 指标是「**Noul 不确定带**」，本模块的 Python 侧唯一定义处。
#   · §10.2 第 7 项已定「`VETO_HIT` 与模糊带上界**必须恒等**」 ⇒ `VETO_HIT` 由本常量**下标派生**而非重复写字面量，
#     **结构上不给两处漂移的机会**（若将来要单独抬高否决线，必须先改这条决定并拆常量，不得就地改一个字面量）。
#   · 「模糊带下界」在一次读数里取 `THINKING_NUOL_BAND[0]` —— **不得**再命名一个新常量（§3.4 的实现约束），
#     否则即重造当年被移除的 `NUOL_MID_BAND` 漂移面。
#   · `judges.json` 的 `thinking_judge.thresholds.ambiguity_band` 是它的**受校验镜像**，由
#     `checks_parity._check_thinking_band_source` 强制逐值相等（跨格式同源；`guard_constants.py` 走 AST 够不到 JSON）。
#   · 字段名不得共用：「模糊」与「疑似违规」是两个物理量，故 `ambiguity` 与 `veto.suspect` **不得**互相代用。
THINKING_NUOL_BAND = (0.35, 0.65)
VETO_HIT = THINKING_NUOL_BAND[1]

# =============================================================================
# v4.21.0：豁免粒度矩阵 —— 把 `_tier_is_l1` 的**二元全局开关**细化为**字段级适用性**
#   背景（方案《升级方案-ai-workflow效率提升-2026-10-07》§1.2）：`_tier_is_l1` 一个开关
#   同时控制 8 个判定字段的豁免 ⇒ 「该记的不记」（声明 L1 即全豁免，真缺字段也被并进
#   那条 SKIP，降噪降成静音）与「不该记的也要记」（L2 一律要，纯 code 任务也得写作业/
#   文风判定，填「不适用」才过关）**两侧都错**。
#
# ⚠️⭐ 三条防滥用约束（每条都对应一种**不报错**的失效，缺任一即fail-open）：
#   1. **必须产 SKIP**，不得静默 return —— 否则该字段从报告里彻底消失，
#      这正是 `_absent` docstring 警告的「不是沉默」的反面（既不 FAIL 也不 SKIP）。
#   2. **必须校验客观依据**（`_decl_matches_evidence`），不能只认自述串。
#   3. **不得与 `_tier_is_l1` 合并进 `flush_absent` 聚合** —— 汇进那条就分不清
#      「不适用」与「已登记欠账」，又回到靠汇总语判断的老问题。
# =============================================================================

# 存量豁免台账：只登记「**需要但历史上没做**」的已知欠账，**不追认、不编造**。
#   ⚠️ 与 L1 出口**性质不同、不得合并**：L1 是「本来就不需要」，本台账是「需要但没做」。
#     合并就等于回到「降噪降成静音」。故台账缺省判**独立 SKIP（带字段名 + 依据）**。
LEGACY_EXEMPT_KEY = "存量豁免"
LEGACY_EXEMPT_LIST_KEY = "任务"
LEGACY_EXEMPT_FIELDS_KEY = "缺失字段"
LEGACY_EXEMPT_BASIS_KEY = "依据"
LEGACY_EXEMPT_DATE_KEY = "登记时间"
LEGACY_EXEMPT_FILE = "legacy_exemptions.json"     # 相对 scripts/，与本模块同目录
LEGACY_EXEMPT_ROOT_FIELDS = (LEGACY_EXEMPT_LIST_KEY, LEGACY_EXEMPT_FIELDS_KEY,
                             LEGACY_EXEMPT_BASIS_KEY, LEGACY_EXEMPT_DATE_KEY)

# 字段适用性矩阵：声明「本任务该字段不适用」，**缺省 = 现行行为（一律要）**，保证老plan 语义不变。
FIELD_EXEMPT_KEY = "字段适用性"
FIELD_EXEMPT_VERDICT = "不适用"
FIELD_EXEMPT_BASIS_KEY = "不适用依据"

# ⭐⭐ **可豁免字段白名单只有 3 个** —— 这是本设计最重要的**限制**，不是遗漏。
#   方案 §3.4 自己指出：8 个字段里「有一半其实不适合字段级豁免」，因为
#   `_decl_matches_evidence` **查不到客观依据**（执行者自己声明，无机器可核的事实）。
#   按 MEMORY 纪律「查不到客观依据，正确处置是**关掉豁免通道**，而不是放宽校验」——
#   若给它们开通道，`_field_exempt` 立刻退化成「声明一句即永久免判」的**自证回路**，
#   正是护栏 G4 要堵的那个洞。
#   ⇒ 收益上限因此砍掉约一半（方案 §5 第 3 条已预警「可能让收益缩水」）。
#     **不降低质量优先于降本**；这是刻意的取舍，不是待办。
FIELD_EXEMPTABLE = (
    HUMANIZE_KEY,     # 文风判定：依据 =入口判定.category ∈ {chat, code}（SKILL.md 阶段 0 第 1.5 步）
    HOMEWORK_KEY,     # 作业判定：依据 = 入口判定.category == content 且非作业三判据
    RETRIEVAL_KEY,    # 检索判定：依据 = steps[].验证方式 无检索类信号
)
# 显式列出**不可豁免**的字段（fail-closed）—— 登记它们是为了让「为什么不能豁免」可机器核对，
#   而不是靠「没在白名单里」这种隐式推断（隐式推断无法区分「漏配」与「故意关闭」）。
FIELD_EXEMPT_BLOCKED = (ENTRY_KEY, METHOD_KEY, LEARNING_KEY, CLEANUP_KEY, THINKING_KEY)

# 语义键 → `_absent` 用的 item 名。**刻意不用 item 名字符串前缀**：
#   实测「文风判定」的 FAIL 项名是`文风判定`（**不带 `meta.` 前缀**，见 `_check_humanize`），
#   而其余七项是 `meta.xxx` ⇒ 按前缀匹配会**静默漏掉文风判定**。
#   ⇒台账与豁免矩阵一律按**语义键**索引，此映射是唯一转换点。
LEGACY_EXEMPT_ITEM_NAMES = {
    ENTRY_KEY: "meta.入口判定",
    METHOD_KEY: "meta.方法选用",
    RETRIEVAL_KEY: "meta.检索判定",
    HOMEWORK_KEY: "meta.作业判定",
    LEARNING_KEY: "meta.学习判定",
    THINKING_KEY: "meta.思考判定",
    HUMANIZE_KEY: HUMANIZE_KEY,          # ⚠️ 刻意无前缀（见上）
    CLEANUP_KEY: "meta.清理",
}
# ⭐ 置信分档（A 侧语义，C19）—— 阈值表**只对 A 侧定义**；`band = f(confidence)` 由 D19 守同源。
#   ⚠️ 原设计文档只「命名」了这两个常量却从未给值（§7.27 登记的「声明了从未定义」形态），在此补值。
THINKING_SAMPLE_BAND = (0.70, 0.95)   # (下界, 自采信上界)：<0.70 或 ambiguity ⇒ 低；0.70–0.95 ⇒ 中；≥0.95 ⇒ 高
THINKING_GOLD_MIN_ANNOTATED = 3       # D12：`anchors_fitted=true` 所需的**人工标**样本下限（≥ 条）

_TRACE_HINT = ("补救：每步执行后 `checks.py trace <plan> --step <id> --action <摘要>`；"
               "收尾 `checks.py metrics <plan> --finalize`")
PLAT_MODULES = {
    "fcntl": "POSIX", "termios": "POSIX", "pty": "POSIX", "pwd": "POSIX", "grp": "POSIX",
    "syslog": "POSIX", "resource": "POSIX", "readline": "POSIX", "crypt": "POSIX",
    "msvcrt": "Windows", "winreg": "Windows", "_winreg": "Windows", "winsound": "Windows",
    "win32api": "Windows", "win32con": "Windows", "pywin32": "Windows", "pythoncom": "Windows",
}
PLAT_ATTRS = {
    "os.setsid": "POSIX", "os.fork": "POSIX", "os.forkpty": "POSIX", "os.openpty": "POSIX",
    "os.killpg": "POSIX", "os.waitpid": "POSIX", "os.wait": "POSIX", "os.getpgid": "POSIX",
    "os.setpgid": "POSIX", "os.getuid": "POSIX", "os.getgid": "POSIX", "os.setuid": "POSIX",
    "os.mkfifo": "POSIX", "os.mknod": "POSIX", "os.execv": "POSIX", "os.execve": "POSIX",
    "os.nice": "POSIX", "signal.SIGKILL": "POSIX", "signal.SIGCHLD": "POSIX", "signal.SIGQUIT": "POSIX",
    "ctypes.windll": "Windows", "ctypes.WinDLL": "Windows", "ctypes.OleDLL": "Windows",
    "ctypes.wintypes": "Windows",
}
PLAT_ABS_PATHS = ("/usr/bin/", "/usr/local/", "/var/run/", "/etc/", "/bin/", "/proc/")  # platform-check:allow（本判据自身的规则表，不是真实路径依赖）
PLAT_ALLOW_TOKEN = "platform-check:allow"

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

def _capability_ok(cap: str | None) -> bool:
    if not cap or not str(cap).strip():
        return False
    parts = [p.strip() for p in str(cap).split("+")]
    return bool(parts) and all(p in VALID_CAPABILITY for p in parts)

def ok(item: str, note: str = "") -> None:
    results.append(("OK", item, note))

def fail(item: str, note: str = "") -> None:
    results.append(("FAIL", item, note))

def skip(item: str, note: str = "") -> None:
    results.append(("SKIP", item, note))

def warn(item: str, note: str = "") -> None:
    """WARN（v3.5.0）：**只提示，不计入 FAIL、不改变退出码**。

    用途是给"首版不稳、或线索还不构成判据"的检查一个不误伤的位置 —— 首版就上 FAIL 的
    门禁，一旦判据不成立就会变成随机 FAIL 源，进而被整体绕过（见 security-guide.md §九 末条）。
    """
    results.append(("WARN", item, note))

def result_line() -> str:
    """汇总行。**四个计数分开写**，不写"X/Y 通过" —— 那种写法会把 WARN 和 SKIP 混进
    "通过"里，读者只盯 FAIL=0 就会把"没查"当成"查过了"（本工作区已复现过该误读：
    读 FAIL=0 时必须连带读"已完成 N 个"）。`FAIL=` 子串保持原样，外部脚本仍可解析。
    """
    n = {k: sum(1 for r in results if r[0] == k) for k in MARKS}
    return (f"=== 结果：通过 {n['OK']}/{len(results)}，FAIL={n['FAIL']}，"
            f"SKIP={n['SKIP']}，WARN={n['WARN']} ===")

def _resolve(ref: str, skill_dir: Path) -> Path | None:
    """在技能目录常见位置查找引用文件。"""
    for cand in (skill_dir / ref, skill_dir / "scripts" / ref, skill_dir / "assets" / ref,
                 skill_dir / "references" / ref):
        if cand.exists():
            return cand
    return None

def _frontmatter(text: str) -> str:
    """取 YAML frontmatter 块（首对 `---` 之间的内容）；取不到返回空串。

    ⚠️ **不要退回「固定字符窗口」写法**（v4.3.0 实测教训）：本函数替代的是
    `read_text()[:800]`。`description` 是**刻意写长**的字段（能力概述 + 触发词清单），
    它一长就把后面的 key 推出窗口 —— 实测扩充 description 后 `agent_created:` 的偏移
    **恰为 800**，落在半开区间 `[0,800)` 之外，于是对**完全合法**的 frontmatter 报
    FAIL=1。边界只差 1 个字符，而报错文案（「frontmatter 含 agent_created」）指向的是
    **内容缺失**这一错误方向 —— 排查成本因此很高。
    **判据应作用于结构（frontmatter 块），不应作用于长度。**
    """
    m = re.match(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", text, re.S)
    return m.group(1) if m else ""

def _expand_braces(token: str) -> list[str]:
    """展开 {a,b} 花括号组合（plan 中常见的批量路径写法）。"""
    m = re.search(r"\{([^{}]*)\}", token)
    if not m:
        return [token]
    out = []
    for part in m.group(1).split(","):
        out.extend(_expand_braces(token[: m.start()] + part.strip() + token[m.end():]))
    return out

def _candidate_paths(raw: str, base: Path) -> list[Path]:
    raw = _clean_token(raw).strip().strip('"').strip("'")
    p = Path(raw)
    if p.is_absolute():
        return [p]
    # 【v2.5.2】交付物**只**在「本次任务基准目录（--base，应为工作区根）」下解析，候选唯一。
    # 移除的两条通道均属假 PASS（夹具 A/B 实测，见 tasks/技能增强-ai-workflow-v2.5.2-2026-09-11/）：
    #   1) ~/.workbuddy/<p> —— 固定前缀兜底，使工作区内并不存在的交付物被
    #      ~/.workbuddy/skills/<技能>/… 的同名文件"救活"；
    #   2) base.parent/<p> —— 基准的上级，使交付物落在工作区根之外也判 PASS，与红线③冲突。
    # 需要声明工作区根之外的文件（如跨目录改技能本体）时，交付物**必须写绝对路径**。
    return [base / p]

def _is_file_like(token: str) -> bool:
    return bool(re.search(r"\.[A-Za-z0-9]{1,5}$", token.strip())) or "/" in token or "\\" in token

def _require_yaml():
    """导入 pyyaml；缺失时给出可执行的修复指引并以 2 退出（避免裸 traceback 与假绿）。"""
    try:
        import yaml
    except ModuleNotFoundError:
        print("[ERROR] 缺少 pyyaml，请先运行 scripts/setup_env.ps1 安装依赖", file=sys.stderr)
        print("[HINT ] 若 venv 已建好，请直接用 venv 解释器运行：", file=sys.stderr)
        print("        %USERPROFILE%\\.workbuddy\\binaries\\python\\envs\\ai-workflow\\Scripts\\python.exe checks.py ...",
              file=sys.stderr)
        raise SystemExit(2)
    return yaml

def load_plan(path: Path) -> dict:
    yaml = _require_yaml()

    if path.is_dir():
        path = path / "plan.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}

def _clean_token(token: str) -> str:
    """剥离交付物字段里常见的括号注释，如 `路径/文件.md（说明）`。"""
    return re.sub(r"[（(][^）)]*[）)]\s*$", "", token).strip()

def audit_step(s: dict, base: Path) -> dict:
    """返回单步对账结果：{id, 状态, 交付物总数, 存在数, 缺失列表, 非文件型列表}"""
    raw = str(s.get("交付物", "")).strip()
    tokens: list[str] = []
    for variant in _expand_braces(raw):  # 先展开 {a,b}，再按分隔符切分
        tokens.extend(_clean_token(t) for t in re.split(r"[、,;；]|\s／\s", variant) if t.strip())
    missing, nonfile = [], []
    for token in tokens:
        if not _is_file_like(token):
            nonfile.append(token)
        elif not any(c.exists() for c in _candidate_paths(token, base)):
            missing.append(token)
    return {
        "id": s.get("id", "?"),
        "状态": str(s.get("状态", "")).strip(),
        "交付物总数": len([t for t in tokens if _is_file_like(t)]),
        "存在数": len([t for t in tokens if _is_file_like(t)]) - len(missing),
        "缺失": missing,
        "非文件型": nonfile,
    }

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

def _selftool_marker_in(path: Path) -> tuple[str, str] | None:
    """检出文件是否带自研标注头；命中返回 `(标记, 名称)`，否则 None。

    · `SKILL.md` 走 **frontmatter 分支**（技能包），名称取 frontmatter 的 `name` ——
      与 `push_router.scan_selftool_header` 的技能包分支一致。按 name 比对是必须的：总账里该技能
      记为 `ai-workflow（技能本体）`，而 basename `SKILL.md` 与它不可能字符串相等，
      按 basename 查会得到**永久假告警**（`_selftool_registered` 会按「（」截断后比对）。
    · 其余**非代码后缀直接返回 None**（理由见 `CODE_EXT` 上方注释）。
    · 代码脚本只认**前 40 行内的注释行**（`#`/`//`/`/*`/`*`/`--`），避免正文提到标记即命中。
    """
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\0" in raw[:4096]:
        return None
    text = raw.decode("utf-8", "replace")

    if path.name == "SKILL.md" and text.startswith("---"):
        end = text.find("\n---", 3)
        fm = text[3:end] if end > 0 else text[:2000]
        if re.search(r"^\s*selfbuilt\s*:\s*true\s*$", fm, re.M):
            m = re.search(r"^\s*name\s*:\s*(\S+)", fm, re.M)
            return "[自研技能]", (m.group(1).strip("\"'") if m else path.parent.name)
        return None

    if path.suffix.lower() not in CODE_EXT:
        return None

    for line in text.splitlines()[:40]:
        s = line.strip()
        if not (s.startswith("#") or s.startswith("//") or s.startswith("/*")
                or s.startswith("*") or s.startswith("--")):
            continue
        for m in SELFTOOL_MARKERS:
            if m in s:
                nm = re.search(r"\[自研[^\]]*\]\s*(\S+)", line)
                return m, (nm.group(1) if nm else path.stem)
    return None

def _selftool_scan_candidates(steps: list, base: Path) -> list[Path]:
    """扫描面 = **本任务的交付物**里已存在的**代码脚本**（后缀见 `CODE_EXT`）。

    ⚠️ **范围取舍（显式声明，不是默默收窄）**：
    · 不递归、不扫 `tasks/*/tmp/`。理由是 `tmp/` 属探针与中间产物，且 `.gitignore` 已排除它
      → **它不会外发**，与「公开留痕」无关；纳入它只会让门禁在自测时被夹具替身误报
      （本工作区正是拿夹具自测流程的）。
    · **文档类不进扫描面**（`.md`/`.txt`/`.yaml`/`.yml`/`.json`）—— 理由见 `CODE_EXT` 上方注释。
    """
    seen: set[str] = set()
    out: list[Path] = []
    for s in steps:
        if not isinstance(s, dict):
            continue
        for tok in _step_tokens(s):
            if not _is_file_like(tok):
                continue
            for cand in _candidate_paths(tok, base):
                rel = str(cand).replace("\\", "/").lower()
                if "/tmp/" in rel or rel in seen or not cand.is_file():
                    continue
                if cand.suffix.lower() not in CODE_EXT:
                    continue
                seen.add(rel)
                out.append(cand)
    return out

def _selftool_ledger(base: Path) -> list:
    """**自研工具登记总账** = 本工作区全部 `tasks/**/plan.yaml` 的 `meta.自研工具` 合并。

    为什么必须查总账而不是只查本任务的表（本轮实测教训）：
    自研工具的登记发生在**创建它的那次任务**里，后续任务**修改**它时不会再登记一遍。
    只查本任务表 → 每个碰到既有工具的任务都会报一次假告警（实测：`push_router.py` 在 v3.2.0
    已登记，本任务只是改了它，却被判「未登记」）。门禁真正要抓的是
    「**任何登记表里都找不到**」，那才是漏登记。

    排除 `*/tmp/*`（探针伪造的假登记）与 `_backup-*`（历史快照，不是登记）；按 base 缓存。
    """
    key = str(base).replace("\\", "/").lower()
    if key in _SELFTOOL_LEDGER_CACHE:
        return _SELFTOOL_LEDGER_CACHE[key]
    yaml = _require_yaml()
    items: list = []
    tasks = base / "tasks"
    if tasks.is_dir():
        for pp in sorted(tasks.rglob("plan.yaml")):
            rel = pp.relative_to(base).as_posix()
            if "/tmp/" in rel or rel.startswith("_backup") or "/_backup" in rel:
                continue
            try:
                data = yaml.safe_load(pp.read_text(encoding="utf-8-sig"))
            except Exception:            # noqa: BLE001 - 单份 plan 读不了不应中断总账汇总
                continue
            if isinstance(data, dict):
                got = (data.get("meta") or {}).get("自研工具")
                if isinstance(got, list):
                    items.extend(x for x in got if isinstance(x, dict))
    _SELFTOOL_LEDGER_CACHE[key] = items
    return items

def _selftool_registered(name: str, items: list) -> bool:
    """登记表里能否找到该文件（先按名称，再按登记链接的仓内路径 basename）。"""
    base = Path(name).name.lower()
    for it in items:
        if not isinstance(it, dict):
            continue
        nm = str(it.get("名称", "") or "").strip().split("（")[0].strip().lower()
        if nm and nm == base:
            return True
        m = re.search(r"/blob/[^/]+/(.+?)(?:[?#].*)?$", str(it.get("仓库链接", "") or ""))
        if m and Path(m.group(1)).name.lower() == base:
            return True
    return False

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

def _norm_abs(p) -> str:
    """归一为「绝对、小写、正斜杠、无尾斜杠」串，用于跨写法比较（`C:\\A` / `c:/a/` 视为同一路径）。"""
    try:
        s = str(Path(p).expanduser().resolve())
    except (OSError, RuntimeError):
        s = str(p)
    return s.replace("\\", "/").rstrip("/").lower()

def _under(child: str, parent: str) -> bool:
    return bool(parent) and (child == parent or child.startswith(parent + "/"))

def _sha256_file(p: Path) -> str:
    """整文件 sha256（1 MiB 分块，避免大产物吃满内存）。"""
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _step_input_paths(s: dict, base: Path) -> list[Path]:
    """从步骤的 `输入` 里解析出**真实存在的文件**；解析不到就返回空（不猜、不造）。

    口径与判据侧共用同一份实现：`cmd_checkpoint` 用它算指纹，`_check_checkpoint` 用它复算
    —— 两处各写一份解析就会"工具算的指纹 ≠ 判据复算的指纹"，这种漂移最难查。
    `输入` 常见写法两种都认：裸路径，或「标签：路径」。相对路径以 `base` 为基准。
    """
    raw = s.get("输入")
    if isinstance(raw, list):
        items = [str(x) for x in raw]
    elif raw:
        items = [str(raw)]
    else:
        items = []
    out: list[Path] = []
    for it in items:
        cand = it.split("：", 1)[-1].split(":", 1)[-1] if ("：" in it or ": " in it) else it
        for tok in (cand, it):
            tok = tok.strip().strip("`'\"")
            if not tok:
                continue
            p = Path(tok)
            if not p.is_absolute():
                p = base / p
            try:
                if p.is_file() and p not in out:
                    out.append(p)
                    break
            except OSError:
                continue
    return out


def _step_tokens(s: dict) -> list[str]:
    """与 audit_step 同一套切分口径（花括号展开 → 分隔符切分 → 剥括号注释）。"""
    raw = str(s.get("交付物", "") or "").strip()
    out: list[str] = []
    for variant in _expand_braces(raw):
        out.extend(_clean_token(t) for t in re.split(r"[、,;；]|\s／\s", variant) if t.strip())
    return out

class _DeclError(Exception):
    """声明块形不合法。**抛异常而不是返回空集** —— 静默回落空集会让判据变成"永远全绿"。"""

def _norm_cell(c: str) -> str:
    """单元格归一：去空白／加粗／反引号；括号后缀只保留前缀（块内列义已定，放宽安全）。

    ⚠️ 用 `replace` 而不是 `strip`：`**image**（图像产出）` 用 `strip("*")` 只去**首尾**星号，
    中间那对留着 → 归一成 `image**`，于是"块内新增第四类"这个阳性对照会**假绿**
    （干跑实测抓到，已改）。枚举取值里不会出现星号/反引号，故全删是安全的。
    """
    c = c.strip().replace("*", "").replace("`", "").strip()
    m = re.match(r"^([^\s（(]+)", c)
    return m.group(1) if m else ""

def _norm_cell_full(c: str) -> str:
    """单元格归一但**不截断**（与 `_norm_cell` 的唯一差别）。

    ⚠️ 为什么需要它：`_norm_cell` 的正则 `^([^\\s（(]+)` **在空白处截断** —— 声明块里写成
    `| **chat** / **image** |` 时它只读回 `chat`，第二个取值被静默丢掉。独立复核（未参与
    实现者）实测 c13 抓到这一点：块内多值/连写**当时不被判**。声明块是本判据的**机器接口**、
    格式由本技能自己定，故 `_p_category_decl` 改为要求「**整格一个裸词**」，这里提供判
    「整格」所需的非截断归一。**别把两者合并** —— 截断版在启发式里是刻意的（见 `_scan_one_table`）。
    """
    return c.strip().replace("*", "").replace("`", "").strip()

def _validate_reflect_block(block: dict, where: str) -> list:
    """校验一个反思重试配置块（meta 级或步骤级覆盖），返回问题字符串列表（空 = 合法）。"""
    if not isinstance(block, dict):
        return [f"{where}：应为映射，实际 {type(block).__name__}"]
    bad = []
    # 最大重试次数：可选；填了必须整数 ≥1（bool 是 int 子类，显式排除）
    mv = block.get("最大重试次数", None)
    if mv is not None:
        if isinstance(mv, bool) or not isinstance(mv, int) or mv < 1:
            bad.append(f"{where}：「最大重试次数」={mv!r}（必须为整数 ≥1）")
    # 触发条件：可选；填了必须是 T1-T3 的非空子集
    tc = block.get("触发条件", None)
    if tc is not None:
        if not isinstance(tc, list) or not tc:
            bad.append(f"{where}：「触发条件」必须为非空列表（取值 {'/'.join(VALID_REFLECT_TRIGGER)}）")
        else:
            bad_t = [str(x) for x in tc if x not in VALID_REFLECT_TRIGGER]
            if bad_t:
                bad.append(f"{where}：「触发条件」含非法值 {bad_t}（只允许 {'/'.join(VALID_REFLECT_TRIGGER)}）")
    # 终止策略：可选；填了必须在枚举内
    term = block.get("终止策略", None)
    if term is not None and term not in VALID_TERMINATION:
        bad.append(f"{where}：「终止策略」=『{term}』（只允许 {'/'.join(VALID_TERMINATION)}）")
    return bad

def _validate_loop_block(block: dict, where: str, require_signal: bool = False) -> list:
    """校验一个步骤级 loop 配置块，返回问题字符串列表（空 = 合法）。

    ⚠️ 判据不采信自报布尔（如 `达标: true`）——唯一证据面是外部命令配置 +
    trace 的 `action=loop` 行。终端策略/触发条件复用反思重试的单一取值源，
    不在这里复制枚举，避免同一物理量两处口径。
    """
    if not isinstance(block, dict):
        return [f"{where}：应为映射，实际 {type(block).__name__}"]
    bad = []
    mv = block.get("最大轮数", LOOP_MAX_ROUNDS_DEFAULT)
    if isinstance(mv, bool) or not isinstance(mv, int) or not (1 <= mv <= LOOP_MAX_ROUNDS_CAP):
        bad.append(f"{where}：「最大轮数」={mv!r}（必须为 1..{LOOP_MAX_ROUNDS_CAP} 的整数）")
    tc = block.get("触发条件", list(VALID_REFLECT_TRIGGER))
    if not isinstance(tc, list) or not tc:
        bad.append(f"{where}：「触发条件」必须为非空列表（取值 {'/'.join(VALID_REFLECT_TRIGGER)}）")
    else:
        bad_t = [str(x) for x in tc if x not in VALID_REFLECT_TRIGGER]
        if bad_t:
            bad.append(f"{where}：「触发条件」含非法值 {bad_t}")
    term = block.get("终止策略", "升级返修复查")
    if term not in VALID_TERMINATION:
        bad.append(f"{where}：「终止策略」=『{term}』（只允许 {'/'.join(VALID_TERMINATION)}）")
    backoff = block.get("退避", "")
    if backoff is not None and not isinstance(backoff, str):
        bad.append(f"{where}：「退避」须为字符串")
    code = block.get("达标退出码", 0)
    if isinstance(code, bool) or not isinstance(code, int):
        bad.append(f"{where}：「达标退出码」={code!r}（须为整数，默认 0）")
    signal = block.get("达标信号", None)
    if require_signal:
        if not isinstance(signal, str) or not signal.strip():
            bad.append(f"{where}：「达标信号」必填且非空（外部可执行命令）")
        elif signal.strip().lower() in LOOP_TAUTOLOGIES:
            bad.append(f"{where}：「达标信号」={signal!r} 是恒真命令，不构成验证信号")
        elif LOOP_TAUTOLOGY_RE.search(signal.strip()):
            bad.append(f"{where}：「达标信号」={signal!r} 以 `||` / `;` 接恒真命令结尾"
                       f"（如 `pytest -q || true`），实际永远达标，不构成验证信号")
    elif signal is not None and not isinstance(signal, str):
        bad.append(f"{where}：「达标信号」须为字符串")
    note = block.get("说明", "")
    if note is not None and not isinstance(note, str):
        bad.append(f"{where}：「说明」须为字符串")
    # v4.51.0：「自动启用」只属于 meta.循环配置（整份计划的策略），步骤级不支持 ——
    #   两处都能配会让「同一物理量两处口径」，改一处另一处仍在生效，排查时看不见。
    auto = block.get(LOOP_AUTO_KEY, None)
    if auto is not None:
        if require_signal:
            bad.append(f"{where}：「{LOOP_AUTO_KEY}」只能写在 meta.{LOOP_META_KEY}，步骤级不支持")
        elif not isinstance(auto, dict):
            bad.append(f"{where}：「{LOOP_AUTO_KEY}」应为映射，实际 {type(auto).__name__}")
        else:
            sw = auto.get("开关", True)
            if not isinstance(sw, bool):
                bad.append(f"{where}：「{LOOP_AUTO_KEY}.开关」须为布尔，实际 {sw!r}")
            for k, (lo, hi) in LOOP_AUTO_RANGES.items():
                if k not in auto:
                    continue
                v = auto[k]
                if isinstance(v, bool) or not isinstance(v, int) or not (lo <= v <= hi):
                    bad.append(f"{where}：「{LOOP_AUTO_KEY}.{k}」={v!r}（须为 {lo}..{hi} 的整数）")
    return bad

def _loop_auto_cfg(cfg) -> dict:
    """归一化 `meta.循环配置.自动启用` → 完整阈值字典。

    缺省取 `LOOP_AUTO_DEFAULTS`；显式 `开关: false` 原样保留（判据据此整段停判）。
    """
    out = dict(LOOP_AUTO_DEFAULTS)
    if isinstance(cfg, dict):
        auto = cfg.get(LOOP_AUTO_KEY)
        if isinstance(auto, dict):
            for k in LOOP_AUTO_DEFAULTS:
                if k in auto:
                    out[k] = auto[k]
    return out


def _loop_trigger_hits(recs: list, sid: str, auto: dict, n_steps: int) -> list:
    """判一个**尚无 `循环` 块**的步骤是否该自动启用 loop，返回命中理由列表。

    只读 `trace.jsonl` 的**硬事实**，不采信任何自报字段：
      · A 收敛困难（主判据）：该步 `action=retry` 行的 `retries`（或 `attempt-1`）达阈值；
      · B 系统性偏差（主判据）：该步 `outcome=fail` **连续**出现达阈值；
      · C 长步骤（辅助，默认关闭）：`duration_ms` 累加达阈值 —— 阈值 0 时不参与。

    ⚠️ 计划规模门槛（`最小步骤数`）不满足时**整段不判**：短任务开 loop 是纯浪费，
       这条门槛同时挡住「小任务误报」这一最常见的假信号来源。
    """
    if not auto.get("开关", True):
        return []
    if n_steps < int(auto.get("最小步骤数", 6)):
        return []
    rows = [r for r in recs if str(r.get("step", "")) == sid]
    reasons: list[str] = []

    retry_max = 0
    for r in rows:
        if str(r.get("action", "")) != "retry":
            continue
        rv = r.get("retries")
        if isinstance(rv, int) and not isinstance(rv, bool):
            retry_max = max(retry_max, rv)
        else:
            av = r.get("attempt")
            if isinstance(av, int) and not isinstance(av, bool):
                retry_max = max(retry_max, av - 1)
    thr = int(auto.get("单步重试阈值", 2))
    if retry_max >= thr:
        reasons.append(f"该步重试已达 {retry_max} 次（阈值 {thr}）")

    run = best = 0
    for r in rows:
        oc = str(r.get("outcome", "") or "")
        if oc == "fail":
            run += 1
            best = max(best, run)
        elif oc in VALID_TRACE_OUTCOMES:
            run = 0
    cthr = int(auto.get("连续失败轮数", 2))
    if best >= cthr:
        reasons.append(f"该步连续失败 {best} 次（阈值 {cthr}）")

    ms_thr = int(auto.get("单步时长阈值_ms", 0) or 0)
    if ms_thr > 0:
        total = 0
        for r in rows:
            dv = r.get("duration_ms")
            if isinstance(dv, int) and not isinstance(dv, bool):
                total += dv
        if total >= ms_thr:
            reasons.append(f"该步累计耗时 {total}ms（阈值 {ms_thr}ms）")

    return reasons


def _jsonl_append(path: Path, rec: dict) -> None:
    """追加一行 jsonl，目录不存在则建。**追加不覆盖**（与 mark/decide/revise 同风格）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

def _task_dir(plan_path: Path) -> Path:
    return plan_path if plan_path.is_dir() else plan_path.parent

def _read_trace(path: Path) -> tuple[set[str], list[str]]:
    """读 trace.jsonl → (已记录的 step id 集合, action 列表)。坏行跳过，不算致命错误。

    `step` 字段按分隔符**切分后**入集合：`mark --batch` 一次改多步时会把 id 合并写进
    一格（`"15,16,17"`），不切分则 `"16" in {"15,16,17"}` 恒 False —— 闭环判据会对着
    **已经记录过**的步骤判红（2026-12-08 实测，v4.51.2 修）。
    """
    ids: set[str] = set()
    actions: list[str] = []
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return ids, actions
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            rec = json.loads(ln)
        except ValueError:
            continue
        if isinstance(rec, dict):
            if rec.get("step") is not None:
                # 切分口径刻意**宽于**交付物路径切分（本文件 685/983 行的
                # `[、,;；]|\s／\s`）：trace 的 `step` 是 id 列表、id 内不含空格，
                # 故可安全按 `\s` 切；而路径含空格，切 `\s` 会把一条路径切碎。
                # 两处口径不同是**约束不同**，非笔误 —— 改任一处前先看另一处的输入。
                ids.update(p for p in re.split(r"[,，、;；／/\s]+", str(rec.get("step"))) if p)
            actions.append(str(rec.get("action", "") or ""))
    return ids, actions

def _read_trace_records(path: Path) -> list[dict]:
    """读 trace.jsonl → 记录字典列表（坏行跳过；与 `_read_trace` 同一跳过纪律）。"""
    recs: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return recs
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            rec = json.loads(ln)
        except ValueError:
            continue
        if isinstance(rec, dict):
            recs.append(rec)
    return recs

def _attr_chain(node: ast.AST) -> str:
    """把 `a.b.c` 的属性链还原成字符串；非纯 Name/Attribute 链返回空串。"""
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""

class _PlatVisitor(ast.NodeVisitor):
    """收集单平台依赖。只记录确定命中的形态，宁可不报也不误报。"""

    def __init__(self) -> None:
        self.hits: list[tuple[str, str, str, int]] = []  # (类别, 名称, 平台, 行号)
        self.aliases: dict[str, str] = {}

    def visit_Import(self, node: ast.Import) -> None:
        for al in node.names:
            top = al.name.split(".")[0]
            if top in PLAT_MODULES:
                self.hits.append(("模块", al.name, PLAT_MODULES[top], node.lineno))
            self.aliases[al.asname or top] = top
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        top = (node.module or "").split(".")[0]
        if top in PLAT_MODULES:
            self.hits.append(("模块", node.module or "", PLAT_MODULES[top], node.lineno))
        for al in node.names:
            self.aliases[al.asname or al.name] = f"{top}.{al.name}"
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        chain = _attr_chain(node)
        if chain:
            top = chain.split(".")[0]
            full = self.aliases.get(top, top) + chain[len(top):]
            plat = PLAT_ATTRS.get(full)
            if plat:
                self.hits.append(("成员", full, plat, node.lineno))
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str):
            for pref in PLAT_ABS_PATHS:
                if node.value.startswith(pref):
                    self.hits.append(("绝对路径", node.value[:40], "POSIX", node.lineno))
                    break
        self.generic_visit(node)
