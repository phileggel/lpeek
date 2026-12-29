"""`checkparity` runs the suite and keeps its record, over a suite of its own."""

import shutil
import unittest

from support import GATES, Suite, copied, python

GREEN = """import unittest


class T(unittest.TestCase):
    def test_it(self):
        print("  ok    %s")
"""


class TestTheKitIsCopied(Suite):

    def test_a_file_python_is_writing_is_left_out(self):
        """It is listed and then renamed. A link to nothing is as gone."""
        kit = self.tmp() / "pylib"
        (kit / "__pycache__").mkdir(parents=True)
        (kit / "__pycache__" / "whole.cpython-314.pyc").write_text("")
        (kit / "__pycache__" / "half.cpython-314.pyc.1406").symlink_to("gone")
        to = self.tmp() / "copy"
        try:
            copied(kit, to)
            held = sorted(p.name for p in to.rglob("*.pyc*"))
        except shutil.Error as why:
            held = why
        self.check("a copy of the kit leaves out a file Python is writing",
                   "['whole.cpython-314.pyc']", str(held))


class TestTheRecord(Suite):

    def gate(self, record, **modules):
        """The gate over a suite of these modules, and what it recorded."""
        root = self.tmp()
        (root / "gates").mkdir()
        (root / "tests").mkdir()
        shutil.copy(str(GATES / "checkparity.py"), str(root / "gates"))
        for name, text in modules.items():
            (root / "tests" / f"test{name}.py").write_text(text)
        kept = root / "tests" / "PARITY"
        kept.write_text(record)
        got = python(root / "gates" / "checkparity.py", cwd=root)
        return got.returncode, got.stdout + got.stderr, kept.read_text()

    def test_it_is_green_and_records_what_is_added(self):
        status, out, kept = self.gate("one\n", _a=GREEN % "one",
                                      _b=GREEN % "two")
        self.check("checkparity records a check that was added",
                   "added   two", out, status)
        self.check("...beside those it had", "one\ntwo\n", kept)

    def test_it_is_red(self):
        two = GREEN % "two"
        fails = two + "        self.fail('why it fails')\n"
        ends = two + "        import os; os.%s\n"
        for what, modules, want in (
                ("a check that is lost", {"_a": GREEN % "one"},
                 "LOST    two"),
                ("a check that is renamed",
                 {"_a": GREEN % "one", "_b": GREEN % "three"}, "LOST    two"),
                ("a module that is killed",
                 {"_a": GREEN % "one", "_b": ends % "kill(os.getpid(), 9)"},
                 "RED: test_b.py exits -9"),
                ("a module that ends early",
                 {"_a": GREEN % "one", "_b": ends % "_exit(0)"},
                 "RED: test_b.py ends before its tests do"),
                ("a module that fails, and says why",
                 {"_a": GREEN % "one", "_b": fails}, "why it fails"),
                ("a module that does not load",
                 {"_a": GREEN % "one", "_b": GREEN % "two",
                  "_c": "import nowhere\n"}, "RED: test_c.py exits"),
                ("a module that prints no check",
                 {"_a": GREEN % "one", "_b": GREEN % "two",
                  "_c": (GREEN % "x").replace("  ok ", "")},
                 "RED: test_c.py prints no check"),
                ("a module by another name",
                 {"_a": GREEN % "one", "_b": two, "c": fails},
                 "these would not run: tests/testc.py"),
                ("a suite that is not there", {}, "no test module")):
            status, out, kept = self.gate("one\ntwo\n", **modules)
            self.check(f"checkparity is red on {what}", want, out,
                       0 if status == 1 else 1)
            self.check(f"...and leaves the record, on {what}", "one\ntwo\n",
                       kept)


if __name__ == "__main__":
    unittest.main()
