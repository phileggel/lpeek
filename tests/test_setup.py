"""The setup gate, bound to planted omissions.

Bound to this repository's own document every check passes on lines that
happen to be there. So each one plants the omission it looks for, in a
tree of its own with one gate, one skill and one agent prompt.

The count over the real repository is taken **independently** — globbed
here rather than read out of the gate's own output — because a scan
rooted in the wrong place reports `complete` over the pieces it did find.
"""

import shutil

from support import GATES, KIT, Suite, python

COMPLETE = """# The agentic setup

- `CLAUDE.md` — a document, which owes no line and may have one.
- `gates/checksetup.py` — the gate.
- `.claude/skills/run/` — a skill, as its folder.
- `.claude/agents/reader.md` — an agent prompt.
"""


class Setup(Suite):

    def planted(self, setup=COMPLETE):
        """A scan root of its own. The gate globs `gates/`, so the copy
        that runs sits in `plant/` and the piece it finds is a second
        copy where a gate lives."""
        base = self.tmp()
        for d in ("plant", "gates", "docs", ".claude/skills/run",
                  ".claude/agents"):
            (base / d).mkdir(parents=True)
        shutil.copy(str(GATES / "checksetup.py"), str(base / "plant"))
        shutil.copy(str(GATES / "checksetup.py"), str(base / "gates"))
        (base / "CLAUDE.md").write_text("# rules\n")
        (base / ".claude/skills/run/SKILL.md").write_text("# run\n")
        (base / ".claude/agents/reader.md").write_text("# reader\n")
        (base / "docs/agentic-setup.md").write_text(setup)
        return base

    def without(self, path):
        return "".join(line for line in COMPLETE.splitlines(True)
                       if path not in line)

    def scan(self, base):
        got = python(base / "plant" / "checksetup.py", cwd=base)
        return got, got.stdout + got.stderr


class TestTheGateItself(Setup):

    def test_it_is_complete_over_this_repository(self):
        got = python(GATES / "checksetup.py")
        out = got.stdout + got.stderr
        want = (len(list(GATES.glob("*.py")))
                + len(list(KIT.glob(".claude/agents/*.md")))
                + len(list(KIT.glob(".claude/skills/*/SKILL.md"))))
        self.check("checksetup is complete over every piece",
                   f"complete: {want} piece(s)", out, got.returncode)

    def test_a_complete_tree_passes(self):
        got, out = self.scan(self.planted())
        self.check("checksetup passes a tree with every line",
                   "complete: 3 piece(s), 4 line(s)", out, got.returncode)


class TestEachOmissionIsCaught(Setup):

    def test_a_gate_with_no_line(self):
        got, out = self.scan(self.planted(self.without("checksetup.py")))
        self.check("checksetup catches a gate with no line",
                   "NO LINE   gates/checksetup.py", out,
                   0 if got.returncode else 1)

    def test_a_skill_with_no_line(self):
        got, out = self.scan(self.planted(self.without("skills/run/")))
        self.check("checksetup catches a skill with no line",
                   "NO LINE   .claude/skills/run/", out,
                   0 if got.returncode else 1)

    def test_an_agent_prompt_with_no_line(self):
        got, out = self.scan(self.planted(self.without("reader.md")))
        self.check("checksetup catches an agent prompt with no line",
                   "NO LINE   .claude/agents/reader.md", out,
                   0 if got.returncode else 1)

    def test_a_line_naming_no_file(self):
        base = self.planted(COMPLETE + "- `gates/ghost.py` — not here.\n")
        got, out = self.scan(base)
        self.check("checksetup catches a line naming no file",
                   "NO FILE   docs/agentic-setup.md has a line for "
                   "gates/ghost.py", out, 0 if got.returncode else 1)

    def test_a_line_in_any_other_shape(self):
        # Four spaces is a code block to Markdown: the one piece whose
        # only line is shown rather than made.
        for name, item in (("nested", "  - "), ("starred", "* "),
                           ("indented as code", "    - ")):
            base = self.planted(self.without("reader.md") + "\n" + item
                                + "`.claude/agents/reader.md` — a line.\n")
            got, out = self.scan(base)
            self.check(f"checksetup does not credit a line that is {name}",
                       "NO LINE   .claude/agents/reader.md", out,
                       0 if got.returncode else 1)
            self.check("...and says so (%s)" % name, "NOT A LINE", out,
                       0 if got.returncode else 1)

    def test_an_odd_line_fails_on_its_own(self):
        # Every piece has its line here, so the exit rests on this alone.
        base = self.planted(COMPLETE + "  - `CLAUDE.md` — nested.\n")
        got, out = self.scan(base)
        self.check("checksetup fails on a nested line with nothing missing",
                   "FAILED: 3 piece(s)", out, 0 if got.returncode else 1)

    def test_a_file_written_as_a_folder(self):
        base = self.planted(COMPLETE + "- `CLAUDE.md/` — a second name.\n")
        got, out = self.scan(base)
        self.check("checksetup catches a file written as a folder",
                   "NO FILE   docs/agentic-setup.md has a line for "
                   "CLAUDE.md/", out, 0 if got.returncode else 1)

    def test_a_path_from_the_hosts_root(self):
        base = self.planted(COMPLETE + "- `/etc/passwd` — not ours.\n")
        got, out = self.scan(base)
        self.check("checksetup catches a path from the host's root",
                   "INDIRECT  /etc/passwd", out, 0 if got.returncode else 1)

    def test_one_path_spelled_two_ways(self):
        base = self.planted(COMPLETE + "- `./CLAUDE.md` — a second line.\n")
        got, out = self.scan(base)
        self.check("checksetup catches a path written through a dot",
                   "INDIRECT  ./CLAUDE.md", out, 0 if got.returncode else 1)

    def test_a_path_through_a_component_that_is_not_there(self):
        base = self.planted(COMPLETE + "- `gates/ghost/..` — a line.\n")
        got, out = self.scan(base)
        self.check("checksetup catches a path the filesystem resolves away",
                   "INDIRECT  gates/ghost/..", out,
                   0 if got.returncode else 1)

    def test_a_path_listed_twice(self):
        base = self.planted(COMPLETE + "- `CLAUDE.md` — a second line.\n")
        got, out = self.scan(base)
        self.check("checksetup catches a path listed twice",
                   "TWICE     CLAUDE.md", out, 0 if got.returncode else 1)


class TestItRefusesRatherThanReportingComplete(Setup):

    def test_no_document_is_a_refusal(self):
        base = self.planted()
        (base / "docs/agentic-setup.md").unlink()
        got, out = self.scan(base)
        self.check("checksetup refuses with no document to read",
                   "refusing", out, 0 if got.returncode else 1)

    def test_a_fence_is_a_refusal(self):
        base = self.planted(self.without("reader.md") + "\n```\n"
                            "- `.claude/agents/reader.md` — shown.\n```\n")
        got, out = self.scan(base)
        self.check("checksetup refuses a document holding a fence",
                   "holds ```", out, 0 if got.returncode else 1)

    def test_a_tilde_fence_is_a_refusal(self):
        base = self.planted(COMPLETE + "\n~~~\ntext\n~~~\n")
        got, out = self.scan(base)
        self.check("checksetup refuses a document holding a tilde fence",
                   "holds ~~~", out, 0 if got.returncode else 1)

    def test_an_html_block_is_a_refusal(self):
        base = self.planted(self.without("reader.md") + "\n<div hidden>\n"
                            "- `.claude/agents/reader.md` — drafted.\n"
                            "</div>\n")
        got, out = self.scan(base)
        self.check("checksetup refuses a document holding an HTML block",
                   "holds an HTML block", out, 0 if got.returncode else 1)

    def test_a_comment_is_a_refusal(self):
        base = self.planted(self.without("reader.md") + "\ntext <!--\n"
                            "- `.claude/agents/reader.md` — drafted.\n-->\n")
        got, out = self.scan(base)
        self.check("checksetup refuses a document holding a comment",
                   "holds <!--", out, 0 if got.returncode else 1)

    def test_no_pieces_is_a_refusal(self):
        base = self.planted()
        shutil.rmtree(str(base / "gates"))
        shutil.rmtree(str(base / ".claude"))
        got, out = self.scan(base)
        self.check("checksetup refuses over a tree with no pieces",
                   "refusing", out, 0 if got.returncode else 1)
