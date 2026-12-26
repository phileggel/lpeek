#!/usr/bin/env python3
"""Lists every behaviour the port makes up rather than recovering from the
original.

Each entry must carry an untraced marker in a comment naming what was
invented and why — INVENTED:, or any token the campaign adds through
`untraced_markers`. Anything traced to an address carries neither.

    invented            # every untraced behaviour
    invented --count    # the total alone

The paths come from `rule_paths`, never from this file. A tool that
carries its own list of directories names one campaign's layout, and it
reads as generic while doing so because it names no title — the shape
`checkgeneric.py` flags as LAYOUT.

Where rules live is `rule_paths` in re/project.json, the same key
citecheck.py reads, so a campaign states it once. The two still answer
slightly differently and it is worth knowing how: citecheck matches the
entry as a string prefix, this walks it as a path, so `src/game` covers
`src/gameplay.rs` there and not here.

It reports a narrower set than the `invented.sh` it replaces, which grepped
whole source trees rather than the rule paths — a campaign carrying a total
in its notes should expect that number to fall once, and check it.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402
# rule_paths arrives through citecheck, which asks state.py for it, so this
# file reaches the campaign's config by the same route rather than opening
# project.json itself. The markers come from there too, off the same key, so
# both tools report the same untraced set by construction.
from citecheck import (  # noqa: E402
    check_rule_paths, marked, markers, no_port_yet, rule_paths)

# A leading comment opener, so a whole-line comment reads as its own text.
# A trailing one is left alone: the code it sits on is the point.
OPENER = re.compile(r"^\s*(?:/{2,3}|#|;+|--|\*)!?\s*")


def sources():
    """Every file under rule_paths, whether the entry is a directory or a file."""
    for entry in rule_paths():
        target = state.root() / entry
        if target.is_dir():
            yield from sorted(p for p in target.rglob("*") if p.is_file())
        elif target.is_file():
            yield target


def hits():
    for path in sources():
        try:
            text = path.read_text()
        except (OSError, UnicodeDecodeError):
            # Usually an asset, which states nothing; said, because a rule
            # file in another encoding would be a marker nobody counts.
            print(f"; not read: {path}", file=sys.stderr)
            continue
        for n, line in enumerate(text.split("\n"), 1):
            if marked(line):
                yield path.relative_to(state.root()), n, OPENER.sub("", line.strip())


def main():
    if no_port_yet():
        return 0
    check_rule_paths(state.root())
    found = list(hits())
    if "--count" not in sys.argv:
        for path, n, text in found:
            print(f"{path}:{n}  {text}")
        print()
    noun = "behaviour" if len(found) == 1 else "behaviours"
    print(f"{len(found)} untraced {noun} ({' + '.join(markers())})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
