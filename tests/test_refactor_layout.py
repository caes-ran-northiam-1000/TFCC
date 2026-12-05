import os
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class RefactorLayoutSmokeTests(unittest.TestCase):
    def test_every_studio_workspace_has_a_dedicated_package(self):
        from workspaces import WORKSPACE_PACKAGES

        expected = {
            "home", "library", "document", "batch", "viewer", "editor", "ai",
            "ai-settings", "channels", "sources", "research", "transcript",
            "citations", "corpus", "automation", "fonts", "settings",
        }
        self.assertEqual(set(WORKSPACE_PACKAGES), expected)
        for name in expected:
            package = ROOT / "workspaces" / name
            self.assertTrue(package.is_dir(), package)
            self.assertTrue((package / "__init__.py").is_file())

    def test_shared_components_are_importable_without_qt_page_modules(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from components.shared import (
            CodeBlock,
            RoundedItemDelegate,
            RoundedListView,
            TriadCodeBlock,
        )

        self.assertTrue(all((CodeBlock, RoundedItemDelegate,
                             RoundedListView, TriadCodeBlock)))

    def test_legacy_import_paths_remain_available(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from RamaVRIECanvas import RamaVRIECanvas as Canvas
        from manas_editor import NotesWorkspace
        from rama_vrie import RamaVRIECanvas as LegacyCanvas
        from rich_workspace import RichWorkspace
        from RamaVRIECanvas import RichPage, RichWorkspace as UnifiedWorkspace

        self.assertIs(LegacyCanvas, Canvas)
        self.assertTrue(all((NotesWorkspace, RichWorkspace)))
        self.assertIs(RichWorkspace, UnifiedWorkspace)
        self.assertTrue(issubclass(RichPage, object))
        self.assertTrue((ROOT / "transcript_cleaner.py").is_file())


if __name__ == "__main__":
    unittest.main()
