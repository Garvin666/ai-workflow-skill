# -*- coding: utf-8 -*-
"""[自研工具] ppt-master 全模板与动画回归（第三方技能只读调用，不改其源码与锁文件）。

名称：ppt_regression.py
用途：对可选的第三方技能 `ppt-master` 执行全模板质量检查、全模板真实导出、48 个规范转场 +
      203 个对象动画预设（含 `-a auto` 组合）的端到端回归。
适用场景：升级/锁定 ppt-master 或修改本仓 PPT 模式后，发布前的可选依赖回归；默认 CI 不依赖。

阶段：
  templates   : 逐个模板工作区跑官方 `svg_quality_checker --template-mode --canonical-authoring`
  exports     : 全部 7 组 Layout + 2 组 Deck 模板填占位符后真实 Quick 导出 + 交付检查
  transitions : 48 个规范转场 + none 组成一页一转场 Deck，真实导出并核对交付检查
  animations  : 203 个对象动画预设 + `-a auto` 组合，真实导出并核对交付检查
用法： python tests/ppt_regression.py --ppt-skill <ppt-master 目录> [--phase ...] [--workdir <输出目录>]
仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/tests/ppt_regression.py
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PY = sys.executable
ROOT = Path(__file__).resolve().parents[1]
PPT = None
REG = PROJECTS = OUT = LOGS = SUMMARY_PATH = None
PPT_MARKERS = ("scripts/svg_quality_checker.py", "scripts/svg_to_pptx.py",
               "scripts/pptx_delivery_check.py", "scripts/pptx_animation_presets.json")

SAMPLES = {
    "TITLE": "经营复盘", "PAGE_TITLE": "指标概览", "CHAPTER_TITLE": "增长回顾",
    "CHAPTER_NUM": "01", "CHAPTER_DESC": "增长回顾", "CHAPTER_SUBTITLE": "增长回顾",
    "SUBTITLE": "本季进展", "CONTENT_AREA": "样例内容", "BODY_TEXT": "样例正文",
    "KEY_MESSAGE": "样例通过", "FOOTER_NOTE": "样例页脚", "SOURCE": "本地样例",
    "PAGE_NUM": "1", "AUTHOR": "测试", "DATE": "2026-12-16", "THANK_YOU": "谢谢",
    "THANK_YOU_EN": "Thank You", "ENDING_SUBTITLE": "欢迎指正", "CONTACT_INFO": "样例联系",
    "SECTION_NAME": "指标", "ANNOTATION": "注", "BOTTOM_CONTENT": "底部内容",
    "BRAND_LINE": "品牌样例", "CAPTION": "图注", "CTA_TEXT": "查看", "LEFT_CAPTION": "左图注",
    "LEFT_CONTENT": "左侧内容", "LEFT_TITLE": "左标题", "QUOTE_TEXT": "引用文本",
    "RIGHT_CAPTION": "右图注", "RIGHT_CONTENT": "右侧内容", "RIGHT_TITLE": "右标题",
    "SUPPORT_TEXT": "支持文本", "TOP_CONTENT": "顶部内容", "AUTHOR_EN": "Author",
    "ATTRIBUTION": "署名",
}


def resolve_ppt_skill(explicit: str | None = None) -> Path | None:
    """定位 ppt-master 技能目录：显式参数（只信该路径） > PPT_MASTER_DIR > 常见宿主目录探测。"""
    if explicit:
        candidates = [Path(explicit)]
    else:
        candidates = []
        env_dir = os.environ.get("PPT_MASTER_DIR")
        if env_dir:
            candidates.append(Path(env_dir))
        home = Path.home()
        candidates += [home / ".codex/skills/ppt-master",
                       home / ".workbuddy/skills/ppt-master",
                       home / ".claude/skills/ppt-master",
                       home / ".agents/skills/ppt-master"]
    for cand in candidates:
        try:
            if all((cand / rel).exists() for rel in PPT_MARKERS):
                return cand
        except OSError:
            continue
    return None


def configure(ppt_dir: Path, workdir: Path) -> None:
    """绑定本次回归的 ppt-master 路径与输出目录（均为可选参数，不写死本机路径）。"""
    global PPT, REG, PROJECTS, OUT, LOGS, SUMMARY_PATH
    PPT = Path(ppt_dir)
    REG = Path(workdir)
    PROJECTS = REG / "projects"
    OUT = REG / "out"
    LOGS = REG / "logs"
    SUMMARY_PATH = REG / "summary.json"
    REG.mkdir(parents=True, exist_ok=True)


def run(args, *, timeout=1200, log_name=None, cwd=None):
    cwd = cwd or PPT
    t0 = time.perf_counter()
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)          # 隔离会话侧的 safe-delete shim，避免误伤导出器自清理
    env.pop("PYTHONSTARTUP", None)
    proc = subprocess.run([PY, "-u"] + [str(a) for a in args], cwd=str(cwd),
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, env=env)
    elapsed = round(time.perf_counter() - t0, 2)
    if log_name:
        LOGS.mkdir(parents=True, exist_ok=True)
        (LOGS / f"{log_name}.log").write_text(
            f"CMD: {args}\nRC: {proc.returncode}\nTIME: {elapsed}s\n--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}\n",
            encoding="utf-8", newline="\n")
    return {"rc": proc.returncode, "elapsed": elapsed,
            "stdout": proc.stdout, "stderr": proc.stderr}


def load_summary() -> dict:
    if SUMMARY_PATH.exists():
        return json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    return {}


def save_summary(data: dict) -> None:
    REG.mkdir(parents=True, exist_ok=True)
    SUMMARY_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8", newline="\n")


def fill_svg(text: str) -> str:
    def sub(m):
        return SAMPLES.get(m.group(1), "示例内容")
    text = re.sub(r"\{\{([A-Z0-9_]+)\}\}", sub, text)
    if 'lang="' not in text.split(">", 1)[0]:
        text = re.sub(r"<svg\b", '<svg lang="zh-CN"', text, count=1)
    return text


def check_final(project: Path, tag: str) -> dict:
    r = run(["scripts/svg_quality_checker.py", str(project), "--quick-generate",
             "--canonical-authoring", "--stage", "final", "--json"], log_name=f"check-{tag}")
    rep_path = project / "validation" / "svg_quality_report.json"
    summary = None
    if rep_path.exists():
        summary = json.loads(rep_path.read_text(encoding="utf-8")).get("summary")
    return {"rc": r["rc"], "elapsed": r["elapsed"], "summary": summary}


def export_pptx(project: Path, pptx: Path, tag: str, extra: list[str] | None = None) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    args = ["scripts/svg_to_pptx.py", str(project), "--quick-generate"]
    if extra:
        args += extra
    else:
        args += ["--native-charts-and-tables"]
    args += ["-o", str(pptx)]
    r = run(args, log_name=f"export-{tag}")
    return {"rc": r["rc"], "elapsed": r["elapsed"], "pptx": str(pptx),
            "bytes": pptx.stat().st_size if pptx.exists() else 0,
            "tail": r["stdout"][-600:] if r["rc"] != 0 else ""}


def delivery_check(pptx: Path, tag: str) -> dict:
    r = run(["scripts/pptx_delivery_check.py", str(pptx)], log_name=f"delivery-{tag}")
    out = {"rc": r["rc"], "elapsed": r["elapsed"]}
    if r["rc"] == 0:
        try:
            data = json.loads(r["stdout"])
        except Exception as exc:
            out["parse_error"] = f"{type(exc).__name__}: {exc}"
            return out
        anim = data.get("motion") or data.get("animations") or {}
        out.update({
            "status": data.get("status"),
            "slides": data.get("slides", {}).get("count"),
            "errors": len(data.get("errors") or []),
            "advisories": len(data.get("advisories") or []),
            "transition_slide_count": (anim.get("transitions") or {}).get("visual_effect_slide_count"),
            "transition_effects": (anim.get("transitions") or {}).get("effects"),
            "object_animation_slide_count": (anim.get("object_animations") or {}).get("object_animation_slide_count"),
            "timing_slide_count": (anim.get("object_animations") or {}).get("timing_slide_count"),
        })
    else:
        out["tail"] = (r["stdout"] + r["stderr"])[-800:]
    return out


def phase_templates(summary: dict) -> None:
    results = []
    base = PPT / "templates"
    counts = {}
    for kind in ("layouts", "decks", "styles", "brands"):
        for d in sorted(p for p in (base / kind).iterdir() if p.is_dir()):
            tdir = d / "templates"
            if not tdir.is_dir():
                continue
            tag = f"{kind}-{d.name}"
            r = run(["scripts/svg_quality_checker.py", str(tdir), "--template-mode",
                     "--canonical-authoring"], log_name=f"tpl-{tag}")
            ok = r["rc"] == 0
            m = re.search(r"Checking (\d+) SVG", r["stdout"])
            counts[kind] = counts.get(kind, 0) + 1
            results.append({"kind": kind, "id": d.name, "ok": ok, "rc": r["rc"],
                            "elapsed": r["elapsed"], "svg_count": int(m.group(1)) if m else None,
                            "tail": "" if ok else (r["stdout"] + r["stderr"])[-1000:]})
            print(f"[tpl] {tag}: rc={r['rc']} ({r['elapsed']}s)", flush=True)
    summary["templates"] = {"targets": len(results), "kinds": counts,
                            "passed": sum(1 for x in results if x["ok"]),
                            "failed": sum(1 for x in results if not x["ok"]),
                            "results": results}
    save_summary(summary)


def build_project(kind: str, tid: str, summary: dict) -> None:
    src = PPT / "templates" / kind / tid / "templates"
    project = PROJECTS / f"{kind}_{tid}"
    if project.exists():
        shutil.rmtree(project)
    svg_dir = project / "svg_output"
    svg_dir.mkdir(parents=True)
    svgs = sorted(src.glob("*.svg"))
    for i, s in enumerate(svgs, 1):
        (svg_dir / f"{i:02d}_{s.name}").write_text(fill_svg(s.read_text(encoding="utf-8")),
                                                   encoding="utf-8", newline="\n")
    imgs = src.parent / "images"
    if imgs.is_dir():
        shutil.copytree(imgs, project / "images")
    tag = f"{kind}-{tid}"
    chk = check_final(project, tag)
    exp = export_pptx(project, OUT / f"{tag}.pptx", tag)
    dlv = delivery_check(OUT / f"{tag}.pptx", tag) if exp["rc"] == 0 else {"skipped": True}
    summary.setdefault("exports", {})[tag] = {
        "pages": len(svgs), "check": chk, "export": exp, "delivery": dlv,
    }
    save_summary(summary)
    print(f"[export] {tag}: pages={len(svgs)} check_rc={chk['rc']} export_rc={exp['rc']} "
          f"delivery={dlv.get('status')} ({exp['elapsed']}s)", flush=True)


def phase_exports(summary: dict) -> None:
    summary["exports"] = {}
    for kind in ("layouts", "decks"):
        for d in sorted(p for p in (PPT / "templates" / kind).iterdir() if p.is_dir()):
            if (d / "templates").is_dir():
                try:
                    build_project(kind, d.name, summary)
                except Exception as exc:
                    summary.setdefault("exports", {})[f"{kind}-{d.name}"] = {
                        "error": f"{type(exc).__name__}: {exc}"}
                    save_summary(summary)
                    print(f"[export] {kind}-{d.name}: ERROR {exc}", flush=True)


def simple_svg(title: str, subtitle: str, role: str = "content") -> str:
    return (
        f'<svg lang="zh-CN" font-family="Arial" data-pptx-page-role="{role}" '
        'xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720">\n'
        '  <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>\n'
        '  <g id="frame" data-pptx-bounds="80 80 1120 560">\n'
        '    <rect x="80" y="80" width="8" height="120" fill="#00665F"/>\n'
        f'    <text x="110" y="150" font-size="44" font-weight="bold" fill="#17283D">{title}</text>\n'
        f'    <text x="110" y="215" font-size="24" fill="#00665F">{subtitle}</text>\n'
        '  </g>\n'
        '</svg>\n'
    )


def get_native_transition_keys() -> list[str]:
    code = ("import sys, json; sys.path.insert(0, r'" + str(PPT / "scripts") + "'); "
            "import pptx_animations as pa; print(json.dumps(list(pa.NATIVE_TRANSITION_KEYS)))")
    p = subprocess.run([PY, "-c", code], capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-500:])
    return json.loads(p.stdout)


def phase_transitions(summary: dict) -> None:
    keys = get_native_transition_keys()
    project = PROJECTS / "transition_deck"
    if project.exists():
        shutil.rmtree(project)
    svg_dir = project / "svg_output"
    svg_dir.mkdir(parents=True)
    slides = {}
    ordered = keys + ["none"]
    for i, key in enumerate(ordered, 1):
        stem = f"{i:02d}_{key}"
        (svg_dir / f"{stem}.svg").write_text(
            simple_svg(f"Transition {i}: {key}", "Page transition regression", "cover" if i == 1 else "content"),
            encoding="utf-8", newline="\n")
        slides[stem] = {"transition": {"effect": key, "duration": 0.4}}
    (project / "animations.json").write_text(
        json.dumps({"version": 1, "slides": slides}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    val = run(["scripts/animation_config.py", "validate", str(project)], log_name="validate-transition-deck")
    chk = check_final(project, "transition-deck")
    exp = export_pptx(project, OUT / "transition-deck.pptx", "transition-deck")
    dlv = delivery_check(OUT / "transition-deck.pptx", "transition-deck") if exp["rc"] == 0 else {"skipped": True}
    got = dlv.get("transition_effects") or {}
    missing = [k for k in ordered if k != "none" and k not in got]
    summary["transitions"] = {
        "requested": len(ordered), "canonical": len(keys), "validate": val["rc"],
        "check": chk, "export": exp, "delivery": dlv,
        "delivery_effect_keys": sorted(got), "missing_effects": missing,
    }
    save_summary(summary)
    print(f"[transitions] requested={len(ordered)} validate_rc={val['rc']} check_rc={chk['rc']} "
          f"export_rc={exp['rc']} delivered_keys={len(got)} missing={len(missing)}", flush=True)


def animation_effect_keys() -> list[str]:
    data = json.loads((PPT / "scripts" / "pptx_animation_presets.json").read_text(encoding="utf-8"))
    return [e["key"] for e in data["effects"]]


def phase_animations(summary: dict) -> None:
    effects = animation_effect_keys()
    project = PROJECTS / "animation_effects_deck"
    if project.exists():
        shutil.rmtree(project)
    svg_dir = project / "svg_output"
    svg_dir.mkdir(parents=True)
    per_page = 16
    pages = [effects[i:i + per_page] for i in range(0, len(effects), per_page)]
    slides = {}
    for pno, chunk in enumerate(pages, 1):
        stem = f"{pno:02d}_anim"
        parts = [
            '<svg lang="zh-CN" font-family="Arial" data-pptx-page-role="'
            + ("cover" if pno == 1 else "content")
            + '" xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720">\n',
            '  <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>\n',
        ]
        groups = {}
        for j, key in enumerate(chunk):
            gid = f"anim-{pno:02d}-{j + 1:02d}"
            col, row = j % 4, j // 4
            x, y, w, h = 40 + col * 310, 40 + row * 170, 280, 145
            parts.append(
                f'  <g id="{gid}" data-pptx-bounds="{x} {y} {w} {h}">\n'
                f'    <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="#EAF2F0"/>\n'
                f'    <text x="{x + 12}" y="{y + 52}" font-size="12" font-weight="bold" fill="#17283D">{key}</text>\n'
                f'    <text x="{x + 12}" y="{y + 84}" font-size="10" fill="#00665F">effect {pno}-{j + 1}</text>\n'
                '  </g>\n'
            )
            row = {"effect": key, "order": j + 1, "duration": 0.4}
            if key == "emphasis_change_font":
                row["effect_options"] = {"font_name": "Arial"}
            groups[gid] = {"effects": [row]}
        parts.append("</svg>\n")
        (svg_dir / f"{stem}.svg").write_text("".join(parts), encoding="utf-8", newline="\n")
        slides[stem] = {"groups": groups}
    (project / "animations.json").write_text(
        json.dumps({"version": 1, "slides": slides}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    val = run(["scripts/animation_config.py", "validate", str(project)], log_name="validate-animation-effects-deck")
    chk = check_final(project, "animation-effects-deck")
    exp = export_pptx(project, OUT / "animation-effects-deck.pptx", "animation-effects-deck")
    dlv = delivery_check(OUT / "animation-effects-deck.pptx", "animation-effects-deck") if exp["rc"] == 0 else {"skipped": True}
    # 另做一次 `-a auto` 与转场组合的真实导出（扁平两页样例，有可动画的顶层语义组）
    auto_res = {}
    auto_project = PROJECTS / "auto_motion_deck"
    if auto_project.exists():
        shutil.rmtree(auto_project)
    auto_svg_dir = auto_project / "svg_output"
    auto_svg_dir.mkdir(parents=True)
    for i, (stem, role) in enumerate((("01_cover", "cover"), ("02_detail", "content")), 1):
        (auto_svg_dir / f"{stem}.svg").write_text(
            f'<svg lang="zh-CN" font-family="Arial" data-pptx-page-role="{role}" '
            'xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720">\n'
            '  <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>\n'
            '  <g id="title" data-pptx-bounds="80 100 1120 200">\n'
            '    <text x="80" y="180" font-size="44" font-weight="bold" fill="#17283D">Auto motion sample</text>\n'
            '  </g>\n'
            '  <g id="card" data-pptx-bounds="80 360 520 180">\n'
            '    <rect x="80" y="360" width="520" height="180" rx="12" fill="#EAF2F0"/>\n'
            '    <text x="104" y="450" font-size="22" fill="#17283D">Motion unit</text>\n'
            '  </g>\n'
            '</svg>\n', encoding="utf-8", newline="\n")
    auto_check = check_final(auto_project, "auto-motion-deck")
    auto_res = export_pptx(auto_project, OUT / "auto-motion-deck.pptx", "auto-motion-deck",
                           extra=["-a", "auto", "-t", "push"])
    if auto_res["rc"] == 0:
        auto_res["delivery"] = delivery_check(OUT / "auto-motion-deck.pptx", "auto-motion-deck")
    auto_res["check"] = auto_check
    summary["animations"] = {
        "requested_effects": len(effects), "pages": len(pages),
        "validate": val["rc"], "check": chk, "export": exp,
        "delivery": dlv, "auto_push": auto_res,
    }
    save_summary(summary)
    print(f"[animations] requested={len(effects)} pages={len(pages)} validate_rc={val['rc']} "
          f"check_rc={chk['rc']} export_rc={exp['rc']} "
          f"anim_slides={dlv.get('object_animation_slide_count')} auto_rc={auto_res.get('rc')}", flush=True)


def collect_failures(summary: dict, phases: list[str]) -> list[str]:
    """把各阶段摘要中的失败项汇总成可读列表（空列表才允许返回 0）。"""
    failures: list[str] = []
    for err in summary.get("errors") or []:
        failures.append(f"error: {err}")
    if "templates" in phases and summary.get("templates"):
        t = summary["templates"]
        if t.get("failed"):
            failures.append(f"templates: failed={t.get('failed')}/{t.get('targets')}")
        for r in t.get("results") or []:
            if not r.get("ok"):
                failures.append(f"templates: {r.get('kind')}-{r.get('id')} rc={r.get('rc')}")
    if "exports" in phases and summary.get("exports"):
        for tag, item in summary["exports"].items():
            if "error" in item:
                failures.append(f"exports: {tag} {item['error']}")
                continue
            if (item.get("check") or {}).get("rc") != 0:
                failures.append(f"exports: {tag} check_rc={(item.get('check') or {}).get('rc')}")
            if (item.get("export") or {}).get("rc") != 0:
                failures.append(f"exports: {tag} export_rc={(item.get('export') or {}).get('rc')}")
            if (item.get("delivery") or {}).get("status") != "passed":
                failures.append(f"exports: {tag} delivery={(item.get('delivery') or {}).get('status')}")
    if "transitions" in phases and summary.get("transitions"):
        tr = summary["transitions"]
        if tr.get("validate") != 0:
            failures.append(f"transitions: validate_rc={tr.get('validate')}")
        if (tr.get("check") or {}).get("rc") != 0:
            failures.append(f"transitions: check_rc={(tr.get('check') or {}).get('rc')}")
        if (tr.get("export") or {}).get("rc") != 0:
            failures.append(f"transitions: export_rc={(tr.get('export') or {}).get('rc')}")
        if (tr.get("delivery") or {}).get("status") != "passed":
            failures.append(f"transitions: delivery={(tr.get('delivery') or {}).get('status')}")
        if tr.get("missing_effects"):
            failures.append(f"transitions: missing_effects={tr.get('missing_effects')}")
    if "animations" in phases and summary.get("animations"):
        an = summary["animations"]
        if an.get("validate") != 0:
            failures.append(f"animations: validate_rc={an.get('validate')}")
        if (an.get("check") or {}).get("rc") != 0:
            failures.append(f"animations: check_rc={(an.get('check') or {}).get('rc')}")
        if (an.get("export") or {}).get("rc") != 0:
            failures.append(f"animations: export_rc={(an.get('export') or {}).get('rc')}")
        if (an.get("delivery") or {}).get("status") != "passed":
            failures.append(f"animations: delivery={(an.get('delivery') or {}).get('status')}")
        auto = an.get("auto_push") or {}
        if auto.get("rc") != 0:
            failures.append(f"animations: auto_push rc={auto.get('rc')}")
        if (auto.get("delivery") or {}).get("status") != "passed":
            failures.append(f"animations: auto_push delivery={(auto.get('delivery') or {}).get('status')}")
    return failures


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ppt-master 全模板与动画可选回归")
    ap.add_argument("--ppt-skill", help="ppt-master 技能目录（默认 $PPT_MASTER_DIR 或常见目录探测）")
    ap.add_argument("--workdir", help="回归输出目录（默认系统临时目录）")
    ap.add_argument("--phase", default="all",
                    choices=["all", "templates", "exports", "transitions", "animations"])
    args = ap.parse_args(argv)
    ppt = resolve_ppt_skill(args.ppt_skill)
    if ppt is None or not all((ppt / rel).exists() for rel in PPT_MARKERS):
        print("[SKIP] 未找到可用的 ppt-master 依赖（--ppt-skill 或 PPT_MASTER_DIR 指定）",
              file=sys.stderr)
        return 2
    workdir = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(prefix="aiwf_ppt_regression_"))
    configure(ppt, workdir)
    summary = load_summary()
    summary["ppt_master"] = str(PPT)
    phases = ["templates", "exports", "transitions", "animations"]
    todo = phases if args.phase == "all" else [args.phase]
    for phase in todo:
        try:
            globals()[f"phase_{phase}"](summary)
        except Exception as exc:
            summary.setdefault("errors", []).append(f"{phase}: {type(exc).__name__}: {exc}")
            save_summary(summary)
            print(f"[ERROR] phase {phase}: {exc}", flush=True)
    save_summary(summary)
    failures = collect_failures(summary, todo)
    print(f"[ppt-regression] workdir={REG} summary={SUMMARY_PATH} failures={len(failures)}", flush=True)
    for f in failures[:30]:
        print(f"  - {f}", flush=True)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
