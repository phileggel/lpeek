"""`templates/lpeek`: how a campaign runs an instrument outside a session."""

import base64
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import unittest

from support import KIT, Suite, run


class TestTheEntryPoint(Suite):
    def built(self, pin, installed):
        """A campaign with the template in its `re/`, the instruments apart,
        and a `claude` that lists them as `installed`."""
        camp = self.campaign(project='{"rule_paths": ["src/"]}\n')
        camp.write("src/a.py", "x = 1  # INVENTED: a stand-in\n")
        self.pin(camp.root, pin)
        shutil.copy(str(KIT / "templates" / "lpeek"), str(camp.state))
        listed = [{"id": "other@lpeek", "version": installed,
                   "installPath": "/nowhere"},
                  {"id": "lpeek@lpeek", "version": installed,
                   "installPath": str(camp.kit)}]
        claude = self.tmp() / "claude"
        claude.write_text("#!/bin/sh\ncat <<'E'\n%s\nE\n" % json.dumps(listed))
        claude.chmod(0o755)
        env = dict(os.environ,
                   PATH=f"{claude.parent}{os.pathsep}{os.environ['PATH']}")
        env.pop("LPEEK", None)
        return camp, env

    def test_it_runs_and_prints_the_plugin_that_is_pinned(self):
        now = self.version()
        camp, env = self.built(f"v{now}", now)
        got = run(camp.state / "lpeek", "invented", "--count", cwd=camp.root,
                  env=env)
        self.check("re/lpeek runs an instrument with its arguments",
                   "1 untraced behaviour ", got.stdout + got.stderr,
                   got.returncode)
        self.check("...and only the count that was asked for", "NO-LINE",
                   got.stdout if "src/a.py" in got.stdout else "NO-LINE")
        got = run(camp.state / "lpeek", cwd=self.tmp(), env=env)
        self.check("re/lpeek alone prints the folder, from anywhere",
                   f"{camp.tools}\n", got.stdout, got.returncode)

    def test_it_fails_where_the_pinned_version_is_not_installed(self):
        camp, env = self.built("v0.0.1", self.version())
        for args in ((), ("invented", "--count")):
            got = run(camp.state / "lpeek", *args, cwd=camp.root, env=env)
            self.check(f"re/lpeek {' '.join(args)} fails on another version",
                       "marketplace add phileggel/lpeek@v0.0.1 ", got.stderr,
                       0 if got.returncode and not got.stdout else 1)

    def test_a_folder_given_is_held_to_the_pin(self):
        camp, env = self.built("v0.0.1", self.version())
        env["LPEEK"] = str(camp.tools)
        got = run(camp.state / "lpeek", cwd=camp.root, env=env)
        self.check("re/lpeek alone refuses a folder of another version",
                   "pins v0.0.1.", got.stderr,
                   0 if got.returncode and not got.stdout else 1)

    def test_another_project_is_not_reported_on(self):
        now = self.version()
        camp, env = self.built(f"v{now}", now)
        other, _ = self.built(f"v{now}", now)
        got = run(camp.state / "lpeek", "invented", cwd=other.root, env=env)
        self.check("re/lpeek refuses to report on another project",
                   f"run it from {camp.root}", got.stderr,
                   0 if got.returncode and not got.stdout else 1)

    def test_what_is_no_command_is_refused(self):
        now = self.version()
        camp, env = self.built(f"v{now}", now)
        for name in ("reach", "state", "nothing", ""):
            got = run(camp.state / "lpeek", name, cwd=camp.root, env=env)
            self.check(f"re/lpeek refuses {name!r}, which is no command",
                       "lpeek has no command", got.stderr,
                       0 if got.returncode and not got.stdout else 1)

    def test_a_folder_given_that_is_not_lpeek_is_named(self):
        camp, env = self.built("v0.0.1", self.version())
        env["LPEEK"] = "/nowhere"
        got = run(camp.state / "lpeek", cwd=camp.root, env=env)
        self.check("re/lpeek names an LPEEK that holds no instrument",
                   "/nowhere holds no instrument", got.stderr,
                   0 if got.returncode and not got.stdout else 1)

    def test_the_root_of_lpeek_is_not_the_folder_of_its_instruments(self):
        now = self.version()
        camp, env = self.built(f"v{now}", now)
        env["LPEEK"] = str(camp.kit)
        got = run(camp.state / "lpeek", "invented", "--count", cwd=camp.root,
                  env=env)
        self.check("re/lpeek refuses an LPEEK that is the root of a clone",
                   f"{camp.kit} holds no instrument", got.stderr,
                   0 if got.returncode and not got.stdout else 1)

    def test_a_plugin_with_its_instruments_at_its_root_is_refused(self):
        now = self.version()
        camp, env = self.built(f"v{now}", now)
        for f in camp.tools.iterdir():
            f.rename(camp.kit / f.name)
        camp.tools.rmdir()
        got = run(camp.state / "lpeek", "invented", "--count", cwd=camp.root,
                  env=env)
        self.check("re/lpeek refuses a plugin laid out before instruments/",
                   f"{camp.tools} holds no instrument", got.stderr,
                   0 if got.returncode and not got.stdout else 1)
        env["LPEEK"] = str(camp.kit)
        for args in ((), ("invented", "--count")):
            got = run(camp.state / "lpeek", *args, cwd=camp.root, env=env)
            self.check(f"...and its root given as LPEEK, with {len(args)} "
                       "argument(s)", f"{camp.kit} holds no instrument",
                       got.stderr,
                       0 if got.returncode and not got.stdout else 1)

    def test_a_folder_given_is_taken_with_no_claude(self):
        now = self.version()
        camp, env = self.built(f"v{now}", now)
        env.update(LPEEK=str(camp.tools), PATH=os.environ["PATH"])
        got = run(camp.state / "lpeek", cwd=camp.root, env=env)
        self.check("re/lpeek takes the folder that LPEEK gives",
                   f"{camp.tools}\n", got.stdout, got.returncode)


class TestCapstone(Suite):
    BUNDLED = [p.name[len("capstone-"):-len(".dist-info")]
               for p in (KIT / "pylib").glob("capstone-*.dist-info")]

    def asked(self, *versions):
        """What each reader of Capstone does with a copy of the user's own."""
        camp = self.campaign(project="{}")
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        home = self.tmp() / "a home"
        own = home / ".local/share/lpeek/pylib"
        (own / "capstone").mkdir(parents=True)
        (own / "capstone/__init__.py").write_text(
            "raise SystemExit('THE-USERS')\n")
        for version in versions:
            (own / f"capstone-{version}.dist-info").mkdir()
        for tool in ("m68dis.py", "ostraps.py"):
            got = run(sys.executable, camp.tools / tool, "--help",
                      cwd=camp.root, env=dict(os.environ, HOME=str(home)))
            yield tool, own, got.stdout + got.stderr, got.returncode

    def test_a_copy_of_the_users_own_is_taken_first(self):
        for tool, _, out, _ in self.asked(*self.BUNDLED):
            self.check(f"{tool} imports the Capstone of the user's folder",
                       "THE-USERS", out)

    def test_a_copy_of_another_version_is_refused(self):
        mine, = self.BUNDLED
        for what, versions, said in (
                ("another version", ["4.0.2"], "recorded as 4.0.2, and"),
                ("two versions", ["4.0.2", mine], f"recorded as 4.0.2, {mine}, and"),
                ("no version", [], "recorded as no version, and")):
            for tool, own, out, status in self.asked(*versions):
                self.check(f"{tool} refuses a Capstone of {what}", said, out,
                           0 if status else 1)
                self.check(f"...and {tool} gives the command after {what}",
                           f"--target '{own}' capstone=={mine}", out)

    def test_the_documents_name_the_bundled_version(self):
        for name in ("README.md", "skills/init/SKILL.md"):
            named = re.findall(r"capstone==([\w.]+\w)",
                               (KIT / name).read_text())
            self.check(f"{name} names the Capstone of pylib/ and no other",
                       "['%s']" % self.BUNDLED[0], f"{sorted(set(named))}")

    def test_what_dependabot_watches_is_the_bundled_version(self):
        said = [line for line in (KIT / "requirements.txt").read_text()
                .splitlines() if line and not line.startswith("#")]
        self.check("requirements.txt declares the Capstone of pylib/ alone",
                   "['capstone==%s']" % self.BUNDLED[0], str(said))

    def unlike_its_record(self, pylib):
        """The files of `pylib` that are not as the wheel's own record says,
        those it does not name and those it names that are not there. What
        Python writes when it runs is no part of either."""
        info = f"capstone-{self.BUNDLED[0]}.dist-info/RECORD"
        with (pylib / info).open(newline="", encoding="utf-8") as lines:
            record = {name: digest for name, digest, _ in csv.reader(lines)}
        held = {p.relative_to(pylib).as_posix(): p for p in
                pylib.rglob("*") if (p.is_symlink() or not p.is_dir())
                and "__pycache__" not in p.parts}
        # The record gives no hash of itself.
        wrong = [name for name in record.keys() & held.keys()
                 if name != info and record[name] != "sha256="
                 + base64.urlsafe_b64encode(hashlib.sha256(
                     held[name].read_bytes()).digest()).rstrip(b"=").decode()]
        return sorted(wrong + list(record.keys() ^ held.keys()))

    def test_the_bundled_files_are_those_of_the_wheel(self):
        self.check("each file of pylib/ is as the wheel's record says", "[]",
                   str(self.unlike_its_record(KIT / "pylib")))
        # Python takes one before the source it stands beside.
        tracked = run("git", "-C", KIT, "ls-files", "pylib")
        self.check("...and none that Python writes is in the repository",
                   "none", "none" if "__pycache__" not in tracked.stdout
                   else tracked.stdout, tracked.returncode)
        copy = self.tmp() / "pylib"
        shutil.copytree(str(KIT / "pylib"), str(copy))
        with (copy / "capstone/m68k.py").open("a") as altered:
            altered.write("\n")
        (copy / "capstone/lib/libcapstone.so").unlink()
        (copy / "capstone/added.py").write_text("")
        (copy / "argparse").symlink_to(self.tmp())
        self.check("...and one altered, added or missing is seen",
                   "['argparse', 'capstone/added.py', 'capstone/lib/libcapstone.so', "
                   "'capstone/m68k.py']", str(self.unlike_its_record(copy)))


if __name__ == "__main__":
    unittest.main()
