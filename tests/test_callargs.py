"""`callargs`: what each caller of a routine passes to it.

Its own campaign, on programs small enough to read here.
"""

import json
import re
import shutil
import unittest

from support import KIT, Suite

# $40000  jsr 4(a5)                 through the slot, with nothing pushed
# $40004  rts
# $40006  link a6,#0                the routine
# $4000A  unlk a6
# $4000C  rts
# $4000E  pea $1234.w
# $40012  move.w d3,-(a7)
# $40014  clr.l -(a7)
# $40016  jsr $40006.l              ten bytes, and the caller drops ten
# $4001C  lea 10(a7),a7
# $40020  move.w #7,-(a7)
# $40024  tst.w d0
# $40026  beq.s $4002A
# $40028  move.b d1,-(a7)
# $4002A  move.l a0,-(a7)           one path comes in here
# $4002C  bsr.w $40006              four bytes of six or eight
# $40030  addq.l #6,a7
# $40032  move.w d2,-(a7)
# $40034  bne.s $40038
# $40036  move.w d4,-(a7)
# $40038  rts
# $4003A  move.w d5,-(a7)
# $4003C  bmi.s $40038
# $4003E  move.w d6,-(a7)
# $40040  jsr $40006(pc)            cut by the branch before
# $40044  bra.w $40006              a jump, with its caller's pushes
# $40048  jsr (a0)
# $4004A  addq.l #2,a7
# $4004C  jsr $40006(pc)            nothing since the stack was moved
# $40050  move.w d1,-(a7)
# $40052  clr.w -(a7)               called, and run into from above
# $40054  jsr $40006(pc)
# $40058  bsr.s $40052
# $4005A  move.w #5,(a7)            an argument with no push
# $4005E  move.w #7,-(a7)
# $40062  jsr $40006(pc)
# $40066  addq.l #2,a7
# $40068  move.w d3,-(a7)
# $4006A  clr.w (a7)                writes over the push
# $4006C  jsr $40006(pc)
# $40070  addq.l #2,a7
# $40072  move.l #$4EB90004,d0      whose operand looks like a call to it
CODE = bytes.fromhex(
    "4EAD0004" "4E75" "4E560000" "4E5E" "4E75"
    "48781234" "3F03" "42A7" "4EB900040006" "4FEF000A"
    "3F3C0007" "4A40" "6702" "1F01" "2F08" "6100FFD8" "5C8F"
    "3F02" "6602" "3F04" "4E75"
    "3F05" "6BFA" "3F06" "4EBAFFC4" "6000FFC0" "4E90"
    "548F" "4EBAFFB8" "3F01" "4267" "4EBAFFB0" "61F8"
    "3EBC0005" "3F3C0007" "4EBAFFA2" "548F"
    "3F03" "4257" "4EBAFF98" "548F" "203C" "4EB900040006")
# $50000  the base of the table; $50004  jmp $40006.l
TABLE = bytes.fromhex("4E714E71" "4EF900040006")
IMAGES = {"code.bin": (0x40000, CODE), "table.bin": (0x50000, TABLE)}


class TestCallargs(Suite):

    def built(self, mount="flat", values=True, leave=()):
        camp = self.campaign(
            mount, project=json.dumps(
                {"register_values": {"a5": "$50000"}} if values else {}),
            images=json.dumps({"images": [
                "%s@%#x" % (n, load) for n, (load, _) in IMAGES.items()]}))
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        for name, (_, data) in IMAGES.items():
            if name not in leave:
                (camp.root / name).write_bytes(data)
        return camp

    def said(self, out, call):
        """What the report says of one call."""
        found = re.search(r"^  \$%08X .*\n((?:      .*\n)*)" % call, out, re.M)
        return " / ".join(" ".join(line.split()) for line in
                          found.group(0).splitlines()) if found else out

    def test_what_each_call_is_given(self):
        for mount in ("flat", "nested", "plugin"):
            got, out = self.built(mount).tool("callargs.py", "$40006")
            self.check(f"callargs counts the calls ({mount})",
                       "8 call(s) to $00040006; offsets are off a6 after its "
                       "link", out, got.returncode)
            for what, call, want in (
                    ("lists all that a caller drops", 0x40016,
                     "/ $8 clr.l 0 from $00040014 / $C move.w d3 from "
                     "$00040012 / $E pea.l $1234.w from $0004000E / all 10 "
                     "byte(s) that the caller drops after the call"),
                    ("stops where a path comes in", 0x4002C,
                     "/ $8 move.l a0 from $0004002A / INCOMPLETE before "
                     "$0004002A, where $00040026 comes in / the caller drops "
                     "6 byte(s) after the call"),
                    ("stops at a branch", 0x40040,
                     "/ $8 move.w d6 from $0004003E / INCOMPLETE before "
                     "$0004003C, bmi.b $40038"),
                    ("follows the table", 0x40000,
                     "through the slot at $00050004 / 0 byte(s) since the "
                     "first byte of the image"),
                    ("stops where the stack is moved", 0x4004C,
                     "/ 0 byte(s) since $0004004A, addq.l #$2, a7"),
                    ("stops where a routine is run into", 0x40054,
                     "/ $8 clr.w 0 from $00040052 / INCOMPLETE before "
                     "$00040052, where $00040058 comes in"),
                    ("sees an argument that is written", 0x40062,
                     "/ $8 move.w #$7 from $0004005E / INCOMPLETE before "
                     "$0004005A, move.w #$5, (a7), which writes on the stack"),
                    ("sees a push that is written over", 0x4006C,
                     "(pc) code.bin / INCOMPLETE before $0004006A, clr.w (a7), "
                     "which writes on the stack")):
                self.check(f"...{what} ({mount})", want, self.said(out, call),
                           got.returncode)
            for what, want in (
                    ("a jump", "1 jump(s) come to it too, with what they or "
                     "their callers pushed: $00040044\n"),
                    ("a call it cannot follow", "NOT listed: 1 jsr (a0), whose "
                     "target the program computes\n;   any may come to it, or "
                     "in between two pushes"),
                    ("one it cannot read", "$00040074 looks like jsr")):
                self.check(f"...and says {what} ({mount})", want, out,
                           got.returncode)
            self.check(f"...and one alone ({mount})", "[1]",
                       str([out.count("looks like")]), got.returncode)

    def test_what_stands_between_a_push_and_the_call(self):
        """One program each: at $40000 what is given, then a call to $41000,
        `link a6`, and what the caller drops."""
        for what, before, after, want in (
                ("a pop", "3F003F014A5F", "548F",
                 "/ 0 byte(s) since $00040004, tst.w (a7)+ / the caller "
                 "drops 2"),
                ("a push of what is popped", "3F013F1F", "548F",
                 "/ 0 byte(s) since $00040002, move.w (a7)+, -(a7) /"),
                ("a look at the stack", "3F014A57", "548F",
                 "/ $8 move.w d1 from $00040000 / all 2 byte(s)"),
                ("an unlink", "3F014E5E", "548F",
                 "/ 0 byte(s) since $00040002, unlk a6 /"),
                ("an exchange", "3F01CF48", "548F",
                 "/ 0 byte(s) since $00040002, exg.l a7, a0 /"),
                ("a load of a7 among others", "3F014CD0FFFF", "548F",
                 "/ 0 byte(s) since $00040002, movem.l (a0), d0-d7/a0-a7 /"),
                ("a write by an index", "2F023F801002", "588F",
                 "which writes on the stack"),
                ("data", "3F01FFFF", "548F", "/ INCOMPLETE before $00040002, "
                 "dc.w $ffff, which is no instruction")):
            got, out = self.given([(0x40000, before + "4EB900041000" + after
                                    + "4E75"), (0x41000, "4E5600004E75")])
            self.check(f"callargs sees {what} before a call", want,
                       self.said(out, 0x40000 + len(before) // 2),
                       got.returncode)

    def given(self, programs):
        camp = self.campaign(project="{}", images=json.dumps({"images": [
            "%d.bin@%#x" % (n, load) for n, (load, _) in
            enumerate(programs)]}))
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        for n, (_, code) in enumerate(programs):
            (camp.root / f"{n}.bin").write_bytes(bytes.fromhex(code))
        return camp.tool("callargs.py", "$41000")

    def test_it_says_what_it_does_not_see(self):
        # movea.l a7,a0; move.w d1,-(a7); move.w d2,-(a0); jsr; addq.l #2,a7
        got, out = self.given([(0x40000, "204F3F0131024EB900041000548F4E75"),
                               (0x41000, "4E5600004E75")])
        for what, want in (
                ("a value may be an older one", "NOT seen: a write on the "
                 "stack through another register. A value listed above,\n;   "
                 "under \"all\" too, may then be an older one"),
                ("a call through a slot may be missing", "NOT seen: a call "
                 "through a slot of a jump table, where the decoding passes "
                 "over it")):
            self.check(f"callargs says that {what}", want, out,
                       got.returncode)

        for what, calls, count in (("lists a call", "4EB900041000", 1),
                                   ("lists none", "4E71", 0)):
            _, out = self.given([(0x40000, calls + "4E75"),
                                 (0x41000, "4E75")])
            self.check(f"...the older value only where it {what}", str(count),
                       str(out.count("a write on the stack through")))
            self.check(f"...and no shared address where it {what}", "0",
                       str(out.count("Images share addresses")))

    def test_every_jump_to_it_is_named(self):
        got, out = self.given([
            (0x40000, "4A40" "6704" "7201" "7401" "4EF900041000"
                      "303C" "4EF900041000" "4E75" "303C" "60000FE4" "4E75"),
            (0x41000, "4E75")])
        self.check("callargs names a jump that is run into, and branched to",
                   "2 jump(s) come to it too, with what they or their callers "
                   "pushed: $00040002, $00040008", out, got.returncode)
        for at, kind in ((0x40010, "jmp"), (0x4001A, "bra")):
            self.check(f"...and a {kind} that the decoding passes over",
                       "$%08X looks like %s" % (at, kind), out,
                       got.returncode)

    def test_images_that_share_addresses(self):
        got, out = self.given([
            (0x40000, "303C4EB9000410004E75"),
            (0x40000, "4E714E714E714E71" "4EB900041000" "4E75" "4E75"),
            (0x40F00, "4E71" * 0x90), (0x41000, "4E5600004E75")])
        self.check("callargs reads each image as its own", "1 call(s) to",
                   out, got.returncode)
        self.check("...says that a slot may be another image's",
                   "Images share addresses: a slot is read in the image of "
                   "the call", out, got.returncode)
        self.check("...names a call that another image hides",
                   "$00040002 looks like jsr", out, got.returncode)
        self.check("...and the image that its offsets are read in",
                   "off a7 as it starts in 2.bin, one of the 2 images", out,
                   got.returncode)

    def test_the_instructions_before_a_call(self):
        got, out = self.built().tool("callargs.py", "0x40006", "--before", "2")
        self.check("callargs shows the instructions before a call",
                   "code.bin / 00040012 move.w d3, -(a7) / 00040014 clr.l "
                   "-(a7) / $8", self.said(out, 0x40016), got.returncode)

    def test_without_the_register_it_says_what_is_not_listed(self):
        got, out = self.built(values=False).tool("callargs.py", "$40006")
        self.check("callargs says that it follows no table",
                   "NOT listed: 1 jsr d16(a5)", out, got.returncode)
        self.check("...counts the calls it has", "7 call(s) to", out,
                   got.returncode)
        self.check("...and names the key", "`register_values` in project.json",
                   out, got.returncode)

    def test_no_caller_is_not_an_image_it_could_not_read(self):
        got, out = self.built().tool("callargs.py", "$40012")
        self.check("callargs says that nothing calls an address",
                   "0 call(s) to $00040012; offsets are off a7 as it starts",
                   out, got.returncode)
        got, out = self.built(leave=("table.bin",)).tool("callargs.py",
                                                         "$40012")
        self.check("...and refuses with an image that is not there",
                   "lists 2 image(s) and 1 could be read", out,
                   0 if got.returncode else 1)
        got, out = self.built().tool("callargs.py", "here")
        self.check("...and what is no address", "'here' is not an address",
                   out, 0 if got.returncode else 1)


if __name__ == "__main__":
    unittest.main()
