"""计划读写、批量状态输入与 trace 追加。保留 YAML 注释和字段顺序。"""
import json
import re
from pathlib import Path

from aiwf.contracts.specs import VALID_STATUS
from aiwf.domain.plan_helpers import _require_yaml
from aiwf.validation.engine import fail


def load_plan(path: Path) -> dict:
    yaml = _require_yaml()

    if path.is_dir():
        path = path / "plan.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}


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
    if not update_fuse_lines(lines, value):
        return False
    plan_path.write_text("".join(lines), encoding="utf-8")
    return True


def update_fuse_lines(lines: list[str], value: str) -> bool:
    """只修改内存中的计划，供 mark 在所有步骤校验后一起写回。"""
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
            return True
        if ln.strip():
            last_meta = i
    if last_meta is None:  # 没有 meta 块，不擅自新建
        return False
    lines.insert(last_meta + 1, f"  熔断状态: {value}\n")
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


def _jsonl_append(path: Path, rec: dict) -> None:
    """追加一行 jsonl，目录不存在则建。**追加不覆盖**（与 mark/decide/revise 同风格）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
