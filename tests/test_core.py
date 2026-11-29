"""Tests for the ClipStack core. Run with: python -m pytest -q"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from clipstack import core
from clipstack.core import ClipboardWatcher, Store


class StoreCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "clipstack.db"
        self.store = Store(self.db)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class StoreTests(StoreCase):
    def test_add_and_list(self) -> None:
        entry = self.store.add("hello world")
        self.assertIsNotNone(entry)
        entries = self.store.list()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].text, "hello world")

    def test_empty_text_is_not_stored(self) -> None:
        self.assertIsNone(self.store.add(""))
        self.assertIsNone(self.store.add("   "))
        self.assertEqual(len(self.store.list()), 0)

    def test_duplicate_text_is_moved_to_the_top(self) -> None:
        first = self.store.add("one")
        self.store.add("two")
        again = self.store.add("one")
        entries = self.store.list()
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].id, first.id)
        self.assertEqual(again.count, 2)

    def test_search_filters_the_list(self) -> None:
        self.store.add("apple pie")
        self.store.add("banana split")
        results = self.store.list(query="banana")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, "banana split")

    def test_pin_and_unpin(self) -> None:
        entry = self.store.add("keep me")
        self.assertTrue(self.store.set_pinned(entry.id, True))
        self.assertTrue(self.store.get(entry.id).pinned)
        self.store.set_pinned(entry.id, False)
        self.assertFalse(self.store.get(entry.id).pinned)

    def test_pinned_items_come_first(self) -> None:
        plain = self.store.add("plain")
        pinned = self.store.add("pinned")
        self.store.set_pinned(pinned.id, True)
        entries = self.store.list()
        self.assertEqual(entries[0].id, pinned.id)
        self.assertEqual(entries[1].id, plain.id)

    def test_only_pinned_filter(self) -> None:
        self.store.add("plain")
        pinned = self.store.add("pinned")
        self.store.set_pinned(pinned.id, True)
        entries = self.store.list(only_pinned=True)
        self.assertEqual(len(entries), 1)

    def test_delete(self) -> None:
        entry = self.store.add("temporary")
        self.assertTrue(self.store.delete(entry.id))
        self.assertFalse(self.store.delete(entry.id))
        self.assertIsNone(self.store.get(entry.id))

    def test_clear_keeps_pinned_by_default(self) -> None:
        self.store.add("plain")
        pinned = self.store.add("pinned")
        self.store.set_pinned(pinned.id, True)
        removed = self.store.clear()
        self.assertEqual(removed, 1)
        self.assertEqual(len(self.store.list()), 1)

    def test_clear_all(self) -> None:
        self.store.add("plain")
        pinned = self.store.add("pinned")
        self.store.set_pinned(pinned.id, True)
        removed = self.store.clear(keep_pinned=False)
        self.assertEqual(removed, 2)
        self.assertEqual(len(self.store.list()), 0)

    def test_history_is_pruned_to_max_items(self) -> None:
        store = Store(self.db, max_items=5)
        for index in range(12):
            store.add(f"item {index}")
        entries = store.list(limit=100)
        self.assertEqual(len(entries), 5)
        # the newest ones survive
        self.assertEqual(entries[0].text, "item 11")

    def test_pinned_entries_are_never_pruned(self) -> None:
        store = Store(self.db, max_items=3)
        first = store.add("keep forever")
        store.set_pinned(first.id, True)
        for index in range(10):
            store.add(f"item {index}")
        texts = [entry.text for entry in store.list(limit=100)]
        self.assertIn("keep forever", texts)

    def test_stats(self) -> None:
        self.store.add("one")
        self.store.add("two")
        stats = self.store.stats()
        self.assertEqual(stats["entries"], 2)
        self.assertEqual(stats["pinned"], 0)
        self.assertGreater(stats["characters"], 0)

    def test_database_is_created_on_disk(self) -> None:
        self.store.add("hello")
        self.assertTrue(self.db.exists())

    def test_data_survives_a_restart(self) -> None:
        self.store.add("persisted")
        reopened = Store(self.db)
        self.assertEqual(len(reopened.list()), 1)


class PreviewTests(StoreCase):
    def test_preview_is_one_line(self) -> None:
        entry = self.store.add("first line\nsecond line")
        self.assertNotIn("\n", entry.preview)
        self.assertIn("second line", entry.preview)

    def test_preview_is_truncated(self) -> None:
        entry = self.store.add("x" * 500)
        self.assertLessEqual(len(entry.preview), 121)

    def test_format_entry_contains_the_id(self) -> None:
        entry = self.store.add("hello")
        line = core.format_entry(entry, 1)
        self.assertIn(str(entry.id), line)
        self.assertIn("hello", line)


class PrivacyTests(unittest.TestCase):
    def test_long_mixed_token_looks_sensitive(self) -> None:
        self.assertTrue(core.looks_sensitive("Passw0rdSecret123"))

    def test_normal_text_is_not_sensitive(self) -> None:
        self.assertFalse(core.looks_sensitive("hello world"))
        self.assertFalse(core.looks_sensitive("https://example.com/page"))

    def test_should_keep_skips_secrets_and_blanks(self) -> None:
        self.assertFalse(core.should_keep("Passw0rdSecret123"))
        self.assertTrue(core.should_keep("Passw0rdSecret123", skip_secrets=False))
        self.assertFalse(core.should_keep(""))
        self.assertFalse(core.should_keep("   "))


class WatcherTests(StoreCase):
    def test_watcher_stores_new_text(self) -> None:
        values = iter(["first", "first", "second"])
        watcher = ClipboardWatcher(self.store, reader=lambda: next(values, "second"))
        watcher.poll_once()
        watcher.poll_once()   # same text -> ignored
        watcher.poll_once()
        texts = [entry.text for entry in self.store.list()]
        self.assertEqual(texts, ["second", "first"])

    def test_watcher_ignores_empty_text(self) -> None:
        watcher = ClipboardWatcher(self.store, reader=lambda: "")
        self.assertIsNone(watcher.poll_once())
        self.assertEqual(len(self.store.list()), 0)

    def test_watcher_skips_secrets(self) -> None:
        watcher = ClipboardWatcher(self.store, reader=lambda: "Passw0rdSecret123")
        self.assertIsNone(watcher.poll_once())
        self.assertEqual(len(self.store.list()), 0)

    def test_watcher_calls_the_callback(self) -> None:
        seen = []
        watcher = ClipboardWatcher(self.store, reader=lambda: "hello", on_new=seen.append)
        watcher.poll_once()
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].text, "hello")

    def test_watcher_can_be_stopped(self) -> None:
        watcher = ClipboardWatcher(self.store, reader=lambda: "hello", interval=0.01)
        watcher.stop()
        watcher.run(max_iterations=5)
        self.assertEqual(watcher.captured, 0)


class ClipboardTests(unittest.TestCase):
    """The real clipboard - skipped when the machine has no clipboard."""

    def setUp(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows only")

    def test_write_and_read_roundtrip(self) -> None:
        if not core.write_clipboard_text("clipstack roundtrip"):
            self.skipTest("no clipboard available in this session")
        self.assertEqual(core.read_clipboard_text(), "clipstack roundtrip")

    def test_sequence_number_is_available(self) -> None:
        self.assertGreaterEqual(core.clipboard_sequence_number(), 0)


class HelperTests(unittest.TestCase):
    def test_human_size(self) -> None:
        self.assertEqual(core.human_size(0), "0 B")
        self.assertEqual(core.human_size(1024), "1.0 KB")

    def test_version(self) -> None:
        self.assertEqual(core.VERSION, "1.0.0")
        self.assertIn("clipstack", core.PROJECT_URL)

    def test_db_path_is_in_the_data_dir(self) -> None:
        self.assertTrue(str(core.db_path()).endswith("clipstack.db"))


if __name__ == "__main__":
    unittest.main()
