"""Every module imports, every file parses at the floor, and ruff is clean.

The cheapest checks in the suite and the ones that fail first: an
instrument that cannot be imported cannot be tested, and thirteen import
checks once stayed green over an `ImportError` because they asserted no
substring.
"""

import ast
import shutil
import unittest

from support import GATES, KIT, TOOLS, Suite, python, run

# Every instrument a campaign runs. Named rather than globbed: a file that
# stops importing should fail here, and a glob would simply stop listing
# it.
MODULES = (
    "state", "gitscope", "screen",
    "framediff", "statediff", "xrefs", "citeaddr", "citecheck",
    "commentlint", "invented", "placeholders", "asmbuild",
    "fat12x", "stx2img", "reach", "uncited", "romcheck",
)

# The oldest interpreter these tools run on. Measured rather than assumed:
# every file parses under 3.7's grammar, and the binding constraint is
# `subprocess.run(capture_output=)`, which arrived in 3.7 — f-strings, used
# throughout, are only 3.6.
FLOOR = (3, 7)


class TestImports(Suite):

    def test_every_module_imports(self):
        for name in MODULES:
            # The module prints its own success: a traceback then fails the
            # substring as well as the status, so neither alone is
            # load-bearing.
            got = python("-c", f"import sys; sys.path.insert(0, {str(TOOLS)!r})\n"
                               f"import importlib\n"
                               f"importlib.import_module({name!r})\n"
                               f"print('imported')")
            self.check(f"import {name}", "imported",
                       got.stdout + got.stderr, got.returncode)


class TestPythonFloor(Suite):

    def test_every_file_parses_at_the_floor(self):
        """This gates the SYNTAX half and says so: a stdlib call added
        later would parse fine here and fail on a 3.7 interpreter. `vermin`
        is the tool that catches that, and is not worth a dependency until
        something needs it."""
        found = {d: sorted(d.glob("*.py")) for d in (TOOLS, GATES, KIT / "tests")}
        for folder, some in found.items():
            self.assertTrue(some, f"found no file to check in {folder}")
        files = sorted(f for some in found.values() for f in some)
        newer = []
        for f in files:
            try:
                ast.parse(f.read_text(), feature_version=FLOOR)
            except SyntaxError as why:
                newer.append(f"{f.relative_to(KIT)}: {why.msg}")
        verdict = (f"{len(files)} files parse under {FLOOR[0]}.{FLOOR[1]}"
                   if not newer else
                   f"{len(newer)} file(s) need newer syntax:\n  "
                   + "\n  ".join(newer))
        self.check("every file parses under the stated Python floor",
                   f"parse under {FLOOR[0]}.{FLOOR[1]}", verdict,
                   0 if not newer else 1)


class TestLint(Suite):

    def test_ruff_is_clean(self):
        """`pyproject.toml` pins the rule set; see it for what is deliberately
        not enabled. A missing ruff is reported and counted rather than
        passed over."""
        if not shutil.which("ruff"):
            self.skipped("ruff",
                         "not installed — pipx install ruff, or pip install "
                         "ruff")
            return
        got = run("ruff", "check", ".", cwd=KIT)
        self.check("ruff finds no errors", "All checks passed",
                   got.stdout + got.stderr, got.returncode)


if __name__ == "__main__":
    unittest.main()
