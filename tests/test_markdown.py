"""citecheck over markdown, where the unit is the paragraph.

A campaign's evidence file carries address claims and nothing else checks
them, so it belongs in `rule_paths`. Prose wraps, and the claim lives in
the paragraph rather than on the line the wrap left the address on — a
per-line reader reports four to six false UNCITED per paragraph, which is
the rate at which a check stops being read.

Every boundary case here is silent in the same direction: a unit reaching
too far settles lines nobody vouched for.
"""

import unittest

from support import Suite

PROJECT = ('{"rule_paths": ["notes/"], '
           '"comment_sources": [["notes/*.md", ["#"]]]}\n')

NOTES = """
The ring buffer at $00024DB6 keeps head and tail one apart, so it reports
full when the head meets the tail, and one slot is always unused. A
reader that finds it empty returns at once.

- The counter at $00025342 wraps at its sixteenth step, so a reader
  that samples it twice in one step sees the same value.
- The next bullet opens a claim of its own and names no address, so it
  must not inherit the one above it.

| the same again as a table | $0002126C |
| a row that names nothing | and must stay uncited |

## $00026000 | a heading with a pipe, vouching for nothing below it
This sentence sits directly under that heading with no blank line between
them, which is the only shape in which the heading rule decides anything.

The queue at $00028800 is a heading, because what follows underlines it
-
This sentence is a new section, and the heading above vouches for nothing.

Field | Address
--- | ---
head | $0002126C again, in a table written without leading pipes
tail | this row names no address and must not borrow the one above

A paragraph naming $0002A000 and nothing else at all.
```
this fenced line claims nothing, and the fence above it claims less
```

A paragraph naming $0002B000, ending on this line.
<!-- a comment separating two sections, where a heading would be loud -->
This line is a new section and claims nothing of its own.
"""

# The same paragraph unit, on an extension the campaign spelled in caps.
CAPS = ("The ring buffer at $00029900 keeps head and tail one apart, so it "
        "reports\nfull when the head meets the tail.\n")


class Marked(Suite):

    def built(self):
        camp = self.campaign(project=PROJECT,
                             images='{"ranges": ["$20000..$2FFFF"]}\n')
        camp.write("notes/n.md", "seed\n")
        camp.commit("seed")
        camp.append("notes/n.md", NOTES)
        camp.write("notes/U.MD", CAPS)
        return camp

    def uncited(self, out):
        """The UNCITED section alone. Matched against the whole report, a
        line that moved into CITED still appears after the word UNCITED
        and the check passes for the wrong reason."""
        if "== UNCITED" not in out:
            return ""
        return out.split("== UNCITED", 1)[1].split("\n\n", 1)[0]


class TestParagraphUnit(Marked):

    def test_a_wrapped_paragraph_is_one_claim(self):
        camp = self.built()
        got, out = camp.tool("citecheck.py")
        # Five lines vouched for by nothing: the second bullet and its own
        # continuation, the second table row, and the two under the
        # heading. The count is asserted because a paragraph unit that
        # reached too far would shrink it, and reaching too far is the
        # silent direction.
        if "UNCITED (15)" in out:
            v = "ONLY-THE-UNCITED-PARAGRAPH"
        elif "UNCITED (" in out:
            v = "MISCOUNTED: " + " ".join(
                ln for ln in out.splitlines() if "UNCITED" in ln)
        else:
            v = "NO-UNCITED-SECTION"
        self.check("citecheck reads a wrapped paragraph as one claim",
                   "ONLY-THE-UNCITED-PARAGRAPH", v)
        # The address is on the paragraph's first line; the case is that
        # its continuations are reported under it rather than as citing
        # nothing.
        self.check("...and the continuation lines cite what the paragraph "
                   "cites", "n.md:3, n.md:4, n.md:5", out, got.returncode)
        # A list item opens a claim of its own, so a wrapped one carries
        # the citation on its first line.
        self.check("...and a wrapped list item carries its own citation",
                   "n.md:7, n.md:8", out, got.returncode)

    def test_a_sibling_item_does_not_inherit(self):
        """A bullet and a table row open claims of their own. Banking one
        of those marks a row that claims nothing as a row somebody read."""
        camp = self.built()
        _, out = camp.tool("citecheck.py")
        unc = self.uncited(out)
        missed = [ln for ln in ("n.md:9", "n.md:13") if ln not in unc]
        self.check("...and a sibling item does not inherit the one above it",
                   "EACH-OPENS-ITS-OWN",
                   "EACH-OPENS-ITS-OWN" if not missed
                   else "INHERITED: " + " ".join(missed))

    def test_the_boundaries(self):
        camp = self.built()
        _, out = camp.tool("citecheck.py")
        unc = self.uncited(out)
        # Markdown underlines a heading as readily as it prefixes one, and
        # a run of dashes is a thematic break besides.
        self.check("...and an underlined heading is a boundary too",
                   "THE-UNDERLINED-HEADING-IS-A-BOUNDARY",
                   "THE-UNDERLINED-HEADING-IS-A-BOUNDARY"
                   if "a new section, and the heading above vouches for "
                      "nothing" in unc else "IT-VOUCHED-DOWNWARD")
        # The leading pipe is optional in the common dialect, so a row
        # without one would read as prose continuing the row above.
        self.check("...and a table row without a leading pipe is still a row",
                   "THE-BARE-ROW-OPENS-ITS-OWN",
                   "THE-BARE-ROW-OPENS-ITS-OWN"
                   if "must not borrow the one above" in unc
                   else "IT-BORROWED-FROM-THE-ROW-ABOVE")
        # A boundary states nothing an address could vouch for, so the
        # prose it follows must not lend it one. By the shape of the
        # citation rather than a line number: exactly one line carries this
        # address, so a second name in the row is the fence borrowing it.
        row = " ".join(ln for ln in out.splitlines() if "$0002A000" in ln)
        if "," in row:
            v = f"THE-PARAGRAPH-LENT-THE-FENCE-ITS-ADDRESS: {row}"
        elif "0002A000" in row:
            v = "THE-FENCE-CLAIMS-NOTHING"
        else:
            v = "THE-ADDRESS-WENT-MISSING"
        self.check("...and a fence is not credited from the prose above it",
                   "THE-FENCE-CLAIMS-NOTHING", v)
        # An html comment separates two sections where a heading would be
        # too loud, so it is a boundary like any other.
        self.check("...and an html separator ends a claim like a heading does",
                   "THE-COMMENT-IS-A-BOUNDARY",
                   "THE-COMMENT-IS-A-BOUNDARY"
                   if "a new section and claims nothing of its own" in unc
                   else "IT-REACHED-ACROSS-THE-COMMENT")

    def test_the_extension_decides_the_unit(self):
        camp = self.built()
        got, out = camp.tool("citecheck.py")
        self.check("...and the unit follows the extension whatever its case",
                   "U.MD:1, U.MD:2", out)
        # A heading opens a section, not a claim. Letting one vouch
        # downward would settle a whole page from a single line.
        self.check("...and a heading vouches for nothing beneath it",
                   "THE-HEADING-VOUCHED-FOR-NOTHING",
                   "A-HEADING-VOUCHED-FOR-THE-PAGE" if "$00026000" in out
                   else "THE-HEADING-VOUCHED-FOR-NOTHING")

    def test_a_source_file_still_gets_the_code_unit(self):
        """Markdown is the exception; a source file still gets the comment
        block heading its run, so an ordinary campaign sees no change."""
        camp = self.built()
        camp.write("notes/code.rs",
                   "// An unrelated paragraph naming $00021000.\n\n"
                   "let borrowed = 1;\n")
        _, out = camp.tool("citecheck.py")
        if "$00021000" in out:
            v = "PROSE-RULES-REACHED-THE-CODE"
        elif "borrowed" in out:
            v = "THE-CODE-UNIT-IS-UNCHANGED"
        else:
            v = "SAID-SOMETHING-ELSE"
        self.check("...and a source file still gets the code unit",
                   "THE-CODE-UNIT-IS-UNCHANGED", v)


if __name__ == "__main__":
    unittest.main()
