"""The tools inside the directory shape a consumer actually has.

`citecheck`, `commentlint` and `invented` resolve their root from
`__file__`, so they are only exercised honestly from inside a campaign —
`toolkit/` mounted beside `re/`, or under it.

Each test builds its own campaign. The shell suite shared one and relied
on the order the file was written in; a test that depends on the state its
predecessor left is a test nobody can run alone.
"""

import json
import unittest

from support import Suite

PROJECT = """{
  "rule_paths": ["src/game/"],
  "comment_sources": [["src/game/*.py", ["#"]]]
}
"""
# `ranges` rather than `images` so the suite needs no binary fixture: a
# range is the form a campaign uses for a segment it cites but has never
# dumped, and it exercises the same code path.
IMAGES = '{"ranges": ["$1000..$1FFFF"]}\n'


class Campaigned(Suite):

    def seeded(self, mount="flat"):
        """A campaign with one committed rule file."""
        camp = self.campaign(mount=mount, project=PROJECT, images=IMAGES)
        camp.write("src/game/rule.py", "x = 1\n")
        camp.commit("seed")
        return camp


class TestState(Campaigned):

    def test_state_resolves_to_the_projects_re(self):
        camp = self.seeded()
        got = self.run_state(camp)
        self.check("state resolves to the project's re/", str(camp.state),
                   got[1], got[0].returncode)

    def run_state(self, camp):
        from support import python
        done = python("-c",
                      f"import sys; sys.path.insert(0, {str(camp.kit)!r})\n"
                      "import state; print(state.DIR)", cwd=camp.root)
        return done, done.stdout + done.stderr


class TestCitecheckBasics(Campaigned):

    def test_uncited_and_marked(self):
        camp = self.seeded()
        camp.append("src/game/rule.py", "y = 2\n")
        got, out = camp.tool("citecheck.py")
        self.check("citecheck sees an uncited rule line", "UNCITED", out,
                   got.returncode)
        camp.append("src/game/rule.py", "z = 3  # INVENTED: nothing, a test\n")
        got, out = camp.tool("citecheck.py")
        self.check("citecheck honours the markers", "MARKED", out,
                   got.returncode)

    def test_reads_the_diff_whatever_the_prefix_config_says(self):
        """`noprefix` and `mnemonicPrefix` both replace the `b/` the header
        parser reads, and an unreadable header drops every added line under
        it — so the tool reports a clean tree rather than refusing."""
        camp = self.seeded()
        camp.append("src/game/rule.py", "y = 2\n")
        for cfg in ("diff.noprefix", "diff.mnemonicPrefix"):
            camp.git("config", cfg, "true")
            got, out = camp.tool("citecheck.py")
            self.check(f"citecheck reads the diff whatever {cfg} says",
                       "UNCITED", out, got.returncode)
            camp.git("config", "--unset-all", cfg)


class TestInvented(Campaigned):

    def test_lists_and_totals(self):
        """invented reads the same rule_paths, so it finds that line and
        nothing in src/js or src-tauri, which this project does not have."""
        camp = self.seeded()
        camp.append("src/game/rule.py", "z = 3  # INVENTED: nothing, a test\n")
        got, out = camp.tool("invented.py")
        self.check("invented lists the untraced line",
                   "INVENTED: nothing, a test", out, got.returncode)
        self.check("invented totals them", "1 untraced behaviour", out,
                   got.returncode)


class TestCommentlint(Campaigned):

    def test_counts_an_over_budget_block(self):
        """The module-header exemption is the first block *and* a start by
        line 3, so an over-budget block has to sit below that to count."""
        camp = self.seeded()
        camp.write("src/game/wordy.py",
                   "a = 1\nb = 2\nc = 3\nd = 4\n"
                   "# one\n# two\n# three\n# four\n# five\ne = 5\n")
        got, out = camp.tool("commentlint.py")
        self.check("commentlint counts an over-budget block",
                   "1 comment block", out, got.returncode)

    def test_record_lands_beside_the_ledger(self):
        camp = self.seeded()
        camp.write("src/game/wordy.py",
                   "a = 1\nb = 2\nc = 3\nd = 4\n"
                   "# one\n# two\n# three\n# four\n# five\ne = 5\n")
        camp.tool("commentlint.py", "--record")
        out = (camp.state / "commentlint.json").read_text()
        self.check("commentlint --record lands beside it", '"baseline": 1',
                   out)


class TestRecord(Campaigned):

    def cited(self):
        """A campaign whose committed file carries one address.

        Its own file, not another line on rule.py: an `INVENTED:` there
        would sit inside citecheck's eight-line lookback and this would
        come back MARKED.
        """
        camp = self.seeded()
        camp.write("src/game/cited.py", "w = 4  # $1234, read off the binary\n")
        return camp

    def test_a_bare_record_refuses_before_writing(self):
        """The review it would bank reads the working tree, and a ledger
        entry names the commit its claim was read at — which the tree is
        not. The refusal must come before any write, which is what the
        `{}` assertion binds."""
        camp = self.cited()
        got, out = camp.tool("citecheck.py", "--record")
        if got.returncode == 0:
            v = "BANKED-THE-WORKING-TREE"
        elif "needs a rev" in out:
            v = "REFUSED-ASKING-FOR-A-REV"
        else:
            v = f"REFUSED-FOR-ANOTHER-REASON: {out}"
        self.check("--record with no rev refuses", "REFUSED-ASKING-FOR-A-REV",
                   v)
        self.check("...and banked nothing", "{}",
                   (camp.state / "verified.json").read_text())

    def test_record_banks_an_address(self):
        camp = self.cited()
        camp.commit("cite")
        got, out = camp.tool("citecheck.py", "--record", "HEAD")
        self.check("citecheck --record banks an address", "recorded 1", out,
                   got.returncode)
        self.check("the ledger lands in the campaign's re/", "$1234",
                   (camp.state / "verified.json").read_text())

    def test_record_on_an_annotated_tag_stamps_the_peeled_commit(self):
        """An annotated tag is a rev with a sha of its own, and `tag -d`
        can erase it while the commit holding the lines lives on — so the
        stamp must be the peeled commit, or the ledger vouches at a sha
        that can stop resolving."""
        camp = self.cited()
        camp.commit("cite")
        camp.git("-c", "user.email=t@t", "-c", "user.name=t",
                 "tag", "-a", "cite-tag", "-m", "x", "HEAD")
        peeled = camp.git("rev-parse", "--short",
                          "cite-tag^{commit}").stdout.strip()
        tagsha = camp.git("rev-parse", "--short", "cite-tag").stdout.strip()
        got, _ = camp.tool("citecheck.py", "--record", "cite-tag")
        led = (camp.state / "verified.json").read_text()
        if peeled in led:
            v = "STAMPED-THE-COMMIT"
        elif tagsha in led:
            v = "STAMPED-THE-TAG-OBJECT"
        else:
            v = f"STAMPED-NEITHER: {led}"
        self.check("--record on an annotated tag stamps the peeled commit",
                   "STAMPED-THE-COMMIT", v, got.returncode)


class TestAddressWidth(Campaigned):
    """Two properties, one fixture, covered by different lines.

    The first two lines cover the *width*. A six-digit bound banks the
    prefix `$000174` for both — which is $174, inside the exception-vector
    table, so it passes the address filter and reads as one legitimate
    key, and reviewing either routine then settles both.

    The third covers the *right edge*, and only it does: a greedy bound
    wide enough for these two takes them whole with or without a guard.
    """

    WIDE = ("u = 1  # $000174A2, the entry point\n"
            "v = 2  # $000174F8, a different routine entirely\n"
            "w = 3  # claim $1436BC3BE35C, which is a digest and not an "
            "address\n"
            "x = 4  # $0900, in no range, so the SUSPECT section exists "
            "whatever else does\n")

    def test_banks_the_whole_address(self):
        camp = self.seeded()
        camp.write("src/game/wide.py", self.WIDE)
        camp.commit("wide")
        camp.tool("citecheck.py", "--record", "HEAD")
        keys = set(json.loads((camp.state / "verified.json").read_text()))
        # Both, by their whole names. A prefix key is only ever banked in
        # place of the full one, so this is also what a truncation fails.
        got = ("banked 2 distinct addresses"
               if {"$000174A2", "$000174F8"} <= keys
               else f"banked {sorted(keys)}")
        self.check("citecheck banks the whole address, not a prefix of it",
                   "banked 2 distinct addresses", got)

    def test_a_digest_yields_no_token(self):
        """A hex run too long to be an address matches nothing, so no token
        is extracted from it. The SUSPECT section lists tokens without
        their line bodies, which is why this is scoped there and not to the
        whole report, where the digest appears as part of the source line
        either way."""
        camp = self.seeded()
        camp.write("src/game/wide.py", self.WIDE)
        camp.commit("wide")
        _, report = camp.tool("citecheck.py", "HEAD")
        if "== SUSPECT" not in report:
            said = "no SUSPECT section, so the assertion is vacuous"
        elif "$1436BC" in report.split("== SUSPECT")[1]:
            said = "extracted a prefix of a digest as a token"
        else:
            said = "no token was cut out of the digest"
        self.check("citecheck reads a digest as no address at all",
                   "no token was cut out of the digest", said)


class TestHardwareRegisters(Campaigned):
    """A hardware register as the disassembler prints it. Absolute-short
    addressing sign-extends, so the register appears with its top sixteen
    bits filled — the form pasted out of `m68dis`, eight digits wide, so
    only a pattern that accepts eight ever sees it whole.

    The constant on the second line wears the same shape and is not a
    location. The last two lines anchor both sections so they exist
    whatever the two above do: without them a mutation that moves every
    token into one section empties the other, and the assertions stop
    binding the arm they name.
    """

    HW = ("p = 1  # $ffff8240, the first palette register\n"
          "q = 2  # $ffffffff pushed as a sentinel, which is no address\n"
          "r = 3  # $1234, inside the mapped range whatever else changes\n"
          "s = 4  # $0900, outside every range whatever else changes\n"
          "t = 5  # $fffffc21, the clock, at the top edge of the blocks\n")

    def test_a_register_is_an_address_and_a_constant_is_not(self):
        camp = self.seeded()
        camp.write("src/game/hw.py", self.HW)
        _, report = camp.tool("citecheck.py")

        def section(name):
            """One section's own text. Sliced at the next header, because
            every section after the named one would otherwise count as
            inside it."""
            if "== " + name not in report:
                return ""
            return report.split("== " + name, 1)[1].split("\n== ", 1)[0]

        cited, suspect = section("CITED"), section("SUSPECT")
        problems = []
        if not (cited and suspect):
            problems.append("a section is missing, so the rest is vacuous")
        else:
            if "$ffff8240" in suspect:
                problems.append("called a hardware register no address")
            if "$ffff8240" not in cited:
                problems.append("the register was not cited by anything")
            if "$ffffffff" in cited:
                problems.append("banked a sentinel constant as an address")
            # The two spellings of one location must agree, and the block's
            # top edge is where they stop agreeing first.
            if "$fffffc21" not in cited:
                problems.append("the clock is an address in one spelling only")
        self.check("citecheck maps a register at the address m68dis prints",
                   "the register is an address and the constant is not",
                   "; ".join(problems) or
                   "the register is an address and the constant is not")


class TestCitationWindow(Campaigned):
    """A citation is the comment block directly above a line, not whatever
    sits within eight rows of it."""

    WINDOW = """// An unrelated paragraph naming $19000.

let borrowed = 1;

// $13000 sets the retry count, then doubles it when the bay is damaged.
let adjacent = 2;
*state.retries = adjacent;
let continued = 3;

let marked = 4;  // INVENTED: a marker
let after = 5;

#[allow(dead_code)]  // $13000 again, on an attribute line
let attributed = 6;

// $13000 heads this paragraph as well.
let counted = 7;
--decremented;
let after_decrement = 8;
"""

    def test_a_citation_does_not_reach_past_its_own_block(self):
        camp = self.seeded()
        camp.write("src/game/window.rs", self.WINDOW)
        _, report = camp.tool("citecheck.py")
        uncited = report.split("== CITED")[0]
        cited = report.split("== CITED")[1] if "== CITED" in report else ""
        problems = []
        if not cited:
            problems.append("no CITED section at all")
        else:
            if "$19000" in report:
                problems.append("borrowed an unrelated paragraph's address")
            if "$13000" not in cited:
                problems.append("lost the citation directly above the line")
            if "borrowed" not in uncited:
                problems.append("the borrowing line was not reported UNCITED")
            if "after" not in uncited:
                problems.append("the INVENTED: marker reached the line below")
            # A comment heads its whole paragraph: a rule written over
            # several lines is one rule, and only the first line keeping
            # the citation would bury every campaign's report under
            # UNCITED it cannot act on.
            if "continued" in uncited:
                problems.append("the paragraph lost its heading comment")
            # `#[attr]` is an attribute, not a comment. Treated as one it
            # becomes a line that can carry a citation *downward*.
            if "attributed" not in uncited:
                problems.append("an attribute line vouched for the line below")
            # `--x` is a decrement, against `-- ` for a Lua/SQL comment.
            # Read as a comment it would end the run and hide the
            # paragraph's real heading.
            if "after_decrement" in uncited:
                problems.append("a decrement was read as a comment")
        self.check("a citation does not reach past its own block",
                   "boundary ok", "; ".join(problems) or "boundary ok")


if __name__ == "__main__":
    unittest.main()
