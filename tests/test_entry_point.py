"""`templates/lpeek`: how a campaign runs an instrument outside a session."""

import json
import os
import shutil
import unittest

from support import KIT, Suite, run


class TestTheEntryPoint(Suite):
    def built(self, pin, installed):
        """A campaign with the template in its `re/`, the instruments apart,
        and a `claude` that lists them as `installed`."""
        camp = self.campaign("plugin", project='{"rule_paths": ["src/"]}\n')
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
                   f"{camp.kit}\n", got.stdout, got.returncode)

    def test_it_fails_where_the_pinned_version_is_not_installed(self):
        camp, env = self.built("v0.0.1", self.version())
        for args in ((), ("invented", "--count")):
            got = run(camp.state / "lpeek", *args, cwd=camp.root, env=env)
            self.check(f"re/lpeek {' '.join(args)} fails on another version",
                       "marketplace add phileggel/lpeek@v0.0.1 ", got.stderr,
                       0 if got.returncode and not got.stdout else 1)

    def test_a_folder_given_is_held_to_the_pin(self):
        camp, env = self.built("v0.0.1", self.version())
        env["LPEEK"] = str(camp.kit)
        got = run(camp.state / "lpeek", cwd=camp.root, env=env)
        self.check("re/lpeek alone refuses a folder of another version",
                   "pins v0.0.1.", got.stderr,
                   0 if got.returncode and not got.stdout else 1)

    def test_a_copy_mounted_in_a_project_is_refused(self):
        now = self.version()
        camp, env = self.built(f"v{now}", now)
        other = self.campaign("flat", project='{"rule_paths": ["src/"]}\n')
        env["LPEEK"] = str(other.kit)
        got = run(camp.state / "lpeek", "invented", cwd=camp.root, env=env)
        self.check("re/lpeek refuses the copy that another project mounts",
                   "mounted in a project", got.stderr,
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
                   "/nowhere holds no lpeek", got.stderr,
                   0 if got.returncode and not got.stdout else 1)

    def test_a_folder_given_is_taken_with_no_claude(self):
        now = self.version()
        camp, env = self.built(f"v{now}", now)
        env.update(LPEEK=str(camp.kit), PATH=os.environ["PATH"])
        got = run(camp.state / "lpeek", cwd=camp.root, env=env)
        self.check("re/lpeek takes the folder that LPEEK gives",
                   str(camp.kit), got.stdout, got.returncode)


class TestCapstone(Suite):
    def test_a_copy_of_the_users_own_is_taken_first(self):
        camp = self.campaign("plugin", project="{}")
        self.pin(camp.root, f"v{self.version()}")
        home = self.tmp()
        own = home / ".local/share/lpeek/pylib/capstone"
        own.mkdir(parents=True)
        (own / "__init__.py").write_text("raise SystemExit('THE-USERS')\n")
        for tool in ("m68dis.py", "ostraps.py"):
            got = run("python3", camp.kit / tool, "--help", cwd=camp.root,
                      env=dict(os.environ, HOME=str(home)))
            self.check(f"{tool} imports the Capstone of the user's folder",
                       "THE-USERS", got.stdout + got.stderr)


if __name__ == "__main__":
    unittest.main()
