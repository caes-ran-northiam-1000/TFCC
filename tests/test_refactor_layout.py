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
            "home", "library", "viewer", "ai",
            "ai-settings", "channels", "transcript",
            "citations", "corpus", "automation", "fonts", "settings",
        }
        self.assertEqual(set(WORKSPACE_PACKAGES), expected)
        for name in expected:
            package = ROOT / "workspaces" / name
            self.assertTrue(package.is_dir(), package)
            self.assertTrue((package / "__init__.py").is_file())
        editor_folder = ROOT / "workspaces" / "editor"
        self.assertTrue(editor_folder.is_dir())
        self.assertEqual(list(editor_folder.iterdir()), [])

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

    def test_unified_canvas_import_is_available(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from RamaVRIECanvas import RamaVRIECanvas as Canvas
        from RamaVRIECanvas import RichPage, RichWorkspace as UnifiedWorkspace
        from RamaVRIECanvas.rich_workspace import RichPage as LegacyRichPage
        from RamaVRIECanvas.rich_workspace import RichWorkspace as LegacyWorkspace

        self.assertTrue(all((Canvas, UnifiedWorkspace)))
        self.assertIs(LegacyRichPage, RichPage)
        self.assertIs(LegacyWorkspace, UnifiedWorkspace)
        self.assertTrue(issubclass(RichPage, object))
        self.assertTrue((ROOT / "transcript_cleaner.py").is_file())

    def test_rich_workspace_implementation_is_split_by_responsibility(self):
        package = ROOT / "RamaVRIECanvas"
        for module in ("bridge", "context_menu", "demo", "html", "page", "shell", "stream", "workspace"):
            with self.subTest(module=module):
                self.assertTrue((package / f"{module}.py").is_file())


if __name__ == "__main__":
    unittest.main()
