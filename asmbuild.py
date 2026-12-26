#!/usr/bin/env python3
"""Assembles every seeded module and byte-compares it with the original.

    python3 toolkit/asmbuild.py asm/modules.txt

A module tree is right or it is not, and the answer is a comparison rather
than a judgement. Green proves the **transcription** is faithful and says
nothing about comprehension — a module that is entirely `dc.b` passes
perfectly, which is why `placeholders.py` prints beside every pass.

The module list is data, not a list in this file: seeding a module is an
edit to one line and not to a build. Each line is a name and a path,
`#` comments and blank lines ignored:

    name    path/relative/to/the/repository/root

**The path is relative to the repository root**, never to a fixed media
directory. A fixed root makes one absent directory skip the whole run,
including the modules that live elsewhere and could still be checked; per
module, an absent original is a named skip and the rest still run.

**Absent apparatus skips, it does not fail.** No assembler, no module
list, no original: each is reported by name and exits 0, so a tree that
has not started yet is green and a tree that is wrong is not. A skip
nobody can see is the failure this shape exists to avoid, so every one of
them prints.

`-no-opt` is not optional. Byte-identity means nothing if the assembler is
free to pick an encoding the original does not use, and without the flag a
green run asserts something weaker while printing the same word.
"""

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gitscope  # noqa: E402
import state  # noqa: E402
from placeholders import report  # noqa: E402

# vasm, unless the campaign names another. The Motorola-syntax 68k build is
# the one an ST source tree is written for.
VASM = os.environ.get("VASM", "vasmm68k_mot")
SHOWN = 5


def modules(path):
    """`[(name, path)]` from the module list, or a refusal.

    A line naming no path is a config error rather than absent apparatus:
    it cannot be skipped by name, because the name is all there is.
    """
    out = []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        # A comment opens a line; it does not interrupt one. Fields past
        # the second are ignored, so a trailing note needs no marker and a
        # path is read whole.
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            raise SystemExit(
                f"{path}:{n}: {line.strip()!r} names no path.\n"
                "  Refusing to report: a module with no original cannot be "
                "compared,\n  and a run that passes over it reports a pass "
                "it did not make.")
        # Either column can leave the tree, and a comparison against a
        # file from outside it proves nothing while printing `ok`. The
        # name reaches `<name>.s` beside the list and the assembler's
        # output path; the second field reaches the original.
        if escapes(parts[0]) or "/" in parts[0]:
            raise SystemExit(
                f"{path}:{n}: {parts[0]!r} is a path, not a module name.\n"
                "  Refusing to report: a name is read beside this list and "
                "nowhere else,\n  and one that walks out of it assembles "
                "something the tree does not hold.")
        if escapes(parts[1]):
            raise SystemExit(
                f"{path}:{n}: {parts[1]!r} leaves the repository.\n"
                "  Refusing to report: a path is read relative to the root "
                "and stays inside it,\n  and an original from anywhere else "
                "is compared against nothing this tree states.")
        out.append((parts[0], parts[1]))
    return out


def escapes(field):
    """Whether a module list field reaches outside the tree it is read in.

    Joining an absolute path discards its base without saying so, and `..`
    walks out of one — either way what is assembled or compared is a file
    the campaign never stated.
    """
    field = pathlib.PurePosixPath(field)
    return field.is_absolute() or ".." in field.parts


def differences(want, got):
    """The first few offsets at which two images disagree."""
    found = []
    for i in range(min(len(want), len(got))):
        if want[i] != got[i]:
            found.append((i, want[i], got[i]))
            if len(found) == SHOWN:
                break
    return found


def assemble(vasm, src, out):
    """(ok, the assembler's own words when it is not)."""
    done = subprocess.run([vasm, "-Fbin", "-m68000", "-no-opt", "-quiet",
                           "-o", str(out), str(src)],
                          capture_output=True, text=True)
    return done.returncode == 0, done.stderr + done.stdout


def compare(name, src, orig, rel, out):
    """One module's line, and whether it held."""
    ok, why = assemble(VASM, src, out)
    if not ok:
        return False, [f"  {name}: ASSEMBLY FAILED"] + [
            f"      {ln}" for ln in why.splitlines() if ln.strip()]

    want, got = orig.read_bytes(), out.read_bytes()
    if want == got:
        return True, [f"  {name:<9s} ok   {report(src, orig)}"]

    lines = [f"  {name}: DIFFERS from {rel}"]
    if len(want) != len(got):
        lines.append(f"      original {len(want)} bytes, "
                     f"assembled {len(got)}")
    for at, a, b in differences(want, got):
        lines.append(f"      at ${at:08X}: original ${a:02X}, "
                     f"assembled ${b:02X}")
    return False, lines


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    listing = Path(argv[1])
    if state.INSIDE is None:
        raise SystemExit(state.nowhere())
    if state.AROUND and state.AROUND not in listing.resolve().parents:
        raise SystemExit(f"{listing} is not in {state.AROUND}, the campaign "
                         "that holds the working directory.")

    # Each of these is apparatus a campaign may not have yet, and each says
    # so by name. Reported rather than assumed: a run that prints nothing
    # is indistinguishable from a run that checked nothing.
    if not listing.is_file():
        print(f"asm: no {listing} yet — nothing seeded, skipping")
        return 0
    if shutil.which(VASM) is None:
        print(f"asm: {VASM} not found — skipping "
              "(build it from sun.hasenbraten.de/vasm)")
        return 0

    root = Path(gitscope.toplevel())
    here = listing.parent
    status = 0
    with tempfile.TemporaryDirectory(prefix="asmbuild-") as tmp:
        for name, rel in modules(listing):
            src, orig = here / f"{name}.s", root / rel
            if not src.is_file():
                print(f"  {name}: not seeded yet, skipped")
                continue
            if not orig.is_file():
                print(f"  {name}: original missing, skipped ({rel})")
                continue
            ok, lines = compare(name, src, orig, rel, Path(tmp) / f"{name}.bin")
            print("\n".join(lines))
            if not ok:
                status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
