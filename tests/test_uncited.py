"""uncited: what a walk of the program reaches and the port never cites.

Its own campaign, on programs small enough to read here. Each is laid
out so that one wrong step changes a figure the report prints: a path
that should stop runs into an instruction placed after it, and a target
that should be followed is the only way to the block it names.
"""

import json
import shutil
import unittest

from support import KIT, Suite

# $40000  jsr $40010.l        the entry: cited at $40002, inside it
# $40006  jsr (a5)            a call the walk cannot follow, and comes back
# $40008  bsr.w $40020
# $4000C  rts
# $4000E  dc.w $FFFF
# $40010  nop                 cited at $40014
# $40012  bne.s $40016
# $40014  nop
# $40016  rts
# $40018  nop nop nop rts     nothing reaches it
# $40020  rts                 called from $40008, cited nowhere
CODE = bytes.fromhex("4EB900040010" "4E95" "61000016" "4E75" "FFFF"
                     "4E71" "6602" "4E71" "4E75"
                     "4E714E714E714E75" "4E75")
# One routine of thirty-four bytes, every block reached one way only.
# $50000  jmp $50008(pc)
# $50004  rtr                 reached by the bra.s below, backwards
# $50006  dc.w $FFFF
# $50008  dbra d0,$5001C
# $5000C  addq.w #1,d0        shares its first four bits with dbcc
# $5000E  sne d0              and so does this, bit for bit but three
# $50010  dbt d0,$50112       never loops
# $50014  jmp $50024.l
# $5001A  dc.w $FFFF
# $5001C  nop                 reached by the dbra
# $5001E  bne.s $50028
# $50020  rte
# $50022  nop                 nothing reaches it
# $50024  bra.s $50004
# $50026  nop                 nothing reaches it
# $50028  illegal             reached by the bne.s
# $5002A  nop, rts            nothing reaches them
FORMS = bytes.fromhex("4EFA0006" "4E77" "FFFF" "51C80012" "5240" "56C0"
                      "50C80100" "4EF900050024" "FFFF" "4E71" "6608" "4E73"
                      "4E71" "60DE" "4E71" "4AFC" "4E71" "4E75")
# $60000  jsr $7000.w
# $60004  jsr $FF007000.l     the same address on a 24-bit bus
# $6000A  jsr $60021.l        odd
# $60010  jsr $90000.l        in no image
# $60016  jmp $7000.w         a call that does not come back
CALLS = bytes.fromhex("4EB87000" "4EB9FF007000" "4EB900060021"
                      "4EB900090000" "4EF87000")
LOW = bytes.fromhex("4E75")
IMAGES = {"code.bin": (0x40000, CODE), "forms.bin": (0x50000, FORMS),
          "calls.bin": (0x60000, CALLS), "low.bin": (0x7000, LOW)}

RULES = ("main = 1  # inside the entry's first instruction, $40002\n"
         "half = 2  # inside the second routine, $40014\n"
         "past = 3  # the byte after the last routine's last, $40022\n")
PROJECT = {
    "rule_paths": ["src/game/"],
    "comment_sources": [["src/game/*.py", ["#"]]],
    "entry_points": ["$40000", "$50000", "$60000"],
}


class Walked(Suite):

    def built(self, mount="flat", images=None, rules=RULES, **keys):
        project = dict(PROJECT, **keys)
        images = IMAGES if images is None else images
        camp = self.campaign(
            mount=mount,
            project=json.dumps({k: v for k, v in project.items()
                                if v is not None}),
            images=json.dumps({"images": [
                "re/%s@0x%X" % (name, load)
                for name, (load, _) in images.items()]}),
            verified=None, git=False)
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        for name, (_, data) in images.items():
            (camp.state / name).write_bytes(data)
        camp.write("src/game/rules.py", rules)
        return camp

    def listed(self, out):
        """The addresses the report lists as uncited routines."""
        return sorted(line.split()[0] for line in out.splitlines()
                      if line.startswith("  $") and " bytes" in line)

    def stops(self, out):
        """Where the report says the walk stopped, and on what."""
        return sorted(line.strip().replace(", and the walk stopped there", "")
                      for line in out.splitlines()
                      if "and the walk stopped there" in line)

    def row(self, out, entry):
        return " ".join(ln for ln in out.splitlines() if entry in ln)


class TestRoutines(Walked):

    def test_it_lists_the_routines_nothing_cites_in_either_mount(self):
        for mount in ("flat", "nested", "plugin"):
            got, out = self.built(mount).tool("uncited.py")
            self.check(f"uncited lists exactly the routines nothing cites "
                       f"({mount})",
                       "LISTED $00007000 $00040020 $00050000 $00060000 END",
                       "LISTED " + " ".join(self.listed(out)) + " END",
                       got.returncode)

    def test_a_routine_carries_its_size_and_its_callers(self):
        _, out = self.built().tool("uncited.py")
        self.check("uncited gives a routine its size and its callers",
                   "2 bytes  called from $00040008",
                   self.row(out, "$00040020"))

    def test_every_form_is_followed_and_nothing_else(self):
        _, out = self.built().tool("uncited.py")
        self.check("uncited follows each form of jump and stops at each "
                   "form of return", "   34 bytes", self.row(out, "$00050000"))

    def test_a_short_address_and_a_long_one_meet_on_the_bus(self):
        _, out = self.built().tool("uncited.py")
        self.check("uncited reads an absolute short and a 24-bit long as "
                   "one address, and a jump to a routine as a call",
                   "called from $00060000, $00060004, $00060016",
                   self.row(out, "$00007000"))

    def test_the_walk_stops_where_it_must_and_nowhere_else(self):
        _, out = self.built().tool("uncited.py")
        self.check("uncited names each place the walk stopped, and no "
                   "other",
                   "STOPS $0006000A leads to an odd address | $00060010 "
                   "leads to an address outside every image END",
                   "STOPS " + " | ".join(self.stops(out)) + " END")

    def test_the_verdict_says_how_much_was_walked(self):
        _, out = self.built().tool("uncited.py")
        self.check("uncited states how many routines it reached",
                   "uncited: 4 of 6 routine(s)", out)
        self.check("...and over how many bytes of the images",
                   "over 86 of 108 bytes of the images (79.6%)", out)

    def test_it_ends_with_what_it_cannot_see(self):
        _, out = self.built().tool("uncited.py")
        tail = out[out.find("What this cannot see"):]
        self.check("uncited ends with the calls it could not follow",
                   "1  jsr (a5)", tail)
        self.check("...counted apart from the other places it stopped",
                   "  1 call(s) or jump(s) whose target", tail)
        self.check("...and the share of each image it covered",
                   "70.6%  code.bin", tail)

    def test_a_routine_keeps_its_body_from_one_that_jumps_into_it(self):
        """The lower routine is one `bra.s` into the body of the upper,
        and the port cites that body alone."""
        low_high = bytes.fromhex("6010" + "FFFF" * 7 + "4E714E714E75")
        got, out = self.built(
            images={"pair.bin": (0x40000, low_high)},
            rules="upper = 1  # $40014\n",
            entry_points=["$40000", "$40010"]).tool("uncited.py")
        self.check("a routine that jumps into another's body is the one "
                   "listed", "LISTED $00040000 END",
                   "LISTED " + " ".join(self.listed(out)) + " END",
                   got.returncode)

    def test_a_block_below_two_routines_goes_to_the_nearest(self):
        """Three routines, the upper two jumping back to one `rts` that
        stands below both, and the lowest jumping to the middle one."""
        three = bytes.fromhex("600E" + "FFFF" * 3 + "4E75" + "FFFF" * 3
                              + "60F6" + "FFFF" * 7 + "60E6")
        got, out = self.built(
            images={"three.bin": (0x40000, three)},
            rules="shared = 1  # $40008\n",
            entry_points=["$40000", "$40010", "$40020"]).tool("uncited.py")
        self.check("a block below the routines that reach it goes to the "
                   "nearest of them", "LISTED $00040000 $00040020 END",
                   "LISTED " + " ".join(self.listed(out)) + " END",
                   got.returncode)

    def test_a_fall_into_a_routine_is_a_call(self):
        _, out = self.built(
            images={"fall.bin": (0x40000, bytes.fromhex("4E714E714E75"))},
            rules="", entry_points=["$40000", "$40002"]).tool("uncited.py")
        self.check("a fall into a routine is one of its callers",
                   "4 bytes  called from $00040000",
                   self.row(out, "$00040002"))

    def test_a_displacement_backwards(self):
        """$40004 is reached by a `bsr.w` and a `jsr d16(pc)` that stand
        after it, and $40006 by a `dbra` that does."""
        back = bytes.fromhex("60000008" "4E75" "4E71" "4E75" "6100FFF8"
                             "4EBAFFF4" "51C8FFF2" "4E75")
        _, out = self.built(images={"back.bin": (0x40000, back)}, rules="",
                            entry_points=["$40000"]).tool("uncited.py")
        self.check("uncited follows a call backwards",
                   "2 bytes  called from $0004000A, $0004000E",
                   self.row(out, "$00040004"))
        self.check("...and a jump backwards", "   22 bytes",
                   self.row(out, "$00040000"))

    def test_a_computed_call_keeps_its_length(self):
        """Read two bytes short, each of these runs on into its own
        extension word and off the end of the image."""
        through = bytes.fromhex("4EAD0010" "4EB50000" "4EBB0000" "4E75")
        _, out = self.built(images={"through.bin": (0x40000, through)},
                            rules="",
                            entry_points=["$40000"]).tool("uncited.py")
        self.check("uncited steps over the whole of a computed call",
                   "over 14 of 14 bytes", out)
        self.check("...and stops nowhere", "STOPS  END",
                   "STOPS " + " | ".join(self.stops(out)) + " END")
        self.check("...and names each form",
                   "FORMS jsr d16(a5) | jsr d8(a5,xn) | jsr d8(pc,xn) END",
                   "FORMS " + " | ".join(sorted(
                       line.split(None, 1)[1] for line in out.splitlines()
                       if line.startswith("        1  "))) + " END")

    def test_an_instruction_inside_another(self):
        """A `bra.s` into the operand of the instruction before it: the
        same bytes are walked at two alignments."""
        _, out = self.built(
            images={"two.bin": (0x40000, bytes.fromhex("303C4E7560FC"))},
            rules="", entry_points=["$40000"]).tool("uncited.py")
        self.check("a byte walked twice is counted once",
                   "over 6 of 6 bytes of the images (100.0%)", out)
        self.check("...in its routine too", "    6 bytes",
                   self.row(out, "$00040000"))

    def test_a_byte_two_routines_hold(self):
        """The second entry stands in the operand of the first routine's
        first instruction."""
        _, out = self.built(
            images={"two.bin": (0x40000, bytes.fromhex("303C4E754E75"))},
            rules="", entry_points=["$40000", "$40002"]).tool("uncited.py")
        self.check("a byte two routines hold is one byte of the image",
                   "over 6 of 6 bytes of the images (100.0%)", out)
        self.check("...and a byte of each", "    2 bytes",
                   self.row(out, "$00040002"))

    def test_a_citation_inside_the_longer_of_two_instructions(self):
        got, out = self.built(
            images={"two.bin": (0x40000, bytes.fromhex(
                "23FC00004E750004002060F8"))},
            rules="inside = 1  # $40008\n",
            entry_points=["$40000"]).tool("uncited.py")
        self.check("an address inside an instruction cites its routine, "
                   "whatever starts before it", "uncited: 0 of 1", out,
                   got.returncode)

    def test_an_instruction_cut_by_the_end_of_its_image(self):
        for form, cut in (("jsr", "4EB90004"), ("bra", "6000"),
                          ("dbra", "51C8")):
            _, out = self.built(
                images={"cut.bin": (0x40000, bytes.fromhex("4E71" + cut)),
                        "next.bin": (0x40002 + len(cut) // 2,
                                     bytes.fromhex("00104E75"))},
                entry_points=["$40000"]).tool("uncited.py")
            self.check(f"uncited does not read a target from a cut {form}",
                       "STOPS $00040002 is an instruction the image ends "
                       "inside END",
                       "STOPS " + " | ".join(self.stops(out)) + " END")

    def test_a_path_does_not_run_into_the_next_image(self):
        _, out = self.built(
            images={"one.bin": (0x40000, bytes.fromhex("4E71")),
                    "two.bin": (0x40002, bytes.fromhex("4E75"))},
            entry_points=["$40000"]).tool("uncited.py")
        self.check("uncited stops a path at the end of its image",
                   "STOPS $00040000 leads to the end of its image END",
                   "STOPS " + " | ".join(self.stops(out)) + " END")

    def test_a_routine_does_not_run_into_the_next_image(self):
        """The second image is reached from its own entry, and cited."""
        got, out = self.built(
            images={"one.bin": (0x40000, bytes.fromhex("4E71")),
                    "two.bin": (0x40002, bytes.fromhex("4E714E7560FA"))},
            rules="other = 1  # $40002\n",
            entry_points=["$40000", "$40006"]).tool("uncited.py")
        self.check("a routine takes nothing from the image after its own",
                   "LISTED $00040000 END",
                   "LISTED " + " ".join(self.listed(out)) + " END",
                   got.returncode)

    def test_an_entry_on_data_is_said_and_is_no_routine(self):
        got, out = self.built(entry_points=PROJECT["entry_points"]
                              + ["$4000E"]).tool("uncited.py")
        self.check("uncited says where an entry stands on no instruction",
                   "$0004000E is a word that is no instruction", out,
                   got.returncode)
        self.check("...and does not count it as a routine",
                   "uncited: 4 of 6 routine(s)", out)

    def test_a_number_marked_as_a_value_cites_nothing(self):
        _, out = self.built(rules=RULES.replace(
            "$40014", "$40014 citeaddr:value")).tool("uncited.py")
        self.check("a number marked as a value cites no routine",
                   "$00040010", " ".join(self.listed(out)))

    def test_a_file_it_cannot_read_is_said(self):
        camp = self.built()
        (camp.root / "src/game/asset.bin").write_bytes(b"\xff\xfe\x00")
        got, out = camp.tool("uncited.py")
        self.check("uncited says which file of rule_paths it did not read",
                   "; not read:", out, got.returncode)
        self.check("...and goes on to its verdict", "uncited: 4 of 6", out)


# $40000  move.w d0,-$1A(a4)      stored and read back, and cited
# $40004  move.w -$1A(a4),d1
# $40008  move.w d0,$20(a4)       stored and read back
# $4000C  tst.w $20(a4)
# $40010  addi.w #1,$30(a4)       stored and read back by one instruction,
#                                 its operand after the immediate
# $40016  move.w d0,$40(a4)       stored, never read
# $4001A  tst.w $50(a4)           read, never stored
# $4001E  move.w d0,$41000.l      stored and read back
# $40024  tst.w $41000.l
# $4002A  move.l #$50006,$42000.l stored after two words of immediate,
# $40034  tst.w $42000.l          read back, and cited
# $4003A  move.w d0,$0600.w       stored through a short address
# $4003E  tst.w $600.l            and read back through a long one
# $40044  move.w d0,$4007A.l      stored
# $4004A  btst #0,$4007A(pc)      and read back from the program counter,
#                                 the displacement after the bit number
# $40050  move.w d0,$20(a3)       through a register that is no base
# $40054  move.w d0,$FFFF8000.l   a long address and the first short one
# $4005A  tst.w $8000.w           above $7FFF: the same twenty-four bits
# $4005E  move.w d0,-$8000(a4)    the lowest displacement there is, cited
# $40062  tst.w -$8000(a4)        as the sixteen bits it is
# $40066  move.w d0,$FF7FFE.l     the last address under the short ones
# $4006C  tst.w $FF7FFE.l         that a listing prints filled
# $40072  pea $44000.l            takes an address and touches nothing
# $40078  rts
# $4007A  dc.w 0
STORES = bytes.fromhex(
    "3940FFE6" "322CFFE6" "39400020" "4A6C0020" "066C00010030" "39400040"
    "4A6C0050" "33C000041000" "4A7900041000" "23FC0005000600042000"
    "4A7900042000" "31C00600" "4A7900000600" "33C00004007A" "083A0000002C"
    "37400020" "33C0FFFF8000" "4A788000" "39408000" "4A6C8000"
    "33C000FF7FFE" "4A7900FF7FFE" "487900044000" "4E75" "0000")
KEPT = ("first = 1  # -$1a(a4)\n"
        "last = 2  # $8000(a4)\n"
        "other = 3  # $42000\n")


class TestVariables(Walked):

    def stored(self, **keys):
        keys.setdefault("rules", KEPT)
        keys.setdefault("base_register", ["a4"])
        return self.built(images={"stores.bin": (0x40000, STORES)},
                          entry_points=["$40000"], **keys).tool("uncited.py")

    def variables(self, out):
        """What the report lists as uncited variables."""
        return sorted(line.split()[0] for line in out.splitlines()
                      if "  stored at " in line)

    def test_it_lists_the_variables_nothing_cites_in_either_mount(self):
        for mount in ("flat", "nested", "plugin"):
            got, out = self.stored(mount=mount)
            self.check(f"uncited lists exactly the variables nothing cites "
                       f"({mount})",
                       "VARIABLES $00000600 $0004007A $00041000 $00FF7FFE $00FF8000 "
                       "$20(a4) $30(a4) END",
                       "VARIABLES " + " ".join(self.variables(out)) + " END",
                       got.returncode)

    def test_a_variable_carries_its_stores_and_its_reads(self):
        _, out = self.stored()
        self.check("uncited gives a variable its store and read sites",
                   "stored at $0004003A; read at $0004003E",
                   self.row(out, "$00000600 "))
        self.check("...and one instruction that does both is both",
                   "stored at $00040010; read at $00040010",
                   self.row(out, "$30(a4) "))

    def test_the_verdict_counts_the_variables(self):
        _, out = self.stored()
        self.check("uncited counts the variables it found and those "
                   "nothing cites", "and 7 of 10 variable(s)", out)

    def test_with_no_base_register(self):
        got, out = self.stored(base_register=None)
        self.check("with no base_register uncited lists the absolute "
                   "variables alone",
                   "VARIABLES $00000600 $0004007A $00041000 $00FF7FFE $00FF8000 END",
                   "VARIABLES " + " ".join(self.variables(out)) + " END",
                   got.returncode)
        self.check("...says the other form was not looked for",
                   "has no base_register: a variable through a register "
                   "was not looked for", out)
        self.check("...and how many such operands the walk met, by "
                   "register", "9  d16(a4)", out)

    def test_a_register_that_is_no_base(self):
        _, out = self.stored()
        tail = out[out.find("What this cannot see"):]
        self.check("uncited counts the operands through a register that "
                   "is no base", "1  d16(a3)", tail)
        self.check("...and not those through the base",
                   "NO-BASE-IN-TAIL",
                   "BASE-IN-TAIL" if "d16(a4)" in tail else "NO-BASE-IN-TAIL")

    def test_no_base_register_is_said_whatever_the_walk_met(self):
        """The first test program holds no operand through a register."""
        _, out = self.built().tool("uncited.py")
        self.check("uncited says there is no base_register where the walk "
                   "met no operand through a register",
                   "has no base_register: a variable through a register "
                   "was not looked for", out)

    def test_half_a_variable_is_counted(self):
        _, out = self.stored()
        tail = out[out.find("What this cannot see"):]
        self.check("uncited counts what it saw stored and never read, and "
                   "read and never stored",
                   "1 stored and never read, 1 read and never stored", tail)

    def test_the_report_names_the_spelling_it_reads(self):
        _, out = self.stored()
        tail = out[out.find("What this cannot see"):]
        self.check("uncited says how a variable through a base register "
                   "must be written to count as cited",
                   "only as -$10(aN) or $FFF0(aN)", tail)

    def test_a_displacement_cited_is_no_address_cited(self):
        _, out = self.stored(rules=KEPT + "third = 3  # $0600(a4)\n")
        self.check("a displacement off the base register cites no "
                   "address", "$00000600", " ".join(self.variables(out)))

    def test_a_displacement_spelled_as_the_word_it_is(self):
        _, out = self.stored(rules="first = 1  # $FFE6(A4)\n")
        self.check("a displacement cited as its sixteen bits is the "
                   "same variable", "and 9 of 10 variable(s)", out)

    def cited_too(self, name, line, count):
        _, out = self.stored(rules=KEPT + line)
        self.check(name, f"and {count} of 10 variable(s)", out)

    def test_an_address_cited_with_its_top_bits_filled(self):
        self.cited_too("an address cited as a short one prints is that "
                       "address", "top = 4  # $FFFF8000\n", 6)

    def test_an_address_with_other_bits_above_the_bus(self):
        self.cited_too("eight digits with the top byte filled are not "
                       "folded onto the bus", "odd = 4  # $FF000600\n", 7)
        self.cited_too("...nor the last ones under a short address",
                       "low = 4  # $FFFF7FFE\n", 7)

    def test_a_dash_after_a_word_or_a_digit_is_no_sign(self):
        self.cited_too("a dash after a word is not a sign",
                       "word = 4  # frame-$20(a4)\n", 6)
        self.cited_too("...nor one after a digit",
                       "digit = 4  # 0-$30(a4)\n", 6)

    def test_a_sign_after_a_comma(self):
        _, out = self.stored(rules="op = 1  # move.w d0,-$1a(a4)\n")
        self.check("a dash after a comma is a sign",
                   "and 9 of 10 variable(s)", out)

    def test_a_marker_after_a_displacement_marks_nothing_before_it(self):
        self.cited_too("a value marker after a displacement leaves the "
                       "address before it cited",
                       "both = 4  # $41000 $0600(a4) citeaddr:value\n", 6)

    def test_a_dash_between_two_displacements_is_no_sign(self):
        self.cited_too("a dash between two displacements is not the "
                       "sign of the second",
                       "span = 4  # $20(a4)-$30(a4)\n", 5)

    def test_a_number_too_wide_for_a_displacement(self):
        self.cited_too("five digits before a register are an address, "
                       "not a displacement", "wide = 4  # $41000(a4)\n", 6)

    def test_another_base_register(self):
        _, out = self.stored(base_register=["a3"])
        tail = out[out.find("What this cannot see"):]
        self.check("uncited takes the base register the campaign names",
                   "9  d16(a4)", tail)
        self.check("...and lists no variable through another",
                   "VARIABLES $00000600 $0004007A $00041000 $00FF7FFE $00FF8000 END",
                   "VARIABLES " + " ".join(self.variables(out)) + " END")

    def test_two_base_registers(self):
        _, out = self.stored(base_register=["a3", "a4"])
        tail = out[out.find("What this cannot see"):]
        self.check("two base registers are both looked for",
                   "and 7 of 10 variable(s)", out)
        self.check("...and a store through the second is half a variable",
                   "2 stored and never read", tail)

    def test_a_citation_goes_to_its_own_base_register(self):
        """`$20(a4)` is kept and `$20(a3)` is only stored; `$0600` is an
        address the program keeps, and no displacement off a3 cites it."""
        _, out = self.stored(base_register=["a3", "a4"],
                             rules="one = 1  # $20(a3)\n"
                                   "two = 2  # $0600(a3)\n"
                                   "three = 3  # -$1a(a4)\n")
        self.check("with two base registers each citation goes to its "
                   "own", "and 9 of 10 variable(s)", out)

    def test_an_operand_cut_by_the_end_of_the_image(self):
        for form, cut in (("a base-register", "4A6C"),
                          ("an absolute", "4A790004")):
            _, out = self.built(
                images={"cut.bin": (0x40000, bytes.fromhex("4E71" + cut))},
                rules="", base_register=["a4"],
                entry_points=["$40000"]).tool("uncited.py")
            self.check(f"uncited reads no variable from {form} operand "
                       "the image ends inside",
                       "0 stored and never read, 0 read and never stored",
                       out)

    def test_a_base_register_that_is_none(self):
        got, out = self.stored(base_register=["d4"])
        said = "base_register: 'd4' is not an address register" in out
        self.check("uncited refuses a base_register that is no address "
                   "register", "REFUSED-AND-SAID-WHY",
                   "REFUSED-AND-SAID-WHY" if said and "Traceback" not in out
                   else f"OTHERWISE: {out}", 0 if got.returncode else 1)


# $40000  bsr.w $4001A            the entry, cited at its first instruction
# $40004  move.w d0,$20(a4)       a variable through the base register
# $40008  tst.w $20(a4)
# $4000C  move.w d0,$41000.l      a variable at an address
# $40012  tst.w $41000.l
# $40018  rts                     five instructions since the citation
# $4001A  rts                     a routine nothing cites
WHOLE = bytes.fromhex("61000018" "39400020" "4A6C0020" "33C000041000"
                      "4A7900041000" "4E75" "4E75")


class TestRunsAndClasses(Walked):

    def whole(self, *args, classes=None, rules="start = 1  # $40000\n",
              mount="flat"):
        camp = self.built(mount=mount, images={"whole.bin": (0x40000, WHOLE)},
                          rules=rules, base_register=["a4"],
                          entry_points=["$40000"])
        if classes is not None:
            (camp.state / "uncited.json").write_text(
                classes if isinstance(classes, str) else json.dumps(classes))
        return camp.tool("uncited.py", *args)

    def all(self, out):
        """Everything the report lists, by kind."""
        rows = [line for line in out.splitlines()
                if line.startswith("  $") or line.startswith("  -$")]
        return "ROUTINES %s VARIABLES %s RUNS %s END" % tuple(
            " ".join(sorted(r.split()[0] for r in rows if word in r))
            or "none"
            for word in (" bytes ", " stored at ", " instructions, "))

    def test_the_four_things_nothing_cites_in_either_mount(self):
        for mount in ("flat", "nested", "plugin"):
            got, out = self.whole("--run", "5", mount=mount)
            self.check(f"uncited lists the routine, the two variables and "
                       f"the run, and nothing else ({mount})",
                       "ROUTINES $0004001A VARIABLES $00041000 $20(a4) "
                       "RUNS $00040004-$00040018 END", self.all(out),
                       got.returncode)

    def test_a_run_carries_its_length_its_end_and_its_routine(self):
        _, out = self.whole("--run", "5")
        self.check("uncited gives a run its length and its routine",
                   "5 instructions, in the routine at $00040000",
                   self.row(out, "$00040004-$00040018 "))

    def test_a_run_shorter_than_asked_is_not_listed(self):
        _, out = self.whole("--run", "6")
        self.check("a run shorter than --run is not listed",
                   "RUNS none END", self.all(out))
        self.check("...and the verdict says the length it looked for",
                   "0 run(s) of 6 instructions or more", out)

    def test_the_length_has_a_default(self):
        got, out = self.whole()
        self.check("with no --run a short run is not listed",
                   "0 run(s) of 32 instructions or more", out,
                   got.returncode)

    def test_a_citation_ends_a_run(self):
        _, out = self.whole("--run", "2",
                            rules="start = 1  # $40000\n"
                                  "inside = 2  # $4000E\n")
        self.check("a citation inside an instruction ends the run before "
                   "it and starts one after",
                   "RUNS $00040004-$00040008 $00040012-$00040018 END",
                   self.all(out)[self.all(out).find("RUNS"):])

    def test_a_routine_nothing_cites_has_no_run(self):
        _, out = self.whole("--run", "2", rules="")
        self.check("a routine that is itself listed is given no run",
                   "ROUTINES $00040000 $0004001A VARIABLES $00041000 "
                   "$20(a4) RUNS none END", self.all(out))

    def test_another_routine_ends_a_run(self):
        """A `bra.s` over a second routine, which nothing cites, to the
        rest of the first."""
        got, out = self.built(
            images={"over.bin": (0x40000, bytes.fromhex(
                "4E714E716004" "4E714E75" "4E714E75"))},
            rules="one = 1  # $40000\n",
            entry_points=["$40000", "$40006"]).tool("uncited.py", "--run",
                                                    "2")
        self.check("a run ends where another routine's code stands",
                   "RUNS $00040002-$00040004 $0004000A-$0004000C END",
                   self.all(out)[self.all(out).find("RUNS"):],
                   got.returncode)

    def test_bytes_the_walk_never_read_end_no_run(self):
        """A `bra.s` over one word of data, inside one routine."""
        _, out = self.built(
            images={"data.bin": (0x40000, bytes.fromhex(
                "4E716002" "FFFF" "4E714E75"))},
            rules="one = 1  # $40000\n",
            entry_points=["$40000"]).tool("uncited.py", "--run", "3")
        self.check("a run goes on over bytes the walk never read",
                   "3 instructions", self.row(out, "$00040002-$00040008 "))

    def test_a_length_that_is_none(self):
        for bad in ("0", "many"):
            got, out = self.whole("--run", bad)
            self.check(f"uncited refuses --run {bad}",
                       "REFUSED-AND-SAID-WHY",
                       "REFUSED-AND-SAID-WHY" if "--run" in out
                       and "Traceback" not in out and "uncited:" not in out
                       else f"OTHERWISE: {out}", 0 if got.returncode else 1)

    def test_a_classed_entry_disappears_in_either_mount(self):
        for mount in ("flat", "nested", "plugin"):
            got, out = self.whole("--run", "5", mount=mount, classes={
                "routines": {"$4001A": "dead: nothing the walk met calls "
                                       "it but the entry"},
                "variables": {"$20(a4)": "system: a counter of the loader",
                              "$00041000": "system"},
                "runs": {"$40004-$40018": "protection"}})
            self.check(f"an entry classed in uncited.json is not listed "
                       f"({mount})",
                       "ROUTINES none VARIABLES none RUNS none END",
                       self.all(out), got.returncode)
            self.check(f"...and the verdict counts what was classed "
                       f"({mount})", "4 more are classed in uncited.json",
                       out)
            self.check(f"...by kind ({mount})",
                       "1 routine(s), 2 variable(s), 1 run(s)", out)

    def test_one_classed_entry_leaves_the_others(self):
        _, out = self.whole("--run", "5", classes={
            "variables": {"$41000": "system"}})
        self.check("classing one entry leaves the others listed",
                   "ROUTINES $0004001A VARIABLES $20(a4) "
                   "RUNS $00040004-$00040018 END",
                   self.all(out))

    def test_a_class_that_classes_nothing_is_named(self):
        _, out = self.whole("--run", "5", classes={
            "routines": {"$40000": "dead", "$4001A": "dead"}})
        self.check("uncited names a classed entry it does not list",
                   "1 entr(ies) of uncited.json class nothing listed: "
                   "routines $00040000", out)
        self.check("...and does not count it among those it left out",
                   "1 more are classed in uncited.json", out)
        _, out = self.whole(classes={"variables": {"-$20(a3)": "system"}})
        self.check("...a variable through any register among them",
                   "class nothing listed: variables -$20(a3)", out)

    def refused(self, name, want, classes):
        got, out = self.whole(classes=classes)
        said = want in out and "Traceback" not in out \
            and "uncited:" not in out
        self.check(name, "REFUSED-AND-SAID-WHY",
                   "REFUSED-AND-SAID-WHY" if said else f"OTHERWISE: {out}",
                   0 if got.returncode else 1)

    def test_an_entry_classed_without_a_reason(self):
        self.refused("uncited refuses an entry classed with an empty "
                     "reason", "routines '$4001A' has no reason",
                     {"routines": {"$4001A": "  "}})
        self.refused("...and one whose reason is no text",
                     "variables '$20(a4)' has no reason",
                     {"variables": {"$20(a4)": True}})

    def test_a_class_is_of_its_section(self):
        _, out = self.whole("--run", "5", classes={
            "routines": {"$41000": "dead"}})
        self.check("an address classed as a routine does not class the "
                   "variable there",
                   "ROUTINES $0004001A VARIABLES $00041000 $20(a4) "
                   "RUNS $00040004-$00040018 END", self.all(out))

    def test_a_classed_run_is_the_whole_of_it(self):
        """The class names the run the port had with a citation at
        $4000E; without it the run is longer."""
        _, out = self.whole("--run", "2", classes={
            "runs": {"$40004-$40008": "protection"}})
        self.check("a run that grew past its class is listed again",
                   "RUNS $00040004-$00040018 END",
                   self.all(out)[self.all(out).find("RUNS"):])
        self.check("...and the class it left is named",
                   "class nothing listed: runs $00040004-$00040008", out)

    def test_a_classed_run_shorter_than_asked_is_no_stale_class(self):
        _, out = self.whole("--run", "6", classes={
            "runs": {"$40004-$40018": "protection"}})
        self.check("a classed run that --run does not ask for is neither "
                   "named as classing nothing nor counted as left out",
                   "CLASS-STANDS",
                   "CLASS-NAMED-IDLE" if "class nothing" in out
                   else "CLASS-COUNTED" if "more are classed" in out
                   else "CLASS-STANDS" if "uncited:" in out else out)

    def test_a_citation_in_bytes_the_walk_never_read_ends_a_run(self):
        _, out = self.built(
            images={"data.bin": (0x40000, bytes.fromhex(
                "4E716002" "FFFF" "4E714E75"))},
            rules="one = 1  # $40000\ntable = 2  # $40004\n",
            entry_points=["$40000"]).tool("uncited.py", "--run", "2")
        self.check("a cited address between two instructions ends the "
                   "run", "RUNS $00040006-$00040008 END",
                   self.all(out)[self.all(out).find("RUNS"):])

    def test_a_citation_outside_rule_paths_cites_nothing(self):
        camp = self.built(images={"whole.bin": (0x40000, WHOLE)},
                          rules="start = 1  # $40000\n",
                          base_register=["a4"], entry_points=["$40000"])
        camp.write("notes/found.py", "seen = 1  # $4001A\n")
        _, out = camp.tool("uncited.py")
        self.check("a routine named outside rule_paths is listed",
                   "$0004001A", " ".join(self.listed(out)))

    def test_a_run_read_at_two_alignments(self):
        """A `beq.s` into the operand of the `move.l` after it."""
        _, out = self.built(
            images={"two.bin": (0x40000, bytes.fromhex(
                "4E71" "6702" "203C4E754E71" "4E71" "4E71" "4E75"))},
            rules="one = 1  # $40000\n",
            entry_points=["$40000"]).tool("uncited.py", "--run", "6")
        self.check("instructions that share bytes are one run",
                   "6 instructions", self.row(out, "$00040002-$0004000E "))

    def test_another_routine_inside_an_instruction_ends_a_run(self):
        """The second routine is an `rts` in the operand of a `move.l`
        that the first also reads from its middle."""
        _, out = self.built(
            images={"in.bin": (0x40000, bytes.fromhex(
                "4E71" "6702" "203C4E714E75" "4E71" "4E75"))},
            rules="one = 1  # $40000\n",
            entry_points=["$40000", "$40008"]).tool("uncited.py", "--run",
                                                    "1")
        self.check("a run ends at another routine's instruction even "
                   "inside one of its own",
                   "RUNS $00040002-$00040006 $0004000A-$0004000C END",
                   self.all(out)[self.all(out).find("RUNS"):])

    def test_one_name_in_two_sections(self):
        got, out = self.whole(classes={
            "routines": {"$41000": "dead"},
            "variables": {"$41000": "system"}})
        self.check("one address may be classed as a routine and as a "
                   "variable", "1 more are classed in uncited.json", out,
                   got.returncode)

    def test_a_routine_walked_out_of_order(self):
        """A `bra.s` to the last instruction, which jumps back."""
        _, out = self.built(
            images={"back.bin": (0x40000, bytes.fromhex(
                "4E71" "6006" "4E71" "4E71" "4E75" "60F8"))},
            rules="one = 1  # $40000\n",
            entry_points=["$40000"]).tool("uncited.py", "--run", "5")
        self.check("a run is read in the order of the addresses",
                   "5 instructions", self.row(out, "$00040002-$0004000A "))

    def test_a_section_it_does_not_know(self):
        self.refused("uncited refuses a section it does not know",
                     "'routine' is not one of routines, variables, runs",
                     {"routine": {"$4001A": "dead"}})

    def test_an_entry_that_is_no_address(self):
        self.refused("uncited refuses a classed entry that is no address",
                     "routines 'main' is not an address",
                     {"routines": {"main": "dead"}})
        self.refused("...and a variable that is neither an address nor a "
                     "displacement", "variables '20(a4)' is not",
                     {"variables": {"20(a4)": "dead"}})
        for name in ("4001A", "262170", "0x4001A", " $4001A", "$4_001A"):
            self.refused(f"...and one written {name!r}, not as the "
                         "report prints it",
                         f"routines {name!r} is not an address",
                         {"routines": {name: "dead"}})
        for section, name in (("variables", "-$41000"),
                              ("routines", "$123456789"),
                              ("variables", "$20(a4)x"),
                              ("runs", "$40004-$40018x")):
            self.refused(f"...and {name!r} among the {section}",
                         f"{section} {name!r} is not", {section: {name: "x"}})
        self.refused("...and a run that names one instruction",
                     "runs '$40004' is not",
                     {"runs": {"$40004": "protection"}})
        self.refused("...and a routine named as a displacement",
                     "routines '$20(a4)' is not an address",
                     {"routines": {"$20(a4)": "dead"}})

    def test_a_file_that_is_not_json(self):
        self.refused("uncited refuses an uncited.json it cannot read",
                     "uncited.json", "{not json")

    def test_a_name_written_twice(self):
        self.refused("uncited refuses a section written twice",
                     "'routines' is written twice",
                     '{"routines": {"main": 7}, '
                     '"routines": {"$4001A": "dead"}}')
        self.refused("...and an entry written twice",
                     "'$4001A' is written twice",
                     '{"routines": {"$4001A": "", "$4001A": "dead"}}')

    def test_an_entry_written_in_two_spellings(self):
        self.refused("uncited refuses one routine named twice, in two "
                     "spellings", "routines '$0004001A' names an entry "
                     "that is already there",
                     {"routines": {"$4001a": "dead", "$0004001A": "dead"}})
        self.refused("...and one variable",
                     "variables '$FFE0(a4)' names an entry that is already "
                     "there",
                     {"variables": {"-$20(a4)": "x", "$FFE0(a4)": "y"}})

    def test_a_file_that_is_a_folder(self):
        camp = self.built(images={"whole.bin": (0x40000, WHOLE)},
                          rules="", entry_points=["$40000"])
        (camp.state / "uncited.json").mkdir()
        got, out = camp.tool("uncited.py")
        self.check("uncited refuses an uncited.json that is a folder",
                   "REFUSED-AND-SAID-WHY",
                   "REFUSED-AND-SAID-WHY" if "cannot read" in out
                   and "Traceback" not in out and "uncited:" not in out
                   else f"OTHERWISE: {out}", 0 if got.returncode else 1)

    def test_a_file_that_is_no_object(self):
        self.refused("uncited refuses an uncited.json that is a list",
                     "must be an object", ["$4001A"])
        self.refused("...and a section that is one",
                     "must be an object", {"routines": ["$4001A"]})


# A program that calls through a table, a5 holding $40040.
# $40000  jsr 0(a5)           a slot, to $40020
# $40004  jsr 6(a5)           a slot, to $40028
# $40008  jsr -$10(a5)        a routine, with no slot
# $4000C  jsr (a5)            not of the form that is followed
# $4000E  jsr $FFE(a5)        in no image
# $40012  jsr 7(a5)           odd
# $40016  jmp $C(a5)          a slot, to $4002C, and does not come back
# $4001A  dc.w $FFFF, three times
# $40020  nop, rts
# $40028  rts
# $4002C  rts
# $40030  nop, rts
# $40040  jmp $40020.l
# $40046  jmp $40028(pc)
# $4004C  jmp -$14(a5)
TABLE = bytes.fromhex("4EAD0000" "4EAD0006" "4EADFFF0" "4E95" "4EAD0FFE"
                      "4EAD0007" "4EED000C" "FFFFFFFFFFFF"
                      "4E714E75" "FFFFFFFF" "4E75FFFF" "4E75FFFF"
                      "4E714E75" "FFFFFFFFFFFFFFFFFFFFFFFF"
                      "4EF900040020" "4EFAFFE0" "FFFF" "4EEDFFEC")
WITHOUT = """\
uncited: 0 of 1 routine(s) and 0 of 0 variable(s) the walk reached are cited nowhere
  under rule_paths, and 0 run(s) of 32 instructions or more hold no citation in a cited
  routine, over 26 of 80 bytes of the images (32.5%)

What this cannot see:
  Whatever the walk did not reach, from 1 entry point(s). It covered:
    32.5%  table.bin
  7 call(s) or jump(s) whose target the program computes. What only they reach is
  not in the list above, cited or not, until its address is an entry point:
        1  jmp d16(a5)
        1  jsr (a5)
        5  jsr d16(a5)
  project.json has no base_register: a variable through a register was not looked for.
  Half a variable: 0 stored and never read, 0 read and never stored. The other
  half may stand in code the walk did not reach.
  A variable reached through (an), an index, or a register its base was copied to.
  A trap is taken to come back and a return to go to its caller, which no byte says.
"""


class TestRegisterValues(Walked):

    def table(self, mount="flat", rules="main = 1  # $40000\n",
              entry_points=("$40000",), **keys):
        camp = self.built(mount, images={"table.bin": (0x40000, TABLE)},
                          rules=rules, entry_points=list(entry_points),
                          **keys)
        return camp.tool("uncited.py")

    def test_it_lists_the_routine_and_not_the_slot(self):
        for mount in ("flat", "nested", "plugin"):
            got, out = self.table(mount, register_values={"a5": "$40040"})
            self.check(f"uncited lists the routines behind a table ({mount})",
                       "LISTED $00040020 $00040028 $0004002C $00040030 END",
                       "LISTED " + " ".join(self.listed(out)) + " END",
                       got.returncode)
        for routine, size, caller in (
                ("$00040020", 4, "$00040000"), ("$00040028", 2, "$00040004"),
                ("$0004002C", 2, "$00040016"), ("$00040030", 4, "$00040008")):
            row = self.row(out, routine)
            self.check(f"...{routine} with its caller and its own size",
                       f"{size} bytes  called from {caller} END", row + " END")

    def test_what_it_covered_and_what_it_could_not_follow(self):
        got, out = self.table(register_values={"A5": "0x40040"})
        self.check("uncited counts the slots among the bytes it walked",
                   "over 52 of 80 bytes", out, got.returncode)
        self.check("uncited says what it took a register to hold",
                   "7 call(s) or jump(s) go through a5, taken to hold "
                   "$00040040 at each", out)
        self.check("...and counts as computed only the others",
                   "  1 call(s) or jump(s) whose target the program "
                   "computes. What only they reach is\n  not in the list "
                   "above, cited or not, until its address is an entry "
                   "point:\n        1  jsr (a5)\n", out)
        self.check("...and says which left the images",
                   "STOPS $0004000E leads to an address outside every image "
                   "| $00040012 leads to an odd address END",
                   "STOPS " + " | ".join(self.stops(out)) + " END")

    def test_a_slot_is_another_name_of_its_routine(self):
        got, out = self.table(rules="main = 1  # $40000\nslot = 2  # $40046\n",
                              register_values={"a5": "$40040"})
        self.check("a citation of a slot cites the routine behind it",
                   "LISTED $00040020 $0004002C $00040030 END",
                   "LISTED " + " ".join(self.listed(out)) + " END",
                   got.returncode)
        got, out = self.table(entry_points=["$40000", "$40040"],
                              register_values={"a5": "$40040"})
        self.check("an entry point that is a slot is the routine behind it",
                   "LISTED $00040020 $00040028 $0004002C $00040030 END",
                   "LISTED " + " ".join(self.listed(out)) + " END",
                   got.returncode)

    def shape(self, name, pieces, *rows):
        """`pieces` {offset: code} at $40000, a5 holding $40080: each row,
        and no routine but theirs."""
        code = bytearray(b"\xff" * 0x90)
        for at, text in pieces.items():
            held = bytes.fromhex(text.replace(" ", ""))
            code[at:at + len(held)] = held
        got, out = self.built(
            images={"t.bin": (0x40000, bytes(code))}, rules="",
            entry_points=["$40000"],
            register_values={"a5": "$40080"}).tool("uncited.py")
        said = [line.strip() for line in out.splitlines() if " bytes  " in line]
        self.check(name, "THESE-ROWS", "THESE-ROWS" if [
            " ".join(line.split()) for line in said[1:]] == list(rows)
            else out, got.returncode)
        return out

    def test_a_slot_that_a_branch_reaches_calls_its_routine(self):
        out = self.shape(
            "a slot that stands in a routine is a caller too",
            {0: "4EAD0000 4EB900040020 4E75", 0x20: "4E71 605C",
             0x40: "4E75", 0x80: "4EEDFFC0"},
            "$00040020 8 bytes called from $00040004",
            "$00040040 2 bytes called from $00040000, $00040080")
        self.check("...and its bytes are counted once", "over 22 of 144 bytes",
                   out)

    def test_a_slot_that_leads_to_another(self):
        for how, first in (("a plain jmp", "4EF900040088"),
                           ("the register", "4EED0008")):
            self.shape(f"a slot that leads to another by {how} is followed "
                       "to the routine",
                       {0: "4EAD0000 4E75", 0x40: "4E71 4E75", 0x80: first,
                        0x88: "4EF900040040"},
                       "$00040040 4 bytes called from $00040000")

    def test_slots_that_lead_round(self):
        self.shape("slots that lead round to each other are one routine",
                   {0: "4EAD0000 4E75", 0x80: "4EED0008", 0x88: "4EED0000"},
                   "$00040080 4 bytes called from $00040000, $00040080")

    def test_slots_that_share_bytes(self):
        """The second slot's opcode is the first one's operand."""
        _, out = self.built(
            images={"low.bin": (0x4EFA, bytes.fromhex("4E75")),
                    "t.bin": (0x40000, bytes.fromhex(
                        "4EADFF8C 4EADFF90 4E75 4E71 4EF900004EFA FFF6"
                        .replace(" ", "")))},
            rules="", entry_points=["$40000"],
            register_values={"a5": "$40080"}).tool("uncited.py")
        self.check("a byte that two slots share is counted once",
                   "over 20 of 22 bytes", out)

    def test_another_register(self):
        got, out = self.table(register_values={"a4": "$40040"})
        self.check("a value is of its own register",
                   "0 call(s) or jump(s) go through a4", out,
                   got.returncode)
        self.check("...and the calls through the others are not followed",
                   "5  jsr d16(a5)", out)

    def test_without_a_value_nothing_changes(self):
        got, out = self.table()
        self.check("uncited without a value says what it did", "AS-BEFORE",
                   "AS-BEFORE" if got.stdout == WITHOUT else out,
                   got.returncode)


class TestRefusals(Walked):

    def refusal(self, name, want, **keys):
        """A refusal says `want`. A traceback names the key it died on
        too, so it is told apart."""
        got, out = self.built(**keys).tool("uncited.py")
        said = want in out and "Traceback" not in out
        self.check(name, "REFUSED-AND-SAID-WHY",
                   "REFUSED-AND-SAID-WHY" if said else f"OTHERWISE: {out}",
                   0 if got.returncode else 1)

    def test_no_entry_points(self):
        self.refusal("uncited refuses with no entry_points",
                     "has no 'entry_points'", entry_points=None)

    def test_an_empty_list_of_entries(self):
        self.refusal("uncited refuses an empty entry_points",
                     "entry_points is empty", entry_points=[])

    def test_an_entry_in_no_image(self):
        self.refusal("uncited refuses an entry in no image",
                     "entry_points: $00080000 is in no image",
                     entry_points=["$40000", "$80000"])

    def test_an_odd_entry(self):
        self.refusal("uncited refuses an odd entry",
                     "entry_points: $00040001 is odd",
                     entry_points=["$40001"])

    def test_an_entry_that_is_no_address(self):
        self.refusal("uncited refuses an entry that is no address",
                     "entry_points: 'main' is not an address",
                     entry_points=["main"])

    def test_two_images_that_share_addresses(self):
        self.refusal("uncited refuses images that share addresses",
                     "a.bin and b.bin share addresses from $00040002",
                     images={"a.bin": (0x40000, bytes.fromhex("4E714E75")),
                             "b.bin": (0x40002, bytes.fromhex("4E75"))},
                     entry_points=["$40000"])

    def test_an_image_that_holds_nothing(self):
        self.refusal("uncited refuses an image that holds no byte",
                     "empty.bin holds no byte",
                     images=dict(IMAGES, **{"empty.bin": (0x90000, b"")}))

    def test_an_image_that_is_not_on_disk(self):
        camp = self.built()
        (camp.state / "low.bin").unlink()
        got, out = camp.tool("uncited.py")
        self.check("uncited refuses to walk part of the program",
                   "lists 4 image(s) and 3 could be read", out,
                   0 if got.returncode else 1)

    def test_a_register_value_that_is_none(self):
        for what, given, want in (
                ("for no address register", {"d5": "$40000"},
                 "register_values: 'd5' is not an address register"),
                ("for a register there is not", {"a8": "$40000"},
                 "register_values: 'a8' is not an address register"),
                ("that is no address", {"a5": "table"},
                 "register_values: a5 holds 'table', which is not an"),
                ("that is a number", {"a5": 262144},
                 "register_values: a5 holds 262144, which is not an"),
                ("given twice", {"a5": "$40000", "A5": "$50000"},
                 "register_values: A5 is given twice"),
                ("far from every image", {"a5": "$200000"},
                 "no displacement reaches an image"),
                ("in a list", ["a5=$40000"],
                 "'register_values' must be an object, not a list")):
            self.refusal(f"uncited refuses a register value {what}", want,
                         register_values=given)

    def test_rule_paths_that_are_not_there(self):
        self.refusal("uncited refuses rule_paths that are not there",
                     "no rule_paths entry exists", rule_paths=["nowhere/"])


if __name__ == "__main__":
    unittest.main()
