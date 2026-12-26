"""`checkdraft`: what a draft for a public issue may not hold."""

import json
import os
import unittest

from support import Suite, python

PROJECT = json.dumps({
    "_comment": "of/no/interest $00345678",
    "rule_paths": ["port/rules/", "./other/code/", "re/gfx/"],
    "comment_sources": [["re/tools/*.py", ["#"]], ["web/js/vi*.js", ["//"]],
                        ["web/css/v?.css", ["/*"]]],
    "citeaddr_paths": ["asm", "README.md", "port/view.c"],
    "entry_points": ["$00300060", "$900", "$FA1234"]})
IMAGES = json.dumps({"images": ["kept/dumps/PLAY.BIN@0x300000",
                                "kept/dumps/LOW@268832"],
                     "ranges": ["$00340000..$00341000", "$2000..$2010"]})
CLEAN = """xrefs misses a word access

### What I was doing

Reading a program whose variables hang on an address register, `xrefs '$XXXXX'`
says nothing of `$FF8240` or $4BA on an m68000 with a YM2149, in re/tools/ and asm. See
README.md, of/no/interest, 345678: 1000 lines, 2026-12-26, commit 0f39a08.
"""


class TestTheDraft(Suite):
    def ask(self, text, project=PROJECT, images=IMAGES, games="Star Port,Zog",
            mount="flat", **more):
        camp = self.campaign(mount, project=project, images=images)
        draft = self.tmp() / "draft.md"
        draft.write_text(text)
        env = dict(os.environ, LPEEK_GAMES=games,
                   XDG_CONFIG_HOME=str(self.tmp()), **more)
        got = python(camp.kit / "checkdraft.py", draft, cwd=camp.root, env=env)
        return got, got.stdout + got.stderr

    def refused(self, name, text, want, **how):
        got, out = self.ask(text, **how)
        self.check(name, want, out, 0 if got.returncode else 1)

    def test_a_clean_draft_passes_in_every_mount(self):
        for mount in ("flat", "nested", "plugin"):
            got, out = self.ask(CLEAN, mount=mount)
            self.check(f"checkdraft passes a clean draft ({mount})",
                       "no title of the 2 listed, no path and no address", out,
                       got.returncode)

    def test_each_kind_is_refused(self):
        for what, held, want in (
                ("a title", "seen in STAR\nport twice", "TITLE     line 8"),
                ("a path into a home", "/home/someone/x", "HOME "),
                ("a folder of the rules", "in port/rules/a.c", "PATH "),
                ("a file of the rules", "in port/view.c", "PATH "),
                ("a folder of a glob", "in web/js/b.js", "PATH "),
                ("an image by its path", "of kept/dumps/PLAY.BIN", "PATH "),
                ("an image by its name", "of play.bin", "PATH "),
                ("an entry point, bare", "at 300060", "ADDRESS"),
                ("a load address", "from 0x300000", "ADDRESS"),
                ("the end of a range", "to 341000.", "ADDRESS"),
                ("an address nothing gives", "at $41A20", "ADDRESS"),
                ("a file beside an image", "kept/dumps/x.dat", "PATH "),
                ("a low address", "beq.w $918", "ADDRESS"),
                ("a label that holds one", "bsr L41A20", "ADDRESS"),
                ("a longer label", "the CloseAt41A20 routine", "ADDRESS"),
                ("a title in a quote", "Star\n> port", "TITLE "),
                ("a title in bold", "Star **Port**", "TITLE "),
                ("a title with a dot", "star.port", "TITLE "),
                ("a title split unseen", "Star\u200bPort", "TITLE "),
                ("a title with an accent", "Zo\u0308g", "TITLE "),
                ("a home with a capital", "/Users/Someone/x", "HOME "),
                ("a home by its sign", "~/games/x", "HOME "),
                ("a folder given with a dot", "other/code/a.c", "PATH "),
                ("a folder of re/ of its own", "re/gfx/a.s", "PATH "),
                ("a folder of a one-letter glob", "web/css/v1.css", "PATH "),
                ("a path that wraps", "port/\nrules/a.c", "PATH "),
                ("a path with the other slash", "port\\rules\\a", "PATH "),
                ("a path with two", "port//view.c", "PATH "),
                ("a path with a tail", "port/view.c_old", "PATH "),
                ("a low address that is given", "at 0x900", "ADDRESS"),
                ("one given in the machine's", "at $FA1234", "ADDRESS"),
                ("a load in decimal", "at $41A20", "ADDRESS"),
                ("one with a big X", "at 0X300060", "ADDRESS"),
                ("one with an h", "at 300060h", "ADDRESS"),
                ("one with an L", "at L300060", "ADDRESS"),
                ("one inside a range, bare", "at 340010", "ADDRESS"),
                ("digits and letters, bare", "at 41A20", "ADDRESS"),
                ("one as a listing prints it", "00041a20  4e75", "ADDRESS")):
            self.refused(f"checkdraft refuses {what}", CLEAN + held + "\n",
                         want)
        self.refused("checkdraft reads the title line", "Zog: " + CLEAN,
                     "TITLE     line 1")

    def test_outside_a_campaign_it_refuses(self):
        camp = self.campaign("plugin", project=PROJECT, images=IMAGES)
        draft = self.tmp() / "draft.md"
        draft.write_text(CLEAN)
        got = python(camp.kit / "checkdraft.py", draft, cwd=self.tmp(),
                     env=dict(os.environ, LPEEK_GAMES="Zog"))
        self.check("checkdraft refuses outside of a campaign",
                   "no campaign found from", got.stdout + got.stderr,
                   0 if got.returncode else 1)

    def test_what_it_cannot_compare_is_refused(self):
        self.refused("checkdraft refuses with no list of titles", CLEAN,
                     "no title to look for", games="")
        self.refused("checkdraft refuses with no images.json", CLEAN,
                     "was not read", images=None)
        self.refused("checkdraft refuses with no project.json", CLEAN,
                     "was not read", project=None)
        self.refused("checkdraft refuses a configuration that is broken",
                     CLEAN, "was not read", project="{")
        self.refused("checkdraft refuses an empty draft", "\n", "is empty")


if __name__ == "__main__":
    unittest.main()
