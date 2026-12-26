#!/usr/bin/env python3
"""Publish the draft releases, once the owner says yes to each.

    just publish-release

The owner's step after `gates/release.py tag`, and never the agent's: with
no terminal to ask at, it publishes nothing. The drafts come oldest version
first, each shown with its notes. The highest version published is the one
GitHub calls the latest.
"""

import json
import re
import subprocess
import sys
import termios
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")


def run(*args):
    done = subprocess.run(args, cwd=str(HERE), stdin=subprocess.DEVNULL,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(args)} failed:\n  "
                         f"{(done.stdout + done.stderr).strip()}")
    return done.stdout


def number(tag):
    return tuple(map(int, TAG.fullmatch(tag).groups()))


def main():
    if not sys.stdin.isatty():
        raise SystemExit("no terminal to ask at, so nothing is published: "
                         "publishing is the owner's.")
    releases = [r for r in json.loads(run(
        "gh", "release", "list", "--limit", "1000",
        "--json", "tagName,isDraft")) if TAG.fullmatch(r["tagName"])]
    drafts = sorted((r["tagName"] for r in releases if r["isDraft"]),
                    key=number)
    if not drafts:
        raise SystemExit("no draft release to publish")
    tags = [r["tagName"] for r in releases]
    for tag in drafts:
        # `gh` is asked by tag, and nothing says which of the two it takes.
        if tags.count(tag) > 1:
            raise SystemExit(f"{tag} has more than one release: delete the "
                             "one that is not to be published")
    public = [r["tagName"] for r in releases if not r["isDraft"]]
    pushed = run("git", "ls-remote", "--tags", "--refs", "origin").split()
    for tag in drafts:
        # GitHub makes a tag that is missing, on whatever main holds by then.
        if f"refs/tags/{tag}" not in pushed:
            raise SystemExit(f"{tag} is no tag of origin: publishing its "
                             "draft would make one, on another commit")
        print(f"{tag}\n\n" + json.loads(run(
            "gh", "release", "view", tag, "--json", "body"))["body"] + "\n")
        # A yes is to the notes just shown, never one typed before them.
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
        try:
            answer = input(f"Publish {tag}? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print(f"{tag} stays a draft\n")
            continue
        latest = all(number(tag) > number(other) for other in public)
        run("gh", "release", "edit", tag, "--draft=false",
            f"--latest={'true' if latest else 'false'}")
        public.append(tag)
        print(f"{tag} is published\n")


if __name__ == "__main__":
    main()
