"""The genericity gate, bound to planted violations.

Bound to the repository's own contents an assertion passes on a
docstring's prose, and an ordinary edit takes it away in silence. Every
check here plants what it looks for.

The hits are matched **on the planted file**, not on the check name
appearing anywhere: the scanner scans its own source, so a pattern
replaced by nonsense still matches the line that defines it and the name
shows up regardless. That is the same shape as a verdict token appearing
in its own failure message.
"""

import os
import re
import shutil
import subprocess
import unittest

from support import GATES, KIT, SPELLED, SPELLINGS, Suite, python

OFFENDER = '''"""A file that breaks every rule at once, so each check has \
something to
find that does not depend on this repository's own contents."""
import sys
sys.path.insert(0, "/home/somebody/project/CastleQuuxRE")
from game import world            # noqa: F401
RULES = "src-tauri/src/game/"
START = "$1A236"
LEDGER = "verified.json"
'''
PLANTED_MD = ("You are a reviewer validating a Rust port of Castle Quux "
              "against the\noriginal binary it is ported from.\n")
# The titles the planted files name, as the gate is given its own: from
# outside the repository. No program has either name.
TITLES = "castle quux,castlequux"


class Generic(Suite):

    def planted(self):
        """A scan root of its own.

        The gate derives what to scan as its own parent's parent and
        rglobs from there, so it goes one level down: the base is the tree
        it reads, and `templates/` sits beside the directory holding the
        gate exactly as it does in this repository.
        """
        base = self.tmp()
        plant = base / "plant"
        plant.mkdir()
        shutil.copy(str(GATES / "checkgeneric.py"), str(plant))
        # The gate asks git what is in the repository, so a plain
        # directory is a tree it refuses rather than one it reads. Nothing
        # is committed: `--others --exclude-standard` lists a file the
        # moment it is written, which is when a leak is a leak.
        subprocess.run(["git", "init", "-q", str(base)], check=True)
        return base

    def scan(self, base, *args, titles=TITLES):
        got = python(base / "plant" / "checkgeneric.py", *args, cwd=base,
                     env=dict(os.environ, LPEEK_GAMES=titles,
                              XDG_CONFIG_HOME=str(base / "no-config")))
        return got, got.stdout + got.stderr


class TestTheGateItself(Generic):

    def test_it_is_clean_over_this_repository(self):
        got = python(GATES / "checkgeneric.py")
        out = got.stdout + got.stderr
        self.check("checkgeneric is clean", "clean", out, got.returncode)
        # It derives what to scan from its own location, so a move puts it
        # over the wrong tree — and the answer to a smaller tree is
        # `clean`, not an error. Bound to a count taken independently.
        listed = subprocess.run(
            ["git", "-C", str(KIT), "ls-files", "--cached", "--others",
             "--exclude-standard", "-z"], capture_output=True, text=True)
        want = 0
        for name in listed.stdout.split("\0"):
            if not name:
                continue
            parts = name.split("/")
            if {".git", "__pycache__"} & set(parts):
                continue
            if parts[0] == "pylib":
                continue
            want += 1
        self.check("checkgeneric scans every instrument, gate and template",
                   f"{want} file(s)", out, got.returncode)

    def test_it_gives_the_same_answer_under_the_C_locale(self):
        """With PEP 538 coercion and PEP 540 UTF-8 mode both off the locale
        default is ascii, and almost every scanned file carries
        non-ASCII — on the way in and on the way out."""
        env = {k: v for k, v in os.environ.items()
               if k not in ("LANG", "LC_CTYPE")}
        env.update(LC_ALL="C", PYTHONCOERCECLOCALE="0", PYTHONUTF8="0")
        got = python(GATES / "checkgeneric.py", "--list", env=env)
        self.check("checkgeneric gives the same answer under the C locale",
                   "clean", got.stdout + got.stderr, got.returncode)

    def test_it_survives_fd_1_being_closed(self):
        """The stdout pin runs at import. With fd 1 closed `sys.stdout` is
        None, so the guard around it is load-bearing rather than version
        defensiveness."""
        import subprocess
        with open(os.devnull, "w") as null:
            got = subprocess.run(["python3", str(GATES / "checkgeneric.py")],
                                 stdout=subprocess.DEVNULL, stderr=null,
                                 close_fds=True)
        # `>&-` in the shell closes the descriptor outright; DEVNULL is the
        # nearest portable stand-in, and the guard is the same one.
        self.check("...and survives fd 1 being closed", "EXITED-CLEAN",
                   "EXITED-CLEAN" if got.returncode == 0
                   else "RAISED-WITH-STDOUT-CLOSED")


class TestEachCheckCatchesSomething(Generic):

    def test_every_check_finds_its_planted_violation(self):
        root = self.planted()
        (root / "plant" / "offender.py").write_text(OFFENDER)
        _, out = self.scan(root, "--list")
        for name in ("GAME", "HOSTPATH", "STATE", "PROJECT", "LAYOUT",
                     "ADDRESS"):
            hit = re.search(rf"^  {name} .*offender\.py", out, re.M)
            self.check(f"checkgeneric still catches {name}", "FOUND",
                       "FOUND" if hit else "MISSED")

    def test_it_catches_an_address_at_the_width_m68dis_prints(self):
        """A file of its own: sharing the offender would let its five-digit
        line satisfy the ADDRESS assertion by itself, so the wide form
        could go unseen with the case still green — and unseen is exactly
        what it was."""
        root = self.planted()
        (root / "plant" / "wide.py").write_text('ENTRY = "$0001A236"\n')
        _, out = self.scan(root, "--list")
        self.check("checkgeneric catches an address as m68dis prints it",
                   "FOUND",
                   "FOUND" if re.search(r"^  ADDRESS .*wide\.py", out, re.M)
                   else "MISSED")

    def test_a_clean_file_trips_nothing(self):
        """Or "found" means nothing."""
        root = self.planted()
        (root / "plant" / "innocent.py").write_text("BUDGET = 4\n")
        _, out = self.scan(root, "--list")
        self.check("...and flags nothing in a clean file", "LEFT-IT-ALONE",
                   "FLAGGED-AN-INNOCENT-FILE" if "innocent.py" in out
                   else "LEFT-IT-ALONE")


class TestTheDocumentsAreScanned(Generic):
    """A campaign name in a document is the one this gate could not see.

    No document is exempt: the repository is public, and a title in it
    says which programs were read.
    """

    def test_a_planted_title_in_prose_is_found(self):
        root = self.planted()
        (root / "NOTES.md").write_text(PLANTED_MD)
        _, out = self.scan(root, "--list")
        self.check("checkgeneric reads this repository's own prose", "FOUND",
                   "FOUND" if re.search(r"GAME.*NOTES\.md", out) else "MISSED")

    def test_readme_is_read_like_any_document(self):
        """Two files, one title: which file is named is what separates a
        document that is read from one that is passed over."""
        root = self.planted()
        (root / "README.md").write_text(PLANTED_MD)
        (root / "NOTES.md").write_text(PLANTED_MD)
        _, out = self.scan(root)
        named = re.search(r"GAME.*NOTES\.md", out)
        readme = re.search(r"GAME.*README\.md", out)
        self.check("...and README.md may not name a campaign either",
                   "BOTH-FLAGGED",
                   "BOTH-FLAGGED" if named and readme
                   else "README-EXEMPT" if named
                   else "STOPPED-READING-ALTOGETHER")

    def test_a_title_that_is_found_is_not_said(self):
        root = self.planted()
        (root / "NOTES.md").write_text(PLANTED_MD)
        for args in ((), ("--list",)):
            _, out = self.scan(root, *args)
            self.check("checkgeneric says where a title is, and not which "
                       + " ".join(args), "GAME      NOTES.md:1  'a listed "
                       "title'", out, "quux" in out.lower())

    def test_a_title_is_said_by_no_other_check(self):
        root = self.planted()
        for name, text in (("a.py", 'START = "$1A236"  # Castle Quux\n'),
                           ("b.py", '"""Castle\nQuux, $1A236"""\n'),
                           ("castle_quux.md", "Castle Quux\n")):
            (root / name).write_text(text)
        _, out = self.scan(root, "--list")
        for what, want in (
                ("on the line of another hit", "ADDRESS   a.py:1  'not shown'"),
                ("on two lines", "ADDRESS   b.py:2  'not shown'"),
                ("in the name of a file",
                 "GAME      a file named after a listed title:1 ")):
            self.check(f"...nor says a title {what}", want, out,
                       "quux" in out.lower())

    def test_a_title_is_found_however_prose_spells_it(self):
        for name, text in (("wrapped onto the next line", "Castle\nQuux"),
                           ("hyphenated", "Castle-Quux"),
                           ("joined by an underscore", "Castle_Quux"),
                           ("with two spaces", "Castle  Quux")):
            root = self.planted()
            (root / "NOTES.md").write_text("A port of %s.\n" % text)
            _, out = self.scan(root, "--list")
            self.check("...and a title %s is still a title" % name, "FOUND",
                       "FOUND" if re.search(r"GAME.*NOTES\.md", out)
                       else "MISSED")

    def test_a_title_is_found_however_it_is_spelled(self):
        for what, held in SPELLINGS:
            root = self.planted()
            (root / "tests").mkdir()
            for name in ("NOTES.md", "tests/fixture.py"):
                (root / name).write_text("One line.\n%s\n" % held)
                got, out = self.scan(root, titles=SPELLED)
                self.check(f"checkgeneric finds a title {what} in {name}",
                           f"GAME      {name}:2 ", out,
                           0 if got.returncode else 1)

    def test_a_title_of_no_word_is_looked_for_as_it_is(self):
        for listed in ("!!!", "Q++"):
            root = self.planted()
            (root / "NOTES.md").write_text("A quiet line!\nOf %s.\n" % listed)
            _, out = self.scan(root, titles=listed)
            self.check(f"checkgeneric finds {listed} where it is written",
                       "['NOTES.md:2']", str(re.findall(
                           r"GAME +(NOTES\S+)", out)))

    def test_a_fixture_is_read_for_a_title_and_nothing_else(self):
        """`tests/` holds host paths, addresses and state files on
        purpose, so every other check passes over it. A title there is
        published like any other."""
        root = self.planted()
        (root / "tests").mkdir()
        (root / "tests/offender.py").write_text(OFFENDER)
        _, out = self.scan(root, "--list")
        found = sorted(set(re.findall(r"^  (\w+) +tests/offender\.py", out,
                                      re.M)))
        self.check("...and a fixture is read for a title, and for nothing "
                   "else", "['GAME']", str(found))

    def test_with_no_title_it_says_that_game_was_not_checked(self):
        root = self.planted()
        (root / "NOTES.md").write_text(PLANTED_MD)
        _, out = self.scan(root, titles="")
        self.check("...and with no title it says that GAME was not checked",
                   "SAID", "SAID" if "GAME was not checked" in out
                   else "SILENT")
        self.check("...and it finds no title then, rather than every line",
                   "NONE", "NONE" if "GAME " not in out.replace(
                       "GAME was not checked", "") else "FOUND")

    def test_the_titles_are_read_from_the_users_configuration(self):
        root = self.planted()
        (root / "NOTES.md").write_text(PLANTED_MD)
        listed = root / "no-config" / "lpeek"
        listed.mkdir(parents=True)
        (listed / "games").write_text("castle quux\ncastlequux\n")
        _, out = self.scan(root, "--list", titles="")
        self.check("...and the titles are read from the user's "
                   "configuration, one on a line", "FOUND",
                   "FOUND" if re.search(r"GAME.*NOTES\.md", out)
                   else "MISSED")

    def listed_as(self, raw, titles=""):
        """A scan whose configuration file holds `raw`, over one note that
        names the title."""
        root = self.planted()
        (root / "NOTES.md").write_text("A port of Castle Quux.\n")
        listed = root / "no-config" / "lpeek"
        listed.mkdir(parents=True)
        (listed / "games").write_bytes(raw)
        return self.scan(root, "--list", titles=titles)[1]

    def test_a_byte_order_mark_does_not_hide_the_first_title(self):
        out = self.listed_as(b"\xef\xbb\xbfcastle quux\n")
        self.check("...and a byte-order mark before the first title does "
                   "not hide it", "FOUND",
                   "FOUND" if re.search(r"GAME.*NOTES\.md", out)
                   else "MISSED")

    def test_a_variable_holding_no_title_does_not_hide_the_file(self):
        out = self.listed_as(b"castle quux\n", titles=" , ")
        self.check("...and LPEEK_GAMES holding only spaces and commas "
                   "leaves the file read", "FOUND",
                   "FOUND" if re.search(r"GAME.*NOTES\.md", out)
                   else "MISSED")

    def test_a_list_it_cannot_read_is_a_refusal(self):
        out = self.listed_as(b"ch\xe2teau quux\ncastle quux\n")
        self.check("...and a list of titles it cannot read is refused by "
                   "name, with no traceback", "REFUSED",
                   "REFUSED" if "games: cannot read" in out
                   and "Traceback" not in out and "clean" not in out
                   else "RAN-ON")

    def test_a_directory_named_tests_below_the_root_is_read(self):
        for name in ("docs/tests/x.md", "docs/pylib/x.md"):
            root = self.planted()
            (root / name).parent.mkdir(parents=True)
            (root / name).write_text(PLANTED_MD)
            _, out = self.scan(root, "--list")
            self.check("...and `%s` is read like any document" % name,
                       "FOUND", "FOUND" if re.search(
                           r"GAME.*" + re.escape(name), out) else "MISSED")

    def test_a_link_is_read_as_the_path_it_points_at(self):
        root = self.planted()
        os.symlink("../CastleQuuxRE/re", str(root / "campaign"))
        _, out = self.scan(root, "--list")
        self.check("...and a link whose target names a campaign is found",
                   "FOUND", "FOUND" if re.search(r"GAME.*campaign", out)
                   else "MISSED")

    def test_a_layout_path_in_prose_fails_rather_than_advises(self):
        """A path is on `LAYOUTS` because a campaign chose it, so one in a
        document is that campaign's. In code it can equally be an
        illustration of how path matching works, which is what keeps it
        advisory there — so the two must land on opposite sides."""
        # The gate at `gates/`, where its own exemptions are keyed: in
        # `plant/` its source is a hard hit of its own, and the exit
        # status is non-zero whatever the document holds.
        root = self.tmp()
        (root / "gates").mkdir()
        shutil.copy(str(GATES / "checkgeneric.py"), str(root / "gates"))
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / "NOTES.md").write_text("Sources live under src-tauri/src/.\n")
        got = python(root / "gates" / "checkgeneric.py", cwd=root)
        out = got.stdout + got.stderr
        hard = re.search(r"LAYOUT.*NOTES\.md", out.split("advisory")[0])
        self.check("checkgeneric fails on a layout path in prose",
                   "FAILED-ON-IT", "FAILED-ON-IT" if hard and got.returncode
                   else "ADVISED-ONLY" if "NOTES.md" in out else "MISSED")

    def test_a_layout_path_in_code_only_advises(self):
        root = self.planted()
        (root / "plant" / "illustrative.py").write_text(
            'HELP = "e.g. src-tauri/src/"\n')
        _, out = self.scan(root, "--list")
        soft = "advisory" in out and re.search(
            r"LAYOUT.*illustrative\.py", out.split("advisory")[1])
        self.check("...and only advises on one in code", "ADVISORY",
                   "ADVISORY" if soft else "HARD-OR-MISSED")

    def test_an_address_in_prose_is_not_reported(self):
        """In code a `$`-address is a baked-in constant; in prose it is a
        citation inside the explanation. No pattern separates a game's
        address from the machine's, so reporting every one a document
        states buries the hits a reviewer actually reads."""
        root = self.planted()
        (root / "NOTES.md").write_text("The shifter is at $FF8260.\n")
        (root / "plant" / "incode.py").write_text('BASE = "$FF8260"\n')
        _, out = self.scan(root, "--list")
        said = ("PROSE-TOO" if re.search(r"ADDRESS.*NOTES\.md", out)
                else "CODE-ONLY" if re.search(r"ADDRESS.*incode\.py", out)
                else "NEITHER")
        self.check("...and an address is advisory in code, silent in prose",
                   "CODE-ONLY", said)


class TestItRefusesRatherThanReportingClean(Generic):
    """A wrong reading of what is in the tree does not error — it reports
    `clean`, which is the one failure this gate cannot afford."""

    def bare(self):
        """A plant with no `git init` — the scan root is not a repository."""
        root = self.tmp()
        plant = root / "plant"
        plant.mkdir()
        shutil.copy(str(GATES / "checkgeneric.py"), str(plant))
        return root, plant

    def test_a_tree_git_cannot_list_is_a_refusal(self):
        """Matched on this arm's own words. Both refusals say "Refusing",
        so asserting that alone passes when either fires — and deleting
        this one leaves the empty-listing arm to answer in its place."""
        root, plant = self.bare()
        got = python(plant / "checkgeneric.py", cwd=root)
        out = got.stdout + got.stderr
        self.check("checkgeneric refuses a tree git cannot list",
                   "cannot list", out, 0 if got.returncode else 1)

    def test_a_listing_with_nothing_in_it_is_a_refusal(self):
        """A repository whose every file is ignored reads as an empty tree,
        which is what a clean run looks like."""
        root, plant = self.bare()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / ".gitignore").write_text("*\n")
        got = python(plant / "checkgeneric.py", cwd=root)
        out = got.stdout + got.stderr
        self.check("...and refuses a listing with nothing in it",
                   "listed no files", out, 0 if got.returncode else 1)


class TestTemplatesAreScanned(Generic):
    """A template is copied into a campaign, and a name it leaks is most
    often in Markdown, which a .py/.sh scan reads clean over."""

    def test_it_reads_a_templates_markdown_and_only_a_templates(self):
        root = self.planted()
        (root / "templates" / "agents").mkdir(parents=True)
        (root / "templates/agents/planted.md").write_text(PLANTED_MD)
        _, out = self.scan(root, "--list")
        self.check("checkgeneric reads a template's markdown", "FOUND",
                   "FOUND" if re.search(
                       r"GAME.*templates/agents/planted\.md", out)
                   else "MISSED")
        # A campaign name is a campaign name in a document as much as in
        # a constant, and prose is where one survives longest because no
        # run of anything reads it.
        (root / "outside.md").write_text(PLANTED_MD)
        _, out = self.scan(root, "--list")
        self.check("...and reads markdown outside templates too", "FOUND",
                   "FOUND" if re.search(r"GAME.*outside\.md", out)
                   else "MISSED")

    def test_a_template_subdirectory_named_tests_is_still_read(self):
        """`pylib` and `tests` earn their skip by what they are at the
        root. A template subdirectory carrying one of those names is a seed
        like any other, and skipping it would report `clean` over a planted
        title."""
        root = self.planted()
        (root / "templates" / "tests").mkdir(parents=True)
        (root / "templates/tests/seed.md").write_text(PLANTED_MD)
        _, out = self.scan(root, "--list")
        self.check("...and a template subdirectory named tests is still read",
                   "FOUND",
                   "FOUND" if re.search(
                       r"GAME.*templates/tests/seed\.md", out) else "MISSED")

    def test_an_unreadable_template_names_itself(self):
        """A traceback would also refuse, but it names this scanner's own
        line and leaves the reader to find which template it choked on."""
        root = self.planted()
        (root / "templates").mkdir(parents=True)
        (root / "templates/icon.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        _, out = self.scan(root, "--list")
        if "Traceback" in out:
            v = "TRACEBACK"
        elif "templates/icon.png" in out and "cannot read" in out:
            v = "NAMED-THE-FILE"
        else:
            v = f"PASSED-OVER-IT: {out}"
        self.check("...and an unreadable template names itself",
                   "NAMED-THE-FILE", v)

    def test_pycache_is_skipped_inside_a_template(self):
        """A build artefact is not source anywhere — and once an
        undecodable file is a hard stop, a single stray .pyc under a seed
        would stop the gate rather than be skipped."""
        root = self.planted()
        (root / "templates" / "hooks" / "__pycache__").mkdir(parents=True)
        (root / "templates/hooks/__pycache__/x.pyc").write_bytes(
            b"\xcf\r\r\njunk")
        _, out = self.scan(root, "--list")
        self.check("...and __pycache__ is skipped inside a template too",
                   "SKIPPED-IT",
                   f"READ-A-BUILD-ARTEFACT: {out}" if "__pycache__" in out
                   else "SKIPPED-IT")

    def test_an_address_inside_a_template_is_a_hard_failure(self):
        """Never an illustration: the file is copied into a campaign, so a
        literal address there is some other campaign's. Both on the line,
        because a worked example carries pairs — and the third is the first
        again at the width m68dis prints, since a seed leaks an address in
        whichever form it was pasted from."""
        root = self.planted()
        (root / "templates" / "skills").mkdir(parents=True)
        (root / "templates/skills/planted.md").write_text(
            "A rule at $1736C does a thing, see $1A70E and $0001736C.\n")
        got, out = self.scan(root)
        # Above the advisory header only: the fixture tree carries hard
        # hits of its own, so matching the whole report would pass while
        # the planted addresses sat in the advisory list.
        hard = out.split("== advisory")[0]
        missed = [a for a in ("$1736C", "$1A70E", "$0001736C")
                  if a not in hard]
        self.check("checkgeneric fails on an address inside a template",
                   "FAILED-ON-ALL",
                   "FAILED-ON-ALL" if got.returncode == 1 and not missed
                   else f"MISSED: {' '.join(missed)} (exit {got.returncode})")

    def test_a_template_name_that_is_not_utf8_still_reports(self):
        """A template carries any filename, and an address in one is a hard
        hit, so the name gets printed. `reconfigure` resets errors to
        strict unless told otherwise, so a name that is not UTF-8
        tracebacks on the way out."""
        root = self.planted()
        (root / "templates").mkdir(parents=True)
        raw = os.path.join(str(root / "templates").encode(),
                           b"b\xffad.md".decode("latin-1").encode("latin-1"))
        try:
            with open(raw, "wb") as handle:
                handle.write(b"A rule at $1736C does a thing.\n")
        except OSError as why:
            self.skipped("...and a template name that is not UTF-8 still "
                         "reports", f"cannot create the name: {why}")
            return
        _, out = self.scan(root)
        if "Traceback" in out:
            v = "RAISED-ON-THE-NAME"
        elif "$1736C" in out:
            v = "REPORTED-IT"
        else:
            v = f"MISSED-IT: {out}"
        self.check("...and a template name that is not UTF-8 still reports",
                   "REPORTED-IT", v)


class TestSeedsNameNoCampaign(Suite):

    def test_the_seed_names_no_campaigns_layout(self):
        """LAYOUT is advisory inside `templates/`, so nothing fails on it —
        which is exactly why it needs asserting: the gate reports it and
        moves on, and a seed that names one stack is read as the shape a
        port must take."""
        got = python(GATES / "checkgeneric.py", "--list")
        out = got.stdout + got.stderr
        hits = [ln for ln in out.splitlines() if " templates/" in ln]
        self.check("the seed names no campaign's layout",
                   "THE-SEED-NAMES-NO-LAYOUT",
                   "THE-SEED-NAMES-NO-LAYOUT" if not hits
                   else "SEED-CARRIES-HITS: " + " ".join(hits[:2]))

    def test_no_seed_names_a_build_system_or_a_language(self):
        """`checkgeneric` cannot see this one — `npm` and `Rust` are not
        path-shaped — and the seeds are the files a campaign copies before
        it has any judgement about which parts are the toolkit's
        conventions and which are one campaign's habits. A port's language
        is the most load-bearing: a reviewer brief that opens "validating a
        Rust port" tells the model what the codebase is before it has
        looked at one.

        A named list, so it is a sieve and not a proof: it catches the
        stacks the two consuming campaigns actually use, which is where a
        leak comes from.
        """
        pattern = re.compile(
            r"npm|cargo|yarn|tauri|package\.json|\brust\b|\bzig\b", re.I)
        found = []
        for p in (KIT / "templates").rglob("*"):
            if not p.is_file() or "__pycache__" in p.parts:
                continue
            try:
                if pattern.search(p.read_text(errors="replace")):
                    found.append(str(p.relative_to(KIT)))
            except OSError:
                continue
        self.check("...and no seed names a build system or a language",
                   "NO-SEED-NAMES-A-STACK",
                   "NO-SEED-NAMES-A-STACK" if not found
                   else "SEEDS-NAME-ONE: " + " ".join(found))


if __name__ == "__main__":
    unittest.main()
