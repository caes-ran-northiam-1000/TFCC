"""Static checks for the Qt app, which cannot be imported without PySide6.

These catch undefined names (for example a Qt class used without its import),
unused imports, and names imported from tfcc_core that do not exist there.
They are coarse: they do not check attribute names or Qt method signatures.
"""
import ast
import builtins
import pathlib
import unittest

try:
    from tests import _path
except ImportError:
    import _path  # noqa: F401
import tfcc_core

APP = pathlib.Path(_path.ROOT, "_archive", "legacy", "transcript_cleaner.py")
CORE = pathlib.Path(_path.ROOT, "tfcc_core.py")


def analyse(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported = {}  # local name -> (module, original)
    defined = set()
    loads, stored = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imported[(a.asname or a.name).split(".")[0]] = (a.name, a.name)
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                imported[a.asname or a.name] = (node.module, a.name)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            defined.add(node.name)
            if not isinstance(node, ast.ClassDef):
                for arg in node.args.args + node.args.kwonlyargs + node.args.posonlyargs:
                    stored.add(arg.arg)
                if node.args.vararg: stored.add(node.args.vararg.arg)
                if node.args.kwarg: stored.add(node.args.kwarg.arg)
        elif isinstance(node, ast.Lambda):
            for arg in node.args.args + node.args.kwonlyargs:
                stored.add(arg.arg)
        elif isinstance(node, ast.Name):
            (loads if isinstance(node.ctx, ast.Load) else stored).add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            stored.add(node.name)
        elif isinstance(node, ast.Nonlocal):
            stored.update(node.names)
    return imported, defined, loads, stored


class StaticChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.imported, cls.defined, cls.loads, cls.stored = analyse(APP)

    def test_app_compiles(self):
        compile(APP.read_text(encoding="utf-8"), str(APP), "exec")

    def test_core_compiles(self):
        compile(CORE.read_text(encoding="utf-8"), str(CORE), "exec")

    def test_no_undefined_names(self):
        known = set(self.imported) | self.defined | self.stored | set(dir(builtins))
        undefined = sorted(n for n in self.loads if n not in known)
        self.assertEqual(undefined, [], f"undefined names: {undefined}")

    def test_no_unused_imports(self):
        unused = sorted(n for n in self.imported if n not in self.loads)
        self.assertEqual(unused, [], f"unused imports: {unused}")

    def test_core_imports_resolve(self):
        missing = [orig for name, (mod, orig) in self.imported.items()
                   if mod == "tfcc_core" and not hasattr(tfcc_core, orig)]
        self.assertEqual(missing, [])

    def test_no_stylesheet_opacity(self):
        # Qt stylesheets do not support opacity, so this rule silently does nothing.
        self.assertNotIn("opacity:", APP.read_text(encoding="utf-8").replace(" ", ""))

    def test_no_setdefaultstylesheet_on_plain_text(self):
        self.assertNotIn(".setDefaultStyleSheet(", APP.read_text(encoding="utf-8"))

    def test_thread_not_parented_to_dialog(self):
        self.assertNotIn("_TranscriptFetch(video_id, self)", APP.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
