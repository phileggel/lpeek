#!/usr/bin/env python3
"""Every instrument is in `README.md`, and every entry is about a real one.

    python3 gates/checkinventory.py

Presence, never wording. An entry says what a file does and how to call
it, and whether it says so *well* is a reviewer's judgement — the same
split `checkgeneric` keeps with `generic-reviewer`, and a gate that
graded prose would be the second half done badly.

Six failures. Three are the ways the list stops being a list:

- an instrument with no entry, which is how a new file's commit prefix
  becomes a guess;
- an entry naming a file that is not there, which is how the list
  outlives what it describes;
- a runnable instrument whose entry carries no command, which is the
  question the README is opened to answer.

Two are the ways the plugin's commands stop being the instruments, since a
session calls one by its name in `bin/`:

- a runnable instrument with no command there that can be run;
- a command there that is no runnable instrument.

And one is the way an instrument stops being found: a `.py` at the root,
where no command and no campaign looks for it.

The root is this file's grandparent, not its own directory. Rooted at
`gates/` the scan finds three files, calls the list complete, and reports
**clean** with the inventory unenforced.
"""

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"

# An entry opens a block: a backticked filename at the start of a line,
# then an em dash. Indented lines below it are its commands.
ENTRY = re.compile(r"^`([A-Za-z0-9_]+\.py)` — ")
COMMAND = re.compile(r"^ {4,}(\S.*)$")


def instruments():
    """The `.py` files a campaign runs or imports, and which are runnable.

    `instruments/` only. `gates/` and `tests/` are this repository's own
    and no campaign sees them, so an inventory of them would describe
    tools nobody can call.
    """
    found = {}
    for path in sorted(ROOT.glob("instruments/*.py")):
        found[path.name] = "__main__" in path.read_text(errors="replace")
    return found


def entries(text):
    """`{filename: [command, ...]}` for every entry in the README.

    A fenced block and an HTML comment are read past, not into. Both are
    places an entry is *shown* rather than made — a section explaining
    what an entry looks like, a draft left commented out — and crediting
    one is the silent direction of being wrong: the instrument it names
    then has an entry nobody can read, and the gate says `complete`. The
    other direction is loud, because a command inside a fence goes
    uncredited and fails as `NO CALL`.
    """
    found = {}
    current = None
    fenced = False
    commented = False
    for line in text.splitlines():
        bare = line.strip()
        if bare.startswith("```") or bare.startswith("~~~"):
            fenced = not fenced
            continue
        if fenced:
            continue
        if commented:
            commented = "-->" not in line
            continue
        if bare.startswith("<!--"):
            commented = "-->" not in line
            continue
        opened = ENTRY.match(line)
        if opened:
            current = opened.group(1)
            found.setdefault(current, [])
            continue
        if line.startswith("#") or (line and not line[0].isspace()
                                    and current and not COMMAND.match(line)):
            # A heading closes a block. Ordinary prose does not: an entry
            # runs to the next entry or the next heading, and its own
            # description is unindented text.
            if line.startswith("#"):
                current = None
            continue
        got = COMMAND.match(line)
        if got and current:
            found[current].append(got.group(1))
    return found


def main():
    if not README.exists():
        print("no README.md at %s — refusing to report a complete "
              "inventory of a file that is not there" % README)
        return 1
    have = instruments()
    if not have:
        print("no instruments found under %s — refusing to compare an "
              "empty scan against the README" % ROOT)
        return 1
    listed = entries(README.read_text())

    missing = sorted(set(have) - set(listed))
    unknown = sorted(set(listed) - set(have))
    silent = sorted(name for name, runnable in have.items()
                    if runnable and name in listed
                    and not any(c.split()[0] == Path(name).stem
                                for c in listed[name]))

    commands = {p.name for p in ROOT.glob("bin/*") if os.access(p, os.X_OK)}
    wanted = {Path(name).stem for name, runs in have.items() if runs}

    for name in missing:
        print("  MISSING   %s has no entry in README.md" % name)
    for name in unknown:
        print("  NO FILE   README.md has an entry for %s, which is not here"
              % name)
    for name in silent:
        print("  NO CALL   %s is runnable and its entry shows no "
              "`%s` command" % (name, Path(name).stem))

    for name in sorted(wanted - commands):
        print("  NO COMMAND  %s.py is runnable and bin/%s is not"
              % (name, name))
    for name in sorted(commands - wanted):
        print("  NO TOOL   bin/%s runs no instrument" % name)
    stray = sorted(p.name for p in ROOT.glob("*.py"))
    for name in stray:
        print("  AT ROOT   %s is not in instruments/" % name)

    bad = (len(missing) + len(unknown) + len(silent)
           + len(wanted ^ commands) + len(stray))
    runnable = sum(1 for r in have.values() if r)
    print("%s: %d instrument(s), %d runnable, %d entr(ies)"
          % ("FAILED" if bad else "complete", len(have), runnable,
             len(listed)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
