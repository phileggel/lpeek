"""The `.idx` contract, and that one module owns it.

These run in-process rather than through a subprocess: the assertion that
matters most is an identity — `framediff.screen is screen` — and that is
not observable from outside.
"""

import sys
import unittest

from support import KIT, Suite

sys.path.insert(0, str(KIT))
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


if __name__ == "__main__":
    unittest.main()
