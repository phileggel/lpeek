#!/usr/bin/env python3
"""Comment blocks over budget, with a ratchet so the count only falls.

    python3 toolkit/commentlint.py            # check against the baseline
    python3 toolkit/commentlint.py --list     # every block, worst first
    python3 toolkit/commentlint.py --record   # bank the current count

Every other discipline here has a mechanical check and comment length had
only a sentence, so it drifted. The budget is per contiguous run of
comment lines, so a comment on the line above a block joins it. The first
block in a file is exempt — a module header earns its length.

The ratchet is what makes it bind before the backlog is swept: the total
may fall and may not rise. Lower `baseline` when you sweep.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state

BASELINE = state.path("commentlint.json")
BUDGET = 4

# Each glob with the prefix that starts a comment line in it. Campaign
# state, so it lives in re/project.json, and required: a default would name
# a layout inside a consuming project, which the one rule forbids.
#
# Read on use, not at import — at import a refusal makes `import
# commentlint` fail in a bare clone.
_SOURCES = None


def sources():
    """`(glob, comment prefixes)` from the campaign's config, read once."""
    global _SOURCES
    if _SOURCES is None:
        _SOURCES = [(g, tuple(p))
                    for g, p in state.config("comment_sources")]
    return _SOURCES


def blocks(path, prefixes):
    """(length, first line) for each contiguous run of comment lines."""
    out, run, start = [], 0, 0
    for n, line in enumerate(path.read_text().split("\n"), 1):
        text = line.strip()
        if text.startswith(prefixes):
            if not run:
                start = n
            run += 1
            continue
        if run:
            out.append((run, start))
        run = 0
    if run:
        out.append((run, start))
    return out


def check_sources():
    """Refuse when no `comment_sources` glob matches under the root.

    A glob that matches nothing yields no blocks, and no blocks compares
    clean against any baseline — so a stale config, a typo'd glob, or a
    seed nobody edited reports `ok` over a tree it never opened. `--record`
    then banks that as the floor, and the budget never binds again.

    One matching glob is enough: a campaign may legitimately have a
    pattern that is empty today, and refusing there would make an ordinary
    clean run a failure.
    """
    if any(any(state.root().glob(pattern)) for pattern, _ in sources()):
        return
    listed = "".join(f"    {pattern}\n" for pattern, _ in sources())
    raise SystemExit(
        f"no comment_sources glob matches under {state.root()}:\n{listed}"
        "  Either the campaign's project.json comment_sources is stale, or\n"
        "  this is a seed nobody edited. Refusing to report `ok` over a\n"
        "  tree these globs cannot see."
    )


def survey():
    check_sources()
    found = []
    for pattern, prefixes in sources():
        for path in sorted(state.root().glob(pattern)):
            got = blocks(path, prefixes)
            # A module header is the first block and starts in the first
            # three lines — anything lower is a comment on real code.
            for i, (length, start) in enumerate(got):
                if i == 0 and start <= 3:
                    continue
                if length > BUDGET:
                    found.append((length, path.relative_to(state.root()), start))
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true", help="print every block")
    ap.add_argument("--record", action="store_true", help="bank the count")
    args = ap.parse_args()

    found = sorted(survey(), reverse=True)
    total = len(found)

    if args.list:
        for length, path, start in found:
            print(f"  {length:>3} lines  {path}:{start}")

    if args.record:
        state.require(BASELINE.name).write_text(
            json.dumps({"baseline": total}, indent=2) + "\n")
        print(f"commentlint: baseline recorded at {total}")
        return 0

    baseline = (json.loads(BASELINE.read_text())["baseline"]
                if BASELINE.exists() else total)
    if total > baseline:
        print(f"commentlint: {total} blocks over {BUDGET} lines, up from {baseline}")
        for length, path, start in found[:10]:
            print(f"  {length:>3} lines  {path}:{start}")
        print("  run with --list for all of them")
        return 1
    note = "" if total == baseline else f" (down from {baseline} — re-record)"
    print(f"  ok: {total} comment blocks over {BUDGET} lines{note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
