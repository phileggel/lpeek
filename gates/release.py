#!/usr/bin/env python3
"""Cut a release: move Unreleased under a version heading, open the next, tag.

    python3 release.py 0.5.0 "xrefs reads every addressing form"

One operation, because the steps cannot be verified apart: the version
heading, the next empty section, and the tag are one state or none of
them are. Done by hand that gap has produced a red suite twice, once for
a missing heading and once for an empty one.

The middle number is the reader's decision, not this tool's: it moves when
a tool changes what it *reports*, and nothing here can tell that from a
refactor. Pass the version you mean.
"""

import datetime
import re
import subprocess
import sys
from pathlib import Path

# The repository this gate checks, which is its *parent*: these live in
# gates/ because no campaign runs them. Deriving the root from
# `.parent` would scan this folder alone — and a smaller tree does not
# error, it reports clean.
HERE = Path(__file__).resolve().parents[1]
CHANGELOG = HERE / "CHANGELOG.md"
# What an Unreleased section with nothing in it says, so that a release a
# consumer need not act on states it rather than being blank.
DECLINED = "Nothing a consumer must act on."
VERSION = re.compile(r"^\d+\.\d+\.\d+$")


def git(*args):
    done = subprocess.run(["git", *args], cwd=HERE,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed:\n  {done.stderr.strip()}")
    return done.stdout.strip()


def main():
    if len(sys.argv) != 3 or not VERSION.match(sys.argv[1]):
        raise SystemExit(__doc__.strip())
    version, why = sys.argv[1], sys.argv[2]
    tag = f"v{version}"

    if tag in git("tag", "-l").split():
        raise SystemExit(f"{tag} already exists")
    # A merge in progress populates the index, so the staged-work guard
    # below would read a conflict as stray work — and both its remedies are
    # wrong there: committing completes the merge, unstaging discards the
    # resolution. A conflicted cherry-pick or rebase populates the index the
    # same way and is not covered: a conflicted rebase cannot reach here at
    # all, because `git checkout main` refuses on an unresolved index.
    merging = subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"],
                             cwd=HERE, capture_output=True, text=True)
    if merging.returncode == 0:
        raise SystemExit(
            "a merge is in progress. Finish or abort it before cutting a "
            "release:\n  git merge --continue, or git merge --abort")
    # The release commit is the one permitted unreviewed, and
    # it earns that only by being mechanical. `git add CHANGELOG.md`
    # stages the whole working copy of the file, so a hand edit sitting
    # there — an act-on line written and never committed — rides into the
    # tag as an instruction two campaigns follow and no pass read.
    if git("status", "--porcelain", "--", "CHANGELOG.md"):
        raise SystemExit(
            "CHANGELOG.md differs from HEAD. The release commit is exempt "
            "from review because\n  its diff is mechanical, and an "
            "uncommitted edit here would ride into the tag\n  unread. "
            "Commit it on its own first, where it is reviewed like anything else.")
    # Anything else staged would be swept into the release commit, where
    # nobody would look for it again.
    staged = [line for line in git("diff", "--cached", "--name-only").split("\n")
              if line]
    if staged:
        raise SystemExit("staged changes:\n  " + "\n  ".join(staged)
                         + "\n  Commit or unstage them first.")

    text = CHANGELOG.read_text()
    head = "## Unreleased\n"
    if head not in text:
        raise SystemExit(f"{CHANGELOG} has no '## Unreleased' heading")
    body = text.split(head, 1)[1].split("\n## ", 1)[0].strip()
    if not body:
        raise SystemExit("the Unreleased section is empty. Write what a "
                         f"consumer must act on, or '{DECLINED}'")

    today = datetime.date.today().isoformat()
    text = text.replace(
        head, f"## Unreleased\n\n{DECLINED}\n\n## {tag} — {today}\n", 1)
    CHANGELOG.write_text(text)

    git("add", "CHANGELOG.md")
    git("commit", "-m", f"doc: {tag} — {why}")
    git("tag", "-a", tag, "-m", why)
    print(f"{tag} cut at {git('rev-parse', '--short', 'HEAD')} and tagged.\n"
          f"  git push origin HEAD && git push origin {tag}")


if __name__ == "__main__":
    main()
