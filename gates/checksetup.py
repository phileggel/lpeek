#!/usr/bin/env python3
"""Every piece of the agentic setup has a line saying what it is for.

    python3 gates/checksetup.py

`docs/agentic-setup.md` gives one list item to each piece, opened by its
backticked path. A piece is a gate, a skill (as its folder) or an agent
prompt. Presence, never wording: whether a line still describes its piece
is a reader's judgement, the split `checkinventory` keeps with a
reviewer.

Three failures:

- a piece with no line, which is how a skill's responsibility becomes
  whatever its prompt grew into;
- a line naming a path that is not there, which is how the document
  outlives what it describes;
- a path listed twice, which is two responsibilities for one piece;
- a path written through `.` or `..` or from `/`, which is one piece
  under a second name, a missing component the filesystem resolves away,
  or a file of the host's;
- a list item opening with a path that is nested, starred or indented,
  which a reader may see as a sub-item or as code and this gate would
  have to guess at.

Two refusals. The root is this file's grandparent, not its own directory,
and a scan that finds no piece is refused: a wrong root does not error,
it reports a short list complete. And a document holding a code fence,
an HTML comment or an HTML block is refused: a line inside one is shown
or drafted rather than made, the document needs none of them, and
telling which lines a reader sees is a Markdown parser this gate is not.
"""

import posixpath
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "docs" / "agentic-setup.md"

# A line is `- ` at the left margin, then a backticked path. One shape,
# so that what the gate credits and what a reader sees as a top-level
# list item are the same lines.
LINE = re.compile(r"^- `([^`\s]+)`")
# Anything else that opens with a list marker and a backtick: nested,
# starred, or indented far enough to be a code block.
LOOSE = re.compile(r"^\s*[-*+]\s+`")


def pieces():
    """The paths that owe a line, as the document writes them."""
    found = [p.relative_to(ROOT).as_posix() for p in ROOT.glob("gates/*.py")]
    found += [p.relative_to(ROOT).as_posix()
              for p in ROOT.glob(".claude/agents/*.md")]
    found += [p.parent.relative_to(ROOT).as_posix() + "/"
              for p in ROOT.glob(".claude/skills/*/SKILL.md")]
    return sorted(found)


def lines(text):
    """Every path the document gives a line to, in order."""
    return [m.group(1) for m in map(LINE.match, text.split("\n")) if m]


def main():
    if not SETUP.exists():
        print("no docs/agentic-setup.md at %s — refusing to report a "
              "setup described by a file that is not there" % SETUP)
        return 1
    have = pieces()
    if not have:
        print("no gate, skill or agent prompt found under %s — refusing "
              "to compare an empty scan against the document" % ROOT)
        return 1
    text = SETUP.read_text()
    hidden = [mark for mark in ("```", "~~~", "<!--") if mark in text]
    if any(line.lstrip().startswith("<") for line in text.split("\n")):
        hidden.append("an HTML block")
    if hidden:
        print("docs/agentic-setup.md holds %s — refusing to say which of "
              "its lines a reader sees" % " and ".join(hidden))
        return 1
    odd = [line.strip() for line in text.split("\n")
           if LOOSE.match(line) and not LINE.match(line)]
    listed = lines(text)
    once = list(dict.fromkeys(listed))

    missing = [p for p in have if p not in once]
    unknown = [p for p in once if not ((ROOT / p).is_dir() if p.endswith("/")
                                       else (ROOT / p).exists())]
    twice = [p for p in once if listed.count(p) > 1]
    indirect = [p for p in once if p.startswith("/") or posixpath.normpath(p)
                + ("/" if p.endswith("/") else "") != p]

    for path in missing:
        print("  NO LINE   %s has no line in docs/agentic-setup.md" % path)
    for path in unknown:
        print("  NO FILE   docs/agentic-setup.md has a line for %s, which "
              "is not here" % path)
    for path in twice:
        print("  TWICE     %s has more than one line" % path)
    for path in indirect:
        print("  INDIRECT  %s is not the path as written from the root"
              % path)

    for line in odd:
        print("  NOT A LINE  %s — a line is `- ` at the margin, then the "
              "path" % line)

    bad = len(missing) + len(unknown) + len(twice) + len(indirect) + len(odd)
    print("%s: %d piece(s), %d line(s)"
          % ("FAILED" if bad else "complete", len(have), len(once)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
