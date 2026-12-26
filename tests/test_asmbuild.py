"""`asmbuild.py`: assemble every seeded module, byte-compare, report.

The assembler is stubbed rather than required. A suite that skips without
vasm is a suite whose every arm is untested on any machine that does not
have it, and the arms here — a module that differs, one that fails to
assemble, one nobody has seeded — are the ones a campaign acts on.

The stub refuses to run without `-no-opt`, so the flag is bound by the
checks that expect a pass rather than by a check that reads the command
line. Byte-identity against an original built by an optimising assembler
asserts something weaker while printing the same word.
"""

import os
import unittest

from support import Suite

# Enough of vasm to answer the questions here: it lays down the bytes a
# `dc.b` line names, and it fails the way an assembler fails.
STUB = r'''#!/usr/bin/env python3
import pathlib
import re
import sys

args = sys.argv[1:]
if "-no-opt" not in args:
    sys.exit("stub: called without -no-opt, so byte-identity proves nothing")
out = pathlib.Path(args[args.index("-o") + 1])
src = pathlib.Path(args[-1])

data = bytearray()
for line in src.read_text().splitlines():
    if "BOGUS" in line:
        sys.exit(f'error 2 in line 1 of "{src}": unknown mnemonic <bogus>')
    if not re.match(r"^\s*dc\.b\s", line):
        continue
    body = line.split(";", 1)[0]
    data += bytes(int(b, 16) for b in re.findall(r"\$([0-9A-Fa-f]{2})", body))
out.write_bytes(bytes(data))
'''

# Four seeded bytes and two a reader has classified, so the module is not
# uniformly one thing and the reported figure has to come out of both.
MODULE = ("\tdc.b\t$DE,$AD,$BE,$EF\t; $001000\n"
          "\tdc.b\t$CA,$FE\t; the mode word, classified\n")
IMAGE = bytes([0xDE, 0xAD, 0xBE, 0xEF, 0xCA, 0xFE])


class Built(Suite):

    def campaign_with(self, mount="flat", listing="m  media/m.bin",
                      module=MODULE, image=IMAGE):
        camp = self.campaign(mount=mount, project="{}", images=None,
                             verified=None)
        stub = camp.root / "vasmstub"
        stub.write_text(STUB)
        stub.chmod(0o755)
        camp.write("asm/modules.txt", listing + "\n")
        if module is not None:
            camp.write("asm/m.s", module)
        if image is not None:
            (camp.root / "media").mkdir(parents=True, exist_ok=True)
            (camp.root / "media" / "m.bin").write_bytes(image)
        camp.commit("seed")
        return camp

    def build(self, camp, listing="asm/modules.txt", vasm=None):
        env = dict(os.environ)
        env["VASM"] = vasm or str(camp.root / "vasmstub")
        return camp.tool("asmbuild.py", listing, env=env)


class TestItComparesBytes(Built):

    def test_a_module_that_matches_reports_its_placeholder_figure(self):
        for mount in ("flat", "nested", "plugin"):
            camp = self.campaign_with(mount=mount)
            got, out = self.build(camp)
            # The whole line, alignment included: a campaign reads its
            # progress out of this format rather than out of a field.
            self.check(f"asmbuild reports a matching module ({mount} mount)",
                       "  m         ok   4 of 6 bytes placeholder, "
                       "2 decoded (33.3%)", out, got.returncode)

    def test_a_module_that_differs_names_the_first_bytes(self):
        # Differing at byte 0, because a scan starting at 1 reports the
        # same thing for any fixture whose first difference is later.
        camp = self.campaign_with(image=bytes([0x00, 0xAD, 0xBE, 0x00,
                                               0xCA, 0xFE]))
        got, out = self.build(camp)
        self.check("asmbuild names where a differing module first differs",
                   "at $00000000: original $00, assembled $DE", out,
                   0 if got.returncode else 1)
        self.check("...and the ones after it", "at $00000003: original $00, "
                   "assembled $EF", out, 0 if got.returncode else 1)

    def test_a_module_of_another_size_says_so(self):
        camp = self.campaign_with(image=IMAGE + b"\x99")
        got, out = self.build(camp)
        self.check("asmbuild names a size mismatch as a size mismatch",
                   "original 7 bytes, assembled 6", out,
                   0 if got.returncode else 1)

    def test_an_assembly_failure_carries_the_assembler_s_words(self):
        camp = self.campaign_with(module=MODULE + "\tBOGUS\td0,d1\n")
        got, out = self.build(camp)
        self.check("asmbuild passes on what the assembler said",
                   "unknown mnemonic", out, 0 if got.returncode else 1)


class TestItSkipsByName(Built):
    """Absent apparatus is green and named. Absent apparatus that is green
    and silent is the shape a campaign reads as a pass."""

    def test_a_module_nobody_has_seeded(self):
        camp = self.campaign_with(module=None)
        got, out = self.build(camp)
        self.check("asmbuild names a module nobody has seeded",
                   "m: not seeded yet, skipped", out, got.returncode)

    def test_an_original_the_tree_does_not_hold(self):
        camp = self.campaign_with(image=None)
        got, out = self.build(camp)
        self.check("asmbuild names an original the tree does not hold",
                   "m: original missing, skipped (media/m.bin)", out,
                   got.returncode)

    def test_no_module_list_at_all(self):
        camp = self.campaign_with()
        got, out = self.build(camp, listing="asm/nothing.txt")
        self.check("asmbuild skips green with no module list",
                   "nothing seeded, skipping", out, got.returncode)

    def test_no_assembler(self):
        camp = self.campaign_with()
        got, out = self.build(camp, vasm="no_such_assembler_anywhere")
        self.check("asmbuild skips green with no assembler",
                   "not found — skipping", out, got.returncode)


class TestItRefuses(Built):

    def test_a_line_naming_no_path(self):
        """The one shape that cannot be skipped by name, because the name
        is all the line holds."""
        camp = self.campaign_with(listing="orphan")
        got, out = self.build(camp)
        # Its own words rather than the exit status alone: removing the
        # refusal makes the tool crash on the same line, which is also a
        # non-zero exit and would pass a check that only asked for one.
        self.check("asmbuild refuses a module list line naming no path",
                   "names no path", out, 0 if got.returncode else 1)
        self.check("...and says which line", "modules.txt:1", out,
                   0 if got.returncode else 1)

    def test_a_path_that_leaves_the_repository(self):
        """Joining an absolute path discards the root without saying so,
        and the `ok` that follows claims identity with a file the campaign
        does not hold."""
        for why, rel in (("an absolute path", "/etc/hostname"),
                         ("a path climbing out", "../outside/m.bin")):
            camp = self.campaign_with(listing=f"m  {rel}")
            got, out = self.build(camp)
            self.check(f"asmbuild refuses {why}", "leaves the repository",
                       out, 0 if got.returncode else 1)

    def test_a_name_that_leaves_the_directory(self):
        """The same escape in the other column. The name reaches the
        source beside the list and the assembler's own output path, so it
        walks out of the tree exactly as readily."""
        # `..` alone carries no separator, so it reaches the escape half
        # of the guard rather than the separator half — without it that
        # half is a line nothing exercises.
        for why, name in (("a module name holding a path", "../../evil"),
                          ("a module name that is a path", "sub/m"),
                          ("a module name that is only dots", "..")):
            camp = self.campaign_with(listing=f"{name}  media/m.bin")
            got, out = self.build(camp)
            self.check(f"asmbuild refuses {why}", "is a path, not a module",
                       out, 0 if got.returncode else 1)

    def test_no_module_list_argument(self):
        camp = self.campaign_with()
        got, out = camp.tool("asmbuild.py")
        # The usage it prints, for the same reason: dropping the argument
        # guard raises IndexError, which exits non-zero and says nothing.
        self.check("asmbuild refuses without a module list",
                   "asmbuild.py asm/modules.txt", out,
                   0 if got.returncode else 1)


class TestTheRootIsTheRepository(Built):

    def test_a_path_outside_the_media_directory_is_still_checked(self):
        """Paths resolve against the repository root, so one absent
        directory does not decide the whole run. A fixed media root skips
        every module when it is missing, including the ones that are
        there."""
        camp = self.campaign_with(
            listing="m  media/m.bin\nelsewhere  vendor/other.bin")
        camp.write("asm/elsewhere.s", MODULE)
        (camp.root / "vendor").mkdir(parents=True, exist_ok=True)
        (camp.root / "vendor" / "other.bin").write_bytes(IMAGE)
        got, out = self.build(camp)
        both = out.count("ok   4 of 6 bytes placeholder")
        self.check("asmbuild resolves each original against the repository "
                   "root", "BOTH-MODULES-CHECKED",
                   "BOTH-MODULES-CHECKED" if both == 2
                   else f"CHECKED {both} OF 2", got.returncode)


if __name__ == "__main__":
    unittest.main()
