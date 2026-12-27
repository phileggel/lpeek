"""`placeholders.py`: how much of a module is still a seeded `dc.b`.

The figure is a transcription measure, and every way it can be wrong is
silent in the same direction — a rule that misses a placeholder line
reports those bytes as decoded, so a module reads as further along than
anybody has read it.

The counts here are asserted exactly rather than as "some": a line that
changes sides changes the number by its own length, which is the whole
failure and is invisible in a check that only asks for a percentage.
"""

import unittest

from support import TOOLS, Suite, python

# Line 4 is four placeholder bytes, line 5 two in the `+$` form, line 6 a
# table somebody classified, and line 7 the alignment case — two spaces
# after the semicolon, so the rule declines it and it must be named rather
# than counted as decoded.
SRC = ("\tsection\ttext\n"
       "start:\n"
       "\tmove.w\t#1,d0\t\t; $001000\n"
       "\tdc.b\t$01,$02,$03,$04\t; $001004\n"
       "\tdc.b\t$05,$06\t; +$001008\n"
       "\tdc.b\t$07,$08\t; the mode table, classified\n"
       "\tdc.b\t$09,$0A\t;  $00100C\n")

PLACEHOLDER = 6      # lines 4 and 5, by their bytes
DECLINED = 7         # the line the rule declines, by number

# Four ways of seeding that the placeholder rule cannot see, each mixed
# with a line it can. The mixture is the point: a whole-file check is
# satisfied by the one line that matches and says nothing about the four
# that do not, so those bytes go to the decoded side in silence.
MIXED = {
    "a label ahead of the directive": "lbl:\tdc.b\t$DE,$AD\t; $001000\n",
    "the address ahead of the bytes": "00001000  dc.b $DE,$AD\t; $001000\n",
    "the directive in capitals": "\tDC.B\t$DE,$AD\t; $001000\n",
    "lowercase hex": "\tdc.b\t$de,$ad\t; $001000\n",
}
SEEN = "\tdc.b\t$01,$02\t; $001002\n"

# The header every seeded module carries. It is prose about `dc.b`, not a
# `dc.b`, and a rule reading whole lines calls it a data line — on a
# finished module, which is the one moment the reading is acted on.
HEADER = "; Every byte still in dc.b is unread; seeded from $001000 up.\n"


class Placeholders(Suite):

    def built(self, original=b"0123456789"):
        d = self.tmp()
        (d / "m.s").write_text(SRC)
        (d / "orig.bin").write_bytes(original)
        return d

    def measure(self, d, *args):
        got = python(TOOLS / "placeholders.py", d / "m.s", *args)
        return got, got.stdout + got.stderr


class TestTheCount(Placeholders):

    def test_it_counts_seeded_bytes_against_the_original(self):
        d = self.built()
        got, out = self.measure(d, d / "orig.bin")
        # 6 of 10, so 4 decoded — the classified table on line 6 is on the
        # decoded side and the `+$` form on line 5 is not.
        self.check("placeholders counts seeded bytes against the original",
                   f"{PLACEHOLDER} of 10 bytes placeholder, 4 decoded "
                   f"(40.0%)", out, got.returncode)

    def test_it_names_the_line_the_rule_declines(self):
        """A `dc.b` that looks seeded and no longer matches is the silent
        case: counted as decoded, it flatters the figure by its own
        length."""
        d = self.built()
        got, out = self.measure(d, d / "orig.bin")
        self.check("...and names the dc.b line the rule declines",
                   f"1 dc.b line(s) holding bytes the placeholder rule did "
                   f"not count: {DECLINED}", out, got.returncode)

    def test_it_reports_bytes_alone_without_an_original(self):
        d = self.built()
        got, out = self.measure(d)
        self.check("placeholders reports bytes alone without an original",
                   f"{PLACEHOLDER} bytes placeholder", out, got.returncode)


class TestTheStatedBoundary(Placeholders):
    """The docstring tells a campaign which seeds this measures. A claim
    about what a tool does not see is the one kind nobody notices going
    stale, because widening the rule makes the tool better and the sentence
    wrong in the same commit."""

    # Each keeps a marker on every line and is still missed, because it
    # loses the comment convention rather than the shape.
    SILENT = {
        "dc.w of packed words": "\tdc.w\t$DEAD,$BEEF\t; $001000\n",
        "a Devpac * comment": "\tdc.b\t$DE,$AD\t* $001000\n",
        "a marker written 0x": "\tdc.b\t$DE,$AD\t; 0x001000\n",
    }

    def test_the_silences_the_docstring_claims(self):
        for why, seeded in self.SILENT.items():
            d = self.tmp()
            (d / "m.s").write_text(seeded)
            (d / "orig.bin").write_bytes(b"12")
            got = python(TOOLS / "placeholders.py", d / "m.s", d / "orig.bin")
            out = got.stdout + got.stderr
            # Both arms of "missed", because a widening ends the silence
            # either way: the line starts being named, or it starts being
            # counted. Only the second moves the figure, which is the half
            # a campaign's ledger would feel.
            if "did not count" in out:
                verdict = "NAMED-IT-AFTER-ALL"
            elif "0 of 2 bytes placeholder" not in out:
                verdict = f"COUNTED-IT-AFTER-ALL: {out.strip()}"
            else:
                verdict = "SILENT-AS-DOCUMENTED"
            self.check(f"placeholders is silent about {why}, as it says",
                       "SILENT-AS-DOCUMENTED", verdict, got.returncode)


class TestTheEdges(Placeholders):

    def test_more_placeholder_than_bytes_is_loud(self):
        """The rule being wrong presents as a negative count. Printed as a
        percentage it is a plausible-looking small number."""
        d = self.built(original=b"0123")
        got, out = self.measure(d, d / "orig.bin")
        self.check("placeholders says so when the rule counts past the module",
                   "MORE PLACEHOLDER THAN BYTES", out, got.returncode)

    def test_an_empty_original_does_not_divide_by_zero(self):
        d = self.tmp()
        (d / "m.s").write_text("")
        (d / "orig.bin").write_bytes(b"")
        got = python(TOOLS / "placeholders.py", d / "m.s", d / "orig.bin")
        self.check("placeholders survives an original of no bytes",
                   "0 of 0 bytes placeholder, 0 decoded (0.0%)",
                   got.stdout + got.stderr, got.returncode)

    def test_a_line_seeded_another_way_is_not_reported_as_read(self):
        """The rule is one convention. A line written to another still
        carries its address, and that is what makes it findable — counted
        as decoded it flatters the figure by its own length."""
        for why, seeded in MIXED.items():
            d = self.tmp()
            (d / "m.s").write_text(seeded + SEEN)
            (d / "orig.bin").write_bytes(b"123456")
            got = python(TOOLS / "placeholders.py", d / "m.s", d / "orig.bin")
            # Line 1 is the one the rule cannot see; line 2 it counts. A
            # check asserting only that the note exists would pass on a
            # rule that flagged both.
            self.check(f"placeholders names a seeded line written with {why}",
                       "1 dc.b line(s) holding bytes the placeholder rule "
                       "did not count: 1", got.stdout + got.stderr,
                       got.returncode)

    def test_prose_about_dc_b_is_not_a_dc_b(self):
        """The header is on every seeded module, so a rule reading whole
        lines misfires on all of them — and does it first on the module
        closest to finished, where the count is otherwise zero."""
        d = self.tmp()
        (d / "m.s").write_text(HEADER + "\tmove.w\t#1,d0\t\t; $001000\n")
        (d / "orig.bin").write_bytes(b"123456")
        got = python(TOOLS / "placeholders.py", d / "m.s", d / "orig.bin")
        out = got.stdout + got.stderr
        self.check("placeholders reads a dc.b in prose as prose",
                   "PROSE-IS-NOT-A-DATA-LINE",
                   "A-COMMENT-WAS-COUNTED" if "did not count" in out
                   else "PROSE-IS-NOT-A-DATA-LINE", got.returncode)

    def test_it_refuses_without_a_module(self):
        got = python(TOOLS / "placeholders.py")
        self.check("placeholders refuses without a module", "refused",
                   self.refused(got))


if __name__ == "__main__":
    unittest.main()
