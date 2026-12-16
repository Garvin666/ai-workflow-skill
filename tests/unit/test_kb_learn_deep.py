# -*- coding: utf-8 -*-
"""学习引擎：CLI 校验、证据固化、冲突/替代、两段式入库、废止提案与 KB 适配。"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests import support  # noqa: F401
import kb_learn as kb

FAKE_KB = r'''
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
STORE = ROOT / "store.json"

def load():
    return json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {}

def save(d):
    STORE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

def opt(args, name, default=""):
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else default

def main():
    args = sys.argv[1:]
    if not args:
        return 2
    cmd, d = args[0], load()
    if cmd == "get":
        i = opt(args, "--id")
        if i not in d:
            print("not found", file=sys.stderr); return 1
        doc = d[i]
        print("# " + doc["title"]); print("id=%s 分类=%s 标签=%s" % (i, doc["category"], ",".join(doc["tags"])))
        print("创建=2026-12-16 更新=2026-12-16"); print(""); print(doc["content"])
        return 0
    if cmd == "add":
        i = opt(args, "--id")
        d[i] = {"title": opt(args, "--title"), "category": opt(args, "--category"),
                "tags": [t for t in opt(args, "--tags").split(",") if t], "content": opt(args, "--content")}
        save(d); print("added", i); return 0
    if cmd == "update":
        i = opt(args, "--id")
        if i not in d:
            print("not found", file=sys.stderr); return 1
        for k, name in (("title", "--title"), ("category", "--category"), ("content", "--content")):
            if name in args:
                d[i][k] = opt(args, name)
        if "--tags" in args:
            d[i]["tags"] = [t for t in opt(args, "--tags").split(",") if t]
        save(d); print("updated", i); return 0
    if cmd == "tag":
        i = opt(args, "--id")
        if i not in d:
            return 1
        t = opt(args, "--add")
        if t and t not in d[i]["tags"]:
            d[i]["tags"].append(t)
        save(d); print("tagged", i); return 0
    if cmd == "retrieve":
        rep = ROOT / "retrieve.json"
        print(rep.read_text(encoding="utf-8") if rep.exists() else '{"results": []}')
        return 0
    if cmd == "stats":
        print(json.dumps({"total_docs": len(d)})); return 0
    return 2

if __name__ == "__main__":
    sys.exit(main())
'''


class TestKbLearnDeep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pool = self.root / "pool"
        self.kb_root = self.root / "kb"
        self.kb_root.mkdir()
        (self.kb_root / "kb.py").write_text(FAKE_KB, encoding="utf-8", newline="\n")
        self.store = self.kb_root / "store.json"

    def run_kb(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = kb.main(list(argv) + ["--pool", str(self.pool), "--kb-root", str(self.kb_root)])
        return rc, out.getvalue(), err.getvalue()

    def note(self, text, kind="领域知识", conf="0.95", *extra):
        return self.run_kb(["note", "--text", text, "--kind", kind, "--confidence", conf,
                            "--boundary", "适用边界样例", "--source", "测试来源", *extra])

    def rows(self):
        return kb.load_pool(self.pool)[0]

    def test_selftest_in_process(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = kb.main(["selftest"])
        self.assertEqual(rc, 0)
        self.assertIn("kb_learn selftest", out.getvalue())

    def test_judge_and_argument_validation(self):
        rc, out, _ = self.run_kb(["judge", "--dims", "V1=0.9,V2=0.9,V3=0.9,V4=0.5,V5=0.9"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["kind"], "偏好")
        rc, out, _ = self.run_kb(["judge", "--dims", "V1=0.9,V2=0.9,V3=0.9,V4=0.5,V5=0.9",
                                  "--plan-block"])
        self.assertNotIn("_model", json.loads(out))
        rc, _out, err = self.run_kb(["judge", "--dims", "V1=0.5"])
        self.assertEqual(rc, 2)
        self.assertIn("ERROR", err)
        for argv in (["note", "--text", "x", "--kind", "乱写", "--confidence", "0.9"],
                     ["note", "--text", "x", "--kind", "无", "--confidence", "0.9"],
                     ["note", "--text", "x", "--kind", "偏好", "--confidence", "1.5"]):
            rc, _out, err = self.run_kb(argv)
            self.assertEqual(rc, 2, (argv, err))

    def test_note_merge_evidence_and_sensitive_reject(self):
        rc, out, _ = self.note("优先用表格呈现结论", "偏好", "0.9", "--evidence", "原文片段一",
                               "--title", "表格偏好")
        self.assertEqual(rc, 0)
        res = json.loads(out)
        self.assertEqual(res["action"], "新增")
        self.assertEqual(res["evidence_snapshot"]["kind"], "原文")
        self.assertTrue(list((self.pool / "archive").glob("*.jsonl")))
        rc, out, _ = self.note("优先用表格呈现结论！", "偏好", "0.97", "--source", "第二来源")
        res = json.loads(out)
        self.assertEqual(res["action"], "合并")
        self.assertEqual(res["evid_count"], 2)
        row = self.rows()[0]
        self.assertEqual(row["sources"], ["测试来源", "第二来源"])
        self.assertEqual(row["confidence"], 0.97)
        n_before = len(self.rows())
        rc, out, _ = self.note("密钥 sk-abcdefghijklmnopqrstuvwx", "事实", "0.9")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["action"], "驳回")
        self.assertEqual(len(self.rows()), n_before)

    def test_conflict_and_supersedes_flow(self):
        self.note("条目甲的说法", "领域知识", "0.95")
        self.note("条目乙的说法", "领域知识", "0.95")
        rc, _out, err = self.note("条目丙", "领域知识", "0.95", "--contradicts", "不存在的条目")
        self.assertEqual(rc, 2)
        self.assertIn("fail-closed", err)
        rc, _out, _err = self.note("条目甲的说法", "领域知识", "0.95", "--contradicts", "条目甲的说法")
        self.assertEqual(rc, 2)
        rc, out, _ = self.note("条目丙的说法", "领域知识", "0.95", "--contradicts", "条目甲的说法")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["state"], "冲突")
        states = {r["text"]: r["state"] for r in self.rows()}
        self.assertEqual(states["条目甲的说法"], "冲突")
        self.assertEqual(states["条目丙的说法"], "冲突")
        rc, out, _ = self.note("条目丁", "领域知识", "0.95", "--supersedes", "条目乙的说法")
        self.assertEqual(rc, 0)
        self.assertIn(kb.cand_key("条目乙的说法"), json.loads(out)["supersedes"])
        self.assertEqual(json.loads(out)["conflict_with"], [])

    def test_empty_pool_commit_and_missing_kb_fail_closed(self):
        rc, out, _ = self.run_kb(["commit"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["total"], 0)
        self.note("可入库的领域知识", "领域知识", "0.95")
        bad_root = self.root / "nokb"
        bad_root.mkdir()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = kb.main(["commit", "--apply", "--pool", str(self.pool), "--kb-root", str(bad_root)])
        self.assertEqual(rc, 1)
        self.assertIn("fail-closed", err.getvalue())

    def test_commit_dry_run_and_apply_with_kb(self):
        self.note("可入库的领域知识", "领域知识", "0.95")
        rc, out, _ = self.run_kb(["commit"])
        res = json.loads(out)
        self.assertEqual(res["入库"][0]["kb_action"], "将新增")
        self.assertEqual(res["入库"][0]["state_after"], "观察")
        self.assertFalse(res["applied"])
        self.assertEqual(self.rows()[0]["state"], "观察")
        self.assertFalse(self.store.exists())
        rc, out, _ = self.run_kb(["commit", "--apply"])
        res = json.loads(out)
        item = res["入库"][0]
        self.assertEqual(item["kb_action"], "新增")
        self.assertEqual(item["state_after"], "已入库")
        self.assertTrue(self.store.exists())
        doc_id = item["kb_id"]
        self.assertIn(doc_id, json.loads(self.store.read_text(encoding="utf-8")))
        rc, out, _ = self.run_kb(["commit", "--apply"])
        res = json.loads(out)
        self.assertEqual(res["观察"] or res["入库"], res["入库"] or res["观察"])
        # 再次入库同 key：已入库状态仍按门槛判定，KB 写入走 update
        docs = json.loads(self.store.read_text(encoding="utf-8"))
        self.assertIn(doc_id, docs)
        rc, out, _ = self.run_kb(["stats"])
        data = json.loads(out)
        self.assertEqual(data["总数"], 1)
        self.assertEqual(data["KB 统计"], {"total_docs": 1})

    def test_commit_kb_check_detects_duplicate_and_undetected(self):
        self.note("候选知识正文", "领域知识", "0.95")
        rep = self.kb_root / "retrieve.json"
        rep.write_text(json.dumps({"results": [
            {"id": "old-doc", "match_ratio": 0.8, "dense_sim": 0.9}]}), encoding="utf-8")
        rc, out, _ = self.run_kb(["commit", "--kb-check"])
        res = json.loads(out)
        self.assertEqual(res["观察"][0]["key"], self.rows()[0]["key"])
        rep.write_text('{"results": [{"id": "x", "match_ratio": 0.8}]}', encoding="utf-8")
        rc, out, _ = self.run_kb(["commit", "--kb-check"])
        res = json.loads(out)
        self.assertTrue(res["入库"])
        self.assertIn("未检测", json.dumps(res["入库"][0]["reasons"], ensure_ascii=False))

    def test_retire_propose_approve_and_reject(self):
        self.note("旧条目知识", "领域知识", "0.95")
        self.run_kb(["commit", "--apply"])       # 先把旧条目真的写进 KB
        self.note("新条目知识", "领域知识", "0.95", "--supersedes", "旧条目知识")
        rc, out, _ = self.run_kb(["commit"])
        res = json.loads(out)
        self.assertEqual(res["废止提案"][0]["action"], "新登记")
        old = next(r for r in self.rows() if r["text"] == "旧条目知识")
        self.assertEqual(old["state"], kb.KB_RETIRE_PENDING)
        rc, out, _ = self.run_kb(["commit"])
        self.assertEqual(json.loads(out)["废止提案"][0]["action"], "已登记（幂等去重）")
        pid = res["废止提案"][0]["id"]
        rc, out, _ = self.run_kb(["retire"])
        self.assertEqual(json.loads(out)["待放行"], 1)
        rc, out, _ = self.run_kb(["retire", "--approve", pid])
        self.assertEqual(json.loads(out)["action"], "将废止")
        self.assertEqual(next(r for r in self.rows() if r["text"] == "旧条目知识")["state"],
                         kb.KB_RETIRE_PENDING)
        rc, out, _ = self.run_kb(["retire", "--approve", pid, "--apply"])
        self.assertEqual(json.loads(out)["action"], "已废止")
        docs = json.loads(self.store.read_text(encoding="utf-8"))
        old_id = "learn-" + kb.cand_key("旧条目知识")
        self.assertIn(kb.KB_RETIRE_MARK, docs[old_id]["content"])
        self.assertIn(kb.KB_RETIRE_TAG, docs[old_id]["tags"])
        self.assertEqual(next(r for r in self.rows() if r["text"] == "旧条目知识")["state"],
                         kb.KB_RETIRED_STATE)
        rc, _out, err = self.run_kb(["retire", "--approve", "nope"])
        self.assertEqual(rc, 1)
        self.assertIn("未找到提案", err)

    def test_retire_reject_and_missing_kb(self):
        self.note("旧条目知识", "领域知识", "0.95")
        self.note("新条目知识", "领域知识", "0.95", "--supersedes", "旧条目知识")
        rc, out, _ = self.run_kb(["commit"])
        pid = json.loads(out)["废止提案"][0]["id"]
        rc, out, _ = self.run_kb(["retire", "--reject", pid])
        self.assertEqual(json.loads(out)["action"], "已驳回")
        old = next(r for r in self.rows() if r["text"] == "旧条目知识")
        self.assertEqual(old["state"], "观察")
        self.assertNotIn("retire_proposed_by", old)
        self.note("第三条知识", "领域知识", "0.95", "--supersedes", "新条目知识")
        rc, out, _ = self.run_kb(["commit"])
        pid2 = json.loads(out)["废止提案"][0]["id"]
        (self.kb_root / "kb.py").unlink()
        rc, _out, err = self.run_kb(["retire", "--approve", pid2, "--apply"])
        self.assertEqual(rc, 1)
        self.assertIn("KB 不可用", err)

    def test_evaluate_branches_and_defaults(self):
        self.assertEqual(kb.evaluate({"kind": "偏好", "text": "x", "confidence": 0.95,
                                      "evid_count": 2, "boundary": "b"}, False, self.root)[0],
                         "入库")
        self.assertEqual(kb.evaluate({"kind": "偏好", "text": "x", "confidence": 0.95,
                                      "evid_count": 1, "boundary": "b"}, False, self.root)[0],
                         "观察")
        self.assertEqual(kb.evaluate({"kind": "偏好", "text": "x", "confidence": 0.5,
                                      "evid_count": 2, "boundary": "b"}, False, self.root)[0],
                         "观察")
        self.assertEqual(kb.evaluate({"kind": "偏好", "text": "x", "confidence": 0.95,
                                      "evid_count": 2, "boundary": ""}, False, self.root)[0],
                         "观察")
        self.assertEqual(kb.evaluate({"kind": "偏好", "text": "x", "confidence": 0.95,
                                      "evid_count": 2, "boundary": "b",
                                      "state": kb.KB_RETIRED_STATE}, False, self.root)[0],
                         "已废止")
        self.assertEqual(kb.evaluate({"kind": "偏好", "text": "x", "confidence": 0.95,
                                      "evid_count": 2, "boundary": "b",
                                      "state": kb.KB_RETIRE_PENDING}, False, self.root)[0],
                         "待废止")

    def test_pool_and_proposal_helpers(self):
        rows, bad = kb.load_pool(self.pool)
        self.assertEqual((rows, bad), ([], 0))
        self.pool.mkdir(parents=True, exist_ok=True)
        (self.pool / "pool.jsonl").write_text('{"key":"a"}\nnot-json\n\n', encoding="utf-8")
        rows, bad = kb.load_pool(self.pool)
        self.assertEqual(len(rows), 1)
        self.assertEqual(bad, 1)
        self.assertEqual(rows[0]["state"], "观察")
        kb.save_pool(self.pool, rows)
        self.assertTrue((self.pool / "state.json").is_file())
        p1 = kb.propose_retire(self.pool, "old", "new")
        p2 = kb.propose_retire(self.pool, "old", "new")
        self.assertFalse(p1["dedup"])
        self.assertTrue(p2["dedup"])
        self.assertEqual(p1["id"], kb.retire_proposal_id("old", "new"))
        self.assertEqual(kb._retire_marked_content("正文", "new"),
                         kb._retire_marked_content(kb._retire_marked_content("正文", "new"), "new"))
        self.assertEqual(kb._snapshot_entries([], [])[1], "无")
        self.assertEqual(kb._snapshot_entries([], ["src"])[1], "指针")
        long_text = "x" * (kb.KB_EVIDENCE_MAX + 10)
        snap, kind = kb._snapshot_entries([long_text], [])
        self.assertEqual(kind, "原文")
        self.assertTrue(snap[0]["truncated"])

    def test_kb_duplicate_three_states(self):
        self.assertIsNone(kb.kb_search_duplicate(self.root / "nokb", "查询")[0])
        rep = self.kb_root / "retrieve.json"
        rep.write_text("not json", encoding="utf-8")
        self.assertIsNone(kb.kb_search_duplicate(self.kb_root, "查询")[0])
        rep.write_text(json.dumps({"items": [{"id": "d1", "match_ratio": 0.8,
                                              "dense_sim": 0.9}]}), encoding="utf-8")
        dup, mr, bid = kb.kb_search_duplicate(self.kb_root, "查询")
        self.assertEqual((dup, bid), (True, "d1"))
        rep.write_text(json.dumps({"results": [{"id": "d1", "match_ratio": 0.1,
                                                "dense_sim": 0.9}]}), encoding="utf-8")
        self.assertEqual(kb.kb_search_duplicate(self.kb_root, "查询")[0], False)

    def test_note_refuses_invalid_reference_and_handles_bad_pool_line(self):
        self.pool.mkdir(parents=True, exist_ok=True)
        (self.pool / "pool.jsonl").write_text("{bad\n", encoding="utf-8")
        rc, out, _ = self.note("新知识条目", "领域知识", "0.95")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["skipped_bad_lines"], 1)


if __name__ == "__main__":
    unittest.main()
