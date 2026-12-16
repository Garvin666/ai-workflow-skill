# 手册与脚本索引

## 手册与脚本索引（按需加载，勿预读）

> 只读与本次任务相关的那几篇。完整参数见 `references/ops.md`。「时机」是唯一加载判据，未命中就不读。

### A 模式与流程

| 文件 | 用途 | 时机 |
| --- | --- | --- |
| `references/playbook.md` | 八类任务差异化流程 | 命中具体任务类型 |
| `references/homework-mode.md` | 作业模式 S0–S2 与作答纪律 | 作业识别命中 |
| `references/research-mode.md` | 科研模式 R0–R6、运行级要素 §7、制图 §7.11 | 科研识别命中 |
| `references/literature-reading-mode.md` | 文献精读（科研 R2 子阶段）、证据档口径源 | 文献识别命中 |
| `references/teardown-mode.md` | 逆向拆解 D0–D5、两层分界 | 外部产物识别命中 |
| `references/diagram-mode.md` | 图示设计 P0–P4、义务 F1–F8 | 图示识别命中 |
| `references/method-card-mode.md` | 方法原理卡片（R5 第三通道）、五区版式 | 出方法解释图 |
| `references/ppt-mode.md` | PPT 模式 Y0–Y4、映射 `ppt-master` | 演示识别命中 |
| `references/learning-model.md` | 学习模型 K1–K5 回路 | 阶段 6 收尾 |
| `references/memory-handoff.md` | 记忆管理与交接（两库分层） | 阶段 6 收尾 |
| `references/repo-rules-probe.md` | 外部仓库规则前置调研：三态语义、字段、局限 | 涉外部仓库读改推 |
| `references/discussion-mode.md` | 讨论模式 DM0–DM4、触发 T-a–T-c、边界 DM-N1–N3、退出 E1–E3 | 讨论识别命中（含显式口令） |
| `references/stage3-details.md` | 阶段 3 执行细则 §1–§8（模型路由／子智能体编排／质量把关／文风质检／独立审核／反思重试／循环节点／返修复查） | 命中对应机制时按节读（v4.52.0 外迁） |
| `references/mode-cards.md` | 6 张独立模式接口卡全文（触发／前置路由／结构／义务／验收／分界） | 命中任一产出结构模式时（v4.52.0 外迁） |

### B 判据与路由

| 文件 | 用途 | 时机 |
| --- | --- | --- |
| `references/thinking-panel.md` | 任务审计 thinking-judge（四态、否决轴 A1–A6） | 阶段 0 第 0 步 |
| `references/self-judge.md` | 意图快判；**主类枚举唯一取值源** | 阶段 0 第 1 步 |
| `references/humanize-judge.md` | 文风判别四态、S1–S5 | 阶段 0 第 1.5 步 |
| `references/homework-judge.md` | 模式选用快判 | 阶段 0 识别 |
| `references/method-judge.md` | 方法选用快判 | 阶段 3 第②步 |
| `references/retrieval-judge.md` | 检索快判、五类源 | 阶段 3 第 5 条 |
| `references/learning-judge.md` | 学习信号快判 | 阶段 6 收尾 |
| `references/quality-gates.md` | 证据分级、验证闭环、评审六偏差 | 阶段 2/3/5 |
| `references/capability-routing.md` | 能力路由四类判据 | 阶段 3 编排 |
| `references/adaptive-planning.md` | 拆解四规则、R1–R6 | 阶段 3 计划 |
| `references/reflection-retry.md` | 反思重试 T1–T3 | 步骤失败 |
| `references/loop-node.md` | 步骤级 loop 外层迭代（配置／trace／自动启用／诚实边界） | 步骤需逐轮收敛 |
| `references/security-guide.md` | 信息安全分级与出站扫描 | 涉及出站/凭据 |

### C 口径源与规范

| 文件 | 用途 |
| --- | --- |
| `references/data-model.md` | **口径唯一源**：plan schema ＋ 枚举注册表 |
| `references/state-model.md` | 状态与熔断状态机（唯一口径源） |
| `references/decision-tables.md` | 十张决策表集中映射 |
| `references/policy.md` | 闸门决策表 ＋ S1–S4 ＋ 越界授权 |
| `references/process-model.md` | 阶段 0–6 活动图 ＋ 决策表 |
| `references/routing-table.md` | 阶段×档位映射 ＋ category 联动 |
| `references/routing-guide.md` | 模型档位**唯一口径源** |
| `references/orchestration.md` | 子代理编排、Handoff 模板、并行升级 |
| `references/artifact-engineering.md` | 产物工程 16 条纪律、判据可信度 §6 |
| `references/git-conventions.md` | Git 分支模型与五步流程（仅写代码/提交） |
| `references/push-routing.md` | 两仓分工与推送验收（阶段 6） |
| `references/skill-hygiene.md` | 技能库卫生六条（仅改本体） |
| `references/external-skills.md` | 七上游 ＋ 素材库路由与适配 |
| `references/laya-backend.md` | Laya 离线决策服务（影子后端） |
| `references/office-guide.md` | openpyxl / python-docx / pypdf 避坑 |
| `references/interface-contract.md` | **自研工具接口契约**：退出码四码语义（按「结论是否可得」划分）、根路径参数登记制、兼容性策略、C1–C5 判据映射 |
| `references/ops.md` | 脚本用法速查、环境检测、故障排查、链接核验 |
| `assets/contracts/plan-v1.json` | **计划契约机器源**（枚举 / 必填 / 分层；`checks_core` 常量为兼容导出，§〇 摘要由 gendocs 生成） |
| `assets/contracts/modes.json` | **产出结构模式登记表机器源**（独立模式 6 + 附属子阶段 2，编号与手册索引自它生成） |
| `assets/contracts/result-v1.json` | **结果协议契约**（`aiwf-result/1`：`checks.py plan --json` payload 键集与不变量） |
| `assets/contracts/aiwf-package.json` | **包模块清单**（`aiwf-package/1`：`scripts/aiwf/**/*.py` 双向对账；未被 import 的占位 __init__.py 缺失也 FAIL） |

### D 判据集与模板

| 文件 | 用途 |
| --- | --- |
| `references/aesthetic-rubric.yaml` | 审美判据集 36 条（**数据文件**，改阈值须留痕） |
| `references/humanize-rubric.yaml` | 去 AI 味判据集 35 条 ＋ 否证清单 10 条（**数据文件**） |
| `assets/plan-template.yaml` ／ `report-template.md` ／ `templates/README.md` | 计划、报告、确认表规范 |
| `assets/ledger-template.md` | 交付履历台账格式 |
| `assets/熔断报告模板.md` | 熔断报告格式与必填五节 |

### E 核心命令

- `scripts/archive_tasks.py` 检查任务归档条件与文档引用。
- `scripts/discussion_guard.py` 检查讨论模式下的写入路径和文档形态。
- `scripts/git_check.py` 核对 Git 开发规范。
- `scripts/office_io.py` 读取和写入 Office 文件。

```
scripts/gate.py                check <路径…> --base <根> --intent <read|write|delete|move>  统一闸门，fail-closed
scripts/checks.py              skill | plan <plan.yaml> --base <根> [--phase pre-clean|final] [--json] | status | mark | decide | revise
                               selftool | trace | metrics | visibility                 自检与门禁（通过 aiwf 分层包执行）
scripts/cleanup_task.py        clean --plan <plan.yaml> [--apply] | selftest              产物清理（默认 dry-run）
scripts/artifacts.py           --selftest                                              交付物统一解析与 aiwf-artifacts/1 清单
scripts/http_fetch.py          --github-search | --github-code-search | --github-repo | --check-links
scripts/ai_call.py             --prompt-file <文件> [--system-file] [--model] [--stats] [--batch-file --concurrency]  模型调用封装（用量回显）
scripts/repo_rules_probe.py    --repo <owner/name,...> [--json] [--selftest]               外部仓库规则探测（三态：有/无/未检测）
scripts/data_query.py          files|sql|find|big                                         大数据集直查（DuckDB）
scripts/gen_skill_index.py     [--check]                                                  技能库索引生成/新鲜度
scripts/external_skill_lint.py [--root] [--skill] [--verify-lock]                         外部技能放宽判据（限 lock 登记）
scripts/iface_lint.py          --check | --text | --json | --selftest                    接口契约校验（C1–C5，见手册）
scripts/perf_baseline.py       <子命令> --label <名> [--selftest]                         性能基线（改判据前先量）
scripts/outbound_scan.py       <路径…> [--list] [--json]                                  出站扫描（本机绝对路径）
scripts/push_router.py         push --base --head [--apply] | classify                    两仓分流（默认 dry-run）
scripts/push_ontology.py       --base --head [--apply]                                    本体通道（Git Data API）
scripts/verify_push.py         --rev <rev> --prev-remote <sha>                            推送后验收（7 类判据）
scripts/sync_copies.py         [--apply] [--root <根>] [--selftest]                      副本分发（默认 dry-run，覆盖前备份）
scripts/verify_copies.py       [--root <根>] [--selftest]                                副本一致性全量验收（逐文件 sha256+版本）
scripts/publish_tools.py       push --file <路径> [--apply] | verify                      工具入 public 仓
scripts/guard_constants.py     [--selftest]                                               跨模块常量同源守卫
scripts/laya_client.py         --judge <k> | --selfcheck                                  Laya 客户端；不可达 exit 3
scripts/laya_ensure.py         check|status|ensure|with|selftest                          Laya 可用性网关
scripts/laya_record.py         run|append|stats|review|export|selftest                    影子期采样落盘
scripts/homework_model.py      aggregate|agree|selftest                                   模式选用聚合模型（未拟合）
scripts/thinking_model.py      aggregate|gold|agree|selftest                              思考聚合模型（未拟合）
scripts/kb_learn.py            judge|note|commit|retire|stats|selftest                    学习引擎（默认 dry-run）
scripts/humanize_scan.py       --text [--gate] | --diff-fidelity | --audit | --selftest   去 AI 味校验（35 条）
scripts/check_aesthetics.py    --rubric --css [--geom] [--scale-from] | --batch | --audit 审美校验（36 条）
scripts/geom-probe.js          [作用域选择器]                                              渲染色取数（页面侧）
scripts/diagram_export.py      <html> --formats svg,pdf,png [--verify] [--selftest]       三通道导出；svg 转调上游
                                                                                          真源 export_svg.py
scripts/check_vector_export.py <pdf|svg> [--expect WxH] [--selftest]                      投稿级矢量件（零 Type3）
scripts/methodcard_lib.py      --selftest                                                 卡片核心库自检
scripts/methodcard_build.py    --selftest                                                 卡片组装器自检
scripts/methodcard_check.py    <card.html> [--png] [--selftest]                           卡片几何自检
scripts/checkpoint_selftest.py 输入指纹/检查点判据可复跑用例（28 例）
scripts/loop_selftest.py       loop 门禁正控与阴性对照（20 例）
scripts/loop_auto.py           loop 自动启用建议器（只读 trace，产可粘贴片段，不改 plan）
```

> 脚本在本表与 `references/ops.md` 双处登记，新增脚本须同时更新两处。`scripts/memory_handoff.py` 用法见 `references/memory-handoff.md`；`scripts/judges.json` 是各 judge 的 JSON 侧镜像，由校验器读取，不需单独加载。
> 演进台账 `_archive/changelog.md`（**只追加、无上限增长**）｜⚠️ **勿整篇读**，查历史只读开头。
