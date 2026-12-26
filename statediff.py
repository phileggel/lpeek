#!/usr/bin/env python3
"""Compares two snapshots of the same memory region — game-agnostic.

Pixel diffing only checks what a screen draws. Comparing the bytes a program
holds reaches every rule, including those no screen displays: load the same
save into both sides, run the same action, and any divergence names a rule
that is wrong.

Regions are compared as records so a mismatch is reported as
"record 3, offset $1A" rather than a flat file offset, which is what makes the
output actionable.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402,F401 — refuses a version the campaign does not pin


def records(a, b, stride, names=None, skip=()):
    """Differences between two byte strings read as fixed-size records.

    `skip` holds (offset, length) spans to ignore within every record — for
    fields known to be runtime state rather than simulation.
    """
    ignored = set()
    for off, length in skip:
        ignored.update(range(off, off + length))
    out = []
    count = min(len(a), len(b)) // stride
    for i in range(count):
        base = i * stride
        for o in range(stride):
            if o in ignored:
                continue
            if a[base + o] != b[base + o]:
                label = names[i] if names and i < len(names) else str(i)
                out.append((label, o, a[base + o], b[base + o]))
    return out


def report(title, diffs, limit=24):
    if not diffs:
        print(f"{title}: identical")
        return 0
    print(f"{title}: {len(diffs)} differing bytes")
    for entry in diffs[:limit]:
        # Both readers report here. `records` yields
        # (label, offset-within-record, a, b); `flat` yields
        # (absolute offset, a, b), because a region with no record
        # structure has no record to name — so it prints the address it
        # does have rather than an offset into nothing.
        if len(entry) == 4:
            label, off, x, y = entry
            where = f"record {label:>6}  +${off:02X}"
        else:
            off, x, y = entry
            where = f"offset ${off:06X}"
        print(f"  {where}  original ${x:02X}  port ${y:02X}")
    if len(diffs) > limit:
        print(f"  ... {len(diffs) - limit} more")
    return len(diffs)


def flat(a, b, base=0, skip=()):
    """Differences in a region with no record structure, as absolute offsets."""
    ignored = set()
    for off, length in skip:
        ignored.update(range(off, off + length))
    return [
        (base + i, a[i], b[i])
        for i in range(min(len(a), len(b)))
        if i not in ignored and a[i] != b[i]
    ]
