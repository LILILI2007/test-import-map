import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_import_map as app


class Mapping(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def add(self, *paths):
        for name in paths:
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("raise RuntimeError('must not run')")

    def check(self, *args, code=0):
        result = subprocess.run([sys.executable, "-I", "-S", app.__file__, self.root,
                                 "--json", *args], capture_output=True)
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout) if code != 2 else None

    def test_flat(self):
        self.add("a/test_same.py", "b/test_same.py")
        self.assertEqual(self.check(code=1)["conflicts"][0]["files"],
                         ["a/test_same.py", "b/test_same.py"])

    def test_packages(self):
        self.add("a/__init__.py", "b/__init__.py", "a/test_same.py", "b/test_same.py")
        self.assertEqual(list(self.check()["modules"]), ["a.test_same", "b.test_same"])

    def test_split(self):
        self.add("a/tests/__init__.py", "b/tests/__init__.py",
                 "a/tests/a_test.py", "b/tests/b_test.py")
        self.assertEqual(self.check(code=1)["conflicts"],
                         [dict(name="tests", files=[], packages=["a/tests", "b/tests"])])

    def test_shadow(self):
        self.add("test_x.py", "test_x/__init__.py", "test_x/test_child.py")
        self.assertEqual(self.check(code=1)["conflicts"][0]["name"], "test_x")

    def test_skip(self):
        self.add("a/conftest.py", "b/conftest.py", ".hidden/test_x.py", "build/test_x.py",
                 "venv/test_x.py", "pkg/__init__.py")
        self.assertEqual(self.check("--pattern", "*.py")["files"], 0)

    def test_nested(self):
        self.add("x/__init__.py", "x/y/__init__.py", "x/y/test_z.py")
        self.assertEqual(app.analyze(self.root / "x/y")["modules"], {"x.y.test_z": ["test_z.py"]})

    def test_invalid_parent(self):
        self.add("a-b/__init__.py", "a-b/test_unit.py")
        self.assertIn("test_unit", self.check()["modules"])

    def test_dot(self):
        self.add("test_x.y.py")
        self.check(code=2)

    def test_patterns(self):
        self.add("s/spec_one.py", "z/spec_one.py", "test_other.py")
        self.assertEqual(self.check("--pattern", "spec*.py", "--exclude", "z")["files"], 1)

    def test_no_reads(self):
        self.add("test_unit.py")
        with patch.object(Path, "open", side_effect=AssertionError):
            self.assertEqual(app.analyze(self.root)["files"], 1)

    def test_file(self):
        self.add("a")
        with self.assertRaises(ValueError):
            app.analyze(self.root / "a")

    def test_fallback(self):
        self.add("outside/test_run.py")
        report = self.check("--testpath", "tests", code=1)
        self.assertTrue(report["fallback"])
        self.assertEqual(report["files"], 1)

    def test_partial(self):
        self.add("outside/test_run.py", "a/tests/test_run.py")
        report = self.check("--testpath", "*/tests", "--testpath", "lost", code=1)
        self.assertFalse(report["fallback"])
        self.assertEqual(report["unmatched"], ["lost"])
        self.assertEqual(report["files"], 1)

    def test_recursive_glob(self):
        self.add("tests/test_a.py", "a/b/tests/test_b.py", ".hidden/tests/test_c.py")
        report = self.check("--testpath", "**/tests", "--testpath", "a")
        self.assertEqual(report["testpaths"]["**/tests"], ["a/b/tests", "tests"])
        self.assertEqual(report["files"], 2)

    def test_empty(self):
        self.add("outside/test_run.py")
        (self.root / "tests").mkdir()
        report = self.check("--testpath", "tests")
        self.assertEqual(report["files"], 0)
        self.assertFalse(report["fallback"])

    def test_invalid_glob(self):
        self.add("test_run.py")
        for spec in ("", "..", "/abs", "a/**", "test_run.py"):
            self.check("--testpath", spec, code=2)
