"""`gates/publish.py`: each draft published on a yes, and on nothing else.

`gh` is a script that answers what the fixture says and records what it was
asked; the terminal is a real one, made for the test.
"""

import json
import os
import pty
import shutil
import subprocess
import sys
import threading
import unittest

from support import GATES, Suite, run

GH = """#!/bin/sh
here=$(dirname "$0")
case "$2" in
list) cat "$here/releases" ;;
view) printf '{"body": "notes of %s"}' "$3" ;;
edit) shift 2; echo "$@" >> "$here/edited" ;;
esac
"""


class Publish(Suite):

    def published(self, drafts, *answers, public=(), tags=None,
                  terminal=True, ahead=""):
        """The exit status, what it said, and what `gh release edit` was
        asked. Each answer is typed at its prompt, `ahead` before the start."""
        r, origin, self.bin = self.tmp(), self.tmp(), self.tmp()
        (r / "gates").mkdir()
        shutil.copy(str(GATES / "publish.py"), str(r / "gates"))
        run("git", "init", "-q", "--bare", origin)
        run("git", "init", "-q", r)
        run("git", "-C", r, "-c", "user.email=t@t", "-c", "user.name=t",
            "commit", "-q", "--allow-empty", "-m", "seed")
        run("git", "-C", r, "remote", "add", "origin", origin)
        for tag in drafts if tags is None else tags:
            run("git", "-C", r, "push", "-q", "origin",
                f"HEAD:refs/tags/{tag}")
        (self.bin / "gh").write_text(GH)
        (self.bin / "gh").chmod(0o755)
        (self.bin / "releases").write_text(json.dumps(
            [{"tagName": t, "isDraft": True} for t in drafts]
            + [{"tagName": t, "isDraft": False} for t in public]))
        env = dict(os.environ,
                   PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        ours, theirs = pty.openpty()
        try:
            os.write(ours, ahead.encode())
            going = subprocess.Popen(
                [sys.executable, str(r / "gates" / "publish.py")], env=env,
                stdin=theirs if terminal else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            # A prompt with no answer left to type would wait for ever.
            stop = threading.Timer(30, going.kill)
            stop.start()
            said, left = b"", list(answers)
            while True:
                byte = going.stdout.read(1)
                if not byte:
                    break
                said += byte
                if said.endswith(b"[y/N] ") and left:
                    os.write(ours, left.pop(0).encode())
            going.stdout.close()
            status = going.wait()
            stop.cancel()
        finally:
            os.close(ours)
            os.close(theirs)
        edited = self.bin / "edited"
        return (status, said.decode(),
                edited.read_text() if edited.exists() else "NOTHING")

    def test_each_draft_oldest_first(self):
        status, said, edited = self.published(["v0.10.0", "v0.9.0"],
                                              "y\n", "yes\n")
        self.check("publish.py publishes each draft, oldest version first",
                   "v0.9.0 --draft=false --latest=true\n"
                   "v0.10.0 --draft=false --latest=true\n", edited, status)
        self.check("...and shows its notes first",
                   "notes of v0.9.0\n\nPublish v0.9.0?", said)

    def test_only_on_a_yes(self):
        # An empty line, a no, another word, and the end of the input.
        for what, answer in (("nothing", "\n"), ("n", "n\n"),
                             ("another word", "later\n"), ("Ctrl-D", "\x04")):
            status, said, edited = self.published(["v0.1.0"], answer)
            self.check(f"publish.py leaves a draft answered with {what}",
                       "NOTHING", edited, status)
            self.check(f"...and says so, after {what}", "v0.1.0 stays a draft",
                       said)

    def test_a_yes_typed_ahead_is_no_yes(self):
        _, _, edited = self.published(["v0.1.0"], "n\n", ahead="y\n")
        self.check("publish.py takes no yes typed before its question",
                   "NOTHING", edited)

    def test_the_latest_is_the_highest_version(self):
        status, _, edited = self.published(
            ["v0.1.0", "v0.3.0", "v0.5.0"], "y\n", "y\n", "y\n",
            public=["v0.2.0", "v0.4.0"])
        self.check("publish.py leaves the latest to the highest version",
                   "v0.1.0 --draft=false --latest=false\n"
                   "v0.3.0 --draft=false --latest=false\n"
                   "v0.5.0 --draft=false --latest=true\n", edited, status)

    def refused(self, name, want, *args, **how):
        status, said, edited = self.published(*args, **how)
        self.check(name, want, said, 0 if status else 1)
        self.check(f"{name}: nothing published", "NOTHING", edited)

    def test_no_terminal(self):
        self.refused("publish.py refuses with no terminal", "no terminal",
                     ["v0.1.0"], "y\n", terminal=False)

    def test_no_draft(self):
        self.refused("publish.py refuses with no draft", "no draft release",
                     [], "y\n", public=["v0.1.0"])

    def test_a_draft_whose_tag_is_not_pushed(self):
        self.refused("publish.py refuses a draft with no tag",
                     "v0.1.0 is no tag of origin", ["v0.1.0"], "y\n", tags=[])

    def test_two_releases_of_one_tag(self):
        self.refused("publish.py refuses a tag that has two releases",
                     "v0.1.0 has more than one release", ["v0.1.0"], "y\n",
                     public=["v0.1.0"])


if __name__ == "__main__":
    unittest.main()
