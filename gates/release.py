#!/usr/bin/env python3
"""Cut a version in two steps, with a pull request between them.

    python3 gates/release.py prepare 0.5.0 "xrefs reads every addressing form"
    python3 gates/release.py tag 0.5.0

`prepare` runs on a branch. It moves Unreleased under the version's heading,
opens the next section, writes the version in the plugin's manifest and
commits. The pull request of that branch is the version's commit on `main`.

`tag` runs once it is merged. It finds that commit on `origin/main`, never on
the branch, whose commit a squash leaves out of `main`. It refuses unless
`Quality` is green there, then tags it, pushes the tag and makes the draft
release with the version's own lines. Publishing the draft is the owner's.
Run again after a failure, it goes on from the tag it made.

The middle number is the reader's decision, not this tool's: it moves when
a tool changes what it *reports*, and nothing here can tell that from a
refactor. Pass the version you mean.
"""

import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

# The repository this gate checks, which is its *parent*: these live in
# gates/ because no campaign runs them. Deriving the root from
# `.parent` would scan this folder alone — and a smaller tree does not
# error, it reports clean.
HERE = Path(__file__).resolve().parents[1]
CHANGELOG = "CHANGELOG.md"
MANIFEST = ".claude-plugin/plugin.json"
# What an Unreleased section with nothing in it says, so that a release a
# consumer need not act on states it rather than being blank.
DECLINED = "Nothing a consumer must act on."
VERSION = re.compile(r"^\d+\.\d+\.\d+$")


def run(*args, stdin=None):
    done = subprocess.run(args, cwd=str(HERE), input=stdin,
                          capture_output=True, text=True)
    if done.returncode != 0:
        # The hook that a push runs reports on stdout.
        said = (done.stdout + done.stderr).strip()
        raise SystemExit(f"{' '.join(args)} failed:\n  {said}")
    return done.stdout.strip()


def git(*args):
    return run("git", *args)


def section(text, heading):
    """The lines under the heading that starts so, or None without one."""
    found = re.search(rf"^## {re.escape(heading)}(?: [^\n]*)?\n(.*?)(?=^## |\Z)",
                      text, re.M | re.S)
    return found and found.group(1).strip()


def prepare(version, why):
    tag = f"v{version}"
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch in ("main", "HEAD"):
        raise SystemExit("nothing is committed to main but through a pull "
                         "request. Cut a branch first.")
    if tag in git("tag", "-l").split():
        raise SystemExit(f"{tag} already exists")
    # A merge in progress populates the index, so the staged-work guard
    # below would read a conflict as stray work — and both its remedies are
    # wrong there: committing completes the merge, unstaging discards the
    # resolution. A conflicted cherry-pick or rebase populates the index the
    # same way and is not covered.
    merging = subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"],
                             cwd=str(HERE), capture_output=True, text=True)
    if merging.returncode == 0:
        raise SystemExit(
            "a merge is in progress. Finish or abort it before cutting a "
            "release:\n  git merge --continue, or git merge --abort")
    # The release commit is the one permitted unreviewed, and
    # it earns that only by being mechanical. `git add` stages the whole
    # working copy of both files, so a hand edit sitting there — an act-on
    # line written and never committed — rides into the version as an
    # instruction the campaigns follow and no pass read.
    if git("status", "--porcelain", "--", CHANGELOG, MANIFEST):
        raise SystemExit(
            f"{CHANGELOG} or {MANIFEST} differs from HEAD. The release commit "
            "is exempt\n  from review because its diff is mechanical, and an "
            "uncommitted edit here would\n  ride into the version unread. "
            "Commit it on its own first, where it is reviewed\n  like "
            "anything else.")
    # Anything else staged would be swept into the release commit, where
    # nobody would look for it again.
    staged = [line for line in git("diff", "--cached", "--name-only").split("\n")
              if line]
    if staged:
        raise SystemExit("staged changes:\n  " + "\n  ".join(staged)
                         + "\n  Commit or unstage them first.")

    changelog, manifest = HERE / CHANGELOG, HERE / MANIFEST
    text = changelog.read_text(encoding="utf-8")
    head = "## Unreleased\n"
    if head not in text:
        raise SystemExit(f"{changelog} has no '## Unreleased' heading")
    if section(text, tag) is not None:
        raise SystemExit(f"{changelog} already has a heading for {tag}")
    if not section(text, "Unreleased"):
        raise SystemExit("the Unreleased section is empty. Write what a "
                         f"consumer must act on, or '{DECLINED}'")

    today = datetime.date.today().isoformat()
    changelog.write_text(text.replace(
        head, f"## Unreleased\n\n{DECLINED}\n\n## {tag} — {today}\n", 1),
        encoding="utf-8")
    plugin = json.loads(manifest.read_text(encoding="utf-8"))
    plugin = {**plugin, "version": version}
    manifest.write_text(json.dumps(plugin, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")

    git("add", CHANGELOG, MANIFEST)
    git("commit", "-m", f"doc: {tag} — {why}")
    print(f"{tag} prepared on {branch}. Once its pull request is merged and "
          f"Quality is\ngreen on main:\n  python3 gates/release.py tag {version}")


def tag_and_draft(version):
    tag = f"v{version}"
    git("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main")
    # The oldest commit a shallow clone holds has no parent there, and would
    # read as the one that wrote the version.
    if git("rev-parse", "--is-shallow-repository") != "false":
        raise SystemExit("this clone is shallow: the version's commit cannot be "
                         "told.\n  git fetch --unshallow")
    # The commits of main that wrote the version or took it away, newest
    # first. The version is the last one that wrote it: a version reverted and
    # prepared again has two, and a later version takes this one away.
    wrote = f'"version": "{version}"'
    commit = next((c for c in git("log", "--format=%H", f"-S{wrote}",
                                  "origin/main", "--", MANIFEST).split()
                   if wrote in git("show", f"{c}:{MANIFEST}")), None)
    if commit is None:
        raise SystemExit(f"no commit of origin/main writes {version} in "
                         f"{MANIFEST}.\n  Merge the pull request of "
                         "`prepare` first.")
    notes = section(git("show", f"{commit}:{CHANGELOG}"), tag)
    if not notes:
        raise SystemExit(f"{CHANGELOG} says nothing under {tag} at {commit}")

    runs = json.loads(run("gh", "run", "list", "--workflow", "Quality",
                          "--commit", commit, "--branch", "main",
                          "--event", "push", "--limit", "1",
                          "--json", "status,conclusion"))
    if not runs or runs[0]["conclusion"] != "success":
        state = (runs[0]["conclusion"] or runs[0]["status"]) if runs else "no run"
        raise SystemExit(f"Quality is not green on {commit}: {state}")

    if tag not in git("tag", "-l").split():
        git("tag", "-a", tag, "-m", tag, commit)
    elif git("rev-parse", f"{tag}^{{commit}}") != commit:
        raise SystemExit(f"{tag} already exists, and not on {commit}")
    git("push", "origin", f"refs/tags/{tag}")
    # GitHub takes a second draft for the same tag.
    releases = json.loads(run("gh", "release", "list", "--limit", "1000",
                              "--json", "tagName"))
    if tag in [release["tagName"] for release in releases]:
        raise SystemExit(f"{tag} already has a release")
    url = run("gh", "release", "create", tag, "--draft", "--verify-tag",
              "--title", tag, "--notes-file", "-", stdin=notes)
    print(f"{tag} tagged at {commit[:7]}, its release is a draft:\n  {url}\n"
          "Publishing it is the owner's.")


def main():
    step, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if not args or not VERSION.match(args[0]):
        raise SystemExit(__doc__.strip())
    if step == "prepare" and len(args) == 2:
        prepare(*args)
    elif step == "tag" and len(args) == 1:
        tag_and_draft(*args)
    else:
        raise SystemExit(__doc__.strip())


if __name__ == "__main__":
    main()
