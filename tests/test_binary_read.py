"""m68dis and ostraps, against fixtures whose bytes are the test.

Readable hex rather than a committed blob: what the instrument is supposed
to see is written where the assertion is.
"""

import unittest

from support import TOOLS, Suite, python

#   $31C00  jmp    $31C10        4E F9 0003 1C10
#   $31C06  move.w #5,$12000     33 FC 0005 0001 2000
#   $31C0E  nop                  4E 71
#   $31C10  rts                  4E 75
PROGRAM = bytes.fromhex("4EF900031C1033FC0005000120004E714E75")

#   $30000  move.w #$4A,-(a7)    another routine's push
#   $30004  rts                  the boundary a byte-scan walks past
#   $30006  trap   #$1           GEMDOS with NO push of its own
#   $30008  move.w #$8,-(a7)
#   $3000C  trap   #$e           XBIOS 8 = Floprd
#   $3000E  move.w #$4,-(a7)
#   $30012  trap   #$d           BIOS 4 = Rwabs
TRAPS = bytes.fromhex("3F3C004A4E754E413F3C00084E4E3F3C00044E4D")


class TestM68dis(Suite):

    def setUp(self):
        self.dir = self.tmp()
        self.bin = self.dir / "program.bin"
        self.bin.write_bytes(PROGRAM)
        self.spec = f"{self.bin}@0x31C00"

    def dis(self, *args):
        got = python(TOOLS / "m68dis.py", *args)
        return got, got.stdout + got.stderr

    def test_decodes(self):
        got, out = self.dis(self.bin, 0, 20, "0x31C00")
        self.check("m68dis decodes the jmp", "jmp", out, got.returncode)

    def test_a_68020_form_is_a_data_word(self):
        """Each of these is one long instruction to capstone in its 68000
        mode, so the `nop` after it moves with the size."""
        ask = ("import sys; sys.path.insert(0, sys.argv[1]); import m68dis\n"
               "b = bytes.fromhex(sys.argv[2])\n"
               "print(sorted(m68dis.starts_between(b, 0, 0, len(b)))[:2],"
               " m68dis.instruction_from(b, 0, 0))")
        for name, code in (
                ("a full-format index", "303001610001"),
                ("a scaled index", "30300400"),
                ("an index behind an immediate", "003000120200"),
                ("an index behind a register mask", "4CB000030200"),
                ("an index on a move's destination", "11BC00120200"),
                ("an index behind an absolute source", "21B90001E0000200"),
                ("a bftst", "E8D00000")):
            blob = bytes.fromhex(code + "4E71")
            word = f"dc.w ${code[:4].lower()}"
            self.bin.write_bytes(blob)
            got, out = self.dis(self.bin, 0, len(blob), "0x31C00")
            self.check(f"m68dis reads {name} only a 68020 has as data",
                       f"00031c00 {word} 00031c02",
                       " ".join(out[out.find("00031c00"):].split()),
                       got.returncode)
            got = python("-c", ask, TOOLS, blob.hex())
            self.check(f"...and the other two readers agree on {name}",
                       f"[0, 2] {word}", got.stdout + got.stderr,
                       got.returncode)

    def test_what_capstone_reads_as_something_else(self):
        """Each form with two words after it, so that a reading taken from
        what follows shows."""
        ask = ("import sys; sys.path.insert(0, sys.argv[1])\n"
               "from m68dis import _CS\nfrom ostraps import decode\n"
               "forms = ((0x8108, 8, 2, 'sbcd.b', '-(a{y}), -(a{x})'),\n"
               "         (0xE030, 8, 2, 'roxr.b', 'd{x}, d{y}'),\n"
               "         (0x013C, 1, 4, 'btst.b', 'd{x}, #$5'))\n"
               "wrong = []\n"
               "for first, low, size, name, ops in forms:\n"
               "    for x in range(8):\n"
               "        for y in range(low):\n"
               "            for after in ('7000', '00000005'):\n"
               "                code = ((first | x << 9 | y).to_bytes(2, 'big')\n"
               "                        + bytes.fromhex('0005' * (size == 4)\n"
               "                                        + after + '4E75'))\n"
               "                got = [(i.size, i.mnemonic, i.op_str)\n"
               "                       for i in decode(_CS, code, 0)]\n"
               "                want = (size, name, ops.format(x=x, y=y))\n"
               "                if got[0] != want or got[-1][1] != 'rts' \\\n"
               "                        or len(got) != 3:\n"
               "                    wrong.append(got)\n"
               "print('wrong:', len(wrong), 'of 272', wrong[:1])")
        got = python("-c", ask, TOOLS)
        self.check("the decoder gives sbcd -(Ay),-(Ax), roxr.b Dn,Dm and "
                   "btst Dn,#imm as a 68000 has them, whatever follows",
                   "wrong: 0 of 272", got.stdout + got.stderr,
                   got.returncode)
        ask = ("import sys; sys.path.insert(0, sys.argv[1])\n"
               "from ostraps import misread\n"
               "want = {f | x << 9 | y for f, low in ((0x8108, 8),\n"
               "        (0xE030, 8), (0x013C, 1))\n"
               "        for x in range(8) for y in range(low)}\n"
               "got = {w for w in range(0x10000)\n"
               "       if misread(w.to_bytes(2, 'big') + bytes(8), 0)}\n"
               "print('caught:', len(got), 'others:', len(got ^ want))")
        got = python("-c", ask, TOOLS)
        self.check("...and gives no other first word a reading of its own",
                   "caught: 136 others: 0", got.stdout + got.stderr,
                   got.returncode)
        self.bin.write_bytes(bytes.fromhex(
            "870A7000" "C30A" "8300" "E230" "E290" "033CFF1F" "03380040"
            "4E75" "033C"))
        got, out = self.dis(self.bin, 0, 24, "0x31C00")
        self.check("m68dis lists each so, at its address, and leaves the "
                   "forms beside them as they are",
                   "00031c00 sbcd.b -(a2), -(a3) / 00031c02 moveq #$0, d0 / "
                   "00031c04 abcd.b -(a2), -(a1) / 00031c06 sbcd.b d0, d1 / "
                   "00031c08 roxr.b d1, d0 / 00031c0a roxr.l #$1, d0 / "
                   "00031c0c btst.b d1, #$1f / 00031c10 btst.l d1, $40.w / "
                   "00031c14 rts / 00031c16 btst.b d1, #$0",
                   " / ".join(" ".join(line.split())
                              for line in out.split("\n")
                              if line.startswith("00031c")), got.returncode)
        ask = ("import sys; sys.path.insert(0, sys.argv[1])\n"
               "from m68dis import _CS\nfrom ostraps import decode\n"
               "for code in ('4E71033C', '4E71E2304E71033C00054E75'):\n"
               "    print([(i.address, i.size) for i in decode(\n"
               "        _CS, bytes.fromhex(code), 0x100)])")
        got = python("-c", ask, TOOLS)
        self.check("the decoder gives an instruction that the bytes end "
                   "inside the bytes that are left, and no more",
                   "[(256, 2), (258, 2)]\n", got.stdout + got.stderr,
                   got.returncode)
        self.check("...and each instruction that it reads its own way the "
                   "address it stands at",
                   "[(256, 2), (258, 2), (260, 2), (262, 4), (266, 2)]",
                   got.stdout + got.stderr, got.returncode)

    def test_a_68000_index_is_still_read(self):
        """A brief extension word keeps its size, whatever comes before."""
        self.bin.write_bytes(bytes.fromhex(
            "30300010" "003000120010" "4CB000030010" "11BC00121010"
            "4E730100" "4EB00010" "4E71"))
        got, out = self.dis(self.bin, 0, 32, "0x31C00")
        self.check("m68dis reads every brief index and an rte before data",
                   "move.w ori.b movem.w move.b rte btst.l jsr nop",
                   " ".join(line.split()[1] for line in out.split("\n")
                            if line.startswith("00031c")), got.returncode)

    def test_refuses_a_disagreeing_pair(self):
        """The two-number form is what let a routine be cited ten bytes
        off: an offset and a base that disagree produce correct code at
        wrong addresses, which decodes cleanly and reads as consistent.

        A NONZERO offset, so the derived address differs from the load
        address — at offset 0 the two coincide and this cannot fail for
        the property it is named after."""
        got, out = self.dis(self.bin, "0x10", 4, "0x99999",
                            "--images", self.spec)
        status = 0 if got.returncode else 1
        self.check("m68dis refuses an offset and base that disagree",
                   "not $99999", out, status)
        self.check("and says which address the offset really is",
                   "is address $31C10", out, status)

    def test_refuses_an_unparseable_images(self):
        """A check that switches itself off on a typo is worse than no
        check: the listing looks exactly as it did on the day it went
        wrong."""
        got, _ = self.dis(self.bin, 0, 8, "0x99999", "--images", "nosuchspec")
        self.check("m68dis refuses an --images it cannot parse",
                   "refused", self.refused(got))

    def test_refuses_an_absent_image(self):
        """The subtler half: a spec that parses but names a file that is
        not there. `load_images` skips it with a note and carries on, which
        would leave the base check quietly off."""
        got, _ = self.dis(self.bin, 0, 8, "0x99999",
                          "--images", f"{self.dir / 'absent.bin'}@0x31C00")
        self.check("m68dis refuses an --images that is not there",
                   "refused", self.refused(got))

    def test_says_when_it_could_not_check(self):
        """Two free numbers and nothing to reconcile them: the tool has to
        say the check did not run."""
        got, _ = self.dis(self.bin, 0, 8, "0x99999")
        self.check("m68dis says when it could not check a base",
                   "taken on trust", got.stderr, got.returncode)

    def test_refuses_at_beside_a_positional(self):
        got, _ = self.dis(self.bin, "--at", "0x31C00", "--images", self.spec)
        self.check("m68dis refuses --at beside a positional file",
                   "refused", self.refused(got))

    def test_at_names_the_image(self):
        """`--at` leaves no filename on the command line, so it has to name
        the bytes it answered with — this output becomes citations."""
        got, out = self.dis("--at", "0x31C10", "--length", 4,
                            "--images", self.spec)
        self.check("m68dis --at names the image it resolved",
                   "program.bin @ $31C00", out, got.returncode)
        self.check("m68dis --at derives the offset from the load address",
                   "00031c10  rts", out, got.returncode)

    def test_refuses_an_address_two_images_hold(self):
        got, out = self.dis("--at", "0x31C10", "--images", self.spec,
                            self.spec)
        self.check("m68dis --at refuses an address two images hold",
                   "is in more than one image", out,
                   0 if got.returncode else 1)
        self.check("...and says what a campaign does about it",
                   "a base of its own", out)
        got, out = self.dis("--at", "0x31C10", "--images", self.spec,
                            "--images", self.spec)
        self.check("...and where each is given by an --images of its own",
                   "is in more than one image", out,
                   0 if got.returncode else 1)

    def test_derives_a_missing_base(self):
        got, out = self.dis(self.bin, "0x10", 4, "--images", self.spec)
        self.check("m68dis derives a missing base from the manifest",
                   "00031c10", out, got.returncode)


class TestOstraps(Suite):
    """The bug these retire: a backward byte-scan for `3F3C` crosses the
    `rts` and answers with a push belonging to the routine before."""

    def setUp(self):
        self.dir = self.tmp()
        self.traps = self.dir / "traps.bin"
        self.traps.write_bytes(TRAPS)

    def test_names_calls_and_refuses_to_cross_a_boundary(self):
        got = python(TOOLS / "ostraps.py", "--images",
                     f"{self.traps}@0x30000")
        out = got.stdout + got.stderr
        self.check("ostraps names a direct XBIOS call", "XBIOS  Floprd",
                   out, got.returncode)
        self.check("ostraps names a BIOS call", "BIOS   Rwabs",
                   out, got.returncode)
        self.check("ostraps reports a trap with no push as thunked",
                   "GEMDOS THUNKED", out, got.returncode)
        # The byte-scan's answer, which must not appear: it belongs to the
        # routine above the rts.
        self.check("ostraps does not read a push across a boundary", "none",
                   "leaked" if "Mshrink" in out else "none")

    def test_reads_the_image_of_every_images(self):
        """The trap is in the first image alone: a second `--images` that
        takes its place leaves a report with no call and no error."""
        empty = self.dir / "empty.bin"
        empty.write_bytes(bytes.fromhex("4E714E75"))
        got = python(TOOLS / "ostraps.py", "--images",
                     f"{self.traps}@0x30000", "--images", f"{empty}@0x40000")
        self.check("ostraps reads the image of every --images",
                   "XBIOS  Floprd", got.stdout + got.stderr, got.returncode)

    def test_a_push_read_through_data_names_nothing(self):
        """`move.w #8,-(a7)`, the word, a `nop`, then the trap. A line-A
        word is a call an ST makes, so the push still reaches the trap."""
        for name, word, named in (
                ("a form only a 68020 has", "E8D00010", False),
                ("a word nothing decodes", "FFFF", False),
                ("a line-A call", "A00A", True)):
            blob = self.tmp() / "data.bin"
            code = bytes.fromhex("3F3C0008" + word + "4E714E4E4E71")
            blob.write_bytes(code)
            got = python(TOOLS / "ostraps.py", "--images", f"{blob}@0x30000")
            self.check(f"ostraps judges a push behind {name}",
                       "Floprd" if named else "THUNKED",
                       got.stdout + got.stderr, got.returncode)
            got = python(TOOLS / "m68dis.py", blob, 0, len(code), "0x30000")
            self.check(f"...and m68dis agrees behind {name}",
                       "; Floprd" if named else "; XBIOS",
                       got.stdout + got.stderr, got.returncode)

    def test_the_tables_are_the_ST_s_exactly(self):
        """Both edges are load-bearing: a number missing from the ST set
        reads as a call nobody makes, and a number named for a machine
        never measured against reads as fact. The whole key set is
        asserted rather than a sample, because a sample cannot see an
        omission."""
        got = python("-c", f"""
import sys
sys.path.insert(0, {str(TOOLS)!r})
import ostraps
ST = [0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A,
      0x0B, 0x0E, 0x10, 0x11, 0x12, 0x13, 0x14, 0x19, 0x1A, 0x20, 0x2A,
      0x2B, 0x2C, 0x2D, 0x2F, 0x30, 0x31, 0x36, 0x39, 0x3A, 0x3B, 0x3C,
      0x3D, 0x3E, 0x3F, 0x40, 0x41, 0x42, 0x43, 0x45, 0x46, 0x47, 0x48,
      0x49, 0x4A, 0x4B, 0x4C, 0x4E, 0x4F, 0x56, 0x57]
# 41 and 64 are not contiguous with the rest, and that is the measured
# shape: TOS 1.04 dispatches those two and stubs every other entry from
# 40 up. A range() here would name two dozen calls the ROM does not have.
print("gemdos=%s bios=%s xbios=%s" % (
    sorted(ostraps.GEMDOS) == ST,
    sorted(ostraps.BIOS) == list(range(12)),
    sorted(ostraps.XBIOS) == list(range(40)) + [41, 64]))
print("later=%s" % ([ostraps.named("GEMDOS", n) for n in (0x15, 0x44, 0x60)]
                    + [ostraps.named("XBIOS", n) for n in (40, 42)]))
""")
        out = got.stdout + got.stderr
        self.check("ostraps covers the ST's calls exactly",
                   "gemdos=True bios=True xbios=True", out, got.returncode)
        # $15 Srealloc and $44 Mxalloc are assigned GEMDOS numbers no ST
        # dispatches, and XBIOS 40 and 42 are the ROM's stub — all must
        # report unnamed rather than be named from a machine nothing here
        # has measured.
        self.check("ostraps leaves a stubbed or later call unnamed",
                   "later=['$15 unnamed', '$44 unnamed', '$60 unnamed', "
                   "'$28 unnamed', '$2A unnamed']", out, got.returncode)

    def test_callers_reports_an_absence(self):
        """`--callers` is the half that emits citations. The entry IS found
        — the instruction after the rts — and nothing reaches it, so it
        must report an absence rather than invent a caller."""
        got = python(TOOLS / "ostraps.py", "--images",
                     f"{self.traps}@0x30000", "--callers")
        out = got.stdout + got.stderr
        self.check("ostraps finds the stub entry after a boundary",
                   "stub entry $30006", out, got.returncode)
        self.check("ostraps reports no caller rather than inventing one",
                   "no caller reaches it", out, got.returncode)

    def test_admits_an_unknown_entry(self):
        """When the window shows no routine end at all the entry is
        unknown. The available fallback is the window's first instruction —
        trap minus the lookback, never a routine start."""
        nopad = self.dir / "nopad.bin"
        nopad.write_bytes(bytes.fromhex("4E71") * 40 + bytes.fromhex("4E41"))
        got = python(TOOLS / "ostraps.py", "--images", f"{nopad}@0x40000",
                     "--callers")
        self.check("ostraps admits when a stub entry is unknown",
                   "not identified", got.stdout + got.stderr, got.returncode)


if __name__ == "__main__":
    unittest.main()
