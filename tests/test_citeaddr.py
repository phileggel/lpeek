"""citeaddr: a cited address that lands inside an instruction.

Its own campaign — the tool needs an image whose bytes are known, an asm
text whose anchors bound them, and claims of every judgeable kind. Both
anchor shapes are exercised, a zero-width label and a `dc.b` row whose
payload is itself data, because the two differ exactly where a span
begins.

Line numbers in `claims.md` are named by constant rather than written into
each assertion: appending a fixture to that file once shifted the ghost
claim from line 7 to line 9 while two checks went on asserting `:7`, which
they still passed and no longer tested.
"""

import json
import os
import re
import shutil
import sys
import unittest

from support import KIT, TOOLS, Suite, run

# 4E71 nop; 33FC 0777 FFFF 8240 move.w #$777,$ffff8240.l (8 bytes);
# 4E75 rts; DE AD BE EF data; 4E71 nop; 4E75 rts.
CODE = bytes.fromhex("4E71" "33FC0777FFFF8240" "4E75" "DEADBEEF" "4E71" "4E75")
# AA BB data; the same 8-byte move.w; 4E75 rts; CC data.
PAY = bytes.fromhex("AABB" "33FC0777FFFF8240" "4E75" "CC")

LABELS = ("Entry:\t; $40000\n"
          "\tnop\n"
          "\tmove.w\t#$777,$ffff8240.l\n"
          "\tjmp\t$40004.l\t; resumes at $40002\n"
          "\trts\n"
          "\tdc.b\t$DE,$AD,$BE,$EF\t; $4000C\n"
          "After:\t; $40010\n"
          "\tnop\n"
          "\trts\n"
          "Tail:\t; $40014\n")
SEEDED = ("\tdc.b\t$AA,$BB\t; $50000\n"
          "\tmove.w\t#$777,$ffff8240.l\n"
          "\trts\n"
          "\tdc.b\t$CC\t; $5000C\n")

CLAIMS = [
    "The move at $40002 writes the palette.",                       # 1
    "A wrong one: $40004 is inside that move.",                     # 2
    "Deliberately inside it, and saying so: $40004 holds the "
    "immediate.  citeaddr:mid",                                     # 3
    "The region runs to $4000B, its last byte.",                    # 4
    "The data holds $4000D, which no span decodes.",                # 5
    "The seeded run's mid: $50006 is inside its move too.",         # 6
    "A wrapped exemption: $40004 is inside the move,",              # 7
    "and the marker trails onto the next line.  citeaddr:mid",      # 8
]
MID, ESCAPED, EXTENT, DATA, SEEDED_MID, WRAP = 2, 3, 4, 5, 6, 7
GHOST = len(CLAIMS) + 1     # the line appended for the unbacked span

ANCHORS = [
    ["labels.s",
     "^(?P<label>[A-Za-z_][A-Za-z0-9_]*):\\t; \\$(?P<addr>[0-9A-F]+)$"],
    ["seeded.s",
     "^\\tdc\\.b\\t(?P<bytes>(?:\\$[0-9A-F]{2})(?:,\\$[0-9A-F]{2})*)"
     "\\t; \\$(?P<addr>[0-9A-F]+)$"],
]
PROJECT = {
    "rule_paths": ["docs/"],
    "comment_sources": [["docs/*.md", ["#"]]],
    "citeaddr_anchors": ANCHORS,
    "citeaddr_paths": ["docs/", "labels.s", "seeded.s"],
}


class Cited(Suite):

    def built(self, git=False):
        camp = self.campaign(
            project=json.dumps(PROJECT),
            images='{"images": ["re/code.bin@0x40000", '
                   '"re/pay.bin@0x50000"]}\n',
            verified=None, git=git)
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        (camp.state / "code.bin").write_bytes(CODE)
        (camp.state / "pay.bin").write_bytes(PAY)
        camp.write("labels.s", LABELS)
        camp.write("seeded.s", SEEDED)
        camp.write("docs/claims.md", "\n".join(CLAIMS) + "\n")
        return camp

    def anchors(self, camp, entries):
        d = dict(PROJECT, citeaddr_anchors=entries)
        (camp.state / "project.json").write_text(json.dumps(d))

    def hinted(self, out, where):
        """Whether the hint belongs to *this* hit. Matched per hit rather
        than over the whole report: a search over every line would find
        one hit's hint while reading another's block."""
        lines = out.splitlines()
        for n, line in enumerate(lines):
            if where in line:
                return any("adjacent line" in ln for ln in lines[n:n + 4])
        return False


class TestFlagging(Cited):

    def test_it_flags_and_names_what_it_lands_inside(self):
        camp = self.built()
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr flags a citation inside an instruction",
                   "FLAGGED-THE-MID",
                   "FLAGGED-THE-MID"
                   if f"claims.md:{MID}: $00040004" in out
                   else f"MISSED-THE-MID: {out}")
        # The flag says the citation is wrong; the enclosing instruction
        # says what it meant. Both cases a flag covers read the same
        # without it.
        self.check("...and names the instruction it lands inside",
                   "NAMED-THE-ENCLOSING",
                   "NAMED-THE-ENCLOSING"
                   if "inside $00040002  move.w" in out else "LEFT-IT-BARE")

    def test_the_escape_hint(self):
        """An escape exempts the line it is written on. Wrapping prose puts
        the token on one line and the marker on the next, and the flag then
        reads exactly like a citation nobody meant to exempt."""
        camp = self.built()
        _, out = camp.tool("citeaddr.py")
        if self.hinted(out, f"claims.md:{WRAP}"):
            v = "POINTED-AT-THE-WRAP"
        elif f"claims.md:{WRAP}" in out:
            v = "FLAGGED-WITHOUT-THE-HINT"
        else:
            v = "DID-NOT-FLAG-THE-WRAP"
        self.check("...and says so when the escape wrapped off the line",
                   "POINTED-AT-THE-WRAP", v)
        # A hit with no escape anywhere near it must not be told to go
        # looking for one.
        self.check("...and stays quiet where no escape is near",
                   "QUIET-WHERE-THERE-IS-NONE",
                   "HINTED-WITH-NO-ESCAPE"
                   if self.hinted(out, f"claims.md:{MID}")
                   else "QUIET-WHERE-THERE-IS-NONE")
        # The harder quiet case, and the one a wider reach gets wrong: the
        # nearest escape belongs to the wrap. The two citations are not
        # even in the same image, so no wrap could have joined them.
        self.check("...and does not claim a neighbour's marker",
                   "STOPPED-AT-THE-ADJACENT-LINE",
                   "REACHED-A-NEIGHBOURS-MARKER"
                   if self.hinted(out, f"claims.md:{SEEDED_MID}")
                   else "STOPPED-AT-THE-ADJACENT-LINE")

    def test_what_is_passed_over_rather_than_judged(self):
        camp = self.built()
        _, out = camp.tool("citeaddr.py")
        self.check("...while citeaddr:mid on the line exempts it",
                   "HONOURED-THE-ESCAPE",
                   "FLAGGED-THE-ESCAPED-LINE"
                   if f"claims.md:{ESCAPED}" in out else "HONOURED-THE-ESCAPE")
        self.check("...and a region's last byte is a legitimate citation",
                   "HONOURED-THE-LAST-BYTE",
                   "FLAGGED-AN-EXTENT" if f"claims.md:{EXTENT}" in out
                   else "HONOURED-THE-LAST-BYTE")
        self.check("...and bytes behind a marked dc.b are not judged",
                   "PASSED-OVER-THE-DATA",
                   "JUDGED-UNDECODED-BYTES" if f"claims.md:{DATA}" in out
                   else "PASSED-OVER-THE-DATA")
        self.check("...and a payload anchor's span is judged too",
                   "FLAGGED-THE-SEEDED-MID",
                   "FLAGGED-THE-SEEDED-MID"
                   if f"claims.md:{SEEDED_MID}: $00050006" in out
                   else f"MISSED-THE-SEEDED-MID: {out}")
        self.check("...and an asm operand claims nothing",
                   "READ-ONLY-THE-COMMENTS",
                   "READ-AN-ASM-OPERAND" if "labels.s" in out
                   else "READ-ONLY-THE-COMMENTS")


class TestTags(Cited):
    """The address mark that ends a data row says where the row's own bytes
    are, in its own module."""

    def loader(self, row):
        """A second listing, that no anchor names, at addresses the first
        one takes over later."""
        camp = self.built()
        camp.write("asm/loader.s", row)
        d = dict(PROJECT, citeaddr_paths=["asm"])
        (camp.state / "project.json").write_text(json.dumps(d))
        return camp.tool("citeaddr.py")[1]

    def test_a_row_of_another_module_makes_no_claim(self):
        self.check("citeaddr takes the mark of a data row for no citation of "
                   "another module", "citeaddr: 0 citation(s)",
                   self.loader("\tdc.b\t$60,$1A\t; $40004\n"))

    def test_a_comment_of_that_listing_is_still_read(self):
        rows = {"a comment": "; it jumps to $40004 and stays\n",
                "a comment that ends on the address": "\tnop\t; $40004\n",
                "words beside a data row": "\tdc.b\t$60\t; read at $40004\n",
                "a citation before the mark":
                    "\tdc.b\t$60\t; see $40004 ; $40004\n"}
        for what, row in rows.items():
            self.check(f"...and still reads {what}",
                       "loader.s:1: $00040004 is not an instruction start",
                       self.loader(row))

    def test_naming_what_is_there_still_reads_the_next_listing(self):
        camp = self.built()
        camp.write("asm/first.s", "\tnop\t; from $40002\n")
        camp.write("asm/loader.s", "\tdc.b\t$60\t; $40004\n"
                                   "\tnop\t; to $40004\n")
        _, out = camp.tool("citeaddr.py", "--disasm", "asm")
        self.check("...and --disasm names what a citation lands on",
                   "first.s:1: $00040002  move.w", out)
        self.check("...and goes on to the next listing",
                   "loader.s:2: $00040004 is not an instruction start", out)

    def test_a_mark_inside_its_own_module_is_still_judged(self):
        camp = self.built()
        camp.append("labels.s", "\tdc.b\t$FF\t; $40014\n"
                                "\tdc.b\t$FF\t; $40004\n")
        _, out = camp.tool("citeaddr.py")
        self.check("...and a mark inside a span of its own listing is judged",
                   "labels.s:12: $00040004 is not an instruction start", out)
        self.anchors(camp, ANCHORS + [
            ["labels.s", "^(After|Tail):\\t; \\$(?P<addr>[0-9A-F]+)$"]])
        _, out = camp.tool("citeaddr.py")
        self.check("...where two entries anchor that listing too",
                   "labels.s:12: $00040004 is not an instruction start", out)
        (camp.root / "linked.s").symlink_to(camp.root / "labels.s")
        _, out = camp.tool("citeaddr.py", "linked.s")
        self.check("...and where it is reached through a link",
                   "linked.s:12: $00040004 is not an instruction start", out)


class TestSummary(Cited):
    """The default line is the verdict. How far the tool reaches is a
    different quantity from a campaign's coverage measure — classified
    data is read and has no instruction grid — so printing it in the same
    vocabulary invites a comparison with no answer."""

    def test_the_default_states_the_verdict_alone(self):
        camp = self.built()
        _, out = camp.tool("citeaddr.py")
        if "instruction starts" in out:
            v = "REACH-IN-THE-DEFAULT"
        elif "landing elsewhere" in out:
            v = "VERDICT-ONLY"
        else:
            v = "NO-SUMMARY-AT-ALL"
        self.check("citeaddr's default summary states the verdict alone",
                   "VERDICT-ONLY", v)
        got, vout = camp.tool("citeaddr.py", "--verbose")
        self.check("...and --verbose adds the reach", "REACH-ON-REQUEST",
                   "REACH-ON-REQUEST"
                   if "instruction starts" in vout
                   and "instruction grid" in vout else "REACH-WITHHELD")
        # --verbose must not be read as a path. The verdict line prints
        # either way — over the tree and over nothing at all — so the count
        # is what separates them.
        flagged = re.search(r"^citeaddr: (\d+)", vout, re.M)
        flagged = flagged.group(1) if flagged else ""
        if got.returncode == 1 and flagged == "3":
            v = "SCANNED-THE-TREE"
        elif flagged == "0":
            v = "SCANNED-NOTHING"
        else:
            v = "SCANNED-SOMETHING-ELSE"
        self.check("...without taking the flag for a path", "SCANNED-THE-TREE",
                   v)

    def test_a_target_that_is_not_there_refuses(self):
        """Over an empty file list every run is clean, which is the answer
        a tree with nothing wrong gives."""
        camp = self.built()
        got, _ = camp.tool("citeaddr.py", "--verbos")
        self.check("citeaddr refuses a target that is not there",
                   "REFUSED-THE-MISSING-PATH",
                   "RAN-CLEAN-OVER-NOTHING" if got.returncode == 0
                   else "REFUSED-THE-MISSING-PATH")
        plain, _ = camp.tool("citeaddr.py")
        self.check("...and exits 1 on it", "refused",
                   "refused" if plain.returncode != 0 else "passed")


class TestWhatGitIgnores(Cited):
    """A file git ignores under a listed folder is a capture, a log, a
    command file: an address in it is no claim, and it is on one machine
    only, so a gate reading it is red there and green everywhere else."""

    # A citation inside the 8-byte move, flagged wherever it is read.
    WRONG = "A capture's own number: $40006.\n"

    def flagged(self, out):
        n = re.search(r"^citeaddr: (\d+)", out, re.M)
        return n.group(1) if n else "no verdict"

    def ignoring(self):
        camp = self.built(git=True)
        camp.write(".gitignore", "*.log\ncaps/\n")
        camp.write("docs/trace.log", self.WRONG)
        return camp

    def test_an_ignored_file_is_not_read(self):
        camp = self.ignoring()
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr does not read a file git ignores",
                   "counted 3",
                   f"counted {self.flagged(out)}"
                   + (", and listed the ignored file"
                      if "trace.log" in out else ""),
                   1 if "trace.log" in out else 0)
        self.check("...and says how many it left out",
                   "1 file(s) that git ignores", out)

    def test_nothing_is_said_when_nothing_is_left_out(self):
        camp = self.built(git=True)
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr says nothing of ignored files when there is "
                   "none", "SILENT",
                   "SPOKE" if "git ignores" in out or "repository" in out
                   else "SILENT")

    def test_an_ignored_file_named_outright_is_read(self):
        camp = self.ignoring()
        _, out = camp.tool("citeaddr.py", "docs/trace.log")
        self.check("citeaddr reads an ignored file that is named outright",
                   "trace.log:1: $00040006", out)

    def test_an_ignored_folder_named_outright_is_read(self):
        """Every file under it is ignored, so leaving them out reads
        nothing and reports a clean folder."""
        camp = self.ignoring()
        camp.write("caps/run.txt", self.WRONG)
        _, out = camp.tool("citeaddr.py", "caps")
        self.check("citeaddr reads an ignored folder that is named "
                   "outright", "run.txt:1: $00040006", out)

    def listing(self, camp, *paths):
        d = dict(PROJECT, citeaddr_paths=list(paths) + ["labels.s",
                                                       "seeded.s"])
        (camp.state / "project.json").write_text(json.dumps(d))

    def test_an_ignored_folder_listed_under_a_listed_folder_is_read(self):
        """Its own entry reads it whole, whatever the entry above it left
        out on the way down."""
        camp = self.ignoring()
        camp.write("docs/caps/run.txt", self.WRONG)
        self.listing(camp, "docs/", "docs/caps/")
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr reads an ignored folder listed under a listed "
                   "folder", "run.txt:1: $00040006", out)
        self.check("...and counts only what no entry read",
                   "1 file(s) that git ignores", out)

    def test_a_file_read_through_its_own_entry_is_not_counted(self):
        camp = self.ignoring()
        self.listing(camp, "docs/", "docs/trace.log")
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr does not count as left out a file it read",
                   "READ-AND-NOT-COUNTED",
                   "READ-AND-NOT-COUNTED"
                   if "trace.log:1: $00040006" in out
                   and "git ignores" not in out else f"MISCOUNTED: {out}")

    def test_a_name_git_would_quote_is_left_out_too(self):
        """A quote, a space, a letter outside ASCII and a byte that is no
        UTF-8: git prints each of them another way unless asked not to."""
        camp = self.ignoring()
        camp.write('docs/a "b" \u00e9.log', self.WRONG)
        raw = os.path.join(os.fsencode(str(camp.root / "docs")),
                           b"caf\xe9.log")
        with open(raw, "w") as handle:
            handle.write(self.WRONG)
        got, out = camp.tool("citeaddr.py")
        self.check("citeaddr leaves out an ignored file whatever its name",
                   "3 file(s) that git ignores", out)
        self.check("...and reads nothing of them", "counted 3",
                   f"counted {self.flagged(out)}")

    def test_a_listed_folder_that_is_a_link_is_asked_about_too(self):
        camp = self.ignoring()
        os.symlink(str(camp.root / "docs"), str(camp.root / "linked"))
        _, out = camp.tool("citeaddr.py", "linked")
        self.check("citeaddr does not read an ignored file through a "
                   "linked folder", "1 file(s) that git ignores", out)

    def test_a_listed_folder_inside_a_submodule_is_read(self):
        """The campaign's git refuses a path in a submodule, which has
        its own answer."""
        camp = self.ignoring()
        sub = self.tmp()
        for args in (("init", "-q"), ("add", "-A"),
                     ("-c", "user.email=t@t", "-c", "user.name=t",
                      "commit", "-qm", "seed")):
            if args[0] == "add":
                (sub / "notes").mkdir()
                (sub / "notes" / "n.md").write_text(self.WRONG)
                (sub / ".gitignore").write_text("*.log\n")
            run("git", "-C", sub, *args)
        camp.git("-c", "protocol.file.allow=always", "submodule", "add",
                 "-q", str(sub), "vendor")
        camp.write("vendor/notes/trace.log", self.WRONG)
        _, out = camp.tool("citeaddr.py", "vendor/notes")
        self.check("citeaddr reads a listed folder inside a submodule",
                   "n.md:1: $00040006", out)
        self.check("...and leaves out what the submodule ignores",
                   "1 file(s) that git ignores", out)

    def test_what_git_takes_from_the_environment_changes_nothing(self):
        """git gives a hook its own location and its switches. A location
        with no work tree beside it makes every tracked file under a
        folder look untracked, another index does the same, and a switch
        on how a path is read makes git refuse the question. The pattern
        sits in the folder, where git finds it from there."""
        camp = self.ignoring()
        camp.write("docs/.gitignore", "*.log\n")
        camp.write("docs/kept.log", self.WRONG)
        camp.git("add", "-f", "docs/kept.log")
        for name, value in (
                ("GIT_DIR", camp.root / ".git"),
                ("GIT_INDEX_FILE", camp.root / "no-such-index"),
                ("GIT_WORK_TREE", camp.root / "docs"),
                ("GIT_LITERAL_PATHSPECS", 1),
                ("GIT_GLOB_PATHSPECS", 1),
                ("GIT_NOGLOB_PATHSPECS", 1),
                ("GIT_ICASE_PATHSPECS", 1)):
            _, out = camp.tool("citeaddr.py",
                               env=dict(os.environ, **{name: str(value)}))
            ok = ("kept.log:1: $00040006" in out
                  and "1 file(s) that git ignores" in out)
            self.check(f"citeaddr reads the same files with {name} in "
                       f"the environment", "SAME-FILES",
                       "SAME-FILES" if ok else f"OTHER-FILES: {out}")

    def test_a_folder_outside_the_campaign_is_named_and_read(self):
        camp = self.built()
        outside = self.tmp()
        (outside / "clean.md").write_text("Nothing cited here.\n")
        got, out = camp.tool("citeaddr.py", str(outside))
        self.check("citeaddr reads a folder outside the campaign that no "
                   "repository holds", "git could not say", out,
                   got.returncode)

    def test_a_folder_git_cannot_answer_for_is_named_whatever_its_name(self):
        camp = self.built()
        raw = os.path.join(os.fsencode(str(camp.root)), b"caf\xe9")
        os.mkdir(raw)
        with open(os.path.join(raw, b"clean.md"), "w") as handle:
            handle.write("Nothing cited here.\n")
        got, out = camp.tool("citeaddr.py", os.fsdecode(b"caf\xe9"))
        self.check("citeaddr names a folder whose name is not UTF-8",
                   "citeaddr: 0 citation(s)", out, got.returncode)

    def test_a_file_reached_twice_is_counted_once(self):
        camp = self.ignoring()
        os.symlink(str(camp.root / "docs"), str(camp.root / "linked"))
        _, out = camp.tool("citeaddr.py", "docs", "linked")
        self.check("citeaddr counts once a file two entries left out",
                   "1 file(s) that git ignores", out)
        _, out = camp.tool("citeaddr.py", "docs", "linked/trace.log")
        self.check("...and not at all when another spelling of it was read",
                   "READ-AND-NOT-COUNTED",
                   "READ-AND-NOT-COUNTED"
                   if "linked/trace.log:1: $00040006" in out
                   and "git ignores" not in out else f"MISCOUNTED: {out}")

    def test_a_folder_named_like_a_pattern_is_that_folder(self):
        """A leading colon opens git's own syntax for a path."""
        camp = self.ignoring()
        camp.write(":notes/trace.log", self.WRONG)
        camp.write(":notes/claims.md", self.WRONG)
        _, out = camp.tool("citeaddr.py", ":notes")
        self.check("citeaddr asks git for a folder by its name, whatever "
                   "the name", "1 file(s) that git ignores", out)

    def test_a_reason_is_gits_own(self):
        camp = self.ignoring()
        (camp.root / ".git" / "config").write_text("no config at all\n")
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr gives git's own reason when git cannot answer",
                   "bad config", out)
        self.check("...and reads every file", "trace.log:1: $00040006", out)

    def test_without_git_every_file_is_read_and_it_says_so(self):
        camp = self.ignoring()
        env = dict(os.environ, PATH=str(self.tmp()))
        _, out = camp.tool("citeaddr.py", env=env)
        self.check("citeaddr reads every file where git is not installed",
                   "trace.log:1: $00040006", out)
        self.check("...and says so", "git did not run", out)

    def test_an_ignored_folder_holding_a_tracked_file_is_read_too(self):
        """Evidence forced into an ignored folder makes git answer for
        the file and no longer for the folder, which the pattern still
        names."""
        camp = self.ignoring()
        camp.write("caps/run.txt", self.WRONG)
        camp.write("caps/kept.txt", "evidence\n")
        camp.git("add", "-f", "caps/kept.txt")
        _, out = camp.tool("citeaddr.py", "caps")
        self.check("...and so is one that holds a tracked file",
                   "run.txt:1: $00040006", out)

    def test_a_tracked_file_is_read_whatever_the_patterns_say(self):
        camp = self.ignoring()
        camp.git("add", "-f", "docs/trace.log")
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr reads a tracked file an ignore pattern matches",
                   "trace.log:1: $00040006", out)

    def test_with_no_repository_every_file_is_read_and_it_says_so(self):
        camp = self.built()
        camp.write(".gitignore", "*.log\n")
        camp.write("docs/trace.log", self.WRONG)
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr reads every file where there is no repository",
                   "trace.log:1: $00040006", out)
        self.check("...and says it could not ask git", "not a git repository",
                   out)


class TestRefusals(Cited):
    """A stale config's output reads exactly like a tree with nothing to
    check."""

    def refuses(self, camp, name, wanted):
        got, out = camp.tool("citeaddr.py")
        if got.returncode == 0:
            v = "ran"
        else:
            v = "refused" if wanted in out else "wrong-message"
        self.check(name, "refused", v)

    def test_an_anchor_regex_with_no_addr_group(self):
        camp = self.built()
        self.anchors(camp, [["labels.s", "^(?P<label>[A-Za-z_]+):"]])
        self.refuses(camp, "citeaddr refuses an anchor regex with no addr "
                           "group", "(?P<addr>")

    def test_a_pattern_that_matches_no_anchor(self):
        camp = self.built()
        self.anchors(camp, [["labels.s",
                             "^NOSUCH:\\t; \\$(?P<addr>[0-9A-F]+)$"]])
        self.refuses(camp, "citeaddr refuses a pattern that matches no "
                           "anchor", "no anchor")

    def test_two_images_that_share_addresses(self):
        """Read from the first that holds it, a listing of the second is
        judged against another program's bytes, and nothing says so."""
        camp = self.built()
        (camp.state / "images.json").write_text(json.dumps(
            {"images": ["re/pay.bin@0x4000A", "re/code.bin@0x40000"]}))
        self.refuses(camp, "citeaddr refuses images that share addresses",
                     "code.bin and pay.bin share addresses from $0004000A")
        self.refuses(camp, "...and says what the campaign does about it",
                     "a base of its own")

    def test_an_empty_image_shares_nothing(self):
        camp = self.built()
        (camp.state / "e.bin").write_bytes(b"")
        (camp.state / "images.json").write_text(json.dumps(
            {"images": ["re/code.bin@0x40000", "re/e.bin@0x40004",
                        "re/pay.bin@0x50000"]}))
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr does not take an empty image for one that "
                   "shares addresses", f"claims.md:{MID}: $00040004", out)

    def test_a_payload_it_cannot_count(self):
        """Decimal bytes count zero `$`, so the span would open over the
        row's own data and bless citations into it. The anchor regex is
        deliberately loose — the natural spelling a campaign writes —
        because a strict one never hands the tool the bad payload."""
        camp = self.built()
        camp.write("seeded.s",
                   "\tdc.b\t1,2,3\t; $50000\n\trts\n\tdc.b\t$CC\t; $50005\n")
        self.anchors(camp, [["seeded.s",
                             "^\\tdc\\.b\\t(?P<bytes>[^;]*?)"
                             "\\t; \\$(?P<addr>[0-9A-F]+)$"]])
        self.refuses(camp, "citeaddr refuses a payload it cannot count",
                     "$XX per byte")

    def test_anchors_that_run_backwards(self):
        """The file's order and its marks disagreeing: absorbing that
        silently reports a smaller tree as clean."""
        camp = self.built()
        camp.write("desc.s",
                   "B:\t; $50008\n\tnop\nA:\t; $50000\n\trts\nC:\t; $50010\n")
        self.anchors(camp, [["desc.s",
                             "^(?P<label>[A-Za-z_]+):\\t; "
                             "\\$(?P<addr>[0-9A-F]+)$"]])
        self.refuses(camp, "citeaddr refuses anchors that run backwards",
                     "below the")


class TestSpans(Cited):

    def test_a_lowercase_tail_mark_truncates(self):
        """A mark the pattern missed would not merely go unread: the data
        line would drop its span instead of truncating it, and the lost
        coverage prints as a smaller clean tree."""
        sys.path.insert(0, str(TOOLS))
        import citeaddr
        p = self.tmp() / "lower.s"
        p.write_text("Lo:\t; $40000\n\tnop\n\tdc.b\t$ff\t; $4000a\n"
                     "Hi:\t; $4000c\n")
        found, matched = citeaddr.spans(
            p, re.compile(r"^(?P<label>[A-Za-z_]+):\t; \$(?P<addr>[0-9A-Fa-f]+)$"),
            citeaddr.DATA_BUILTIN)
        problems = []
        if matched != 2:
            problems.append(f"matched {matched}")
        if (0x40000, 0x4000A) not in found:
            problems.append(f"the lowercase mark dropped its span: {found}")
        self.check("a lowercase tail mark truncates the span it closes",
                   "lowercase mark truncates",
                   "; ".join(problems) or "lowercase mark truncates")

    def test_coverage_is_a_union_not_a_sum(self):
        """A second anchors entry attesting bytes the first already covers
        — the same file anchored two ways is the ordinary shape — must not
        inflate the byte total: a double-counted byte reads as coverage
        that does not exist."""
        camp = self.built()
        def total():
            _, out = camp.tool("citeaddr.py", "--verbose")
            m = re.search(r"over (\d+) bytes", out)
            return m.group(1) if m else ""
        single = total()
        self.anchors(camp, ANCHORS + [ANCHORS[0]])
        double = total()
        if not single or not double:
            v = "NO-BYTE-TOTAL-PRINTED"
        elif single == double:
            v = "COUNTED-THE-UNION"
        else:
            v = f"COUNTED-A-BYTE-TWICE: {single} vs {double}"
        self.check("an overlapping anchors entry does not inflate coverage",
                   "COUNTED-THE-UNION", v)

    def test_a_span_past_every_image_is_reported(self):
        """An unjudged citation and a judged-clean one must not print the
        same report.

        The ghost claim shares its line with a citation that must flag,
        because "passed over" and "never scanned" otherwise print the same
        nothing — the flagged neighbour is what proves the line reached the
        scan.
        """
        camp = self.built()
        camp.append("labels.s",
                    "Ghost:\t; $70000\n\tnop\n\trts\nEnd:\t; $70004\n")
        camp.append("docs/claims.md",
                    "A second mid at $40004 sits beside the ghost start "
                    "$70000.\n")
        _, out = camp.tool("citeaddr.py")
        self.check("citeaddr names a span no image covers",
                   "NAMED-THE-UNBACKED-SPAN",
                   "NAMED-THE-UNBACKED-SPAN"
                   if "no image covers this span" in out
                   else f"SILENT-ON-IT: {out}")
        self.check("...the ghost claim's own line provably reached the scan",
                   "LINE-WAS-SCANNED",
                   "LINE-WAS-SCANNED"
                   if f"claims.md:{GHOST}: $00040004" in out
                   else "LINE-NEVER-REACHED-THE-SCAN")
        # A membership test that misses its own lower boundary calls the
        # span's first byte outside it, and an address outside an unbacked
        # span but inside no backed one is flagged — so an unjudgeable
        # citation would read as a wrong one.
        self.check("...and a citation at its first byte is passed over, not "
                   "flagged", "PASSED-IT-OVER",
                   "FLAGGED-THE-UNJUDGEABLE"
                   if f"claims.md:{GHOST}: $00070000" in out
                   else "PASSED-IT-OVER")


if __name__ == "__main__":
    unittest.main()
