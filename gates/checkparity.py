#!/usr/bin/env python3
"""No check disappears while the suite moves from shell to Python.

    python3 gates/checkparity.py

Runs both suites, reads the name off every `ok`/`FAIL`/`SKIP` line each
prints, and compares the two sets against the names recorded in
`tests/PARITY`. A name in the record that neither suite reports is a
check that was lost in the move — which looks exactly like a suite that
still passes.

**Asymmetric, deliberately.** A missing name fails; an added one is
reported and does not. Coverage may grow during a conversion — a module
the shell list never named, a case a fixture never reached — and refusing
that would make the gate an argument against fixing gaps. Coverage may
not shrink, which is the whole reason this exists.

The shell suite is optional. With `tests/run.sh` gone the record stands
alone against the Python suite, which is the same guard for the same
reason: coverage may grow and may not shrink.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "tests" / "PARITY"
# `  ok    name`, `  FAIL  name`, `  SKIP  name — why` — the one format
# both suites print, so neither needs to know it is being compared.
#
# The leading `[.FEsx]*` is unittest's own progress characters, which it
# writes without newlines: a printed line lands after them on the same
# row, and a pattern anchored at two spaces reads that row as noise. Two
# checks went missing that way before the class was allowed for.
LINE = re.compile(r"^[.FEsx]*\s{0,2}(?:ok|FAIL|SKIP) {2,}(.+?)(?: — .*)?$")


def names(cmd):
    """Every check name a suite reports, however it reported it."""
    done = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    found = set()
    for line in (done.stdout + done.stderr).splitlines():
        m = LINE.match(line)
        if m:
            found.add(m.group(1).strip())
    if not found:
        raise SystemExit(
            f"{' '.join(cmd)} reported no check names at all.\n"
            "  Refusing to compare: an empty reading is indistinguishable "
            "from a suite\n  whose checks all moved elsewhere.")
    return found


def main():
    # The shell suite only while one exists. Its absence is the end of the
    # conversion, not a suite that reported nothing.
    shell = (names(["sh", "tests/run.sh"])
             if (ROOT / "tests" / "run.sh").exists() else set())
    python = names([sys.executable, "-m", "unittest", "discover",
                    "-s", "tests", "-t", "tests"])
    live = shell | python
    if not RECORD.exists():
        RECORD.write_text("\n".join(sorted(live)) + "\n")
        print(f"recorded {len(live)} check name(s) in "
              f"{RECORD.relative_to(ROOT)}")
        return 0
    recorded = {n for n in RECORD.read_text().splitlines() if n.strip()}
    lost = sorted(recorded - live)
    gained = sorted(live - recorded)
    print(f"shell {len(shell)}, python {len(python)}, "
          f"recorded {len(recorded)}")
    for n in gained:
        print(f"  added   {n}")
    for n in lost:
        print(f"  LOST    {n}")
    if lost:
        print(f"{len(lost)} check(s) in the record are reported by neither "
              "suite.")
        return 1
    if gained:
        RECORD.write_text("\n".join(sorted(live)) + "\n")
        print(f"{len(gained)} added; record updated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
