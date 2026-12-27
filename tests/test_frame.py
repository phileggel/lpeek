"""The `.idx` contract, and that one module owns it.

These run in-process rather than through a subprocess: the assertion that
matters most is an identity — `framediff.screen is screen` — and that is
not observable from outside.
"""

import struct
import sys
import unittest
import zlib

from support import TOOLS, Suite, python

sys.path.insert(0, str(TOOLS))
import framediff  # noqa: E402
import screen  # noqa: E402


class TestScreen(Suite):

    def test_planar_to_idx_to_png(self):
        """A round trip through the contract: four bitplanes in, indices
        and a palette out, PNG at the end.

        Exactly one plane is set, so the bit is weighted as well as
        present: setting all four would make pixel 0 index 15 under any
        permutation of the planes, and the classic bitplane bug — the
        weighting reversed — would pass.
        """
        tmp = self.tmp()
        frame = bytearray(160 * screen.H)
        frame[1 * 2] = 0x80             # plane 1 only, so pixel 0 is index 2
        regs = bytearray(32)
        regs[4], regs[5] = 0x07, 0x77   # palette entry 2 is $777, white

        pixels, palette = screen.planar_to_indexed(frame, regs)
        self.assertEqual(pixels[0], 2)
        self.assertEqual(pixels[1], 0)
        self.assertEqual(palette[2], 0x777)

        screen.write_idx(tmp / "f.idx", pixels, palette)
        back, pal = screen.load_idx(tmp / "f.idx")
        self.assertEqual(back, pixels, "indices did not survive the round trip")
        self.assertEqual(bytes(pal[6:9]), b"\x07\x07\x07")

        screen.idx_to_png(tmp / "f.idx", tmp / "f.png")
        head = (tmp / "f.png").read_bytes()[:8]
        self.check("screen survives planar -> idx -> png", "ok",
                   "ok" if head == b"\x89PNG\r\n\x1a\n" else f"not a PNG: {head!r}")


class TestFramediff(Suite):

    def test_reads_the_contract_through_screen(self):
        """Not "the same values" — the same module. Two copies with
        identical bodies pass any behavioural check on the day they are
        written, which is exactly how these two came to be duplicated
        (#7)."""
        tmp = self.tmp()
        self.assertIs(framediff.screen, screen,
                      "framediff carries its own .idx reader")
        self.assertEqual((framediff.W, framediff.H), (screen.W, screen.H))

        # ...and it still works end to end, over frames screen.py wrote.
        a = bytearray(screen.W * screen.H)
        palette = [0] * 16
        palette[3] = 0x700
        screen.write_idx(tmp / "fa.idx", bytes(a), palette)
        a[screen.W * 10 + 5] = 3
        screen.write_idx(tmp / "fb.idx", bytes(a), palette)
        framediff.main(tmp / "fa.idx", tmp / "fb.idx", tmp / "fd.png")
        head = (tmp / "fd.png").read_bytes()[:8]
        self.check("framediff reads the .idx contract through screen", "ok",
                   "ok" if head == b"\x89PNG\r\n\x1a\n" else "no PNG")


SHOWN = (320, 200, 4, 3, 0, 0, 0)       # the header `capture` writes


def captured(pixels, palette, header=SHOWN, colours=None, filtered=0,
             lines=200, packed=None, more=b""):
    """A PNG as hatarigato's `capture` writes it, or off by what is given."""
    def chunk(tag, held):
        return (struct.pack(">I", len(held)) + tag + held
                + struct.pack(">I", zlib.crc32(tag + held)))

    rows = b"".join(
        bytes([filtered if y == 7 else 0]) + bytes(
            pixels[y * 320 + x] << 4 | pixels[y * 320 + x + 1]
            for x in range(0, 320, 2)) for y in range(lines))
    if colours is None:
        colours = bytes((c >> shift & 7) * 255 // 7
                        for c in palette for shift in (8, 4, 0))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", *header))
            + chunk(b"PLTE", colours) + chunk(b"IDAT", packed or zlib.compress(rows))
            + (chunk(b"tEXt", more) if more else b"")
            + chunk(b"IEND", b""))


class TestFramediffPng(Suite):

    PALETTE = [n * 0x111 & 0x777 for n in range(15)] + [0x052]

    def setUp(self):
        self.d = self.tmp()
        # Every colour number, each beside every other.
        self.a = bytes((x * 7 + y * 3 + x * y) % 16
                       for y in range(200) for x in range(320))
        b = bytearray(self.a)
        for at in (0, 1, 320 * 77 + 160, 320 * 199 + 319):
            b[at] ^= 5
        self.b = bytes(b)
        screen.write_idx(self.d / "a.idx", self.a, self.PALETTE)
        screen.write_idx(self.d / "b.idx", self.b, self.PALETTE)

    def diff(self, a, b, *masks):
        """The report and the picture of the differences."""
        out = self.d / "out.png"
        if out.exists():
            out.unlink()
        got = python(TOOLS / "framediff.py", self.d / a, self.d / b, out, *masks)
        return got, out.read_bytes() if out.exists() else None

    def test_a_png_says_what_its_idx_says(self):
        (self.d / "a.png").write_bytes(captured(self.a, self.PALETTE))
        (self.d / "b.png").write_bytes(captured(self.b, self.PALETTE))
        want, picture = self.diff("a.idx", "b.idx")
        self.check("framediff finds the differences of two .idx",
                   "4 differing pixels of 64000", want.stdout, want.returncode)
        for a, b in (("a.png", "b.idx"), ("a.idx", "b.png"),
                     ("a.png", "b.png")):
            got, drawn = self.diff(a, b)
            same = got.stdout == want.stdout and drawn == picture
            self.check(f"framediff says the same of {a} and {b}", "THE-SAME",
                       "THE-SAME" if same else got.stdout + got.stderr,
                       got.returncode)

    def test_a_png_is_told_by_its_bytes_too(self):
        (self.d / "a").write_bytes(captured(self.a, self.PALETTE))
        got, _ = self.diff("a", "b.idx")
        self.check("framediff reads a PNG under any name",
                   "4 differing pixels", got.stdout, got.returncode)
        (self.d / "a").write_bytes(b"\x88PNG" + bytes(500))
        got, _ = self.diff("a", "b.idx")
        self.check("framediff refuses a file too short for a frame",
                   "it is no frame", got.stderr, 0 if got.returncode else 1)

    def test_a_png_numbered_anew_is_said(self):
        """The same picture, its colours in another order: no mark is left
        in the file, and only the palette tells."""
        turned = bytes(15 - n for n in self.a)
        palette = self.PALETTE[::-1]
        (self.d / "again.png").write_bytes(captured(turned, palette))
        got, _ = self.diff("again.png", "a.idx")
        self.check("framediff says that a PNG has another palette",
                   "the palettes differ", got.stdout, got.returncode)
        got, _ = self.diff("a.idx", "again.png")
        self.check("...on either side", "the palettes differ", got.stdout,
                   got.returncode)
        screen.write_idx(self.d / "pulse.idx", self.a, palette)
        got, _ = self.diff("pulse.idx", "a.idx")
        self.check("...and says nothing of it for two .idx", "QUIET",
                   "QUIET" if got.stdout.startswith("0 differing")
                   else got.stdout, got.returncode)

    def test_what_it_says_of_two_idx(self):
        got, _ = self.diff("a.idx", "b.idx", "0,0,8,8")
        self.check("framediff says of two .idx what it did", "AS-BEFORE",
                   "AS-BEFORE" if got.stdout == (
                       "2 differing pixels of 64000 (0.00%)\n"
                       "  text row  9: cols 20..20 (1 cells, 1px)\n"
                       "  text row 24: cols 39..39 (1 cells, 1px)\n"
                       f"wrote {self.d / 'out.png'}\n") else got.stdout,
                   got.returncode)

    def test_any_other_png_is_refused(self):
        whole = captured(self.a, self.PALETTE)
        damaged = bytearray(whole)
        damaged[200] ^= 1
        for what, data, why in (
                ("with no colour numbers",
                 captured(self.a, self.PALETTE, (320, 200, 8, 2, 0, 0, 0)),
                 "is not 320x200 with a colour number"),
                ("of another size",
                 captured(self.a, self.PALETTE, (320, 170, 4, 3, 0, 0, 0)),
                 "is not 320x200 with a colour number"),
                ("cut short", whole[:-20], "cut short or damaged"),
                ("cut between two chunks", whole[:-12],
                 "cut short or damaged"),
                ("with pixels that do not unpack",
                 captured(self.a, self.PALETTE, packed=b"no zlib"),
                 "pixels cannot be read"),
                ("with a chunk `capture` does not write",
                 captured(self.a, self.PALETTE, more=b"by=another"),
                 "it holds other chunks"),
                ("cut inside its first bytes", whole[:5], "is no PNG"),
                ("with a damaged byte", bytes(damaged),
                 "cut short or damaged"),
                ("with lines missing",
                 captured(self.a, self.PALETTE, lines=199),
                 "does not hold all its lines"),
                ("with a filtered line",
                 captured(self.a, self.PALETTE, filtered=1),
                 "lines are filtered"),
                ("with colours an ST has not",
                 captured(self.a, self.PALETTE, colours=bytes(47) + b"\x80"),
                 "not sixteen colours of the ST"),
                ("with fewer colours",
                 captured(self.a, self.PALETTE, colours=bytes(45)),
                 "not sixteen colours of the ST")):
            (self.d / "bad.png").write_bytes(data)
            got, drawn = self.diff("bad.png", "b.idx")
            self.check(f"framediff refuses a PNG {what}", why, got.stderr,
                       0 if got.returncode and drawn is None
                       and not got.stdout else 1)


if __name__ == "__main__":
    unittest.main()
