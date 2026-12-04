"""Tests for the workspace backends: projects, automation (watches/templates), library KV."""

import pathlib
import tempfile
import unittest

import _path  # noqa: F401
from tfcc import automation, projects
from tfcc.library import Library
from tfcc.model import Block, Document, content_hash


def tmp():
    return pathlib.Path(tempfile.mkdtemp())


def doc(text, title="T", **kw):
    base = dict(title=title, source_type="web", retrieved="2026-12-03",
                blocks=[Block("paragraph", text)])
    base.update(kw)
    base.setdefault("raw_hash", content_hash(text))
    return Document(**base)


LONG = ("Stamford Bridge history. Harald Hardrada invaded England in 1066. "
        "King Harold fought him at Stamford Bridge. William the Conqueror followed. "
        "The Norman Conquest changed England.")


class Projects(unittest.TestCase):
    def test_project_lifecycle(self):
        lib = Library(":memory:")
        lib.create_collection(projects.PROJECT_PREFIX + "Normans")
        d = doc(LONG, title="Battle")
        did, _ = lib.add(d)
        lib.add_to_collection(projects.PROJECT_PREFIX + "Normans", did)

        docs = projects.project_docs(lib, projects.PROJECT_PREFIX + "Normans")
        self.assertEqual(len(docs), 1)
        summary = projects.project_summary(lib, projects.PROJECT_PREFIX + "Normans")
        self.assertEqual(summary["documents"], 1)
        matrix = projects.coverage_matrix(docs)
        self.assertTrue(matrix["terms"])
        lib.close()

    def test_gaps_and_order(self):
        lib = Library(":memory:")
        a = doc(LONG, title="A")
        b = doc("Photosynthesis powers nearly all life on Earth today.", title="B")
        da, _ = lib.add(a)
        db, _ = lib.add(b)
        col = projects.PROJECT_PREFIX + "P"
        lib.add_to_collection(col, da)
        lib.add_to_collection(col, db)
        docs = projects.project_docs(lib, col)
        self.assertTrue(projects.gaps(docs))
        order = projects.reading_order(docs)
        self.assertEqual(len(order), 2)
        lib.close()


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

    def test_templates(self):
        lib = Library(":memory:")
        automation.save_template(lib, "nightly", {"preset": "lecture", "workers": 2})
        t = automation.get_template(lib, "nightly")
        self.assertEqual(t["preset"], "lecture")
        self.assertEqual(automation.list_templates(lib)[0]["name"], "nightly")
        automation.delete_template(lib, "nightly")
        self.assertIsNone(automation.get_template(lib, "nightly"))
        lib.close()

    def test_hooks_listing(self):
        hooks = automation.list_hooks(tmp() / "missing.toml")
        self.assertEqual(hooks, [])


if __name__ == "__main__":
    unittest.main()
