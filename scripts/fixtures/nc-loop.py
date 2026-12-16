# -*- coding: utf-8 -*-
"""loop 判据阴性对照（4 例）：证明判据不是恒真。

每例都从一个合法配置出发，只改坏一个点，期望对应判据转红。
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from aiwf.domain.plan_helpers import _validate_loop_block  # noqa: E402
from aiwf.validation.loop import check_loop  # noqa: E402

GOOD = {"达标信号": "python -m pytest tests/test_x.py -q", "最大轮数": 3}


def expect(tag: str, got, want: str) -> bool:
    hit = got == want
    print("[%s] %s：实际=%s 期望=%s" % ("PASS" if hit else "MISS", tag, got, want))
    return hit


def judge_block(block: dict) -> bool:
    return bool(_validate_loop_block(block, "夹具.循环", require_signal=True))


def main() -> int:
    missed = 0
    missed += not expect("正控：合法块无问题", judge_block(dict(GOOD)), False)

    bad = dict(GOOD)
    bad["达标信号"] = "exit 0"
    missed += not expect("恒真信号被抓", judge_block(bad), True)

    bad = dict(GOOD)
    bad["最大轮数"] = 0
    missed += not expect("轮数越界被抓", judge_block(bad), True)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        plan = root / "plan.yaml"
        plan.write_text(
            'meta:\n  任务: "nc-loop"\nsteps:\n  - id: 1\n    做什么: "跑验证"\n'
            '    验证方式: "signal"\n    状态: 完成\n    交付物: "out.txt"\n'
            '    循环:\n      达标信号: "python -m pytest -q"\n      最大轮数: 2\n',
            encoding="utf-8",
        )
        meta = {"任务": "nc-loop"}
        steps = [{
            "id": 1, "状态": "完成", "循环": {"达标信号": "python -m pytest -q", "最大轮数": 2},
        }]
        results = [d.as_tuple() for d in check_loop(meta, steps, plan)]
        st = next((s for s, item, _ in results if "循环配置 合法" in item), "(缺该项)")
        missed += not expect("完成态无 trace 被抓", st, "FAIL")

    print("\n=== 结果：%d/4 符合期望 ===" % (4 - missed))
    return 0 if missed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
