"""The inventory gate, bound to planted omissions.

Bound to this repository's own README every check passes on prose that
happens to be there, and the day an entry goes missing is the day the
check was supposed to speak. So each one plants the omission it looks
for, in a tree of its own with two instruments and a README naming them.

The count over the real repository is taken **independently** — globbed
here rather than read out of the gate's own output — because a scan
rooted in the wrong place reports `complete` over the handful of files it
did find, and `complete` is what a passing run looks like.
"""

import shutil

from support import GATES, TOOLS, Suite, python

LIBRARY = '"""A library nobody runs."""\n'
RUNNABLE = ('"""Something to run."""\n\n\n'
            'if __name__ == "__main__":\n    pass\n')

COMPLETE = """## The instruments

`lib.py` — a library a campaign imports.

`run.py` — a thing a campaign runs.

    run ARG
"""


class Inventory(Suite):

    def planted(self, readme=COMPLETE):
        """A scan root of its own, with the gate one level inside it.

        The gate derives what to scan as its own parent's parent, so a
        copy at `base/plant/` reads `base` — the same relationship
        `gates/` has to this repository.
        """
        base = self.tmp()
        plant = base / "plant"
        plant.mkdir()
        shutil.copy(str(GATES / "checkinventory.py"), str(plant))
        (base / "instruments").mkdir()
        (base / "instruments" / "lib.py").write_text(LIBRARY)
        (base / "instruments" / "run.py").write_text(RUNNABLE)
        (base / "README.md").write_text(readme)
        (base / "bin").mkdir()
        self.command(base, "run")
        return base

    def command(self, base, name, mode=0o755):
        (base / "bin" / name).write_text("#!/bin/sh\n")
        (base / "bin" / name).chmod(mode)

    def scan(self, base):
        got = python(base / "plant" / "checkinventory.py", cwd=base)
        return got, got.stdout + got.stderr


class TestTheGateItself(Inventory):

    def test_it_is_complete_over_this_repository(self):
        got = python(GATES / "checkinventory.py")
        out = got.stdout + got.stderr
        self.check("checkinventory is complete", "complete", out,
                   got.returncode)

    def test_it_counts_every_instrument(self):
        got = python(GATES / "checkinventory.py")
        out = got.stdout + got.stderr
        # Counted here rather than believed: a gate rooted one directory
        # too deep finds fewer files and calls that list complete.
        want = len(list(TOOLS.glob("*.py")))
        runnable = len([p for p in TOOLS.glob("*.py")
                        if "__main__" in p.read_text(errors="replace")])
        self.check("checkinventory covers every instrument",
                   f"{want} instrument(s), {runnable} runnable", out,
                   got.returncode)

    def test_a_complete_tree_passes(self):
        got, out = self.scan(self.planted())
        self.check("checkinventory passes a tree with every entry",
                   "2 instrument(s), 1 runnable", out, got.returncode)


class TestEachOmissionIsCaught(Inventory):

    def test_an_instrument_with_no_entry(self):
        base = self.planted(COMPLETE.replace(
            "`lib.py` — a library a campaign imports.\n\n", ""))
        got, out = self.scan(base)
        self.check("checkinventory catches an instrument with no entry",
                   "MISSING   lib.py", out, 0 if got.returncode else 1)

    def test_an_entry_naming_no_file(self):
        base = self.planted(COMPLETE + "\n`ghost.py` — a file that is not "
                                       "here.\n")
        got, out = self.scan(base)
        self.check("checkinventory catches an entry naming no file",
                   "NO FILE   README.md has an entry for ghost.py",
                   out, 0 if got.returncode else 1)

    def test_a_runnable_instrument_with_no_command(self):
        base = self.planted(COMPLETE.replace(
            "\n    run ARG\n", ""))
        got, out = self.scan(base)
        self.check("checkinventory catches a runnable entry with no command",
                   "NO CALL   run.py", out, 0 if got.returncode else 1)

    def test_a_command_for_the_wrong_tool_is_not_a_command(self):
        # A block that shows how to call something *else* answers the
        # question the README is opened with by naming the wrong file.
        base = self.planted(COMPLETE.replace("    run ARG",
                                             "    other ARG"))
        got, out = self.scan(base)
        self.check("checkinventory does not credit another tool's command",
                   "NO CALL   run.py", out, 0 if got.returncode else 1)


    def test_a_runnable_instrument_the_plugin_gives_no_command_for(self):
        base = self.planted()
        (base / "bin" / "run").unlink()
        got, out = self.scan(base)
        self.check("checkinventory catches an instrument with no command in "
                   "bin/", "NO COMMAND  run.py", out,
                   0 if got.returncode else 1)
        self.command(base, "run", mode=0o644)
        got, out = self.scan(base)
        self.check("...and a command that cannot be run",
                   "NO COMMAND  run.py", out, 0 if got.returncode else 1)

    def test_a_command_that_runs_no_instrument(self):
        base = self.planted()
        self.command(base, "ghost")
        self.command(base, "lib")
        got, out = self.scan(base)
        self.check("checkinventory catches a command with no instrument",
                   "NO TOOL   bin/ghost", out, 0 if got.returncode else 1)
        self.check("...and a command for a library", "NO TOOL   bin/lib",
                   out, 0 if got.returncode else 1)


class TestAnEntryHasToBeReal(Inventory):
    """Somewhere a reader would find it, not merely somewhere it appears.

    Both of these are the silent direction: the instrument is credited
    with an entry that renders as an example or as nothing at all, and
    the gate reports `complete` over a README that does not document it.
    """

    def shown_not_said(self, wrapper):
        without = COMPLETE.replace(
            "`lib.py` — a library a campaign imports.\n\n", "")
        return self.planted(without + "\n## How to write an entry\n\n"
                            + wrapper)

    def test_an_entry_inside_a_fence_is_not_an_entry(self):
        base = self.shown_not_said(
            "```\n`lib.py` — a library a campaign imports.\n```\n")
        got, out = self.scan(base)
        self.check("checkinventory does not credit an entry inside a fence",
                   "MISSING   lib.py", out, 0 if got.returncode else 1)

    def test_an_entry_inside_a_comment_is_not_an_entry(self):
        base = self.shown_not_said(
            "<!--\n`lib.py` — a library a campaign imports.\n-->\n")
        got, out = self.scan(base)
        self.check("checkinventory does not credit a commented-out entry",
                   "MISSING   lib.py", out, 0 if got.returncode else 1)


class TestItRefusesRatherThanReportingClean(Inventory):

    def test_no_readme_is_a_refusal(self):
        base = self.planted()
        (base / "README.md").unlink()
        got, out = self.scan(base)
        self.check("checkinventory refuses with no README to read",
                   "refusing", out, 0 if got.returncode else 1)

    def test_a_file_at_the_root_is_not_passed_over(self):
        base = self.planted()
        (base / "stray.py").write_text(RUNNABLE)
        got, out = self.scan(base)
        self.check("checkinventory fails over a .py at the root, which no "
                   "command would find", "AT ROOT   stray.py", out,
                   0 if got.returncode else 1)

    def test_no_instruments_is_a_refusal(self):
        base = self.planted()
        (base / "instruments" / "lib.py").unlink()
        (base / "instruments" / "run.py").unlink()
        got, out = self.scan(base)
        self.check("checkinventory refuses over a tree with no instruments",
                   "refusing", out, 0 if got.returncode else 1)
