"""`gates/release.py`: cutting and tagging as one operation.

Three steps that cannot be verified apart — the version heading, the next
empty section, and the tag. Done by hand the gap between them has produced
a red suite twice.
"""

import shutil
import unittest

from support import GATES, KIT, Suite, python, run

CHANGELOG = """# Changelog

## Unreleased

- **A tool reports differently.** Act: re-check the negatives.

## v0.1.0 — 2026-01-01

The first one.
"""


class Released(Suite):

    def repo(self):
        r = self.tmp()
        (r / "gates").mkdir(parents=True)
        shutil.copy(str(GATES / "release.py"), str(r / "gates"))
        shutil.copy(str(KIT / "state.py"), str(r))
        (r / "CHANGELOG.md").write_text(CHANGELOG)
        run("git", "init", "-q", r)
        # Named rather than inherited: a host with init.defaultBranch=main
        # leaves the merge case checking out a branch that does not exist,
        # after which no merge starts and the guard is reported as having
        # cut a release mid-merge. `symbolic-ref` says it without needing
        # `init -b`'s git 2.28.
        self.git(r, "symbolic-ref", "HEAD", "refs/heads/main")
        self.git(r, "config", "user.email", "t@t")
        self.git(r, "config", "user.name", "t")
        self.git(r, "add", "-A")
        self.git(r, "commit", "-qm", "seed")
        # Tagged at the seed, because the review record's range is "what
        # this tag would carry that the last one did not". A repository
        # with no tag at all is having its whole history released, and
        # every commit in it owes a pass — true, and not what these
        # fixtures are about.
        self.git(r, "tag", "v0.1.0")
        return r

    def git(self, where, *args):
        return run("git", "-C", where, *args)

    def cut(self, r, version, message):
        got = python(r / "gates" / "release.py", version, message, cwd=r)
        return got, got.stdout + got.stderr


class TestReleaseCuts(Released):

    def test_it_cuts_and_tags_in_one_operation(self):
        r = self.repo()
        got, out = self.cut(r, "0.2.0", "a tool reports differently")
        self.check("release.py cuts and tags in one operation", "cut at", out,
                   got.returncode)
        # The tag has to exist, or the gap this closes is still open.
        self.check("...and the tag is there", "v0.2.0",
                   self.git(r, "tag", "-l").stdout)
        # The one commit subject this repository writes mechanically. It
        # must be a scope the convention allows, or the toolkit re-asserts
        # an abolished prefix on every release and nothing notices.
        subject = self.git(r, "log", "-1", "--format=%s").stdout.strip()
        self.check("...and its subject carries a scope the convention allows",
                   "SCOPED-SUBJECT",
                   "SCOPED-SUBJECT" if subject.startswith("doc: v0.2.0")
                   else f"WROTE: {subject}")
        self.check("...with the version heading dated", "## v0.2.0 — 20",
                   (r / "CHANGELOG.md").read_text())


class TestReleaseRefusals(Released):

    def test_it_refuses_an_empty_unreleased(self):
        """A release nobody can act on is a release nobody can weigh."""
        r = self.repo()
        self.cut(r, "0.2.0", "a tool reports differently")
        p = r / "CHANGELOG.md"
        p.write_text(p.read_text().replace(
            "Nothing a consumer must act on.\n", ""))
        # Committed, because an uncommitted CHANGELOG is its own refusal
        # and would fire first — leaving this case green over a state it
        # never reached.
        self.git(r, "add", "-A")
        self.git(r, "commit", "-qm", "doc: empty the section")
        got, out = self.cut(r, "0.3.0", "nothing")
        self.check("release.py refuses an empty Unreleased", "is empty", out,
                   0 if got.returncode else 1)

    def test_it_refuses_unrelated_staged_work(self):
        r = self.repo()
        (r / "other.txt").write_text("x\n")
        self.git(r, "add", "other.txt")
        got, out = self.cut(r, "0.4.0", "with something else staged")
        self.check("release.py refuses unrelated staged work", "other.txt",
                   out, 0 if got.returncode else 1)

    def test_it_names_a_merge_in_progress(self):
        """A merge populates the index. Read as stray staged work the
        advice inverts: committing completes the conflicted merge,
        unstaging discards the resolution."""
        r = self.repo()
        self.git(r, "checkout", "-q", "-b", "sidebranch")
        (r / "f.txt").write_text("theirs\n")
        self.git(r, "add", "-A")
        self.git(r, "commit", "-qm", "side")
        self.git(r, "checkout", "-q", "main")
        (r / "f.txt").write_text("ours\n")
        self.git(r, "add", "-A")
        self.git(r, "commit", "-qm", "ours")
        self.git(r, "merge", "sidebranch")
        got, out = self.cut(r, "0.5.0", "during a merge")
        if got.returncode == 0:
            v = "CUT-A-RELEASE-MID-MERGE"
        elif "merge is in progress" in out:
            v = "NAMED-THE-MERGE"
        elif "unstage" in out:
            v = "CALLED-IT-STRAY-STAGED-WORK"
        else:
            v = "REFUSED-FOR-SOME-OTHER-REASON"
        self.check("release.py names a merge in progress", "NAMED-THE-MERGE",
                   v)
        self.git(r, "merge", "--abort")


if __name__ == "__main__":
    unittest.main()
