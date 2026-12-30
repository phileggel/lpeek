"""xrefs: what reaches an address, and what it honestly cannot see.

The fixtures are hex with the disassembly beside them, because what the
instrument is supposed to see is the test.

The table checks run in-process. They ask capstone about all 65536
opwords, and capstone is the only thing here that knows the whole opcode
map — a hand-written `DATA_EA` once missed the entire ALU group, 3800
opwords of everyday compiled code, and every query about a variable one
of them touched would have answered zero.
"""

import sys
import unittest

from support import KIT, TOOLS, Suite, python

sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(KIT / "pylib"))
import xrefs  # noqa: E402

#   $28000  rts                4E75
#   $28002  lea $2800e(pc),a0  41FA 000A
#   $28006  pea $2800e(pc)     487A 0006
#   $2800A  jsr $28000(pc)     4EBA FFF4   BACKWARD: the common direction
#   $2800E  jsr $28014(pc)     4EBA 0004     for a call to an already-emitted
#   $28012  nop                4E71          function in compiled C
#   $28014  jmp $28014(pc)     4EFA FFFE
PCREL = bytes.fromhex("4E7541FA000A487A00064EBAFFF44EBA00044E714EFAFFFE")

#   $30000  jsr $8(a5)   4EAD 0008   -> $30008 when a5 = $30000
#   $30008  rts
DISP = bytes.fromhex("4EAD00084E714E714E75")


class Xrefs(Suite):
    """One image per test, named by the address it is about."""

    def image(self, name, hexbytes):
        d = getattr(self, "_dir", None) or self.tmp()
        self._dir = d
        p = d / name
        p.write_bytes(bytes.fromhex(hexbytes.replace(" ", "")))
        return p

    def ask(self, target, image, *args, cwd=None):
        got = python(TOOLS / "xrefs.py", target, "--images", image, *args,
                     cwd=cwd)
        return got, got.stdout + got.stderr


class TestPcRelative(Xrefs):
    """`jsr d16(pc)` is what a C compiler emits for an intra-module call,
    so a compiled ST binary is almost entirely this form — one image had
    several of them to each absolute jump, and xrefs saw none of it."""

    def test_backward_call(self):
        img = self.image("pcrel.bin", PCREL.hex())
        got, out = self.ask("$28000", f"{img}@0x28000")
        self.check("xrefs sees a backward jsr d16(pc)", "jsr d16(pc)",
                   out, got.returncode)
        self.check("xrefs counts the backward call", "1 reference(s)",
                   out, got.returncode)

    def test_reads_the_image_of_every_images(self):
        """The reference is in the first image alone, and a zero from an
        image that was not read is the negative this tool must not give."""
        img = self.image("pcrel.bin", PCREL.hex())
        other = self.image("other.bin", "4E714E75")
        got, out = self.ask("$28000", f"{img}@0x28000",
                            "--images", f"{other}@0x40000")
        self.check("xrefs reads the image of every --images",
                   "1 reference(s)", out, got.returncode)

    def test_lea_and_pea(self):
        """lea/pea are how a compiled binary reaches DATA, so they are what
        a "nothing else reaches this table" negative usually turns on."""
        img = self.image("pcrel.bin", PCREL.hex())
        got, out = self.ask("$2800E", f"{img}@0x28000")
        self.check("xrefs sees lea d16(pc)", "lea d16(pc)", out,
                   got.returncode)
        self.check("xrefs sees pea d16(pc)", "pea d16(pc)", out,
                   got.returncode)
        self.check("xrefs counts the lea and the pea", "2 reference(s)",
                   out, got.returncode)

    def test_any_pc_relative_operand(self):
        """The displacement is measured from the extension word, not the
        opcode:
              $28100  move.w $2810A(pc),d0   303A 0008   ext at $28102, +8
              $28104  cmp.w  $2810A(pc),d0   B07A 0004   ext at $28106, +4
        """
        img = self.image("pcany.bin", "303A0008 B07A0004 4E71 4E75")
        got, out = self.ask("$2810A", f"{img}@0x28100")
        self.check("xrefs sees a PC-relative operand that is not a call",
                   "move.w d16(pc)", out, got.returncode)
        self.check("...and a PC-relative comparison", "cmp.w d16(pc)",
                   out, got.returncode)
        self.check("...counting both", "2 reference(s)", out, got.returncode)

    def test_displacement_past_a_register_mask(self):
        """movem puts the register mask ahead of the displacement, and the
        PC it is measured from is that later word, not the opcode.
              $28200  movem.l $28208(pc),d0-d7   4CFA 00FF 0004
        """
        img = self.image("pcmask.bin", "4CFA 00FF 0004 4E71 4E75")
        got, out = self.ask("$28208", f"{img}@0x28200")
        self.check("a PC-relative displacement past a register mask resolves",
                   "movem.l d16(pc),regs", out, got.returncode)
        self.check("...and counts as one reference", "1 reference(s)",
                   out, got.returncode)

    def test_m68dis_agrees_about_the_same_bytes(self):
        """The two tools have to agree: disagreeing silently is what let a
        wrong negative survive a method followed correctly."""
        img = self.image("pcrel.bin", PCREL.hex())
        got = python(TOOLS / "m68dis.py", img, 0, 22, "0x28000")
        out = got.stdout + got.stderr
        self.check("m68dis reads the same backward call", "$28000(pc)",
                   out, got.returncode)
        self.check("m68dis reads the same lea", "$2800e(pc)", out,
                   got.returncode)


class TestIndexed(Xrefs):

    def test_indexed_is_counted_never_resolved(self):
        """The target is a base plus a scaled index held in a register, so
        `--base` closes one run-time fact and not the other. A count is all
        the tool can honestly say, and saying nothing is what makes a zero
        unweighable.
              $28300  move.w $10(a0,d0.w),d1   3230 0010
        """
        img = self.image("idx.bin", "3230 0010 4E75")
        got, out = self.ask("$28310", f"{img}@0x28300")
        self.check("an indexed operand is counted", "indexed d8(An,Xn)",
                   out, got.returncode)
        self.check("...naming the register", "a0 1", out, got.returncode)
        self.check("...and the zero stays honest", "0 reference(s)",
                   out, got.returncode)


class TestDispatch(Xrefs):
    """`jsr d16(An)` is dispatch through a base register: the destination
    is not in the instruction. A campaign wrote "the BIOS path appears
    unused" on a run that could not see most of its binary's calls, so
    silence is not an option — the gap gets counted."""

    def test_counted_when_unresolvable(self):
        img = self.image("disp.bin", DISP.hex())
        got, out = self.ask("0x30008", f"{img}@0x30000")
        self.check("xrefs counts d16(An) it cannot resolve",
                   "a5      1 dispatch,     0 data site(s)", out,
                   got.returncode)
        # The displacement column is a set per register, so a value used
        # under two of them is counted under each. Printed in a column it
        # invites addition, and a campaign added it into an evidence file
        # as a total.
        self.check("...beside a note that the column does not sum",
                   "displacement column is per register and does not sum",
                   out, got.returncode)
        self.check("and still reports the honest zero", "0 reference(s)",
                   out, got.returncode)

    def test_resolved_from_a_supplied_base(self):
        img = self.image("disp.bin", DISP.hex())
        got, out = self.ask("0x30008", f"{img}@0x30000",
                            "--base", "a5=$30000")
        self.check("xrefs resolves d16(An) from a supplied base",
                   "jsr d16(a5)", out, got.returncode)
        self.check("and counts it as a reference", "1 reference(s)",
                   out, got.returncode)
        # A --base hit is still a linear-sweep hit, so the run says how
        # many sites were checked rather than implying the gap closed.
        self.check("a resolved register reports what it checked",
                   "site(s) checked against", out, got.returncode)
        # ...and carries no caveat, because the site counts partition:
        # each site is filed under exactly one base register.
        self.check("...and no does-not-sum caveat where there is no such "
                   "column", "NO-CAVEAT",
                   "CAVEAT-OVER-COLUMNS-THAT-SUM" if "does not sum" in out
                   else "NO-CAVEAT")


class TestWideAccess(Xrefs):
    """A displacement sweep answers about the address written down, not
    the bytes touched. Two accesses reach a target without naming it.

          $31000 movem.l d16(a4),d0-d1   4CEC 0003 0010  -> $31010..$31017
          $31006 move.l  d16(a4),d2      242C 0020       -> $31020..$31023
    """

    WIDE = "4CEC 0003 0010 242C 0020 4E75"

    def test_a_movem_spanning_the_target(self):
        img = self.image("wide.bin", self.WIDE)
        got, out = self.ask("0x31014", f"{img}@0x31000",
                            "--base", "a4=$31000")
        self.check("xrefs names a movem that spans the target",
                   "movem.l d16(a4)", out, got.returncode)
        self.check("...with the span it covers", "$31010..$31017", out,
                   got.returncode)
        self.check("...over an otherwise clean zero", "0 reference(s)",
                   out, got.returncode)

    def test_a_long_beginning_at_target_minus_two(self):
        """The only overlapping start a 68000 has, since a word cannot
        begin at an odd address."""
        img = self.image("wide.bin", self.WIDE)
        got, out = self.ask("0x31022", f"{img}@0x31000",
                            "--base", "a4=$31000")
        self.check("xrefs names a .l beginning at target-2",
                   "$31020..$31023", out, got.returncode)

    def test_it_says_what_it_swept_when_nothing_covers(self):
        img = self.image("wide.bin", self.WIDE)
        got, out = self.ask("0x31040", f"{img}@0x31000",
                            "--base", "a4=$31000")
        self.check("...and counts every arm it swept, not just movem",
                   "2 site(s) swept (1 .l, 1 movem), none covering", out,
                   got.returncode)
        # The negative is over the registers --base named, never over the
        # image. A conclusion that does not say so reads as the second.
        self.check("...and names the registers the negative is over",
                   "no wider d16(a4) access covers", out, got.returncode)
        self.check("...and names the categories never swept at all",
                   "NOT swept in any case: absolute, indexed and pc-relative",
                   out, got.returncode)

    def test_it_does_not_disown_the_sweep_it_ran(self):
        """A run that lists covering accesses must not also say it cannot
        find them: the convention is to quote the cannot-see line rather
        than call a negative complete, so a bullet disowning the sweep
        costs a proven negative."""
        img = self.image("wide.bin", self.WIDE)
        got, out = self.ask("0x31022", f"{img}@0x31000",
                            "--base", "a4=$31000")
        if "answers about the address written down" in out:
            v = "DISOWNED-ITS-OWN-SWEEP"
        elif "carrying no displacement" in out:
            v = "STATED-THE-RESIDUAL-LIMIT"
        else:
            v = "SAID-NEITHER"
        self.check("...and does not disown the sweep it just performed",
                   "STATED-THE-RESIDUAL-LIMIT", v, got.returncode)

    def test_with_no_base_it_says_it_did_not_look(self):
        """Both directions, or the text is pinned to one run."""
        img = self.image("wide.bin", self.WIDE)
        got, out = self.ask("0x31022", f"{img}@0x31000")
        v = ("SAID-IT-DID-NOT-LOOK"
             if "answers about the address written down" in out
             else "CLAIMED-A-SWEEP-IT-DID-NOT-RUN")
        self.check("...and with no --base it says it did not look",
                   "SAID-IT-DID-NOT-LOOK", v, got.returncode)

    def test_a_word_access_whose_mnemonic_carries_no_size(self):
        """The 68000's memory shifts and rotates are word-only and spell
        it nowhere, so a sweep taking the size off the suffix scores them
        zero — and then reports a complete negative over the odd byte one
        of them covers.

              $31000  asl d16(a4)   E1EC 0030  -> word at $31030..$31031
        """
        img = self.image("sizeless.bin", "E1EC 0030 4E75" + " 4E71" * 8)
        got, out = self.ask("0x31031", f"{img}@0x31000",
                            "--base", "a4=$31000")
        self.check("xrefs covers an odd byte under a word whose mnemonic "
                   "has no size", "$31030..$31031", out, got.returncode)
        # The swept count prints on the negative branch, which is also
        # where it matters: that is the run whose "none covering" a reader
        # has to weigh.
        got, out = self.ask("0x31050", f"{img}@0x31000",
                            "--base", "a4=$31000")
        self.check("...and counts it among the sites it swept",
                   "1 site(s) swept (1 .w)", out, got.returncode)

    def test_movep_touches_every_other_byte(self):
        """The one form for which target-2 is not the only overlapping
        start.
              $32000 movep.w $10(a4),d0   010C 0010   -> $32010, $32012
              $32004 movep.l $20(a4),d0   014C 0020   -> $32020,$22,$24,$26
        """
        img = self.image("movep.bin", "010C 0010 014C 0020 4E75")
        got, out = self.ask("0x32012", f"{img}@0x32000",
                            "--base", "a4=$32000")
        self.check("xrefs sees a movep.w reaching every other byte",
                   "movep.w d16(a4)", out, got.returncode)
        self.check("...and says the stride rather than a solid span",
                   "every 2nd byte", out, got.returncode)
        # Six past the movep.l start — unreachable if the check stopped at
        # target-2, which is the claim movep falsifies.
        got, out = self.ask("0x32026", f"{img}@0x32000",
                            "--base", "a4=$32000")
        self.check("xrefs reaches a movep.l six bytes past its start",
                   "movep.l d16(a4)", out, got.returncode)

    def test_a_word_covering_an_odd_interior_byte(self):
        """An interior byte is queried one at a time, so an odd target is
        ordinary: a `.w` at target-1 covers it, and dropping the `.w` arm
        reads as clean.
              $34000 move.w $10(a4),d0   302C 0010   -> $34010..$34011
        """
        img = self.image("wordcov.bin", "302C 0010 4E75")
        got, out = self.ask("0x34011", f"{img}@0x34000",
                            "--base", "a4=$34000")
        self.check("xrefs sees a .w covering an odd interior byte",
                   "move.w d16(a4)", out, got.returncode)

    def test_it_names_the_sites_it_could_not_sweep(self):
        """A negative over the named registers is not one over the image.
              $33000 movem.l d16(a0),d0-d1   4CE8 0003 0010
              $33006 movem.l d16(a4),d0-d1   4CEC 0003 0040
        """
        img = self.image("twobase.bin",
                         "4CE8 0003 0010 4CEC 0003 0040 4E75")
        got, out = self.ask("0x33100", f"{img}@0x33000",
                            "--base", "a4=$33000")
        self.check("xrefs names the movem sites it could not sweep",
                   "NOT swept: a0 1 movem", out, got.returncode)

    def test_a_word_only_register_is_a_gap_too(self):
        """A `.w` covers an odd target from target-1, so a register
        holding only `.w` sites is a gap like any other.
              $35000 move.w $10(a0),d0   3028 0010
              $35004 move.l $20(a4),d1   222C 0020
        """
        img = self.image("warm.bin", "3028 0010 222C 0020 4E75")
        got, out = self.ask("0x35100", f"{img}@0x35000",
                            "--base", "a4=$35000")
        self.check("xrefs counts a .w-only register as unswept",
                   "NOT swept: a0 1 .w", out, got.returncode)


class TestDataAccess(Xrefs):
    """A variable reached as d16(An) is the same blindness as dispatch,
    and in a compiled binary it covers most of the program's data.

    Every trap in one image, with a4 = $30000 and the target at $30010:
      $30000  4A6C 0010        tst.w   $10(a4)          READ
      $30004  426C 0010        clr.w   $10(a4)          WRITE, same EA field
      $30008  396C 0010 0020   move.w  $10(a4),$20(a4)  READ  (source)
      $3000E  396C 0020 0010   move.w  $20(a4),$10(a4)  WRITE (dest, after
                                                        the source's ext word)
      $30014  48EC 00FF 0010   movem.l regs,$10(a4)     WRITE, mask first
      $3001A  4CEC 00FF 0010   movem.l $10(a4),regs     READ,  mask first
    """

    DATA = ("4A6C0010 426C0010 396C00100020 396C00200010 "
            "48EC00FF0010 4CEC00FF0010 4E75")

    def test_resolves_variables_and_their_direction(self):
        img = self.image("data.bin", self.DATA)
        got, out = self.ask("0x30010", f"{img}@0x30000",
                            "--base", "a4=$30000")
        self.check("xrefs resolves a d16(An) variable, not just dispatch",
                   "6 reference(s)", out, got.returncode)
        # Direction is the opcode's, not the field's: tst reads what clr
        # writes, and both put the EA in the same six bits.
        self.check("...and reads tst as a read", "tst.w d16(a4) [READ]",
                   out, got.returncode)
        self.check("...and clr as a write", "clr.w d16(a4) [WRITE]", out,
                   got.returncode)
        # The displacement is not always the first extension word, and for
        # both of these the site missed is the WRITE.
        self.check("...and finds a MOVEM through its register mask",
                   "movem.l regs,d16(a4) [WRITE]", out, got.returncode)
        self.check("...and a MOVE destination past its source",
                   "-> move.w d16(a4) [WRITE]", out, got.returncode)

    def test_one_opword_carries_the_form_twice(self):
        """`move.w d16(a4),d16(a4)` reads one variable and writes another.
        Keyed one-to-one the second overwrites the first, and half these
        sites vanish."""
        img = self.image("data.bin", self.DATA)
        got, out = self.ask("0x30020", f"{img}@0x30000",
                            "--base", "a4=$30000")
        self.check("one opword carries the form twice", "2 reference(s)",
                   out, got.returncode)

    def test_unresolved_is_counted_not_guessed(self):
        """That count is what makes a zero visibly unproven on a binary
        whose data is all d16(An)."""
        img = self.image("data.bin", self.DATA)
        got, out = self.ask("0x30010", f"{img}@0x30000")
        self.check("an unresolved variable is counted, not silently absent",
                   "data site(s)", out, got.returncode)
        self.check("...and the zero is still honest", "0 reference(s)",
                   out, got.returncode)

    def test_refuses_a_base_for_a_register_with_no_sites(self):
        """It resolves nothing and says nothing, so the report lists the
        *other* registers and the flag reads as "checked"."""
        img = self.image("data.bin", self.DATA)
        got, out = self.ask("0x30010", f"{img}@0x30000",
                            "--base", "a1=$30000")
        self.check("xrefs refuses a --base for a register with no sites",
                   "no d16(aN) site", out, 0 if got.returncode else 1)


class TestUndumpedRanges(Xrefs):
    """A campaign can cite a DATA or BSS segment it has never dumped. No
    image covers it, so a query about it is not a negative — nothing was
    scanned there — and only the manifest knows the difference."""

    def manifest(self, body):
        """The folder of a campaign with this manifest."""
        root = self.tmp()
        self.pin(root, "v" + self.version())
        (root / "re").mkdir()
        (root / "re/images.json").write_text(body)
        return root

    def test_an_undumped_region_is_named(self):
        img = self.image("disp.bin", DISP.hex())
        camp = self.manifest('{"images": [], "ranges": ["$40000..$40FFF"]}\n')
        got, out = self.ask("0x30006", f"{img}@0x30000", cwd=camp)
        self.check("an undumped region is named as unscanned",
                   "never dumped", out, got.returncode)
        self.check("...and the range is spelled out", "$40000..$40FFF",
                   out, got.returncode)
        # It qualifies every answer, not only a query whose target falls
        # inside one: the address looked for is elsewhere, but code
        # mentioning it may sit in the region nobody dumped.
        got, out = self.ask("0x30008", f"{img}@0x30000",
                            "--base", "a5=$30000", cwd=camp)
        self.check("...even beside a found reference", "never dumped",
                   out, got.returncode)
        self.check("...which is still reported", "1 reference(s)", out,
                   got.returncode)

    def test_a_fully_dumped_map_says_nothing(self):
        """Or the note means nothing wherever it appears."""
        img = self.image("disp.bin", DISP.hex())
        camp = self.manifest('{"images": [], "ranges": []}\n')
        got, out = self.ask("0x30006", f"{img}@0x30000", cwd=camp)
        self.check("a fully dumped map says nothing",
                   "SILENT-WHEN-EVERYTHING-IS-DUMPED",
                   "NOTED-A-FULLY-DUMPED-MAP" if "never dumped" in out
                   else "SILENT-WHEN-EVERYTHING-IS-DUMPED")

    def test_a_covered_range_is_not_listed(self):
        """Without this case "everything is undumped" passes as readily as
        the rule."""
        img = self.image("disp.bin", DISP.hex())
        camp = self.manifest(
            '{"images": [], "ranges": ["$30000..$30007", "$40000..$40FFF"]}\n')
        got, out = self.ask("0x30006", f"{img}@0x30000", cwd=camp)
        self.check("a covered range sits beside an uncovered one",
                   "never dumped", out, got.returncode)
        self.check("...and only the uncovered one is listed",
                   "LISTED-ONLY-THE-UNSCANNED-ONE",
                   "LISTED-A-SCANNED-RANGE" if "$30000..$30007" in out
                   else "LISTED-ONLY-THE-UNSCANNED-ONE")


class TestBaseRefusals(Xrefs):

    def refuse(self, name, want, base):
        img = self.image("disp.bin", DISP.hex())
        got, out = self.ask("0x30008", f"{img}@0x30000", "--base", base)
        self.check(name, want, out, 0 if got.returncode else 1)

    def test_refusals(self):
        self.refuse("xrefs refuses a --base value that is not an address",
                    "not an address", "a5=zzz")
        self.refuse("xrefs refuses a register that does not exist",
                    "N in 0-7", "a9=$30000")
        self.refuse("xrefs refuses a malformed --base",
                    "expected aN=ADDR", "nonsense")


class TestTables(Suite):
    """The tables against capstone, which is the only thing here that
    knows the whole opcode map."""

    @classmethod
    def setUpClass(cls):
        from capstone import CS_ARCH_M68K, CS_MODE_M68K_000, Cs
        cls.md = Cs(CS_ARCH_M68K, CS_MODE_M68K_000)
        cls.md.detail = True
        # Distinct filler, so an operand that reads an extension word
        # cannot be confused with one that does not.
        cls.filler = bytes.fromhex("00100020003000400050")
        # Pinned by observation, not by name: capstone's Python M68K_AM_*
        # values are not all aligned with what it reports
        # (M68K_AM_PCI_INDEX_BASE_DISP is 13, the observed mode is 12), so
        # a named constant here could silently compare against the wrong
        # form.
        cls.PCI_DISP = next(
            op.address_mode for op in
            next(cls.md.disasm(bytes.fromhex("4EBA0010"), 0x1000,
                               count=1)).operands)
        assert cls.PCI_DISP == 11, cls.PCI_DISP
        cls.ABS_LONG = next(
            op.address_mode for op in
            next(cls.md.disasm(bytes.fromhex("4EB900012345"), 0x1000,
                               count=1)).operands)

    @staticmethod
    def operands(ins):
        """`ins.operands`, or none.

        capstone raises rather than answering for an opword it decoded as
        data, and the attribute itself is what raises — so an unguarded
        read stops the sweep at the first one instead of skipping it.
        """
        from capstone import CsError
        try:
            return list(ins.operands)
        except CsError:
            return []

    def each_opword(self):
        from capstone import CsError
        for word in range(0x10000):
            try:
                yield word, next(self.md.disasm(
                    word.to_bytes(2, "big") + self.filler, 0x1000, count=1))
            except (StopIteration, CsError):
                continue      # capstone declines it: not an instruction

    def test_tables_cover_every_form_capstone_knows(self):
        from capstone import CsError
        from capstone.m68k import (M68K_AM_REGI_ADDR_DISP, M68K_OP_MEM,
                                   M68K_REG_A0)
        truth, named, pcrel, abs_truth = {}, {}, {}, {}
        for word, ins in self.each_opword():
            # Every operand read is guarded: capstone raises rather than
            # answering for an opword it decoded as data, and an
            # unguarded read stops the sweep at the first one.
            ops = self.operands(ins)
            try:
                regs = {op.mem.base_reg for op in ops
                        if op.type == M68K_OP_MEM
                        and op.address_mode == M68K_AM_REGI_ADDR_DISP}
            except CsError:
                regs = set()
            if regs:
                truth[word], named[word] = regs, ins.mnemonic
            for op in ops:
                try:
                    if op.type != M68K_OP_MEM:
                        continue
                    if op.address_mode == self.PCI_DISP:
                        pcrel[word] = ins.mnemonic
                    elif op.address_mode == self.ABS_LONG:
                        abs_truth[word] = ins.mnemonic
                except CsError:
                    pass

        problems = []
        # bftst is 68020 bitfield and cannot appear in a 68000 image, which
        # is this repository's whole scope.
        covered = set(xrefs.DATA_EA)   # dispatch is a view of this
        missed = sorted(w for w in set(truth) - covered
                        if not named[w].startswith("bf"))
        if missed:
            problems.append(
                f"{len(missed)} d16(An) opword(s) in no table, e.g. "
                + ", ".join(f"${w:04X} {named[w]}" for w in missed[:6]))
        # The other direction: an entry capstone calls invalid can only
        # ever match data, so it is a false-positive generator.
        extra = sorted(covered - set(truth))
        if extra:
            problems.append(
                f"{len(extra)} table entr(y/ies) are not instructions, e.g. "
                + ", ".join(f"${w:04X}" for w in extra[:6]))
        # ...and the tables must agree on WHICH register.
        for word, regs in truth.items():
            if word not in xrefs.DATA_EA:
                continue
            ours = {r for r, _, _, _ in xrefs.DATA_EA[word]}
            theirs = {r - M68K_REG_A0 for r in regs}
            if ours != theirs:
                problems.append(f"${word:04X} {named[word]}: table says "
                                f"{sorted(ours)}, capstone {sorted(theirs)}")
        pc_missed = sorted(w for w in set(pcrel) - set(xrefs.PCREL)
                           if not pcrel[w].startswith("bf"))
        if pc_missed:
            problems.append(
                f"{len(pc_missed)} d16(PC) opword(s) not in PCREL, e.g. "
                + ", ".join(f"${w:04X} {pcrel[w]}" for w in pc_missed[:6]))
        pc_extra = sorted(set(xrefs.PCREL) - set(pcrel))
        if pc_extra:
            problems.append(
                f"{len(pc_extra)} PCREL entr(y/ies) are not 68000 d16(PC)")
        # FORMS says where an absolute-long operand sits relative to its
        # opcode. The filler words are distinct, so the value capstone
        # reports identifies the distance it was read from: a hand-listed
        # version recorded `move.l d16(An),(abs).L` at 6 bytes when the
        # operand is at 4, and those writes reported as "data or table".
        AT = {0x00100020: 2, 0x00200030: 4, 0x00300040: 6}
        wrong, unseen = [], []
        seen = dict(self.each_opword())
        for word, entries in xrefs.FORMS.items():
            ins = seen.get(word)
            if ins is None:
                unseen.append(word)
                continue
            real = set()
            for op in self.operands(ins):
                try:
                    # An absolute long carries its value in `imm`.
                    if (op.type == M68K_OP_MEM
                            and op.address_mode == self.ABS_LONG):
                        real.add(AT.get(op.imm))
                except CsError:
                    pass
            claimed = {d for d, _ in entries}
            if real and not (claimed & real):
                wrong.append((word, sorted(claimed),
                              sorted(x for x in real if x)))
        if wrong:
            problems.append(
                f"{len(wrong)} FORMS distance(s) disagree with capstone, e.g. "
                + "; ".join(f"${w:04X} table {c} real {r}"
                            for w, c, r in wrong[:5]))
        if unseen:
            problems.append(
                f"{len(unseen)} FORMS entr(y/ies) are not instructions")
        # ...and every opcode that CAN name an absolute long must be in the
        # table. Checking only the entries present lets a whole family be
        # dropped without a word.
        abs_missed = sorted(
            w for w in set(abs_truth) - set(xrefs.FORMS)
            if not abs_truth[w].startswith(("bf", "tst", "cmpi")))
        if abs_missed:
            problems.append(
                f"{len(abs_missed)} abs.l opword(s) not in FORMS, e.g. "
                + ", ".join(f"${w:04X} {abs_truth[w]}"
                            for w in abs_missed[:6]))

        verdict = (f"d16(An) coverage exact over {len(truth)} opwords, "
                   f"d16(PC) over {len(pcrel)}, FORMS over "
                   f"{len(xrefs.FORMS)}"
                   if not problems else "\n".join(problems))
        self.check("the d16(An) tables cover every form capstone knows",
                   "coverage exact", verdict, 0 if not problems else 1)

    def test_condition_names_agree_with_capstone(self):
        """`CONDITIONS` is the last table here written by hand. Sixteen
        mnemonics indexed by the condition nibble, so a transposition is
        silent — a `bcc` reported where the binary branches on `bcs` reads
        as a fact about the code rather than about this list."""
        wrong = []
        for cond in range(16):
            word = 0x6000 | (cond << 8) | 0x04
            got = None
            for i in self.md.disasm(word.to_bytes(2, "big") + b"\x4e\x71" * 6,
                                    0x1000, count=1):
                got = i.mnemonic.split(".")[0]
            if got != xrefs.CONDITIONS[cond]:
                wrong.append(f"{cond:X}: ours {xrefs.CONDITIONS[cond]}, "
                             f"capstone {got}")
        verdict = (f"all {len(xrefs.CONDITIONS)} condition names agree with "
                   "capstone" if not wrong else "; ".join(wrong))
        self.check("the branch condition names agree with capstone",
                   "all 16 condition names agree", verdict,
                   0 if not wrong else 1)


class TestJmpOperand(Xrefs):

    def test_finds_the_jmp_operand(self):
        #   $31C00  jmp $31C10   4EF9 0003 1C10
        img = self.image("program.bin",
                         "4EF900031C1033FC0005000120004E714E75")
        got, out = self.ask("0x31C10", f"{img}@0x31C00")
        self.check("xrefs finds the jmp operand", "31C10", out,
                   got.returncode)
        self.check("xrefs states what it cannot see", "NOT covered", out,
                   got.returncode)


if __name__ == "__main__":
    unittest.main()
