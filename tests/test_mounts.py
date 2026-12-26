"""Both documented mounts, and a checkout that is neither.

`<campaign>/re/toolkit/` is the mount that catches path bugs: there the
toolkit's parent is `<campaign>/re`, a *subdirectory* of the git top
level. `git diff` is indifferent and reports top-level-relative paths from
anywhere, which is why `rule_paths` match at all — but `git ls-files`
enumerates only the cwd's subtree and prints cwd-relative names, so the
untracked half found nothing and printed the same `no changed rule lines`
it was written to remove.

Building any of this in one mount only proves the easy half.
"""

import os
import shutil
import sys
import unittest

from support import KIT, Suite, python, run

MOUNTS = ("flat", "nested", "plugin")
FAILING_GIT = ("#!/bin/sh\n"
               'echo "fatal: simulated git failure" >&2\nexit 128\n')


class TestBareCheckout(Suite):
    """The toolkit's parent directory always exists, so accepting it
    unconditionally resolves a bare clone's state directory to whatever
    sits above the checkout — and `--record` writes a ledger there."""

    def test_state_stays_inside_the_checkout(self):
        bare = self.tmp() / "bare" / "toolkit"
        bare.mkdir(parents=True)
        for f in KIT.glob("*.py"):
            shutil.copy(str(f), str(bare))
        got = python("-c", f"import sys; sys.path.insert(0, {str(bare)!r})\n"
                           "import state; print(state.DIR, state.FOUND)")
        self.check("state stays inside the checkout", f"{bare} False",
                   got.stdout + got.stderr, got.returncode)
        got = python("-c", f"import sys; sys.path.insert(0, {str(bare)!r})\n"
                           "import state\n"
                           "try:\n"
                           "    state.require('verified.json')\n"
                           "except SystemExit as e:\n"
                           "    print('refused:', e)\n"
                           "else:\n"
                           "    print('WROTE ANYWAY')")
        self.check("a write refuses rather than guessing", "refused:",
                   got.stdout + got.stderr, got.returncode)

    def test_the_nested_mount_resolves_on_day_one(self):
        """Requiring evidence blocked this shape once, and told it to
        remount when it was mounted exactly as state.py documents."""
        root = self.tmp() / "nested"
        nest = root / "re" / "toolkit"
        nest.mkdir(parents=True)
        for f in KIT.glob("*.py"):
            shutil.copy(str(f), str(nest))
        got = python("-c", f"import sys; sys.path.insert(0, {str(nest)!r})\n"
                           "import state; print(state.DIR, state.FOUND)")
        self.check("toolkit under re/ resolves on day one",
                   f"{root / 're'} True", got.stdout + got.stderr,
                   got.returncode)


class TestThePlugin(Suite):
    """The instruments of the installed plugin, which stand in no campaign.

    `MOUNTS` runs them through what the mounts are run through. Here is what
    is theirs alone: which folder counts, and what happens with none.
    """

    # Each instrument that needs a campaign, with what makes it ask for one.
    ASKS = (("citecheck.py",), ("citecheck.py", "--record", "HEAD"),
            ("citeaddr.py",), ("commentlint.py",), ("commentlint.py", "--record"),
            ("invented.py",), ("uncited.py",), ("xrefs.py", "$1000"),
            ("ostraps.py",), ("m68dis.py", "--at", "$1000"),
            ("asmbuild.py", "none.txt"))

    def built(self):
        camp = self.campaign(
            mount="plugin", project='{"rule_paths": ["src/"]}\n',
            images='{"images": ["a.bin@0x1000"]}\n')
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        camp.write("src/deep/a.py", "x = 1  # INVENTED: a stand-in\n")
        return camp

    def count(self, camp, cwd):
        got = python(camp.kit / "invented.py", "--count", cwd=cwd)
        return got, got.stdout + got.stderr

    def test_from_a_folder_below(self):
        camp = self.built()
        for below in ("src/deep", "re"):
            got, out = self.count(camp, camp.root / below)
            self.check(f"the plugin finds the campaign from its {below}",
                       "1 untraced behaviour ", out, got.returncode)

    def test_a_campaign_imports_from_the_plugin(self):
        camp = self.built()
        camp.write("re/tools/own.py",
                   f"import sys\nsys.path.insert(0, {str(camp.kit)!r})\n"
                   "from ostraps import capstone, stream\n"
                   "import xrefs\n"
                   "print(xrefs.MANIFEST, capstone.__name__, stream.__name__)")
        got = python("re/tools/own.py", cwd=camp.root)
        self.check("a campaign's tool imports from the plugin's folder",
                   f"{camp.state / 'images.json'} capstone stream",
                   got.stdout + got.stderr, got.returncode)

    def test_with_no_campaign_each_refuses_and_writes_nothing(self):
        camp = self.built()
        away = self.tmp()
        run("git", "init", "-q", away)
        (away / "re").mkdir()
        before = sorted(away.rglob("*.*")) + sorted(camp.kit.glob("*.json"))
        for name, *args in self.ASKS:
            got = python(camp.kit / name, *args, cwd=away)
            self.check(f"with no campaign, {' '.join([name, *args])} refuses",
                       "no campaign found from", got.stdout + got.stderr,
                       0 if got.returncode else 1)
        after = sorted(away.rglob("*.*")) + sorted(camp.kit.glob("*.json"))
        self.check("...and nothing is written", "NOTHING-WRITTEN",
                   "NOTHING-WRITTEN" if before == after else f"{after}")

    def test_a_state_given_apart_does_not_give_the_tree(self):
        camp = self.built()
        env = dict(os.environ, RE_STATE=str(camp.state))
        got = python(camp.kit / "invented.py", "--count", cwd=self.tmp(),
                     env=env)
        self.check("RE_STATE alone does not say which tree the plugin reads",
                   "no campaign found from", got.stdout + got.stderr,
                   0 if got.returncode else 1)

    def test_a_listing_of_another_campaign_is_refused(self):
        here, other = self.built(), self.built()
        listing = other.write("asm/modules.txt", "m a.bin\n")
        _, out = here.tool("asmbuild.py", listing)
        self.check("asmbuild refuses a listing outside the campaign",
                   f"is not in {here.root}", out)

    def test_another_version_than_the_pinned_one_refuses(self):
        """Every one, runnable or imported: a report by another version is
        not the one that the campaign's commit names."""
        camp = self.built()
        self.pin(camp.root, "v0.0.1")
        both = f"this is lpeek v{self.version()}, and "
        for tool in sorted(camp.kit.glob("*.py")):
            got = python("-c", f"import sys; sys.path.insert(0, "
                               f"{str(camp.kit)!r}); import {tool.stem}",
                         cwd=camp.root)
            out = got.stdout + got.stderr
            self.check(f"{tool.stem} refuses a version that is not pinned",
                       both, out, 0 if got.returncode else 1)
            self.check(f"...and {tool.stem} names the pinned one",
                       "pins v0.0.1.", out)
            self.check(f"...and {tool.stem} says how to install it",
                       "marketplace add phileggel/lpeek@v0.0.1 ", out)
        got = run(camp.kit / "bin" / "invented", "--count", cwd=camp.root)
        self.check("a command refuses a version that is not pinned", both,
                   got.stdout + got.stderr, 0 if got.returncode else 1)

    def test_a_campaign_that_pins_nothing_is_told_how(self):
        camp = self.built()
        settings = camp.root / ".claude" / "settings.json"
        how = f"marketplace add phileggel/lpeek@v{self.version()} --scope"
        for what, text in (("no settings", None), ("no pin", "{}"),
                           ("settings it cannot read", "{"),
                           ("a pin with no ref", '{"extraKnownMarketplaces":'
                            '{"lpeek": {"source": {}}}}')):
            settings.unlink()
            if text is not None:
                settings.write_text(text)
            got, out = self.count(camp, camp.root)
            self.check(f"a campaign with {what} is told how to pin", how,
                       out, 0 if got.returncode else 1)
            settings.touch()

    def test_a_command_reports_what_the_path_does(self):
        camp = self.built()
        by_path = python(camp.kit / "invented.py", "--count", cwd=camp.root)
        env = dict(os.environ,
                   PATH=f"{camp.kit / 'bin'}{os.pathsep}{os.environ['PATH']}")
        link = self.tmp() / "linked"
        link.symlink_to(camp.kit / "bin" / "invented")
        # `--count` leaves out the lines that the bare command prints, so a
        # command that drops its arguments is not the same.
        for what, command in (("by its name", "invented"),
                              ("through a link", link)):
            got = run(command, "--count", cwd=camp.root / "src", env=env)
            self.check(f"a command called {what} reports what the path does",
                       "THE-SAME", "THE-SAME" if by_path.stdout
                       and got.stdout == by_path.stdout
                       else got.stdout + got.stderr, got.returncode)

    def test_a_project_inside_a_campaigns_folder_is_not_it(self):
        camp = self.built()
        inner = camp.root / "other"
        run("git", "init", "-q", inner)
        got, out = self.count(camp, inner)
        self.check("a repository inside a campaign is not read as it",
                   "no campaign found from", out, 0 if got.returncode else 1)

    def test_a_mount_whose_state_is_apart_is_still_a_mount(self):
        """`<campaign>/toolkit/` with no `re/`: `RE_STATE` says where the
        state is, and the campaign is still the folder around the mount."""
        here, camp = self.built(), self.campaign(
            project='{"rule_paths": ["src/"]}\n')
        camp.write("src/b.py", "y = 2  # INVENTED: b\nz = 3  # INVENTED: b\n")
        camp.state.rename(camp.root / "state")
        got = python(camp.kit / "invented.py", "--count", cwd=here.root,
                     env=dict(os.environ, RE_STATE=str(camp.root / "state")))
        self.check("a mount with no re/ reads its own campaign",
                   "2 untraced behaviours", got.stdout + got.stderr,
                   got.returncode)

    def test_a_mount_answers_from_a_folder_that_is_gone(self):
        camp = self.campaign(project='{"rule_paths": ["src/"]}\n')
        camp.write("src/b.py", "y = 2\n")
        got = run("sh", "-c", 'mkdir "$1" && cd "$1" && rmdir "$1" && '
                  'exec "$2" "$3" --count', "sh", self.tmp() / "gone",
                  sys.executable, camp.kit / "invented.py")
        self.check("a mount answers from a working directory that is gone",
                   "0 untraced behaviour", got.stdout + got.stderr,
                   got.returncode)

    def test_a_mount_does_not_ask_the_working_directory(self):
        here, mounted = self.built(), self.campaign(
            project='{"rule_paths": ["src/"]}\n')
        mounted.write("src/b.py", "y = 2\n")
        got = python(mounted.kit / "invented.py", "--count", cwd=here.root)
        self.check("a mount reads its own campaign from any folder",
                   "0 untraced behaviour", got.stdout + got.stderr,
                   got.returncode)


class TestNestedMountReads(Suite):
    """citecheck has to work in that mount, not merely resolve in it."""

    def test_it_sees_a_staged_and_an_untracked_file(self):
        camp = self.campaign(
            mount="nested", project='{"rule_paths": ["src/game/"]}\n',
            images='{"ranges": ["$1000..$1FFFF"]}\n')
        camp.write("src/game/seed.py", "seed = 0\n")
        camp.commit("seed")
        camp.write("src/game/newrule.py", "n = 1  # $9999, from the listing\n")
        camp.append("src/game/seed.py", "s = 2  # $7777, from the listing\n")
        camp.git("add", "src/game/seed.py")
        got, out = camp.tool("citecheck.py")
        # Only the untracked case exercises the root read — `git diff` is
        # cwd-indifferent, so the staged case passes from ROOT too; it is
        # kept because it binds a refusal nothing else reaches.
        self.check("citecheck sees a staged file from the re/ mount",
                   "$7777", out, got.returncode)
        self.check("citecheck sees an untracked file from the re/ mount",
                   "$9999", out, got.returncode)


class TestCiteaddrChangedInTheNestedMount(Suite):
    """The toolkit's parent here is `<campaign>/re`, a subdirectory of the
    top level `git diff` names files from. A tool matching git's names
    against that parent would caption an empty set, and read exactly like
    a commit that touched no citation."""

    PROJECT = """{
  "citeaddr_anchors": [
    ["asm/labels.s",
     "^(?P<label>[A-Za-z_][A-Za-z0-9_]*):\\\\t; \\\\$(?P<addr>[0-9A-F]+)$"]
  ],
  "citeaddr_paths": ["docs/"]
}
"""
    LABELS = ("Entry:\t; $40000\n"
              "\tnop\n"
              "\tmove.w\t#$777,$ffff8240.l\n"
              "\trts\n"
              "Tail:\t; $4000B\n")

    def test_changed_maps_gits_names(self):
        camp = self.campaign(mount="nested", project=self.PROJECT,
                             images='{"images": '
                                    '["resources/code.bin@0x40000"]}\n',
                             verified=None)
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        # 4E71 nop; 33FC 0777 FFFF 8240 move.w (8 bytes); 4E75 rts.
        (camp.root / "resources").mkdir(parents=True, exist_ok=True)
        (camp.root / "resources" / "code.bin").write_bytes(
            bytes.fromhex("4E71" "33FC0777FFFF8240" "4E75"))
        (camp.root / "asm").mkdir(parents=True, exist_ok=True)
        (camp.root / "asm" / "labels.s").write_text(self.LABELS)
        (camp.root / "docs").mkdir(parents=True, exist_ok=True)
        claims = camp.root / "docs" / "claims.md"
        claims.write_text("Committed already: $40002 writes the palette.\n")
        camp.commit("seed")
        with claims.open("a") as handle:
            handle.write("Added just now: $40002 again, and $40000 too.\n")
        _, out = camp.tool("citeaddr.py", "--disasm", "--changed")
        if "claims.md:2" in out and "move.w" in out:
            v = "CAPTIONED-THE-ADDED-LINE"
        elif "claims.md" in out:
            v = "CAPTIONED-SOMETHING-ELSE"
        else:
            v = "CAPTIONED-NOTHING"
        self.check("citeaddr --changed maps git's names in the re/ mount",
                   "CAPTIONED-THE-ADDED-LINE", v)
        # ...and the committed line must NOT be captioned, or --changed is
        # scoping nothing and the pass above holds for a tool that ignored
        # the flag.
        self.check("...and leaves the committed line alone",
                   "ONLY-WHAT-CHANGED",
                   "ALSO-THE-OLD-LINE" if "claims.md:1" in out
                   else "ONLY-WHAT-CHANGED")
        # The same decoy on the citeaddr side: added_lines must not read a
        # content line as a file header.
        with claims.open("a") as handle:
            handle.write("++ quoting a diff\n"
                         "And then: $40002 writes the palette.\n")
        _, out = camp.tool("citeaddr.py", "--disasm", "--changed")
        self.check("...and reads past a line shaped like a diff header",
                   "READ-PAST-THE-DECOY",
                   "READ-PAST-THE-DECOY"
                   if "claims.md:4" in out and "move.w" in out
                   else "STOPPED-AT-THE-DECOY")


class TestTheEnvironmentOfGit(Suite):
    """What git finds in the environment names a repository, and no
    instrument was asked about that one."""

    def test_another_repository_named_there_is_not_read(self):
        other = self.tmp()
        run("git", "init", "-q", other)
        (other / "a.md").write_text("nothing\n")
        run("git", "-C", other, "add", "-A")
        run("git", "-C", other, "-c", "user.name=t", "-c", "user.email=t@t",
            "commit", "-qm", "one")
        run("git", "-C", other, "-c", "user.name=t", "-c", "user.email=t@t",
            "commit", "-qm", "two", "--allow-empty")
        for mount in ("flat", "nested", "plugin"):
            camp = self.campaign(
                mount, images='{"images": ["m.bin@0x40000"]}',
                project='{"rule_paths": ["src/"], "comment_sources": '
                '[["src/*.py", ["#"]]], "citeaddr_paths": ["docs/"], '
                '"citeaddr_anchors": [["asm/m.s", "^(?P<l>\\\\w+):'
                '\\\\t; \\\\$(?P<addr>[0-9A-F]+)$"]]}')
            shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
            (camp.root / "m.bin").write_bytes(bytes.fromhex("4E714E75"))
            camp.write("asm/m.s", "Entry:\t; $40000\n\tnop\n\trts\n"
                                  "Tail:\t; $40004\n")
            camp.write("asm/modules.txt", "m m.bin\n")
            camp.write("src/a.py", "x = 1\n")
            camp.write("docs/n.md", "one\n")
            camp.commit("seed")
            camp.write("src/a.py", "x = 1\ny = 2\n")
            camp.commit("a rule")
            camp.write("docs/n.md", "one\n$40002 is the end.\n")
            vasm = camp.root / "vasm"
            vasm.write_text('#!/bin/sh\nwhile [ "$1" != -o ]; do shift; '
                            f'done\ncp {camp.root / "m.bin"} "$2"\n')
            vasm.chmod(0o755)
            env = dict(os.environ, VASM=str(vasm))
            for name, said, *args in (
                    ("citecheck.py", "src/a.py:2", "HEAD"),
                    ("citeaddr.py", "n.md:2", "--disasm", "--changed"),
                    ("asmbuild.py", "  m         ok", "asm/modules.txt")):
                plain, want = camp.tool(name, *args, env=env)
                got, out = camp.tool(name, *args, env=dict(
                    env, GIT_DIR=str(other / ".git")))
                self.check(f"{name} reads its campaign, whatever GIT_DIR "
                           f"names ({mount})", "THE-SAME", "THE-SAME"
                           if (out, got.returncode) == (want, plain.returncode)
                           else out)
                self.check(f"...and {name} has something to say ({mount})",
                           said, want, plain.returncode)

    def test_a_hook_sees_the_commit_being_made(self):
        for mount in ("flat", "nested", "plugin"):
            camp = self.campaign(mount, project='{"rule_paths": ["src/"], '
                                 '"comment_sources": [["src/*.py", ["#"]]]}')
            camp.write("src/a.py", "x = 1\n")
            camp.write("src/b.py", "x = 1\n")
            camp.commit("seed")
            hook = camp.root / ".git/hooks/pre-commit"
            hook.parent.mkdir(exist_ok=True)
            hook.write_text(f"#!/bin/sh\n{sys.executable} "
                            f"{camp.kit / 'citecheck.py'}\n")
            hook.chmod(0o755)
            for how, args in (("whole", ["-a"]), ("of a named file",
                                                  ["src/a.py"])):
                camp.write("src/a.py", "x = 1\ny = 2\n"
                           if how == "whole" else "x = 1\ny = 2\nz = 3\n")
                camp.write("src/c.py", "w = 4\n")
                got = run("git", "-c", "user.name=t", "-c", "user.email=t@t",
                          "commit", "-qm", "x", *args, cwd=camp.root)
                out = got.stdout + got.stderr
                line = "src/a.py:2" if how == "whole" else "src/a.py:3"
                self.check(f"citecheck sees a commit {how} from its hook "
                           f"({mount})", "SEEN", "SEEN" if line in out
                           and "src/c.py:1" in out and "src/b.py" not in out
                           else out, got.returncode)


class TestBothMounts(Suite):
    """Everything below is built in both mounts, per CLAUDE.md.

    The check names carry the mount, so losing one is a lost name rather
    than a silently halved run.
    """

    BASE = ('{"rule_paths":["src/game/"],'
            '"comment_sources":[["asm/*.s",[";"]]]}\n')

    def unchecked(self, mount):
        camp = self.campaign(mount=mount, project=self.BASE,
                             images='{"ranges": ["$1000..$1FFFF"]}\n')
        # Importing state.py writes __pycache__, untracked, which would be
        # counted; a campaign ignores it and --exclude-standard honours
        # that.
        camp.write(".gitignore", "__pycache__/\n")
        camp.write("src/game/a.py", "x = 0\n")
        camp.write("asm/m.s", "; seed\n")
        camp.commit("seed")
        camp.append("asm/m.s", "; $7A5C prints the message\n")
        camp.write("NOTES.md", "notes\n")
        return camp

    def test_it_names_what_it_did_not_read(self):
        """A changed file outside rule_paths is one the tool did not read,
        and the bare `no changed rule lines` reads as "the diff is clean".
        A count for the diff at large, and names for the one class that
        carries citations."""
        for mount in MOUNTS:
            camp = self.unchecked(mount)
            got, out = camp.tool("citecheck.py")
            self.check(f"citecheck still reports no rule lines ({mount})",
                       "no changed rule lines", out, got.returncode)
            self.check(f"...and says how many it did not read ({mount})",
                       "2 changed file(s) outside", out, got.returncode)
            # `asm/m.s` is a comment source and not a rule path, so it
            # carries address claims nothing checked.
            self.check(f"...and names the comment source it did not read "
                       f"({mount})", "asm/m.s", out, got.returncode)
            # `NOTES.md` is in neither list. Naming it too would put the
            # citation class back among the build output.
            self.check(f"...without naming a file in neither list ({mount})",
                       "NAMED-ONLY-THE-SOURCES",
                       "LISTED-EVERYTHING" if "NOTES.md" in out
                       else "NAMED-ONLY-THE-SOURCES")
            # A rule line present as well: the block must still appear,
            # because a partial diff reads as complete just as readily as
            # an empty one.
            camp.append("src/game/a.py", "k = 1  # $3333, from the listing\n")
            got, out = camp.tool("citecheck.py")
            self.check(f"...and appears beside real findings ({mount})",
                       "changed file(s) outside", out, got.returncode)

    def test_an_unusable_comment_sources_costs_one_line(self):
        """`glob` refuses an absolute pattern and "." by raising, so a
        shape check alone lets those kill a run whose citation sections
        are already computed."""
        deep = "a/" * 500 + "*.s"
        for mount in MOUNTS:
            camp = self.unchecked(mount)
            for bad in ('"comment_sources":[["/abs/*.s",[";"]]]',
                        '"comment_sources":[[".",[";"]]]',
                        '"comment_sources":"src"',
                        f'"comment_sources":[["{deep}",[";"]]]'):
                (camp.state / "project.json").write_text(
                    '{"rule_paths":["src/game/"],%s}\n' % bad)
                got, out = camp.tool("citecheck.py")
                self.check(f"citecheck still reports over an unusable "
                           f"comment_sources ({mount})",
                           "changed file(s) outside", out, got.returncode)
                self.check(f"...and says the sources are not known ({mount})",
                           "not known here", out, got.returncode)
            # A present, correctly shaped comment_sources whose glob cannot
            # be applied must not be diagnosed as absent or misshapen: a
            # reader told the shape is wrong checks the shape, finds it
            # right, and stops.
            (camp.state / "project.json").write_text(
                '{"rule_paths":["src/game/"],'
                '"comment_sources":[["/abs/*.s",[";"]]]}\n')
            got, out = camp.tool("citecheck.py")
            self.check(f"...naming the glob rather than blaming the shape "
                       f"({mount})", "'/abs/*.s' is not a pattern", out,
                       got.returncode)
            # A glob that matches nothing is a stale config, not an empty
            # answer: left silent it prints exactly what a correct config
            # prints when no comment source happened to change.
            (camp.state / "project.json").write_text(
                '{"rule_paths":["src/game/"],'
                '"comment_sources":[["nope/*.s",[";"]]]}\n')
            got, out = camp.tool("citecheck.py")
            self.check(f"...and calls a glob that matches nothing stale "
                       f"({mount})", "no comment_sources glob matches under",
                       out, got.returncode)

    def test_the_two_refusals_in_both_mounts(self):
        """The root read is the mount-sensitive one — under re/toolkit/ it
        resolves from a subdirectory — and it is the call that raises
        rather than falling back to a root that reports clean."""
        shim = self.tmp() / "nogit"
        shim.mkdir(parents=True, exist_ok=True)
        (shim / "git").write_text(FAILING_GIT)
        (shim / "git").chmod(0o755)
        env = dict(os.environ,
                   PATH=f"{shim}{os.pathsep}{os.environ['PATH']}")
        for mount in MOUNTS:
            camp = self.unchecked(mount)
            got, out = camp.tool("citecheck.py", env=env)
            if got.returncode == 0:
                v = "CALLED-AN-UNREADABLE-REPOSITORY-CLEAN"
            else:
                v = ("REFUSED-AND-NAMED-GIT" if "git" in out
                     else "REFUSED-WITHOUT-NAMING-GIT")
            self.check(f"a failing git read refuses ({mount})",
                       "REFUSED-AND-NAMED-GIT", v)

            (camp.state / "verified.json").write_text('{"$1234": {"claim"\n')
            # A committed citation, because --record banks a commit and the
            # refusal under test sits past the point where an empty review
            # would return.
            camp.write("src/game/c.py", "r = 1  # $1234 does the thing\n")
            camp.commit("cite")
            got, out = camp.tool("citecheck.py", "--record", "HEAD")
            if got.returncode == 0:
                v = "BANKED-OVER-A-LEDGER-IT-COULD-NOT-READ"
            else:
                v = ("RECORD-REFUSED-NAMING-THE-FILE" if "verified.json" in out
                     else "RECORD-REFUSED-WITHOUT-SAYING-WHICH-FILE")
            self.check(f"--record refuses an unreadable ledger ({mount})",
                       "RECORD-REFUSED-NAMING-THE-FILE", v)
            self.check(f"...and left it alone ({mount})",
                       '{"$1234": {"claim"',
                       (camp.state / "verified.json").read_text())

    def test_the_root_guard_in_both_mounts(self):
        """Under re/toolkit/ the derived root is a directory above the
        toolkit's parent. The shape is a campaign nested in a larger
        repository, where `--show-toplevel` ascends past it and every rule
        path stops matching."""
        for mount in MOUNTS:
            camp = self.unchecked(mount)
            (camp.state / "project.json").write_text(
                '{"rule_paths":["nowhere/at/all/"]}\n')
            got, out = camp.tool("citecheck.py")
            if got.returncode == 0:
                v = "CALLED-AN-UNSEEN-TREE-CLEAN"
            else:
                v = ("REFUSED-LISTING-THE-PATHS" if "nowhere/at/all" in out
                     else "REFUSED-WITHOUT-LISTING-THE-PATHS")
            self.check(f"a rule path matching nothing refuses ({mount})",
                       "REFUSED-LISTING-THE-PATHS", v)

    def test_every_reader_finds_the_campaigns_files(self):
        """Paths in the config are relative to the campaign root. Taken
        from the toolkit's parent, they land in `re/` in one mount: a
        marker count then reads 0 and an image reads as absent."""
        for mount in MOUNTS:
            camp = self.campaign(
                mount=mount, images='{"images": ["res/a.bin@0x1000"]}\n',
                project='{"rule_paths":["src/game/"],'
                        '"comment_sources":[["src/game/*.py",["#"]]],'
                        '"citeaddr_anchors":[["asm/a.s",'
                        '"^\\\\w+:\\\\s*;\\\\s*\\\\$(?P<addr>[0-9A-F]+)$"]],'
                        '"citeaddr_paths":["src/game"]}\n')
            shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
            # $1000 jsr $1006 / $1006 rts / $1008 nop
            (camp.root / "res").mkdir()
            (camp.root / "res/a.bin").write_bytes(
                bytes.fromhex("4EB9000010064E754E71"))
            camp.write("asm/a.s", "one:\t; $1000\ntwo:\t; $1006\n"
                                  "end:\t; $1008\n")
            camp.write("src/game/a.py", "x = 1  # INVENTED: a stand-in\n")
            camp.commit("seed")
            camp.append("src/game/a.py", "y = 2  # $1002 is mid-way\n")

            got, out = camp.tool("invented.py", "--count")
            self.check(f"invented counts what the campaign holds ({mount})",
                       "1 untraced behaviour ", out, got.returncode)
            got, out = camp.tool("xrefs.py", "$1006")
            self.check(f"xrefs scans the manifest's image ({mount})",
                       "$01000  jsr", out, got.returncode)
            got, out = camp.tool("m68dis.py", "--at", "$1000", "--length", "6")
            self.check(f"m68dis --at reads the manifest's image ({mount})",
                       "jsr       $1006.l", out, got.returncode)
            got, out = camp.tool("citecheck.py", "--disasm")
            self.check(f"citecheck --disasm reads the same image ({mount})",
                       "ori.b #$6", out, got.returncode)
            # Exit 1 is the verdict here, so the status is inverted.
            got, out = camp.tool("citeaddr.py")
            self.check(f"citeaddr judges a citation ({mount})",
                       "src/game/a.py:2: $00001002 is not an instruction "
                       "start", out, got.returncode != 1)

    def test_invented_refuses_a_scope_that_is_not_there(self):
        """0 over paths that do not exist is the count a finished port
        prints."""
        for mount in MOUNTS:
            for name, project in (
                    ("an unedited seed",
                     (KIT / "templates/project.json").read_text()),
                    ("a stale rule_paths", '{"rule_paths":["gone/"]}\n')):
                camp = self.campaign(mount=mount, project=project)
                got, out = camp.tool("invented.py")
                self.check(f"invented refuses {name} ({mount})",
                           "no rule_paths entry exists under "
                           f"{camp.root}:", out, got.returncode != 1)

    def test_an_ambiguous_root_refuses(self):
        """`<x>/re/toolkit/` with the state elsewhere: `<x>/re` is the
        campaign or its state directory, and nothing in it says which."""
        camp = self.campaign(mount="nested", project='{"rule_paths":["src"]}',
                             images="{}")
        camp.write("src/a.py", "x = 1  # INVENTED: a stand-in\n")
        away = self.tmp()
        shutil.copy(str(camp.state / "project.json"), str(away))
        env = dict(os.environ, RE_STATE=str(away))
        got, out = camp.tool("invented.py", "--count", env=env)
        self.check("RE_STATE is honoured where re/ holds a state file",
                   "1 untraced behaviour ", out, got.returncode)
        for f in camp.state.glob("*.json"):
            f.unlink()
        got, out = camp.tool("invented.py", "--count", env=env)
        self.check("...and an re/ that holds none is refused as ambiguous",
                   "cannot tell whether", out, got.returncode != 1)
        # Only what needs the root refuses, and only where it is a guess.
        (camp.root / "a.bin").write_bytes(bytes.fromhex("4E754E71"))
        got, out = camp.tool("commentlint.py", "--help", env=env)
        self.check("...while --help still answers", "usage:", out,
                   got.returncode)
        got, out = camp.tool("xrefs.py", "$1000", "--images",
                             f"{camp.root / 'a.bin'}@0x1000", env=env)
        self.check("...and so does an image given by its full path",
                   "reference(s) to $01000", out, got.returncode)
        got, out = camp.tool("xrefs.py", "$1000", "--images", "a.bin@0x1000",
                             env=dict(os.environ, RE_STATE=str(camp.state)))
        self.check("...and RE_STATE naming that re/ settles it",
                   "reference(s) to $01000", out, got.returncode)

    def test_invented_names_what_it_could_not_read(self):
        camp = self.campaign(project='{"rule_paths":["src"]}')
        (camp.root / "src").mkdir()
        (camp.root / "src/g.rs").write_bytes(b"// INVENTED: d\xe9lai\n")
        got, out = camp.tool("invented.py", "--count")
        self.check("invented names a file it could not read as text",
                   f"; not read: {camp.root / 'src/g.rs'}", out,
                   got.returncode)
        outside = self.tmp() / "o.rs"
        outside.write_bytes(b"\xe9\n")
        (camp.state / "project.json").write_text(
            '{"rule_paths":["src", "%s"]}' % outside)
        got, out = camp.tool("invented.py", "--count")
        self.check("...wherever the config says it is",
                   f"; not read: {outside}", out, got.returncode)

    def test_a_declared_marker_is_honoured_in_both_mounts(self):
        """`untraced_markers` is read through the same door `rule_paths`
        is, and that door resolves the campaign from the toolkit's parent —
        the repository root in one mount and a subdirectory in the other. A
        token honoured in the flat mount only would be a key that works
        where it was written and nowhere else."""
        for mount in MOUNTS:
            camp = self.unchecked(mount)
            (camp.state / "project.json").write_text(
                '{"rule_paths":["src/game/"],'
                '"comment_sources":[["asm/*.s",[";"]]],'
                '"untraced_markers":["PORT:"]}\n')
            camp.write("src/game/marked.py",
                       "declared = 1  # PORT: the campaign token\n"
                       "builtin = 2  # INVENTED: the token that needs no key\n")
            _, report = camp.tool("citecheck.py")
            marked = (report.split("== MARKED")[1].split("\n==")[0]
                      if "== MARKED" in report else "")
            problems = []
            if not marked:
                problems.append("no MARKED section")
            else:
                if "marked.py:1" not in marked:
                    problems.append("the declared token was not honoured in "
                                    "this mount")
                if "marked.py:2" not in marked:
                    problems.append("the built-in marker was not honoured in "
                                    "this mount")
            self.check(f"a declared untraced marker is honoured ({mount})",
                       "mount markers ok",
                       "; ".join(problems) or "mount markers ok")


if __name__ == "__main__":
    unittest.main()
