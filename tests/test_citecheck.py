"""citecheck's report, its index discipline, and every way it refuses.

Most of these are refusals, and every one of them replaces an answer the
tool used to give: `no changed rule lines` over a tree it could not read
is the shape this file exists to keep out.

The verdict tokens appear in nothing the tools print, so no arm can pass
on the subject's own complaint.
"""

import json
import os
import unittest

from support import TOOLS, Suite, python, run

PROJECT = """{
  "rule_paths": ["src/game/"],
  "comment_sources": [["src/game/*.py", ["#"]]]
}
"""
IMAGES = '{"ranges": ["$1000..$1FFFF"]}\n'


class Checked(Suite):

    def seeded(self, project=PROJECT, images=IMAGES):
        camp = self.campaign(project=project, images=images)
        camp.write("src/game/rule.py", "x = 1\n")
        camp.commit("seed")
        # One uncommitted cited line, always. A clean tree returns before
        # it reads the ledger or the manifest, so a refusal about either
        # would never be reached and its check would pass on an empty run.
        camp.write("src/game/claim.py", "c = 1  # $1234, from the listing\n")
        return camp

    def section(self, report, name):
        """One section's own text, sliced at the next header — every
        section after the named one would otherwise count as inside it."""
        if f"== {name}" not in report:
            return ""
        return report.split(f"== {name}")[1].split("\n==")[0]

    def shim(self, name, script):
        """A directory holding a fake `git`, and a PATH that finds it."""
        d = self.tmp() / name
        d.mkdir(parents=True, exist_ok=True)
        git = d / "git"
        git.write_text(script)
        git.chmod(0o755)
        return d, dict(os.environ, PATH=f"{d}{os.pathsep}{os.environ['PATH']}")


class TestIndexDiscipline(Checked):
    """`git diff` with no rev is worktree-vs-index: blind to an untracked
    file, and blind again once a change is fully staged — the state a
    pre-commit hook runs in. Both print what a clean tree prints."""

    def test_a_fully_staged_change_is_seen(self):
        camp = self.seeded()
        camp.append("src/game/rule.py", "y = 2\n")
        camp.git("add", "-A")
        # The precondition, asserted: this case reads identically either
        # side of `add -A`, so if staging silently did nothing it would
        # pass over an unexercised path and report green.
        status = camp.git("status", "--short").stdout.splitlines()
        indexed = sum(1 for ln in status if ln[:1] in "MAD")
        worktree = sum(1 for ln in status if ln[1:2] in "MAD?")
        if not indexed:
            precond = "PRECOND-NONE-IN-INDEX"
        elif worktree:
            precond = "PRECOND-WORKTREE-STILL-DIRTY"
        else:
            precond = "PRECOND-MET"
        self.check("the staged fixture reached the staged state",
                   "PRECOND-MET", precond)
        got, out = camp.tool("citecheck.py")
        self.check("citecheck sees a fully staged change", "rule.py:2", out,
                   got.returncode)

    def test_an_untracked_file_is_seen(self):
        camp = self.seeded()
        camp.write("src/game/untracked.py",
                   "g = 7  # $BEEF, from the listing\n")
        got, out = camp.tool("citecheck.py")
        self.check("citecheck sees an untracked file", "$BEEF", out,
                   got.returncode)

    def test_reading_does_not_stage(self):
        """A checker that mutates the index can leave a tree it was only
        asked to look at, which is why untracked files are diffed against
        /dev/null rather than `add -N`ed."""
        camp = self.seeded()
        camp.write("src/game/untracked.py", "g = 7  # $BEEF\n")
        camp.tool("citecheck.py")
        out = camp.git("status", "--short", "--",
                       "src/game/untracked.py").stdout
        self.check("citecheck left the index alone",
                   "?? src/game/untracked.py", out)

    def test_reads_past_a_line_shaped_like_a_diff_header(self):
        """An added line whose own text begins `++ ` renders as `+++ ` and
        wears a file header's shape exactly."""
        camp = self.seeded()
        camp.write("src/game/decoy.py",
                   "++ quoting a diff\nq = 8  # $FACE, after the decoy\n")
        got, out = camp.tool("citecheck.py")
        self.check("citecheck reads past a line shaped like a diff header",
                   "$FACE", out, got.returncode)

    def test_refuses_an_embedded_repository(self):
        """`ls-files` reports the directory rather than its files, and
        `git diff --no-index` against a directory exits 1 — the same status
        that means "there is a diff"."""
        camp = self.seeded()
        camp.write("src/game/vendored/lib.py", "v = 8  # $CAFE, unread\n")
        from support import run
        run("git", "init", "-q", camp.root / "src/game/vendored")
        got, out = camp.tool("citecheck.py")
        if got.returncode == 0:
            verdict = "RAN-CLEAN"
        elif "does not look inside" in out:
            verdict = "STOPPED"
        else:
            verdict = "FAILED-ELSEWHERE"
        self.check("citecheck refuses an embedded repository it cannot diff",
                   "STOPPED", verdict)

    def test_reads_past_a_symlink_to_a_directory(self):
        """The reason the refusal keys on the trailing slash rather than on
        the exit status: a symlink to a directory fails the same
        `--no-index` call the same way and is not the same case. `ls-files`
        names it without a slash and enumerates the target's files
        separately, so the report is complete."""
        camp = self.seeded()
        camp.write("src/game/real/r.py", "r = 9  # $D00D, behind a link\n")
        os.symlink("real", str(camp.root / "src/game/dirlink.py"))
        got, out = camp.tool("citecheck.py")
        self.check("citecheck reads past a symlink to a directory", "$D00D",
                   out, got.returncode)


class TestRulePathMatching(Checked):

    def test_a_rule_path_is_a_segment_not_a_prefix(self):
        """`startswith` alone matched a sibling whose name merely begins
        the same way, so `view.rs` claimed `view.rs.orig`. Under a
        directory entry a .orig really is a rule path and stays included —
        asserted so nobody "fixes" that half."""
        import sys
        sys.path.insert(0, str(TOOLS))
        import citecheck
        # The cache behind rule_paths(), because the config is read on use
        # and this probe is about the matcher.
        keep = citecheck._PATHS
        self.addCleanup(setattr, citecheck, "_PATHS", keep)
        citecheck._PATHS = ("src/game/", "src-tauri/src/view.rs")
        ok = citecheck.in_rule_paths
        problems = []
        for path, want, why in (
                ("src-tauri/src/view.rs", True, "lost the file entry itself"),
                ("src-tauri/src/view.rs.orig", False,
                 "a merge .orig became rule source"),
                ("src-tauri/src/view.rs~", False,
                 "an editor backup became rule source"),
                ("src-tauri/src/viewer.rs", False,
                 "a sibling sharing a prefix matched"),
                ("src/game/rule.py", True,
                 "lost a file under a directory entry"),
                ("src/game/rule.py.orig", True,
                 "a directory entry must still cover it")):
            if bool(ok(path)) != want:
                problems.append(why)
        self.check("a rule path is a segment, not a string prefix",
                   "rule paths ok", "; ".join(problems) or "rule paths ok")


class TestNoPortYet(Checked):

    def both(self, paths, declared, port=False):
        """What each tool answers a campaign with, or without, its port."""
        project = {"rule_paths": paths}
        if declared is not None:
            project["no_port_yet"] = declared
        camp = self.campaign(project=json.dumps(project))
        if port:
            camp.write("src/rules/a.py", "x = 1\n")
        for tool in ("citecheck.py", "invented.py"):
            got, out = camp.tool(tool)
            yield tool, camp, out, got.returncode

    def test_a_campaign_that_declares_it_is_told_so(self):
        for tool, camp, out, status in self.both(["src/rules/"], True):
            self.check(f"{tool} says that there is no port, where declared",
                       "no port yet, as the campaign declares: nothing was "
                       "checked", out, status)
            self.check(f"...and {tool} names the root and the paths",
                       f"exists under {camp.root}: src/rules/", out)

    def test_the_others_are_refused(self):
        for what, paths, declared, port, want in (
                ("no port and no declaration", ["src/rules/"], None, False,
                 "no rule_paths entry exists"),
                ("a declaration that says false", ["src/rules/"], False,
                 False, "no rule_paths entry exists"),
                ("a declaration beside a port", ["gone/", "src/rules/"], True,
                 True, "Remove 'no_port_yet'"),
                ("a declaration with no path", [], True, True,
                 "needs rule_paths to say where"),
                ("a declaration over the seed's paths", ["REPLACE-ME/x/"],
                 True, True, "needs rule_paths to say where"),
                ("a declaration over a path from the root",
                 ["/src/rules/"], True, True, "it holds '/src/rules/'"),
                ("a declaration over a pattern", ["src/rules/*.py"], True,
                 True, "it holds 'src/rules/*.py'"),
                ("a declaration over a pattern of a shell",
                 ["src/{rules,ui}/"], True, True, "it holds 'src/{rules"),
                ("a declaration over a path with a space",
                 ["src/rules/", "src/rules/ "], True, False,
                 "it holds 'src/rules/ '"),
                ("a declaration over a file",
                 ["src/rules/a.py/"], True, True, "the port is there"),
                ("a declaration that is a word", ["src/rules/"], "yes", False,
                 "'no_port_yet' must be true or false")):
            for tool, _, out, status in self.both(paths, declared, port):
                self.check(f"{tool} refuses {what}", want, out,
                           0 if status else 1)


    def test_a_ledger_is_not_written_under_it(self):
        for port, want in ((False, "--record: nothing was recorded"),
                           (True, "Remove 'no_port_yet'")):
            camp = self.campaign(project=json.dumps(
                {"rule_paths": ["src/rules/"], "no_port_yet": True}))
            if port:
                camp.write("src/rules/a.py", "x = 1  # $1234\n")
            camp.commit("seed")
            got, out = camp.tool("citecheck.py", "--record", "HEAD")
            self.check("--record refuses under the declaration, "
                       f"{'with' if port else 'without'} a port", want, out,
                       0 if got.returncode else 1)

    def test_a_port_is_seen_from_the_top_of_git(self):
        """`citecheck` reads `rule_paths` from there."""
        over = self.tmp()
        run("git", "init", "-q", over)
        camp = self.campaign(git=False, at=over / "camp", project=json.dumps(
            {"rule_paths": ["camp/src/"], "no_port_yet": True}))
        (camp.root / "src").mkdir()
        for tool in ("citecheck.py", "invented.py"):
            got = python(camp.tools / tool, cwd=camp.root)
            self.check(f"{tool} sees a port below the top of git",
                       f"camp/src/ exists under {over}",
                       got.stdout + got.stderr, 0 if got.returncode else 1)

    @unittest.skipIf(os.geteuid() == 0, "root reads every folder")
    def test_a_folder_it_cannot_read_is_no_answer(self):
        camp = self.campaign(project=json.dumps(
            {"rule_paths": ["src/rules/"], "no_port_yet": True}))
        (camp.root / "src").mkdir(mode=0)
        self.addCleanup((camp.root / "src").chmod, 0o700)
        for tool in ("citecheck.py", "invented.py"):
            got, out = camp.tool(tool)
            self.check(f"{tool} refuses a folder that it cannot read",
                       "cannot tell whether the port is there", out,
                       0 if got.returncode else 1)


class TestDiffHeaders(Checked):
    """Every `+++` header must be consumed, not only the ones that parse:
    an unmatched header leaves `path` on the previous file, and the header
    line starts with `+`, so it becomes that file's rule line and inherits
    its citation."""

    def test_a_deletion_and_a_spaced_name(self):
        camp = self.seeded()
        camp.write("src/game/doomed.py", "gone = 1\n")
        camp.write("src/game/ante.py", "ante = 0\n")
        camp.commit("seed the deletion")
        # The deletion needs a rule file before it in the diff, which git
        # orders by path — `ante.py` < `doomed.py`.
        camp.append("src/game/ante.py", "p = 1  # $ACE1, from the listing\n")
        camp.git("rm", "-q", "src/game/doomed.py")
        camp.git("add", "src/game/ante.py")
        camp.write("src/game/nam éd.py", "u = 1  # $FACE, listed\n")
        got, out = camp.tool("citecheck.py")
        self.check("a non-ASCII, spaced name keeps its own citation",
                   "nam éd.py:1", out, got.returncode)
        # The phantom is the deletion's own header read as a rule line of
        # ante.py, the file before it — so it shows up as `+ /dev/null`.
        self.check("a staged deletion invents no rule line", "NO-PHANTOM",
                   "PHANTOM-DELETION-LINE" if "/dev/null" in out
                   else "NO-PHANTOM")
        self.check("the real citation survives beside a deletion",
                   "NO-PHANTOM",
                   "NO-PHANTOM" if "$ACE1" in out else "LOST-THE-REAL-CITATION")


class TestAddressSpace(Checked):
    """A `$`-token is a shape, not an address, and the ledger's worth is
    that everything in it was read."""

    SPACE = ("pen = 1  # $0900, two packed bytes that are not an address\n"
             "hw = 2  # $FF8260, the shift-mode register\n"
             "real = 3  # $1F00, read off the listing\n")

    def test_a_token_in_no_mapped_range_is_not_an_address(self):
        camp = self.seeded()
        camp.write("src/game/space.py", self.SPACE)
        _, report = camp.tool("citecheck.py")
        problems = []
        if not self.section(report, "SUSPECT"):
            problems.append("no SUSPECT section at all")
        elif not self.section(report, "CITED"):
            problems.append("no CITED section at all")
        else:
            if "$0900" not in self.section(report, "SUSPECT"):
                problems.append("a token in no mapped range was taken for an "
                                "address")
            if "$0900" in self.section(report, "CITED"):
                problems.append("the suspect token was cited anyway")
            # A line whose only citation was not an address is a line
            # nothing vouches for, and dropping the token silently would
            # leave it looking cited.
            if "space.py:1" not in self.section(report, "UNCITED"):
                problems.append("the line kept a citation it no longer has")
            # The machine's own ranges need no declaring, or every campaign
            # would write the same hardware map into its own manifest.
            if "$FF8260" not in self.section(report, "CITED"):
                problems.append("a hardware register was rejected")
            if "$1F00" not in self.section(report, "CITED"):
                problems.append("an address inside the declared range was "
                                "rejected")
        self.check("a token in no mapped range is not an address",
                   "address space ok", "; ".join(problems) or
                   "address space ok")

    def test_record_does_not_bank_a_suspect_token(self):
        camp = self.seeded()
        camp.write("src/game/space.py", self.SPACE)
        camp.commit("space")
        camp.tool("citecheck.py", "--record", "HEAD")
        led = (camp.state / "verified.json").read_text()
        self.check("--record does not bank a suspect token",
                   "BANKED-ONLY-ADDRESSES",
                   "BANKED-A-NON-ADDRESS" if "$0900" in led
                   else "BANKED-ONLY-ADDRESSES")
        # The precondition: it banked *something*, or the assertion above
        # passes on a ledger that was never written.
        self.check("...and banked the real ones", "LEDGER-WAS-WRITTEN",
                   "LEDGER-WAS-WRITTEN" if "$FF8260" in led
                   else "LEDGER-EMPTY-SO-VACUOUS")


class TestLanguages(Checked):
    """What carries a rule is a question about the language the line is
    written in. Asserted by line number, because the CITED section prints
    addresses rather than bodies."""

    FILES = {
        "src/game/lang.rs":
            "pub fn rs_signature(world: &World, binary: &[u8]) -> Vec<TextRun> {\n"
            "Ok(())\n} else {\n} else if rs_conditional > 3 {\n"
            "let rs_operator = base - 1;\n",
        "src/game/lang.js":
            "async function js_signature(stop) {\nreturn;\n"
            "import { thing } from './y.js';\n"
            "closeScreen(h.handler === JS_STOP);\nconst js_literal = 320;\n",
        "src/game/lang.zig":
            "const zig_binding = 3;\n}\nconst zig_declaration;\n",
        "src/game/notes.rs":
            "// A note mentioning #[test] in prose, which is not a test "
            "module.\n    let after_the_note = damage + 1;\n",
    }

    def test_what_carries_a_rule_is_the_languages_question(self):
        camp = self.seeded()
        for path, body in self.FILES.items():
            camp.write(path, body)
        _, report = camp.tool("citecheck.py")
        problems = []
        if "== UNCITED" not in report:
            problems.append("no UNCITED section")
        else:
            for where, why in (
                    # Rust: the signature and the propagation, and the
                    # anchoring that came with them.
                    ("lang.rs:4", "`} else if x > 3 {` is a condition, and a "
                                  "condition is a rule"),
                    ("lang.rs:5", "an operator states something"),
                    ("lang.js:4", "a comparison is a claim"),
                    ("lang.js:5", "a literal is a claim"),
                    # An unrecognised language reports too much rather than
                    # too little: a wrong UNCITED costs a reader a minute, a
                    # wrong TRIVIAL is silent.
                    ("lang.zig:1", "an unknown extension must not get a "
                                   "language's exemptions"),
                    ("lang.zig:3", "an unknown extension was given Rust's "
                                   "bare-declaration arm"),
                    ("notes.rs:2", "a comment mentioning #[test] opened a "
                                   "test module")):
                if where not in report:
                    problems.append(f"{where} was dropped in silence: {why}")
            for where, why in (
                    ("lang.rs:1", "a fn signature with no body states "
                                  "nothing"),
                    ("lang.rs:2", "Ok(()) is propagation punctuation"),
                    ("lang.rs:3", "a bare `} else {` is structure"),
                    # JS: before the per-language table these four were
                    # reported alike, and a campaign kept its 2500-line JS
                    # file out of rule_paths rather than read them.
                    ("lang.js:1", "a JS function signature states nothing"),
                    ("lang.js:2", "a bare return states nothing"),
                    ("lang.js:3", "an import states nothing"),
                    ("lang.zig:2", "a bare close is structure in any "
                                   "language")):
                if where in report:
                    problems.append(f"{where} was reported: {why}")
        self.check("what carries a rule is a question about the language",
                   "languages ok", "; ".join(problems) or "languages ok")

    def test_an_exported_constant_is_not_an_export_statement(self):
        """A blanket `^\\s*export\\s+` swallowed a game constant — the
        silent drop the language table's own comment warns about,
        introduced by the commit that wrote the comment."""
        camp = self.seeded()
        camp.write("src/game/exports.js",
                   "export const MAX_HP = 12;\nexport function draw() {\n"
                   "import { thing } from './y.js';\n")
        _, report = camp.tool("citecheck.py")
        problems = []
        if "== UNCITED" not in report:
            problems.append("no UNCITED section")
        else:
            if "exports.js:1" not in report:
                problems.append("`export const MAX_HP = 12;` is a game "
                                "constant and vanished in silence")
            if "exports.js:2" in report:
                problems.append("an exported signature states nothing")
            if "exports.js:3" in report:
                problems.append("an import states nothing")
        self.check("an exported constant is not an export statement",
                   "exports ok", "; ".join(problems) or "exports ok")


class TestVocabulary(Checked):
    """`untraced_markers` adds to the built-in, and only a declared token
    is added: a marker nobody named must stay UNCITED, or the key reads as
    "any shouty token exempts a line"."""

    VOCAB = ("a = 1  # PORT: a marker this campaign named for itself\n"
             "b = 2  # PRIOR-ART: a token no campaign declared\n"
             "c = 3  # INVENTED: the marker built in, listed or not\n")
    WITH_PORT = ('{"rule_paths": ["src/game/"], '
                 '"untraced_markers": ["PORT:"]}\n')

    def vocab(self, project):
        camp = self.seeded(project=project)
        camp.write("src/game/vocab.py", self.VOCAB)
        return camp

    def test_a_campaigns_token_joins_the_builtin(self):
        camp = self.vocab(self.WITH_PORT)
        _, report = camp.tool("citecheck.py")
        problems = []
        if not (self.section(report, "MARKED")
                and self.section(report, "UNCITED")):
            problems.append("a section is missing")
        else:
            if "vocab.py:1" not in self.section(report, "MARKED"):
                problems.append("a campaign's own untraced_markers was "
                                "ignored")
            if "vocab.py:2" not in self.section(report, "UNCITED"):
                problems.append("an undeclared token exempts a line; the key "
                                "is not a list, it is a mood")
            if "vocab.py:3" not in self.section(report, "MARKED"):
                problems.append("INVENTED: stopped being recognised once the "
                                "key named something else")
        self.check("untraced_markers adds a campaign's token to the built-in",
                   "vocabulary ok", "; ".join(problems) or "vocabulary ok")

    def test_invented_reads_the_same_vocabulary(self):
        """Both tools read the one key, so a campaign cannot be told two
        different untraced sets depending on which it ran."""
        camp = self.vocab(self.WITH_PORT)
        _, report = camp.tool("invented.py")
        problems = []
        if "(INVENTED: + PORT:)" not in report:
            problems.append("invented names a vocabulary citecheck does not "
                            "share")
        if "vocab.py:1" not in report:
            problems.append("the campaign's own token listed nothing")
        if "vocab.py:2" in report:
            problems.append("an undeclared token was listed")
        if "vocab.py:3" not in report:
            problems.append("the built-in marker listed nothing")
        self.check("invented reads the same vocabulary citecheck does",
                   "inventory ok", "; ".join(problems) or "inventory ok")

    # `PORT:` inside a longer name, twice, and as a word of its own, twice:
    # bare, and under Markdown's emphasis. `#HOST:` opens with a character
    # no name holds, so it is found against the digit before it.
    INSIDE = ("VIEWPORT: int = 16\n"
              "d = 4  # PORT: the token as a word of its own\n"
              "VIEW_PORT: int = 16\n"
              "e = 5  # _PORT:_ the token under emphasis\n"
              "f = 6#HOST: a token that opens with its own boundary\n")
    ALONE = (2, 4, 5)

    def inside(self):
        camp = self.seeded(project='{"rule_paths": ["src/game/"], '
                           '"untraced_markers": ["PORT:", "#HOST:"]}\n')
        camp.write("src/game/vocab.py", self.INSIDE)
        return camp

    def test_a_marker_inside_a_longer_word_marks_nothing(self):
        """A line that merely names such a word is asked for its address:
        classed MARKED, it cites nothing and nobody reads it."""
        _, report = self.inside().tool("citecheck.py")
        problems = []
        for n in range(1, 6):
            want = "MARKED" if n in self.ALONE else "UNCITED"
            if "vocab.py:%d:" % n not in self.section(report, want):
                problems.append("line %d is not %s" % (n, want))
        self.check("a marker inside a longer word does not mark the line",
                   "whole word ok", "; ".join(problems) or "whole word ok")

    def test_invented_does_not_count_a_marker_inside_a_longer_word(self):
        _, report = self.inside().tool("invented.py")
        problems = []
        for n in range(1, 6):
            if ("vocab.py:%d " % n in report) != (n in self.ALONE):
                problems.append("line %d is %s" % (
                    n, "not listed" if n in self.ALONE else "listed"))
        if "3 untraced behaviours (" not in report:
            problems.append("the total is not 3")
        self.check("invented does not count a marker inside a longer word",
                   "whole word counted", "; ".join(problems)
                   or "whole word counted")

    def test_a_blank_marker_refuses(self):
        """A blank token is in every line, so one entry marks the whole
        diff — and a report saying nothing is untraced and one saying
        everything is are both a clean-looking run."""
        camp = self.vocab('{"rule_paths": ["src/game/"], '
                          '"untraced_markers": [""]}\n')
        got, out = camp.tool("citecheck.py")
        if "non-empty tokens" not in out:
            v = f"NO-SUCH-MESSAGE: {out}"
        else:
            v = "STOPPED" if got.returncode else "REPORTED-ANYWAY"
        self.check("a blank untraced marker refuses rather than marking "
                   "every line", "STOPPED", v)

    def test_a_scalar_marker_refuses(self):
        """"PORT:" iterates into five one-character tokens, and "P" is in
        most lines of most files."""
        camp = self.vocab('{"rule_paths": ["src/game/"], '
                          '"untraced_markers": "PORT:"}\n')
        got, out = camp.tool("citecheck.py")
        if "must be a list" not in out:
            v = f"NO-SUCH-MESSAGE: {out}"
        else:
            v = "STOPPED" if got.returncode else "REPORTED-ANYWAY"
        self.check("untraced_markers written as a scalar refuses", "STOPPED",
                   v)

    def test_an_absent_key_leaves_the_builtin_alone(self):
        """Absent is its ordinary state — one campaign declares it and the
        other does not."""
        camp = self.vocab('{"rule_paths": ["src/game/"]}\n')
        _, report = camp.tool("citecheck.py")
        marked = self.section(report, "MARKED")
        problems = []
        if not marked:
            problems.append("no MARKED section")
        else:
            if "vocab.py:3" not in marked:
                problems.append("INVENTED: needs the key declared to work")
            if "vocab.py:1" in marked:
                problems.append("PORT: was honoured with no key declaring it")
        self.check("an absent untraced_markers leaves the built-in marker "
                   "alone", "bare ok", "; ".join(problems) or "bare ok")


class TestValueEscape(Checked):
    """A number that is not an address must not reach the ledger.

    An entry means "a review read this address". A 16-bit sentinel banked
    as one is a claim nobody can check, and it filters real work out of
    later reviews once the value collides with a short-form key.

    Every fixture here carries a real citation beside the value, because
    the failure that matters is not the value surviving — it is the
    address going with it. A line reported as vouched for by nothing is
    the loud version of a review's work being discarded.
    """

    # The marker sits against its token. Both campaigns write it this way
    # and it is the only shape that can be read unambiguously.
    ADJACENT = {
        "the value first": "# $FFFE (citeaddr:value) sentinel at $00014000",
        "a real address first":
            "# $00013C36 cmpi.w against $FFFE (citeaddr:value) ends it",
        "an immediate": "# link.w a6,#$FD6A (citeaddr:value) at $00018E9A",
    }

    def cited_section(self, camp, line, name="v"):
        camp.write(f"src/game/{name}.py", f"{name} = 1  {line}\n")
        camp.commit("port the walk")
        got, out = camp.tool("citecheck.py", "HEAD")
        return got, self.section(out, "CITED")

    def test_a_marked_value_goes_and_its_neighbour_stays(self):
        for why, line in self.ADJACENT.items():
            got, cited = self.cited_section(self.seeded(), line)
            gone = [t for t in ("$FFFE", "$FD6A") if t in cited]
            kept = [t for t in ("$00014000", "$00013C36", "$00018E9A")
                    if t in cited]
            if gone:
                verdict = f"BANKED-A-VALUE: {' '.join(gone)}"
            elif not kept:
                verdict = "DROPPED-THE-REAL-ADDRESS-TOO"
            else:
                verdict = "ONLY-THE-VALUE-WENT"
            self.check(f"citecheck exempts a marked value, {why}",
                       "ONLY-THE-VALUE-WENT", verdict, got.returncode)

    def test_a_wrapped_marker_still_reaches_its_token(self):
        """Prose wrapped after the fact puts the marker on the next line.
        A line break separates nothing a reader would call a word."""
        camp = self.seeded()
        camp.write("src/game/w.py",
                   "# leaves at once on an element of $FFFF\n"
                   "# (citeaddr:value), and $0001A5B6 picks the array\n"
                   "w = 1  # the store\n")
        camp.commit("wrap")
        got, out = camp.tool("citecheck.py", "HEAD")
        cited = self.section(out, "CITED")
        if "$FFFF" in cited:
            verdict = "BANKED-THE-WRAPPED-VALUE"
        elif "$0001A5B6" not in cited:
            verdict = "DROPPED-THE-REAL-ADDRESS-TOO"
        else:
            verdict = "ONLY-THE-VALUE-WENT"
        self.check("citecheck reads a marker wrapped onto the next line",
                   "ONLY-THE-VALUE-WENT", verdict, got.returncode)

    def test_an_ambiguous_marker_keeps_both(self):
        """`$1234's cmpi (citeaddr:value)` marks a value the line spells
        `0xFFFF`; `$FFFE no-element sentinel (citeaddr:value)` marks the
        token itself. The two are `token words marker` alike, so the
        ambiguous case keeps the token — banking a value is visible, and
        discarding an address is not."""
        for why, line, real in (
                ("the token is a real address",
                 "# if which != 0xFFFF  $0001A3BC's cmpi (citeaddr:value)",
                 "$0001A3BC"),
                ("a noun sits between",
                 "# $FFFE no-element sentinel (citeaddr:value) at $00014000",
                 "$00014000")):
            got, cited = self.cited_section(self.seeded(), line)
            self.check(f"citecheck keeps an ambiguous marker's token, {why}",
                       real, cited, got.returncode)

    def test_a_marker_that_did_not_take_is_named(self):
        """Keeping the token is the safe choice only if somebody is told.
        Silent, it is a sentinel banked as an address with nothing saying
        why — which is the bug this commit exists to close."""
        camp = self.seeded()
        camp.write("src/game/a.py",
                   "a = 1  # $FFFE no-element sentinel (citeaddr:value) ok\n")
        camp.commit("ambiguous")
        got, out = camp.tool("citecheck.py", "HEAD")
        named = self.section(out, "MARKER NOT TAKEN")
        if "$FFFE" not in named:
            verdict = "KEPT-IT-SILENTLY"
        elif "$FFFE" not in self.section(out, "CITED"):
            verdict = "DID-NOT-KEEP-THE-TOKEN"
        else:
            verdict = "KEPT-AND-SAID-SO"
        self.check("citecheck names a marker that did not take",
                   "KEPT-AND-SAID-SO", verdict, got.returncode)

    def test_a_marker_that_took_is_not_named(self):
        """A section that fires on every marker is one nobody reads."""
        camp = self.seeded()
        camp.write("src/game/b.py",
                   "b = 1  # $FFFE (citeaddr:value) at $00014000\n")
        camp.commit("adjacent")
        got, out = camp.tool("citecheck.py", "HEAD")
        self.check("...and says nothing about one that took",
                   "NOT-NAMED",
                   "NAMED-A-MARKER-THAT-WORKED"
                   if "MARKER NOT TAKEN" in out else "NOT-NAMED",
                   got.returncode)

    def test_a_marked_line_is_not_listed(self):
        """A MARKED line cites nothing by construction, so no token of its
        is banked. Listing one claims a ledger consequence that did not
        happen."""
        camp = self.seeded(project=PROJECT.replace(
            '"comment_sources"',
            '"untraced_markers": ["INVENTED"], "comment_sources"'))
        camp.write("src/game/k.py",
                   "k = 1  # INVENTED $FFFE no-element sentinel "
                   "(citeaddr:value) ok\n")
        camp.commit("marked and ambiguous")
        got, out = camp.tool("citecheck.py", "HEAD")
        if "MARKED" not in out:
            verdict = "THE-LINE-WAS-NOT-MARKED"
        elif "MARKER NOT TAKEN" in out:
            verdict = "LISTED-A-MARKED-LINE"
        else:
            verdict = "SKIPPED-THE-MARKED-LINE"
        self.check("citecheck does not list a marker on a MARKED line",
                   "SKIPPED-THE-MARKED-LINE", verdict, got.returncode)

    def test_the_row_does_not_say_move_the_marker(self):
        """Moved against a real address the marker drops a settled
        citation — the harm keeping the token exists to avoid. The row
        asks for the token to be read."""
        camp = self.seeded()
        camp.write("src/game/a.py",
                   "a = 1  # $FFFE no-element sentinel (citeaddr:value) ok\n")
        camp.commit("ambiguous")
        got, out = camp.tool("citecheck.py", "HEAD")
        head = self.section(out, "MARKER NOT TAKEN").splitlines()[0]
        self.check("citecheck asks for the token to be read, not moved",
                   "Read it", head, got.returncode)

    def test_the_row_names_the_marker_s_own_line(self):
        """A citation window is several lines deep and the marker is
        usually not on the line the finding names. A row pointing at the
        finding sends a reader to a line holding neither marker nor
        token."""
        camp = self.seeded()
        # A code line between the comment block and the cited line, which
        # is the shape that binds this: `citation_window` returns the
        # block heading the run and drops what is between, so the window's
        # length says nothing about how far above the line it sits. With
        # the two adjacent, deriving the line from that length is right by
        # accident.
        # Lines before the comment block as well as between it and the
        # cited line: the first bind the window's position inside the
        # context, the second bind that its length is not the distance.
        camp.write("src/game/d.py",
                   "a = 0\n"
                   "\n"
                   "# $FFFE no-element sentinel (citeaddr:value) here\n"
                   "def f():\n"
                   "    d = 1\n")
        camp.commit("marker above the rule line")
        got, out = camp.tool("citecheck.py", "HEAD")
        named = self.section(out, "MARKER NOT TAKEN")
        if "d.py:3" in named:
            verdict = "NAMED-THE-MARKER-LINE"
        elif "d.py:" in named:
            verdict = f"NAMED-ANOTHER-LINE: {named.strip()}"
        else:
            verdict = "SAID-NOTHING"
        self.check("citecheck names the line the marker is written on",
                   "NAMED-THE-MARKER-LINE", verdict, got.returncode)

    def test_citeaddr_mid_still_cites(self):
        """`citeaddr:mid` marks a real address cited inside an
        instruction. It is still an address a review read."""
        got, cited = self.cited_section(
            self.seeded(), "# $00001B47 citeaddr:mid held", name="m")
        self.check("citecheck still cites an address marked citeaddr:mid",
                   "$00001B47", cited, got.returncode)

    def test_a_marked_value_never_reaches_the_ledger(self):
        camp = self.seeded()
        camp.write("src/game/v.py",
                   "v = 1  # $FFFE (citeaddr:value) sentinel at $00014000\n")
        camp.commit("port the walk")
        got, out = camp.tool("citecheck.py", "--record", "HEAD")
        banked = (camp.state / "verified.json").read_text()
        if "$FFFE" in banked:
            verdict = f"BANKED-A-VALUE: {banked}"
        elif "$00014000" not in banked:
            verdict = f"BANKED-NOTHING: {banked}"
        else:
            verdict = "ONLY-THE-ADDRESS-BANKED"
        self.check("citecheck --record banks the address and not the value",
                   "ONLY-THE-ADDRESS-BANKED", verdict, got.returncode)


class TestEscapeParity(Checked):
    """The two tools that read the marker must agree on its spelling.

    They hold it separately — `citecheck` importing `citeaddr` would pull
    capstone in behind it — and a marker one honours and the other has
    never heard of is exactly how a sentinel reached a ledger.
    """

    def test_the_marker_is_spelled_the_same_in_both(self):
        import ast
        source = (TOOLS / "citeaddr.py").read_text()
        escapes = None
        for node in ast.walk(ast.parse(source)):
            if (isinstance(node, ast.Assign)
                    and getattr(node.targets[0], "id", None) == "ESCAPES"):
                escapes = ast.literal_eval(node.value)
        check = (TOOLS / "citecheck.py").read_text()
        token = None
        for node in ast.walk(ast.parse(check)):
            if (isinstance(node, ast.Assign)
                    and getattr(node.targets[0], "id", None)
                    == "VALUE_ESCAPE"):
                token = ast.literal_eval(node.value)
        if escapes is None or token is None:
            verdict = f"NOT-FOUND: citeaddr={escapes} citecheck={token}"
        elif token not in escapes:
            verdict = f"DRIFTED: {token!r} not in {escapes!r}"
        else:
            verdict = "BOTH-SPELL-IT-THE-SAME"
        self.check("citecheck and citeaddr spell the value escape alike",
                   "BOTH-SPELL-IT-THE-SAME", verdict)


class TestLedger(Checked):
    """An unreadable ledger read as an empty one stops every banked claim
    from counting, silently — and `--record` then writes the current
    commit's addresses over the file. Measured against a real campaign:
    673 entries became 2, under a `recorded 2 addresses` reading like
    success."""

    BROKEN = '{"$1234": {"claim"\n'

    def test_record_refuses_a_ledger_it_cannot_read(self):
        camp = self.seeded()
        # HEAD must carry a citation: with nothing to record the tool
        # returns before it opens the ledger, and the refusal under test
        # is never reached.
        camp.commit("claim")
        (camp.state / "verified.json").write_text(self.BROKEN)
        got, out = camp.tool("citecheck.py", "--record", "HEAD")
        if got.returncode == 0:
            v = "BANKED-OVER-A-LEDGER-IT-COULD-NOT-READ"
        elif "verified.json" in out:
            v = "RECORD-REFUSED-NAMING-THE-FILE"
        else:
            v = "RECORD-REFUSED-WITHOUT-SAYING-WHICH-FILE"
        self.check("--record refuses a ledger it cannot read",
                   "RECORD-REFUSED-NAMING-THE-FILE", v)
        # The file itself, which is the part that cannot be undone.
        self.check("the unreadable ledger was left alone", '{"$1234": {"claim"',
                   (camp.state / "verified.json").read_text())

    def test_a_report_refuses_a_ledger_it_cannot_read(self):
        """A silent {} turns every settled entry back into one to verify —
        a campaign re-reviewing ground it has already covered, with nothing
        saying why."""
        camp = self.seeded()
        (camp.state / "verified.json").write_text(self.BROKEN)
        got, out = camp.tool("citecheck.py")
        if got.returncode == 0:
            v = "REPORTED-OVER-A-LEDGER-IT-COULD-NOT-READ"
        elif "verified.json" in out:
            v = "REPORT-REFUSED-NAMING-THE-FILE"
        else:
            v = "REPORT-REFUSED-WITHOUT-SAYING-WHICH-FILE"
        self.check("a report refuses a ledger it cannot read",
                   "REPORT-REFUSED-NAMING-THE-FILE", v)

    def test_a_missing_ledger_is_a_first_day(self):
        """Without this the refusal above is free to over-reach."""
        camp = self.seeded()
        camp.write("src/game/cited.py", "w = 4  # $1234\n")
        camp.commit("cite")
        (camp.state / "verified.json").unlink()
        got, out = camp.tool("citecheck.py", "--record", "HEAD")
        self.check("a missing ledger is a first day, not a fault", "recorded",
                   out, got.returncode)

    def test_a_malformed_entry_refuses_rather_than_raising(self):
        """A ledger entry with no `claim` raised KeyError from the middle
        of the report — loud, but not a refusal, and not naming the file."""
        camp = self.seeded()
        (camp.state / "verified.json").write_text(
            '{"$12345": {"commit": "abc123"}}\n')
        got, out = camp.tool("citecheck.py")
        if got.returncode == 0:
            v = "REPORTED-AGAINST-A-MALFORMED-ENTRY"
        elif "KeyError" in out:
            v = "RAISED-INSTEAD-OF-REFUSING"
        elif "verified.json" in out:
            v = "REFUSED-NAMING-THE-FILE"
        else:
            v = "REFUSED-WITHOUT-SAYING-WHICH-FILE"
        self.check("a malformed ledger entry refuses, not raises",
                   "REFUSED-NAMING-THE-FILE", v)


class TestAnchor(Checked):
    """The subject anchor only applies when a changed line cites an address."""

    def committed_rule(self, line, subject):
        camp = self.campaign(
            project='{"rule_paths": ["src/game/"], '
                    '"comment_sources": [["src/game/*.py", ["#"]]], '
                    '"untraced_markers": ["PORT:"]}\n')
        camp.write("src/game/rule.py", "x = 1\n")
        camp.commit("seed")
        camp.write("src/game/rule.py", line)
        camp.commit(subject)
        return camp.tool("citecheck.py", "HEAD")

    def test_untraced_change_without_a_citation_needs_no_anchor(self):
        got, report = self.committed_rule(
            "x = 1\nPORT: host-only\n", "describe host rule")
        self.check("a commit with no cited address has no anchor warning",
                   "no anchor warning", "no anchor warning"
                   if "== ANCHOR" not in report else report,
                   got.returncode)

    def test_a_cited_change_still_needs_a_subject_anchor(self):
        got, report = self.committed_rule(
            "x = 2  # $1234, from the listing\n", "describe rule")
        self.check("a cited change with no subject address is reported",
                   "no anchor in the subject", report, got.returncode)

    def test_an_uncited_subject_address_is_still_reported(self):
        got, report = self.committed_rule(
            "x = 2  # $1234, from the listing\n", "$BEEF describe rule")
        self.check("an address absent from changed lines is reported",
                   "anchor $BEEF is cited by no changed line", report,
                   got.returncode)


class TestGitFailures(Checked):
    """A failing git read gave empty stdout, which is indistinguishable
    from a clean tree — so `citecheck` answered `no changed rule lines` to
    a repository it could not read at all."""

    FAILING = ("#!/bin/sh\n"
               'echo "fatal: simulated git failure" >&2\nexit 128\n')
    NO_ROOT = ("#!/bin/sh\n"
               "# Everything works except locating the top level.\n"
               'for a in "$@"; do\n'
               '  if [ "$a" = "--show-toplevel" ]; then\n'
               '    echo "fatal: simulated: cannot establish the root" >&2\n'
               "    exit 128\n  fi\ndone\n"
               'exec /usr/bin/git "$@"\n')

    def test_a_failing_git_refuses(self):
        camp = self.seeded()
        from support import run
        d, env = self.shim("nogit", self.FAILING)
        # The precondition: if the shim were not reached the case would
        # pass over an unexercised path. The token is not the verdict below.
        probe = run("git", "rev-parse", "--show-toplevel", cwd=camp.root,
                    env=env)
        self.check("the failing-git shim is the git that runs", "SHIM-REACHED",
                   "SHIM-REACHED"
                   if "simulated git failure" in probe.stderr
                   else "SHIM-NOT-ON-PATH")
        got, out = camp.tool("citecheck.py", env=env)
        if got.returncode == 0:
            v = "CALLED-AN-UNREADABLE-REPOSITORY-CLEAN"
        else:
            v = "REFUSED-AND-NAMED-GIT" if "git" in out \
                else "REFUSED-WITHOUT-NAMING-GIT"
        self.check("a failing git read refuses rather than reporting clean",
                   "REFUSED-AND-NAMED-GIT", v)

    def test_an_unlocatable_root_refuses(self):
        """A git where only `rev-parse --show-toplevel` fails isolates the
        root read from every other, which otherwise refuses first and masks
        it. This is the shape CLAUDE.md names directly: a wrong root does
        not error, it reports *clean*."""
        camp = self.seeded()
        from support import run
        d, env = self.shim("norootgit", self.NO_ROOT)
        # Both halves, separately, and from inside a known repository.
        other = run("git", "status", "--short", cwd=camp.root, env=env)
        top = run("git", "rev-parse", "--show-toplevel", cwd=camp.root,
                  env=env)
        if other.returncode != 0:
            shim = f"SHIM-BLOCKS-EVERY-COMMAND (git status {other.returncode})"
        elif "cannot establish the root" in top.stderr:
            shim = "ROOT-SHIM-REACHED"
        else:
            shim = f"ROOT-SHIM-NOT-SELECTIVE: {top.stdout}{top.stderr}"
        self.check("the root shim fails only rev-parse", "ROOT-SHIM-REACHED",
                   shim)
        got, _ = camp.tool("citecheck.py", env=env)
        self.check("an unlocatable root refuses rather than guessing",
                   "REFUSED-WITHOUT-A-ROOT",
                   "GUESSED-A-ROOT-AND-REPORTED" if got.returncode == 0
                   else "REFUSED-WITHOUT-A-ROOT")


class TestExitStatus(Checked):

    def test_findings_are_not_a_failure(self):
        """A campaign's pre-commit hook shells out to this and depends on
        the status. Only a refusal is non-zero — and every `check` asserts
        exit 0, vacuously until `main()`'s value reached `sys.exit`, which
        is why two refusals could ship unnoticed."""
        camp = self.seeded()
        camp.append("src/game/rule.py", "y = 2\n")
        got, out = camp.tool("citecheck.py")
        self.check("a run with findings still exits 0", "FINDINGS-EXIT-ZERO",
                   "FINDINGS-EXIT-ZERO" if got.returncode == 0
                   else "FINDINGS-TURNED-INTO-A-GATE")
        # ...and that run reported something, or the assertion above passes
        # on an empty tree.
        self.check("and that run had findings to report", "rule lines,", out)


class TestConfigRefusals(Checked):
    """Config is mandatory, with no defaults: the defaults were one
    campaign's Tauri layout, a path inside a consuming project living in a
    repository whose one rule is that nothing here may know a game."""

    def test_no_map_degrades_a_read_and_refuses_a_write(self):
        camp = self.seeded()
        (camp.state / "images.json").unlink()
        got, out = camp.tool("citecheck.py")
        self.check("a report with no map says it could not check",
                   "NOT VALIDATED", out, got.returncode)
        got, out = camp.tool("citecheck.py", "--record", "HEAD")
        if got.returncode == 0:
            v = "BANKED-WITHOUT-A-MAP"
        else:
            v = ("REFUSED-NAMING-THE-MANIFEST" if "images.json" in out
                 else "REFUSED-WITHOUT-SAYING-WHAT-IS-MISSING")
        self.check("--record refuses with no map to check against",
                   "REFUSED-NAMING-THE-MANIFEST", v)

    def test_no_config_refuses_naming_the_key(self):
        camp = self.seeded()
        (camp.state / "project.json").unlink()
        got, out = camp.tool("citecheck.py")
        if got.returncode == 0:
            v = "RAN-ON-A-DEFAULT-LAYOUT"
        else:
            v = ("REFUSED-NAMING-THE-KEY" if "rule_paths" in out
                 else "REFUSED-WITHOUT-NAMING-THE-KEY")
        self.check("no config is a refusal naming the key",
                   "REFUSED-NAMING-THE-KEY", v)

    def test_a_missing_key_refuses_naming_the_key(self):
        """The likelier case, and the message has to distinguish it from no
        config at all."""
        camp = self.seeded(project='{"comment_sources": []}\n')
        got, out = camp.tool("citecheck.py")
        if got.returncode == 0:
            v = "RAN-ON-A-DEFAULT-LAYOUT"
        else:
            v = ("REFUSED-NAMING-THE-KEY" if "has no 'rule_paths'" in out
                 else "REFUSED-WITHOUT-NAMING-THE-KEY")
        self.check("a missing key is a refusal naming the key",
                   "REFUSED-NAMING-THE-KEY", v)

    def test_commentlint_refuses_a_missing_comment_sources(self):
        camp = self.seeded(project='{"rule_paths": ["src/game/"]}\n')
        got, out = camp.tool("commentlint.py")
        if got.returncode == 0:
            v = "RAN-ON-A-DEFAULT-LAYOUT"
        else:
            v = ("REFUSED-NAMING-THE-KEY" if "comment_sources" in out
                 else "REFUSED-WITHOUT-NAMING-THE-KEY")
        self.check("commentlint refuses a missing comment_sources",
                   "REFUSED-NAMING-THE-KEY", v)

    def test_a_rule_path_matching_nothing_refuses(self):
        """No entry resolving under the derived root is a wrong root, a
        stale config or a typo, and the answer to all three is `no changed
        rule lines` unless it refuses — the string a clean tree prints."""
        camp = self.seeded(project='{"rule_paths": ["nowhere/at/all/"]}\n')
        got, out = camp.tool("citecheck.py")
        if got.returncode == 0:
            v = ("CALLED-AN-UNSEEN-TREE-CLEAN"
                 if "no changed rule lines" in out
                 else "REPORTED-SOMETHING-ELSE")
        else:
            v = ("REFUSED-LISTING-THE-PATHS" if "nowhere/at/all" in out
                 else "REFUSED-WITHOUT-LISTING-THE-PATHS")
        self.check("a rule path matching nothing under the root refuses",
                   "REFUSED-LISTING-THE-PATHS", v)

    def test_an_absent_image_refuses(self):
        """`load_images` *skips* it with a note on stderr — right for a
        scan, wrong for a map, because the missing span takes every correct
        citation into it down to SUSPECT while the report says nothing."""
        camp = self.seeded(
            images='{"images": ["extract/absent.bin@0x31C00"]}\n')
        got, out = camp.tool("citecheck.py")
        if got.returncode == 0:
            v = ("CALLED-REAL-CITATIONS-SUSPECT" if "SUSPECT" in out
                 else "ANSWERED-FROM-A-PARTIAL-MAP")
        else:
            v = "REFUSED-ON-A-PARTIAL-MAP"
        self.check("a manifest naming an absent image refuses",
                   "REFUSED-ON-A-PARTIAL-MAP", v)

    def test_rule_paths_as_a_string_refuses(self):
        """`tuple("src/game/")` is nine one-character entries that match
        nothing — and the root guard passed anyway, because one of them is
        "/" and `root / "/"` is `/`, which exists."""
        camp = self.seeded(
            project='{"rule_paths": "src/game/", "comment_sources": []}\n')
        got, out = camp.tool("citecheck.py")
        if got.returncode == 0:
            v = ("CALLED-A-TREE-OF-RULES-CLEAN"
                 if "no changed rule lines" in out
                 else "ANSWERED-FROM-A-SCALAR")
        else:
            v = "REFUSED-A-SCALAR-RULE-PATHS"
        self.check("rule_paths as a string refuses",
                   "REFUSED-A-SCALAR-RULE-PATHS", v)

    def test_a_non_string_entry_refuses(self):
        """A *list* holding a non-string gets past the list check, so this
        is a separate property — without it, reverting the per-entry check
        left the suite green."""
        camp = self.seeded(
            project='{"rule_paths": ["src/game/", 3], '
                    '"comment_sources": []}\n')
        got, out = camp.tool("citecheck.py")
        if got.returncode == 0:
            v = "ANSWERED-WITH-A-NON-STRING-ENTRY"
        else:
            v = ("REFUSED-A-NON-STRING-ENTRY" if "list of path strings" in out
                 else "FAILED-WITHOUT-SAYING-WHY")
        self.check("a rule_paths entry that is not a string refuses",
                   "REFUSED-A-NON-STRING-ENTRY", v)

    def test_comment_sources_as_a_string_refuses(self):
        """The same door for the other key, since commentlint would
        otherwise fail as a ValueError from unpacking."""
        camp = self.seeded(
            project='{"rule_paths": ["src/game/"], "comment_sources": "x"}\n')
        got, out = camp.tool("commentlint.py")
        if got.returncode == 0:
            v = "ANSWERED-FROM-A-SCALAR"
        else:
            v = ("REFUSED-A-SCALAR" if "must be a list" in out
                 else "FAILED-WITHOUT-SAYING-WHY")
        self.check("comment_sources as a string refuses", "REFUSED-A-SCALAR",
                   v)


class TestATestBodyIsFoundFromTheWholeFile(Checked):
    """A test module opens far above the hunk that adds a line to it, so
    where the test bodies are is read from the file and not from the
    context a diff carries."""

    BASE = ("pub fn rule() -> u8 {\n    1\n}\n\n#[cfg(test)]\nmod tests {\n"
            "    use super::*;\n\n    fn helper(s: &S) -> bool {\n"
            + "".join("        let a%d = s.x + %d;\n" % (i, i)
                      for i in range(40))
            + "        true\n    }\n\n    #[test]\n    fn long_test() {\n"
            + "".join("        assert_eq!(rule(), %d);\n" % i
                      for i in range(40))
            + "    }\n}\n")

    def edited(self):
        """One line added outside the tests, one deep in a helper of the
        module and one in the middle of a test. The first is what keeps
        the check from passing on a report that holds nothing."""
        camp = self.seeded()
        camp.write("src/game/screen.rs", self.BASE)
        camp.commit("a rule file with its tests")
        lines = self.BASE.split("\n")
        lines.insert(1, "    let outside = 2 + 2;")
        lines.insert(30, "        let in_helper = s.end.is_some();")
        lines.insert(80, "        let in_test = rule() + 1;")
        camp.write("src/game/screen.rs", "\n".join(lines))
        return camp

    def verdict(self, report):
        if "let outside" not in report:
            return "NOTHING-REPORTED"
        return ("LEAKED" if "in_helper" in report or "in_test" in report
                else "ONLY-THE-RULE-LINE")

    def test_a_line_added_inside_a_test_module_is_skipped(self):
        camp = self.edited()
        got, report = camp.tool("citecheck.py")
        self.check("citecheck skips a line added deep in a test module",
                   "ONLY-THE-RULE-LINE",
                   self.verdict(report), got.returncode)
        camp.commit("the edit")
        got, report = camp.tool("citecheck.py", "HEAD")
        self.check("...and in a commit, read at that commit",
                   "ONLY-THE-RULE-LINE", self.verdict(report),
                   got.returncode)

    def test_a_commit_is_read_at_its_own_revision(self):
        """The working tree has since lost its test module, so a range
        taken from the file on disk would report the test lines."""
        camp = self.edited()
        camp.commit("the edit")
        camp.write("src/game/screen.rs", "pub fn rule() -> u8 {\n    1\n}\n")
        got, report = camp.tool("citecheck.py", "HEAD")
        self.check("...and never at the working tree's", "ONLY-THE-RULE-LINE",
                   self.verdict(report), got.returncode)

    def test_a_rule_file_that_cannot_be_read_is_a_refusal(self):
        camp = self.seeded()
        link = camp.root / "src/game/gone.rs"
        os.symlink("nowhere.rs", str(link))
        got, report = camp.tool("citecheck.py")
        self.check("citecheck refuses a rule file it cannot read for tests",
                   "gone.rs: cannot read", report,
                   0 if got.returncode else 1)

    TEST_FILE = ("#[test]\nfn one() {\n    let in_test = rule() + 1;\n}\n\n"
                 "fn helper() -> u8 {\n    let in_helper = 7 + 1;\n}\n")

    def files(self, *names, rules='["src/game/"]'):
        """Each file added beside a rule file, and what is reported of it."""
        camp = self.seeded(project='{"rule_paths": %s, "comment_sources": '
                                   '[["src/game/*.py", ["#"]]]}\n' % rules)
        camp.write("src/game/screen.rs",
                   "pub fn rule() -> u8 {\n    let outside = 2 + 2;\n}\n")
        for name in names:
            camp.write(name, self.TEST_FILE)
        camp.git("add", "-A")
        return camp.tool("citecheck.py")

    def test_a_rust_file_of_tests_holds_no_rule_line(self):
        got, report = self.files("src/game/map/tests.rs",
                                 "src/game/tests/map.rs")
        self.check("citecheck finds no rule line in a Rust file of tests",
                   "ONLY-THE-RULE-LINE", self.verdict(report), got.returncode)
        self.check("...and says how many files of tests it left out",
                   "2 changed Rust file(s) of tests", report)

    def test_a_rust_file_that_is_no_file_of_tests_is_read(self):
        for name in ("src/game/contests.rs", "src/game/tests_of_will.rs",
                     "src/game/tests/rules.py"):
            _, report = self.files(name)
            self.check(f"...and reads {name}", "let in_helper", report)

    def test_a_folder_of_tests_above_the_rules_hides_nothing(self):
        """The path is the repository's, and a campaign may stand in a
        folder of that name."""
        _, report = self.files("src/tests/game/view.rs",
                               rules='["src/game/", "src/tests/game/"]')
        self.check("...and reads the rules under a folder of that name",
                   "let in_helper", report)

    def test_a_file_of_tests_named_outright_is_read(self):
        _, report = self.files("src/game/tests.rs",
                               rules='["src/game/", "src/game/tests.rs"]')
        self.check("...and one that rule_paths names itself",
                   "let in_helper", report)

    PAD = "".join("p%d = %d\n" % (i, i) for i in range(30))
    TESTS = ("class TestX:\n    def test_a(self):\n"
             + "".join("        assert f(%d) == %d\n" % (i, i)
                       for i in range(30)))

    def numbered(self, name, base, new):
        """`base` committed and `new` over it, read in both modes: the
        rule line must be reported and the test line must not."""
        camp = self.seeded()
        path = camp.root / "src/game/s.py"
        path.write_bytes(base)
        camp.commit("base")
        path.write_bytes(new)
        for mode, args in (("the working tree", ()), ("a commit", ("HEAD",))):
            if args:
                camp.commit("the edit")
            got, report = camp.tool("citecheck.py", *args)
            said = ("NOTHING-REPORTED" if "RULE_A" not in report
                    and b"RULE_A" in new
                    else "LEAKED" if "TESTLINE" in report else "NUMBERED-RIGHT")
            self.check("citecheck numbers %s as git does, in %s"
                       % (name, mode), "NUMBERED-RIGHT", said, got.returncode)

    def test_a_file_is_numbered_as_git_numbers_it(self):
        pad, tests = self.PAD.encode(), self.TESTS.encode()
        self.numbered(
            "a rule line after a file with no final newline", pad[:-1],
            pad + b"RULE_A = 77\nclass TestY:\n    def test_b(self):\n"
            b"        assert TESTLINE\n")
        self.numbered(
            "a test line appended where there was no final newline",
            pad + tests[:-1], pad + tests + b"        assert TESTLINE == 2")
        self.numbered(
            "a form feed above the hunk",
            pad + b"q = 1 \x0c\nkeep = 0\n" + tests,
            pad + b"q = 1 \x0c\nRULE_A = 77\n" + tests)
        self.numbered(
            "a lone carriage return far above the hunk",
            b"z = 1 \r# c\n" + pad + tests + b"END = 1\n",
            b"z = 1 \r# c\n" + pad + tests + b"RULE_A = 77\nEND = 1\n")
        self.numbered(
            "a file holding a byte that is not UTF-8",
            b"# caf\xe9\n" + pad + tests,
            b"# caf\xe9\n" + pad + tests + b"        assert TESTLINE == 2\n")


if __name__ == "__main__":
    unittest.main()
