# 仓内测试（v5.0.0）

从任务证据搬进版本库的可复跑测试：两类目录对应两个验证面。

| 目录 | 验证面 | 内容 |
| --- | --- | --- |
| `unit/` | 模块 / 判据级（进程内） | 分层单向依赖（`aiwf` 不 import 顶层脚本）、兼容导出面、契约读取 fail-closed、诊断收集器、domain 纯函数、`validation/*` 判据返回 `list[Diagnostic]` 及缺省出口回调、同进程连续/反序校验上下文隔离、application 注入回调 fail-closed / 参数树 / 输出与 gendocs |
| `distribution/` | 分发安装 / CLI 契约级（子进程） | 按 `sync_copies.collect` 白名单构造干净安装目录并在目录外跑 `checks.py skill`（104/104）；删包内嵌套模块 `validation/content.py` 必败 rc=1 `ImportError`；`plan --json` 的 `aiwf-result/1` 协议与退出码不变量；分发/静态工具自检（`guard_constants` / `iface_lint` / `gendocs --check` / `verify_copies` / `sync_copies` / `artifacts`） |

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
