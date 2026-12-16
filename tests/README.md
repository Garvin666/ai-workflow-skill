# 仓内测试（v5.0.2）

从任务证据搬进版本库的可复跑测试：两类目录对应两个验证面。

| 目录 | 验证面 | 内容 |
| --- | --- | --- |
| `unit/` | 模块 / 判据级（进程内） | 分层单向依赖（`aiwf` 不 import 顶层脚本）、兼容导出面、契约读取 fail-closed、诊断收集器、domain 纯函数、`validation/*` 判据返回 `list[Diagnostic]` 及缺省出口回调、同进程连续/反序校验上下文隔离、application 注入回调 fail-closed / 参数树 / 输出与 gendocs |
| `distribution/` | 分发安装 / CLI 契约级（子进程） | 按 `sync_copies.collect` 白名单构造干净安装目录并在目录外跑 `checks.py skill`（全通过且不得低于 v5.0.1 基线）；删包内嵌套模块 `validation/content.py` 必败 rc=1 `ImportError`；`plan --json` 的 `aiwf-result/1` 协议与退出码不变量；分发/静态工具自检（`guard_constants` / `iface_lint` / `gendocs --check` / `verify_copies` / `sync_copies` / `artifacts`） |

## 运行

```bash
# 在技能根目录
python tests/run_all.py
# 或
python -m unittest discover -s tests -t . -v
```

依赖：Python 3.11+ 与 pyyaml（与 `checks.py` 相同，不引入新依赖）。

## 诚实边界

- 只覆盖仓库内可自证的部分：规则/文案的**新旧等价**由任务验收（`verify_v5000` 与存量计划回归）核对，不在此重复。
- `unit` 里的 `validation` 分支测试只挑代表分支，不是全分支枚举；全分支枚举由验收脚本的夹具对照负责。
- `distribution/` 会复制一份白名单文件集到系统临时目录并起多个子进程（约 20–40 秒）。
- `tests/` 不在分发白名单（`sync_copies.collect` 只含 `references/`、`scripts/`、`assets/` 与根四文件），只存在于母本仓，不随技能副本分发。

## 外围脚本与兼容边界

- `test_check_aesthetics.py` 校验颜色、对比度和覆盖理由。
- `test_kb_learn.py` 校验维度、学习状态与冲突优先级。
- `test_laya_record.py` 校验对照样本脱敏与统计分母。
- `test_cleanup_task.py` 只在临时目录验证预清理协议与受保护文件。
- `test_entrypoint.py` 校验分册、索引、体量和旧入口依赖。

新增判据从 `aiwf.contracts.specs` 导入，业务函数用 `aiwf.domain`，校验与编排用 `aiwf.validation` 和 `aiwf.application`。
旧调用者仍可使用 checks 系列导出。新增功能无需在旧入口登记。移除旧名之前应单独评估外部调用者。

## v5.0.2 新增回归

- `test_peripheral_files.py` 以隔离临时目录核对副本、归档、讨论模式、技能锁和索引。
- `test_peripheral_formats.py` 使用 CSV、页码和矢量样例，无需真实用户文档。
- `test_interface_help.py` 校验全部命令的参数帮助，缺失、空白和无法静态识别的字符串均触发失败。
- `test_compat_commands.py` 用隔离解释器及不含旧模块的安装目录验证主命令、引号步骤编号、熔断复位和指标写入。
- `python tests/check_help.py` 单独渲染全部 CLI 帮助页，包含以循环注册的子命令。
- `test_office_roundtrip.py` 用真实 XLSX、DOCX 和 PDF 文件验证读写与句柄释放。缺少相应 Office 依赖时明确报告跳过。

## 发布回归统一入口与补充覆盖

- `python tests/release_regression.py` 顺序执行 5 项可移植门禁（仓内测试、帮助页渲染、`checks.py skill`、`gendocs --check`、`iface_lint --check`），`--out` 输出 JSON 摘要；宿主侧附加项用 `--copies-root <目录>` 与 `--external-skill <名> --external-lock <锁文件>` 追加，可选的 `ppt-master` 回归用 `--ppt-skill <目录>` 追加（缺省不跑、不影响 CI）。CI 配置见 `.github/workflows/regression.yml`（Python 3.11 / 3.12，设置 `PYTHONUTF8=1`），只跑可移植步骤，不依赖本机宿主目录。
- `test_stdio_encoding.py` 在模拟 cp1252 控制台下验证代表性 CLI 仍能输出中文并退出 0，并静态约束所有带 `__main__` 的脚本保留 UTF-8 重配；`test_ppt_regression.py` 验证可选 PPT 回归的依赖探测与失败汇总。`release_regression.py` 为子步骤注入 `PYTHONUTF8=1` / `PYTHONIOENCODING=utf-8`。`test_verify_push.py` 覆盖推送验收器判据 3 的 `--allow-delete` 闸门四态、`--help` 与 `--selftest` 的参数暴露（默认减少仍拒、声明授权删除才放行）。
- `tests/ppt_regression.py` 为可选的第三方 `ppt-master` 全模板/转场/对象动画回归（公开模板工作区质量检查、真实导出与交付检查），需显式 `--ppt-skill <目录>` 或 `PPT_MASTER_DIR`；只读调用，不改第三方源码与锁文件，默认输出到系统临时目录（或 `--workdir` 指定）。
- `test_aesthetics_deep.py` / `test_kb_learn_deep.py` / `test_laya_record_deep.py` / `test_cleanup_task_deep.py` 针对四个大型外围脚本做深层分支回归（解析、判据分支、CLI 错误码、持久化与装配边界）；需要隔离进程内调用 `selftest` 的用例直接复用各自的模块自测。
- `test_legacy_api_retirement.py` 冻结旧导入兼容层（`checks_core`/`checks_cmds`/`checks_parity`/`checks_judges`）的函数清单与内部导入点；旧 API 暂不删除，新增逻辑只进 `aiwf.*`，退役时按快照收紧。
- `test_release_regression.py` 覆盖回归入口自身的步骤构造、失败/异常判定与 JSON 摘要写出。
