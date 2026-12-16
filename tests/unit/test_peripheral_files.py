"""临时文件覆盖归档、讨论写入、同步、锁校验与技能索引。"""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import support  # noqa: F401
import archive_tasks
import discussion_guard
import external_skill_lint
import gen_skill_index
import sync_copies
import verify_copies


class TempFiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, path, text):
        dest = self.root / path
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_text(text, encoding="utf-8")
        return dest


class TestArchive(TempFiles):
    def test_exact_task_reference_does_not_match_shorter_prefix(self):
        self.write("references/workflow-index.md", "见 `tasks/job-10/report.md`")
        hits = archive_tasks.referenced_dirs(self.root, ["job-1", "job-10"])
        self.assertEqual(set(hits), {"job-10"})

    def test_pins_from_cli_and_bom_file_are_merged(self):
        self.write("tasks/_pinned.txt", "\ufeff# 说明\nA\n B \n")
        pins, sources = archive_tasks.load_pins(self.root, "A, C", "")
        self.assertEqual(pins, {"A", "B", "C"})
        self.assertEqual(len(sources), 2)

    def test_snapshot_detects_same_size_edit(self):
        self.write("tasks/x/nested/data.md", "a")
        before = archive_tasks.snapshot(self.root / "tasks/x")
        self.write("tasks/x/nested/data.md", "b")
        after = archive_tasks.snapshot(self.root / "tasks/x")
        self.assertEqual(before[0][:2], ("nested/data.md", 1))
        self.assertNotEqual(before, after)

    def test_undated_and_dated_buckets(self):
        self.assertEqual(archive_tasks.month_of("样例-2026-12-16"), "2026-12")
        self.assertEqual(archive_tasks.month_of("样例"), "undated")


class TestDiscussion(TempFiles):
    def verdict(self, name):
        return discussion_guard.judge_one(self.root / name, self.root)[0]

    def test_new_markdown_and_existing_decision_allowed(self):
        self.write("决策记录.md", "draft")
        self.assertEqual(self.verdict("新增.md"), "allow")
        self.assertEqual(self.verdict("决策记录.md"), "allow")

    def test_no_overwrite_of_existing_deliverable(self):
        self.write("交付.md", "old")
        self.assertEqual(self.verdict("交付.md"), "reject")
        self.assertEqual(self.verdict("script.py"), "reject")

    def test_sibling_task_rejected(self):
        self.assertEqual(self.verdict("../other/方案说明.md"), "reject")

    def test_unknown_parent_is_not_created(self):
        self.assertEqual(self.verdict("missing/讨论.md"), "unknown")
        self.assertFalse((self.root / "missing").exists())


class TestDistribution(TempFiles):
    def setUp(self):
        super().setUp()
        self.src = self.root / "source"
        self.dst = self.root / "target"
        self.write("source/SKILL.md", "new")
        self.write("target/SKILL.md", "old")
        self.write("source/scripts/new.py", "# new")
        self.write("target/scripts/obsolete.py", "# obsolete")
        self.private = self.write("target/tasks/private.md", "keep")
        self.files = sync_copies.collect(self.src)
        self.plan = sync_copies.plan_one(self.dst, self.files)

    def test_planner_and_independent_verifier_agree(self):
        diff = verify_copies.diff_one(self.dst, verify_copies.walk(self.src))
        for field, key, expected in [("create", "only_src", "scripts/new.py"),
                                     ("update", "differ", "SKILL.md"),
                                     ("delete", "only_tgt", "scripts/obsolete.py")]:
            self.assertEqual(self.plan[field], [expected])
            self.assertEqual(diff[key], [expected])

    def test_backup_preserves_changed_and_obsolete(self):
        saved, _ = sync_copies.backup_one(self.plan, self.dst, self.root / "backup")
        self.assertEqual((saved / "SKILL.md").read_text(), "old")
        self.assertTrue((saved / "scripts/obsolete.py").is_file())
        self.assertFalse((saved / "scripts/new.py").exists())

    def test_round_trip_keeps_private_files_and_is_idempotent(self):
        self.assertEqual(sync_copies.apply_one(self.plan, self.files), (1, 1, 1, []))
        self.assertEqual(self.private.read_text(), "keep")
        self.assertEqual(verify_copies.walk(self.dst), verify_copies.walk(self.src))
        again = sync_copies.plan_one(self.dst, self.files)
        self.assertEqual(sync_copies.apply_one(again, self.files), (0, 0, 0, []))

    def test_missing_and_identical_targets_never_classified_as_copies(self):
        for dest, expected in [(self.src, "junction"), (self.root / "missing", "absent")]:
            self.assertEqual(sync_copies.classify(dest, self.src)[0], expected)
            self.assertEqual(verify_copies.classify(dest, self.src), expected)

    def test_backup_directory_is_skipped(self):
        dest = self.root / "_skill-backups" / "target"
        dest.mkdir(parents=True)
        self.assertEqual(sync_copies.classify(dest, self.src)[0], "backup")
        self.assertEqual(verify_copies.classify(dest, self.src), "snapshot")


class TestExternalSkills(TempFiles):
    def check_lock(self):
        lock = {"vendor": "sample", "files": [{"path": "sample/SKILL.md",
                "sha256": hashlib.sha256(b"original").hexdigest()}]}
        with patch.object(external_skill_lint, "add") as result:
            external_skill_lint.check_lock(self.root, lock)
        return result.call_args.args[0]

    def test_missing_target_fails_lock(self):
        self.assertEqual(self.check_lock(), "FAIL")

    def test_changed_bytes_fail_lock(self):
        self.write("sample/SKILL.md", "original")
        self.assertEqual(self.check_lock(), "OK")
        self.write("sample/SKILL.md", "modified")
        self.assertEqual(self.check_lock(), "FAIL")

    def test_index_fingerprint_tracks_restored_entry(self):
        before = gen_skill_index.fingerprint([self.root])
        self.write("sample/SKILL.md", "---\nname: sample\ndescription: demo\n---\n")
        after = gen_skill_index.fingerprint([self.root])
        self.assertEqual(after[1], before[1] + 1)
        self.assertNotEqual(before[0], after[0])

    def test_content_edit_invalidates_index_even_with_equal_file_size(self):
        self.write("sample/SKILL.md", "old")
        before = gen_skill_index.fingerprint([self.root])
        self.write("sample/SKILL.md", "new")
        self.assertNotEqual(before, gen_skill_index.fingerprint([self.root]))
