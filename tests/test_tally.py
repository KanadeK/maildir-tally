import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from maildir_tally.cli import main
from maildir_tally.core import ScanError, _hash_message, compare


class TallyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.left = self.maildir("left")
        self.right = self.maildir("right")

    def maildir(self, name):
        path = self.root / name
        for bucket in ["cur", "new", "tmp"]:
            (path / bucket).mkdir(parents=True)
        return path

    def test_renamed_files_and_delivery_state_do_not_matter(self):
        (self.left / "new" / "a").write_bytes(b"hello\r\n")
        (self.right / "cur" / "renamed").write_bytes(b"hello\r\n")
        self.assertTrue(compare(self.left, self.right)["passed"])

    def test_duplicate_multiplicity(self):
        for name in ["a", "b", "c"]:
            (self.left / "cur" / name).write_bytes(b"same")
        (self.right / "new" / "z").write_bytes(b"same")
        report = compare(self.left, self.right)
        self.assertEqual(report["missing_copies"], 2)
        self.assertEqual(report["extra_copies"], 0)
        self.assertEqual(report["samples"][0]["sha256"], hashlib.sha256(b"same").hexdigest())

    def test_same_message_id_different_body_is_not_equal(self):
        prefix = b"Message-ID: <private@example.invalid>\n\n"
        (self.left / "cur" / "a").write_bytes(prefix + b"one")
        (self.right / "cur" / "a").write_bytes(prefix + b"two")
        result = compare(self.left, self.right)
        self.assertEqual((result["missing_copies"], result["extra_copies"]), (1, 1))
        self.assertNotIn("private@example", json.dumps(result))

    def test_line_endings_are_significant(self):
        (self.left / "cur" / "a").write_bytes(b"hello\n")
        (self.right / "cur" / "a").write_bytes(b"hello\r\n")
        self.assertFalse(compare(self.left, self.right)["passed"])

    def test_folder_move_and_explicit_tree_scope(self):
        folder = self.maildir("left/.Private Folder")
        (folder / "cur" / "a").write_bytes(b"moved")
        (self.right / "new" / "b").write_bytes(b"moved")
        result = compare(self.left, self.right)
        self.assertFalse(result["passed"])
        self.assertNotIn("Private Folder", json.dumps(result))
        self.assertTrue(compare(self.left, self.right, scope="tree")["passed"])
        paths = compare(self.left, self.right, show_paths=True)
        self.assertIn("Private Folder", json.dumps(paths))

    def test_counter_oracle_for_multiple_distinct_contents(self):
        left = [b"a", b"a", b"b", b"c", b"c", b"c", b""]
        right = [b"a", b"b", b"b", b"d", b""]
        for side, values in [(self.left, left), (self.right, right)]:
            for index, value in enumerate(values):
                (side / "new" / str(index)).write_bytes(value)
        result = compare(self.left, self.right)
        self.assertEqual(result["missing_copies"], sum((Counter(left) - Counter(right)).values()))
        self.assertEqual(result["extra_copies"], sum((Counter(right) - Counter(left)).values()))
        self.assertEqual(result["left"]["bytes"], sum(map(len, left)))

    def test_samples_are_capped_but_totals_are_complete(self):
        for index in range(20):
            (self.left / "cur" / str(index)).write_bytes(str(index).encode())
        result = compare(self.left, self.right, max_samples=2)
        self.assertEqual(result["differing_groups"], 20)
        self.assertEqual(result["missing_copies"], 20)
        self.assertEqual(len(result["samples"]), 2)
        self.assertTrue(result["samples_truncated"])

    def test_tmp_and_metadata_are_explicitly_excluded(self):
        (self.left / "tmp" / "pending").write_bytes(b"not committed mail")
        (self.left / "dovecot-uidlist").write_bytes(b"metadata")
        result = compare(self.left, self.right)
        self.assertTrue(result["passed"])
        self.assertEqual(result["left"]["tmp_entries"], 1)
        self.assertEqual(result["left"]["metadata_files"], 1)
        self.assertTrue(result["empty_left"])

    def test_invalid_maildir_and_nested_partial_maildir(self):
        with self.assertRaises(ScanError):
            compare(self.root, self.right)
        (self.left / ".Broken" / "cur").mkdir(parents=True)
        with self.assertRaises(ScanError):
            compare(self.left, self.right)

    def test_directory_in_message_bucket_fails(self):
        (self.left / "cur" / "unexpected").mkdir()
        with self.assertRaises(ScanError):
            compare(self.left, self.right)

    def test_links_are_rejected_when_platform_can_create_them(self):
        target = self.root / "target"
        target.write_bytes(b"private")
        link = self.left / "new" / "link"
        try:
            link.symlink_to(target)
        except OSError:
            self.skipTest("platform did not permit symlink creation")
        with self.assertRaises(ScanError):
            compare(self.left, self.right)

    def test_hardlinks_count_as_distinct_message_copies(self):
        original = self.left / "new" / "a"
        original.write_bytes(b"same inode")
        os.link(original, self.left / "new" / "b")
        result = compare(self.left, self.right)
        self.assertEqual(result["missing_copies"], 2)

    def test_resource_limits_fail_instead_of_partial_equality(self):
        (self.left / "new" / "a").write_bytes(b"12345")
        (self.left / "new" / "b").write_bytes(b"12345")
        for options in [
            {"max_message_bytes": 4},
            {"max_total_bytes": 9},
            {"max_messages": 1},
            {"max_entries": 1},
            {"max_samples": -1},
            {"scope": "unknown"},
        ]:
            with self.subTest(options=options), self.assertRaises(ScanError):
                compare(self.left, self.right, **options)

    def test_observed_file_mutation_fails(self):
        path = self.left / "cur" / "a"
        path.write_bytes(b"before")
        actual = hashlib.sha256

        class MutatingHash:
            def __init__(self):
                self.digest = actual()

            def update(self, data):
                self.digest.update(data)
                path.write_bytes(b"after with a different length")

            def hexdigest(self):
                return self.digest.hexdigest()

        with patch("maildir_tally.core.hashlib.sha256", MutatingHash), self.assertRaises(ScanError):
            _hash_message(path, 100, 100)

    def test_cli_errors_and_privacy(self):
        (self.left / "cur" / "private-message-filename").write_bytes(b"Subject: private\n\nbody")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = main([str(self.left), str(self.right), "--json"])
        self.assertEqual(code, 1)
        self.assertNotIn("private", output.getvalue())
        self.assertNotIn(str(self.root), output.getvalue())
        self.assertTrue(json.loads(output.getvalue())["complete"])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = main([str(self.root / "missing"), str(self.right), "--json"])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(output.getvalue())["complete"])

    def test_cross_api_ctime_meaning_can_differ(self):
        path = self.left / "cur" / "a"
        path.write_bytes(b"stable")
        actual_fstat = os.fstat

        def changed_semantics(descriptor):
            info = actual_fstat(descriptor)
            return SimpleNamespace(
                st_dev=info.st_dev,
                st_ino=info.st_ino,
                st_size=info.st_size,
                st_mtime_ns=info.st_mtime_ns,
                st_ctime_ns=info.st_ctime_ns + 1000000,
            )

        with patch("maildir_tally.core.os.fstat", changed_semantics):
            digest, size = _hash_message(path, 100, 100)
        self.assertEqual((digest, size), (hashlib.sha256(b"stable").hexdigest(), 6))

    def test_message_bytes_and_mtime_unchanged(self):
        a = self.left / "cur" / "a"
        b = self.right / "new" / "b"
        a.write_bytes(b"left-original")
        b.write_bytes(b"right-original")
        originals = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in [a, b]}
        compare(self.left, self.right)
        for path, before in originals.items():
            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)
