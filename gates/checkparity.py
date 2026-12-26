#!/usr/bin/env python3
"""The suite passes, and no check disappears from it.

    python3 gates/checkparity.py

Runs the suite, one process per module and several at a time, and reads the
name off every `ok`/`FAIL`/`SKIP` line it prints. The names are compared with
those recorded in `tests/PARITY`. A name in the record that no module reports
is a check that was lost, which looks exactly like a suite that still passes.

**Asymmetric, deliberately.** A missing name fails; an added one is
recorded and does not. Coverage may grow, and refusing that would make the
gate an argument against fixing gaps. It may not shrink.

A module that fails is red, and so is one that ends before unittest says OK,
and one that prints no name: an empty reading is indistinguishable from a
module whose checks are gone.
"""

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "tests" / "PARITY"
# `  ok    name`, `  FAIL  name`, `  SKIP  name — why`.
#
# The leading `[.FEsx]*` is unittest's own progress characters, which it
# writes without newlines: a printed line lands after them on the same
# row, and a pattern anchored at two spaces reads that row as noise.
LINE = re.compile(r"^[.FEsx]*\s{0,2}(?:ok|FAIL|SKIP) {2,}(.+?)(?: — .*)?$")


def run(module):
    """`(module, what is wrong with it, what it printed, its checks)`"""
    done = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests",
         "-t", "tests", "-p", module.name],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8", errors="replace")
    names = {m.group(1).strip() for m in map(LINE.match,
                                             done.stdout.splitlines()) if m}
    wrong = (f"exits {done.returncode}" if done.returncode
             else "ends before its tests do"
             if not re.search(r"^OK\b", done.stdout, re.M)
             else None if names else "prints no check")
    return module.name, wrong, done.stdout, names


def main():
    # The longest first, or it ends alone: a module's size tells it near
    # enough.
    modules = sorted(ROOT.glob("tests/test_*.py"),
                     key=lambda p: -p.stat().st_size)
    if not modules:
        sys.exit(f"no test module under {ROOT}. Refusing to report a suite "
                 "that is not there.")
    astray = sorted(str(p.relative_to(ROOT)) for p in
                    set(ROOT.glob("tests/**/test*.py")) - set(modules))
    if astray:
        sys.exit("a module is tests/test_*.py, and these would not run: "
                 + ", ".join(astray))
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        ran = list(pool.map(run, modules))
    red = 0
    for module, wrong, said, _ in ran:
        if wrong:
            red += 1
            print(f"{said}RED: {module} {wrong}")
    live = set().union(*(names for *_, names in ran))
    recorded = ({n for n in RECORD.read_text(encoding="utf-8").splitlines()
                 if n.strip()} if RECORD.exists() else set())
    lost = sorted(recorded - live)
    gained = sorted(live - recorded)
    print(f"{len(modules)} module(s), {len(live)} check(s), "
          f"{len(recorded)} recorded")
    for n in lost:
        print(f"  LOST    {n}")
    if red or lost:
        print(f"{red} module(s) red, {len(lost)} check(s) of the record "
              "reported by no module.")
        return 1
    if gained:
        for n in gained:
            print(f"  added   {n}")
        RECORD.write_text("\n".join(sorted(live)) + "\n", encoding="utf-8")
        print(f"{len(gained)} added; record updated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
