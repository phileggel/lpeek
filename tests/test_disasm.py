"""`citecheck --disasm`: the instruction beside a citation, and its limits.

Its own campaign, because it needs `images` entries with real bytes —
the shared fixture elsewhere declares `ranges`, which is precisely the
case with nothing to read.

The five images are sized to the pad, which is the whole subject: capstone
invents the operands it cannot fetch **and** under-reports the size, so an
overrun cannot be found afterwards. A confident wrong instruction is worse
than no instruction.
"""

import shutil
import unittest

from support import KIT, Suite

PROJECT = ('{"rule_paths": ["src/game/"], '
           '"comment_sources": [["src/game/*.py", ["#"]]]}\n')
MANIFEST = ('{"images": ["re/img.bin@0x31000", "re/trunc.bin@0x32000",\n'
            '  "re/spare.bin@0x33000", "re/long.bin@0x34000",\n'
            '  "re/longest.bin@0x35000"]}\n')

IMAGES = {
    # 33FC 0777 FFFF 8240 = move.w #$777,$ffff8240.l, at $31000.
    "img.bin": bytes.fromhex("33FC" "0777" "FFFF" "8240") + b"\x4e\x71" * 8,
    # Eight bytes of a ten-byte instruction, `move.l #imm,(abs).l`: the
    # last two are past the end, so capstone fills them from nothing and
    # reports the size short.
    "trunc.bin": bytes.fromhex("23FC" "1111" "2222" "0003"),
    # Eleven bytes beginning with a two-byte instruction: near the end,
    # and complete, so nothing about it is in doubt.
    "spare.bin": bytes.fromhex("4E71") + b"\x00" * 9,
    # A memory-to-memory move whose source takes the 68020's full-format
    # extension word, which capstone reads as one sixteen-byte
    # instruction. No 68000 program holds it, so it is data.
    "long.bin": bytes.fromhex("11B0" "0133" "2122" "2324" "2526" "2728"
                              "1112" "1314") + b"\x4e\x71" * 8,
    # A 68000's longest, ten bytes. A shorter pad reads part of it and
    # prints a different instruction.
    "longest.bin": bytes.fromhex(
        "23FC" "11112222" "00033344") + b"\x4e\x71" * 8,
}


class Disasm(Suite):

    def seeded(self, manifest=MANIFEST):
        camp = self.campaign(project=PROJECT, images=manifest)
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        for name, blob in IMAGES.items():
            (camp.state / name).write_bytes(blob)
        camp.write("src/game/r.py", "x = 1\n")
        camp.commit("seed")
        return camp

    def after(self, out, marker):
        """The line under the one naming `marker`, which is where the
        reading goes."""
        lines = out.splitlines()
        for n, line in enumerate(lines):
            if marker in line and n + 1 < len(lines):
                return lines[n + 1]
        return ""


class TestDisasmReading(Disasm):

    def test_it_reads_the_instruction_and_says_when_it_cannot(self):
        camp = self.seeded()
        # One address with bytes behind it, one that is a legal citation
        # with none: $FFFF8240 is a hardware register, in MACHINE and in
        # no image.
        camp.append("src/game/r.py",
                    "y = 2  # $00031000 sets the palette\n"
                    "w = 4  # $ffff8240 is the register\n")
        got, out = camp.tool("citecheck.py", "--disasm")
        self.check("citecheck --disasm reads the instruction at a cited "
                   "address", "move.w #$777, $ffff8240.l", out,
                   got.returncode)
        self.check("...and says so when no image covers one",
                   "(no image covers this address)", out, got.returncode)
        # Without the flag the report is what it always was: the addition
        # is opt-in, so a campaign's existing output does not move under
        # it.
        _, plain = camp.tool("citecheck.py")
        self.check("...and prints none of it unasked",
                   "QUIET-WITHOUT-THE-FLAG",
                   "DISASSEMBLED-UNASKED" if "move.w" in plain
                   else "QUIET-WITHOUT-THE-FLAG")

    def test_it_reads_no_image_where_two_hold_the_address(self):
        """The first image's instruction reads as well as the right one."""
        camp = self.seeded('{"images": ["re/longest.bin@0x31000",\n'
                           '  "re/img.bin@0x31000", "re/spare.bin@0x33000"]}')
        camp.append("src/game/r.py",
                    "y = 2  # $00031000 sets the palette\n"
                    "z = 3  # $00033000 does nothing\n")
        _, out = camp.tool("citecheck.py", "--disasm")
        self.check("citecheck --disasm reads neither of two images that hold "
                   "an address", "(in more than one image: longest.bin, "
                   "img.bin)", self.after(out, "$00031000"))
        self.check("...and still reads the address one image holds", "nop",
                   self.after(out, "$00033000"))

    def test_the_ledger_holds_the_address_and_not_the_reading(self):
        """The text is derivable from the image and the address. A
        campaign that re-dumps its image would find a stored copy
        describing bytes it no longer has."""
        camp = self.seeded()
        camp.append("src/game/r.py", "y = 2  # $00031000 sets the palette\n")
        camp.commit("cite")
        camp.tool("citecheck.py", "--disasm", "--record", "HEAD")
        led = (camp.state / "verified.json").read_text()
        if "move.w" in led or "ffff8240.l" in led:
            v = "BANKED-THE-DISASSEMBLY"
        elif "$00031000" in led:
            v = "BANKED-THE-ADDRESS-ALONE"
        else:
            v = f"BANKED-NOTHING: {led.strip()}"
        self.check("...and banks the address without the reading",
                   "BANKED-THE-ADDRESS-ALONE", v)
        # Settled addresses are not re-read: the cost is new work only,
        # which is what keeps the flag usable on a tree with four figures
        # of citations.
        _, out = camp.tool("citecheck.py", "--disasm", "HEAD")
        if "move.w" in out:
            v = "RE-READ-A-SETTLED-ADDRESS"
        elif "SETTLED" in out:
            v = "LEFT-SETTLED-ALONE"
        else:
            v = f"SAID-SOMETHING-ELSE: {out}"
        self.check("...and does not re-read what the ledger settled",
                   "LEFT-SETTLED-ALONE", v)


class TestPadEdges(Disasm):
    """A reading that cannot be checked has to say so."""

    def test_a_reading_the_image_is_too_short_to_settle(self):
        camp = self.seeded()
        camp.append("src/game/r.py",
                    "v = 5  # $00031016 is the last word of the image\n")
        _, out = camp.tool("citecheck.py", "--disasm")
        if "operands past it are invented" in out:
            v = "SAID-IT-COULD-NOT-BE-SURE"
        elif "$00031016" in out:
            v = "READ-IT-WITH-NO-CAVEAT"
        else:
            v = f"DID-NOT-REPORT-IT: {out}"
        self.check("...and marks a reading the image is too short to settle",
                   "SAID-IT-COULD-NOT-BE-SURE", v)

    def test_the_two_edges_of_the_caveat(self):
        """The first is ten bytes out of an eight-byte image, so its
        operands are partly invented. The second is
        complete with nine bytes to spare, and captioning it would teach a
        reader to skip the caption."""
        camp = self.seeded()
        camp.append("src/game/r.py",
                    "p = 6  # $00032000 runs past the end of its image\n"
                    "q = 7  # $00033000 is complete, near the end\n")
        _, out = camp.tool("citecheck.py", "--disasm")
        near = self.after(out, "$00032000")
        self.check("...and marks one the decoder reads past the end of",
                   "MARKED-THE-OVERRUN",
                   "MARKED-THE-OVERRUN"
                   if "operands past it are invented" in near
                   else f"MISSED-IT: {near}")
        far = self.after(out, "$00033000")
        if "operands past it are invented" in far:
            v = "CAPTIONED-A-COMPLETE-READING"
        elif "nop" in far:
            v = "LEFT-THE-COMPLETE-ONE-PLAIN"
        else:
            v = f"SAID-SOMETHING-ELSE: {far}"
        self.check("...and leaves a complete reading uncaptioned",
                   "LEFT-THE-COMPLETE-ONE-PLAIN", v)

    def test_a_68020_form_is_data(self):
        """Printed as an instruction, it is good evidence of a table that
        reads like code."""
        camp = self.seeded()
        camp.append("src/game/r.py",
                    "r = 8  # $00034000 is one long instruction\n")
        got, out = camp.tool("citecheck.py", "--disasm")
        self.check("...and reads a word only a 68020 decodes as data",
                   "dc.w $11b0", out, got.returncode)

    def test_the_decoders_own_longest(self):
        """Which is what sets the pad: a shorter one truncates this
        mid-image and prints a complete-looking instruction."""
        camp = self.seeded()
        camp.append("src/game/r.py",
                    "u = 11  # $00035000 is the decoder longest\n")
        got, out = camp.tool("citecheck.py", "--disasm")
        self.check("...and reads the decoder's own longest instruction whole",
                   "move.l #$11112222, $33344.l", out, got.returncode)

    def test_the_last_byte_of_an_image_is_covered_by_it(self):
        """Saying otherwise sends a reader to fix a manifest that is
        already right."""
        camp = self.seeded()
        camp.append("src/game/r.py",
                    "s = 9  # $00031017 is the last byte of its image\n")
        _, out = camp.tool("citecheck.py", "--disasm")
        last = self.after(out, "$00031017")
        if "no image covers" in last:
            v = "CALLED-A-COVERED-ADDRESS-UNCOVERED"
        elif "too little after it to decode" in last:
            v = "SAID-WHICH-IMAGE-AND-WHY"
        else:
            v = f"SAID-SOMETHING-ELSE: {last}"
        self.check("...and a covered address with no room to decode says so",
                   "SAID-WHICH-IMAGE-AND-WHY", v)

    def test_a_manifest_of_ranges_alone_still_answers(self):
        """A campaign citing segments it has never dumped. Every such
        citation is legal with nothing to read at it, which is an answer
        rather than a failure; an empty-list fallback inside `load_images`
        turns it into one by going back to the manifest for a key that is
        not there, and the report dies half-written."""
        camp = self.seeded(manifest='{"ranges": ["$50000..$50FFF"]}\n')
        camp.append("src/game/r.py",
                    "t = 10  # $00050100 is in a segment nobody dumped\n")
        got, out = camp.tool("citecheck.py", "--disasm")
        if got.returncode == 0 and "no image covers this address" in out:
            v = "ANSWERED-NO-IMAGE"
        elif got.returncode == 0:
            v = f"SAID-SOMETHING-ELSE: {' '.join(out.split())}"
        else:
            v = f"EXIT-{got.returncode}: {' '.join(out.split()[-12:])}"
        self.check("...and a manifest of ranges alone still answers",
                   "ANSWERED-NO-IMAGE", v)


if __name__ == "__main__":
    unittest.main()
