"""`gates/release.py`: a version prepared on a branch, tagged on `main`.

The remote is a bare repository and `gh` a script that answers what the
fixture says of `Quality` and records what it was asked.
"""

import json
import os
import shutil
import unittest

from support import GATES, KIT, Suite, python, run

CHANGELOG = """# Changelog

## Unreleased

- **A tool reports differently.** Act: re-check the negatives.

## v0.1.0 — 2026-01-01

The first one.
"""

GH = """#!/bin/sh
here=$(dirname "$0")
echo "$@" >> "$here/asked"
case "$1" in
run) cat "$here/quality" ;;
release)
    [ "$2" = list ] && { cat "$here/releases"; exit; }
    [ -e "$here/down" ] && exit 1
    cat > "$here/notes"
    echo '[{"tagName": "v0.2.0"}]' > "$here/releases"
    echo https://example.invalid/draft ;;
esac
"""
GREEN = '[{"status": "completed", "conclusion": "success"}]'
RUNNING = '[{"status": "in_progress", "conclusion": ""}]'
RED = '[{"status": "completed", "conclusion": "failure"}]'


class Released(Suite):

    def repo(self):
        r = self.tmp()
        (r / "gates").mkdir(parents=True)
        shutil.copy(str(GATES / "release.py"), str(r / "gates"))
        shutil.copy(str(KIT / "state.py"), str(r))
        (r / "CHANGELOG.md").write_text(CHANGELOG)
        (r / ".claude-plugin").mkdir()
        (r / ".claude-plugin" / "plugin.json").write_text(
            '{\n  "name": "kit",\n  "license": "MIT"\n}\n')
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
        self.git(r, "tag", "v0.1.0")
        origin = self.tmp()
        run("git", "init", "-q", "--bare", origin)
        self.git(r, "remote", "add", "origin", origin)
        self.git(r, "push", "-q", "origin", "main")
        self.git(r, "checkout", "-q", "-b", "release")
        self.bin = self.tmp()
        (self.bin / "gh").write_text(GH)
        (self.bin / "gh").chmod(0o755)
        (self.bin / "quality").write_text(GREEN)
        (self.bin / "releases").write_text("[]")
        return r

    def git(self, where, *args):
        return run("git", "-C", where, *args)

    def release(self, r, *args):
        env = dict(os.environ,
                   PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        got = python(r / "gates" / "release.py", *args, cwd=r, env=env)
        return got, got.stdout + got.stderr

    def cut(self, r, version, message):
        return self.release(r, "prepare", version, message)

    def land(self, r):
        """The branch squashed into `main`, as its pull request is."""
        self.git(r, "checkout", "-q", "main")
        self.git(r, "merge", "-q", "--squash", "release")
        self.git(r, "commit", "-qm", "landed")
        self.git(r, "push", "-q", "origin", "main")
        return self.git(r, "rev-parse", "main").stdout.strip()

    def tags(self, where):
        return self.git(where, "tag", "-l").stdout.split()


class TestReleaseCuts(Released):

    def test_it_prepares_a_version_on_a_branch(self):
        r = self.repo()
        got, out = self.cut(r, "0.2.0", "a tool reports differently")
        self.check("release.py prepares a version on a branch",
                   "v0.2.0 prepared on release", out, got.returncode)
        # The one commit subject this repository writes mechanically. It
        # must be a scope the convention allows, or the toolkit re-asserts
        # an abolished prefix on every release and nothing notices.
        subject = self.git(r, "log", "-1", "--format=%s").stdout.strip()
        self.check("...and its subject carries a scope the convention allows",
                   "SCOPED-SUBJECT",
                   "SCOPED-SUBJECT" if subject.startswith("doc: v0.2.0")
                   else f"WROTE: {subject}")
        self.check("...with the version heading dated", "## v0.2.0 — 20",
                   self.git(r, "show", "HEAD:CHANGELOG.md").stdout)
        manifest = json.loads(
            self.git(r, "show", "HEAD:.claude-plugin/plugin.json").stdout)
        self.check("...and the version in the plugin's manifest",
                   "kit MIT 0.2.0", " ".join(manifest.values()))
        self.check("...and no tag yet", "NO-TAG",
                   "NO-TAG" if self.tags(r) == ["v0.1.0"]
                   else f"MADE: {self.tags(r)}")

    def test_it_tags_the_commit_of_main(self):
        r = self.repo()
        self.cut(r, "0.2.0", "a tool reports differently")
        landed = self.land(r)
        # A later commit of main that touches the manifest is not the version.
        manifest = r / ".claude-plugin" / "plugin.json"
        manifest.write_text(manifest.read_text().replace("MIT", "BSD"))
        self.git(r, "commit", "-qam", "later")
        self.git(r, "push", "-q", "origin", "main")
        # From the branch, whose own commit is the one that must not be tagged.
        self.git(r, "checkout", "-q", "release")
        (self.bin / "down").write_text("")
        got, out = self.release(r, "tag", "0.2.0")
        self.check("release.py says that the draft failed",
                   "release create v0.2.0", out, 0 if got.returncode else 1)
        (self.bin / "down").unlink()
        # Run again, it goes on from the tag it made.
        got, out = self.release(r, "tag", "0.2.0")
        self.check("release.py tags the commit of main and drafts the release",
                   "https://example.invalid/draft", out, got.returncode)
        origin = self.git(r, "remote", "get-url", "origin").stdout.strip()
        self.check("...and the tag is there", landed,
                   self.git(origin, "rev-parse", "v0.2.0^{commit}").stdout)
        self.check("...and Quality was read on that commit",
                   f"--commit {landed} --branch main",
                   (self.bin / "asked").read_text())
        self.check("...annotated", "tag",
                   self.git(r, "cat-file", "-t", "v0.2.0").stdout)
        self.check("...the release is a draft", "release create v0.2.0 --draft",
                   (self.bin / "asked").read_text())
        notes = (self.bin / "notes").read_text()
        self.check("...with the lines of that version alone", "ITS-OWN-LINES",
                   "ITS-OWN-LINES" if "re-check the negatives" in notes
                   and "The first one" not in notes else f"SAID: {notes}")
        got, out = self.release(r, "tag", "0.2.0")
        self.check("...and makes no second draft", "already has a release",
                   out, 0 if got.returncode else 1)

    def test_it_tags_the_last_landing_of_a_version(self):
        r = self.repo()
        self.cut(r, "0.2.0", "too early")
        self.land(r)
        self.git(r, "revert", "--no-edit", "HEAD")
        self.git(r, "push", "-q", "origin", "main")
        self.git(r, "checkout", "-q", "-B", "release")
        self.cut(r, "0.2.0", "again")
        landed = self.land(r)
        self.git(r, "checkout", "-q", "-B", "release")
        self.cut(r, "0.3.0", "the next one")
        self.land(r)
        got, out = self.release(r, "tag", "0.2.0")
        self.check("release.py tags the last landing of a version", landed,
                   self.git(r, "rev-parse", "v0.2.0^{commit}").stdout,
                   got.returncode)


class TestReleaseRefusals(Released):

    def refused(self, name, want, r, *args):
        """Refused for that reason, and no tag made."""
        before = self.tags(r)
        got, out = self.release(r, *args)
        self.check(name, want, out, 0 if got.returncode else 1)
        self.check(f"{name}: no tag", "NO-NEW-TAG",
                   "NO-NEW-TAG" if self.tags(r) == before
                   else f"MADE: {self.tags(r)}")

    def test_it_never_tags_a_commit_that_main_lacks(self):
        r = self.repo()
        self.cut(r, "0.2.0", "not merged")
        self.refused("release.py refuses to tag what main does not hold",
                     "no commit of origin/main", r, "tag", "0.2.0")

    def test_it_tags_only_what_quality_passed(self):
        r = self.repo()
        self.cut(r, "0.2.0", "red on main")
        self.land(r)
        (self.bin / "quality").write_text(RED)
        self.refused("release.py refuses to tag a red commit",
                     ": failure", r, "tag", "0.2.0")
        (self.bin / "quality").write_text(RUNNING)
        self.refused("release.py refuses to tag while Quality runs",
                     ": in_progress", r, "tag", "0.2.0")
        (self.bin / "quality").write_text("[]")
        self.refused("release.py refuses to tag a commit with no run",
                     ": no run", r, "tag", "0.2.0")

    def test_it_refuses_a_shallow_clone(self):
        r = self.repo()
        self.cut(r, "0.2.0", "landed")
        self.land(r)
        (r / "later.txt").write_text("x\n")
        self.git(r, "add", "-A")
        self.git(r, "commit", "-qm", "later")
        self.git(r, "push", "-q", "origin", "main")
        origin = self.git(r, "remote", "get-url", "origin").stdout.strip()
        shallow = self.tmp() / "clone"
        run("git", "clone", "-q", "--depth", "1", "--branch", "main",
            f"file://{origin}", shallow)
        self.refused("release.py refuses a shallow clone", "is shallow",
                     shallow, "tag", "0.2.0")

    def test_it_refuses_a_tag_that_stands_elsewhere(self):
        r = self.repo()
        self.cut(r, "0.2.0", "tagged by hand")
        self.git(r, "tag", "v0.2.0")
        self.land(r)
        self.refused("release.py refuses a tag that stands elsewhere",
                     "already exists, and not on", r, "tag", "0.2.0")

    def test_it_commits_nothing_to_main(self):
        r = self.repo()
        self.git(r, "checkout", "-q", "main")
        before = self.git(r, "rev-parse", "HEAD").stdout
        self.refused("release.py refuses to prepare on main",
                     "Cut a branch first", r, "prepare", "0.2.0", "on main")
        self.check("...and commits nothing", before,
                   self.git(r, "rev-parse", "HEAD").stdout)

    def test_it_refuses_a_version_already_prepared(self):
        r = self.repo()
        self.cut(r, "0.2.0", "once")
        got, out = self.cut(r, "0.2.0", "twice")
        self.check("release.py refuses a version already prepared",
                   "already has a heading", out, 0 if got.returncode else 1)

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
        self.git(r, "checkout", "-q", "release")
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
