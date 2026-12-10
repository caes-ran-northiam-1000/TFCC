"""Tests for automation watches and library KV storage."""

import pathlib
import tempfile
import unittest

import _path  # noqa: F401
from tfcc import automation
from tfcc.library import Library


def tmp():
    return pathlib.Path(tempfile.mkdtemp())


class Automation(unittest.TestCase):
    def test_kv_roundtrip(self):
        lib = Library(":memory:")
        lib.kv_set("k", "v")
        self.assertEqual(lib.kv_get("k"), "v")
        lib.kv_set("k2", "v2")
        self.assertEqual(set(lib.kv_all("k")), {"k", "k2"})
        lib.kv_delete("k")
        self.assertIsNone(lib.kv_get("k"))
        lib.close()

    def test_watch_register_run(self):
        lib = Library(":memory:")
        folder = tmp()
        (folder / "n.txt").write_text("watched automation text", encoding="utf-8")
        automation.add_watch(lib, str(folder), preset="default", tag="auto")
        watches = automation.list_watches(lib)
        self.assertEqual(len(watches), 1)
        self.assertEqual(watches[0]["folder"], str(folder))
        report = automation.run_watch(lib, str(folder))
        self.assertEqual(report["added"], 1)
        automation.remove_watch(lib, str(folder))
        self.assertEqual(automation.list_watches(lib), [])
        lib.close()

    def test_hooks_listing(self):
        hooks = automation.list_hooks(tmp() / "missing.toml")
        self.assertEqual(hooks, [])


if __name__ == "__main__":
    unittest.main()
