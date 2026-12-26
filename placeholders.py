#!/usr/bin/env python3
"""How much of a module is still a placeholder, as a byte count rather than
a feeling.

A byte still in a seeded `dc.b` line is a byte nobody has decoded. Decoded
bytes are the module's size minus those, which is exact and needs no
counting of lines — one line of source is not one byte, and a percentage
over mixed units would be a number nobody measured.

Scattered notes flatter the figure. This does not, provided the placeholder
rule stays honest, so it is stated once and checked: a `dc.b` whose only
trailing comment is an address marker is a seeded placeholder. Anything
else — a label, a real comment, a table somebody classified — is not.

    python3 toolkit/placeholders.py <module>.s [original]

Every way the rule can miss a seeded line reports those bytes as decoded,
so a module reads as further along than anybody has read it. What is
recognised is one convention: `dc.b`, a `;` comment, an address inside it.

A line keeping that comment and losing the shape is declined and **named**
— a label ahead of the directive, capitals, lowercase hex, the address
ahead of the bytes. A line losing the comment convention instead is missed
in **silence**: `dc.w` of packed words, a Devpac `*` comment, a marker
written `0x`. A campaign seeding any of those three ways reads a figure
that is high with nothing to say so.

**A `dc.b` carrying no comment at all is not named either**, and cannot
be: classification is as readily a label and the prose above the line as a
note on it, so a rule counting bare lines calls a finished table unread.

This measures **transcription**, not comprehension, and it is a third
sense of the word coverage in this repository — `citeaddr` reports reach,
and a campaign's own tools report region coverage. Naming it for what it
inventories is what keeps the three apart.
"""

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import state  # noqa: E402,F401 — refuses a version the campaign does not pin

MARKER = re.compile(
    r"^\tdc\.b\t((?:\$[0-9A-F]{2})(?:,\$[0-9A-F]{2})*)\s+; \+?\$[0-9A-F]+$")
# Deliberately wider than the rule above, so a line it declines is reported
# rather than counted as decoded: a label ahead of the directive, the
# address ahead of the bytes, capitals, alignment whitespace, lowercase hex
# — each is a way of seeding that the rule cannot see and the figure can.
DCB_DIRECTIVE = re.compile(r"\bdc\.b\b", re.I)


def unread(code, note):
    """Whether a `dc.b` line holds bytes no reader has accounted for.

    Read on the code half of the line, never the whole of it: a seeded
    module carries a header saying what a `dc.b` means, and a rule reading
    whole lines calls that header a data line.

    A reader who classified a table wrote why, and an address marker is not
    why — so a declined line still carrying one holds bytes the figure has
    quietly moved to the decoded side.
    """
    return DCB_DIRECTIVE.search(code) and "$" in note


def measure(path):
    """(placeholder bytes, lines holding bytes the rule did not count)."""
    placeholder, suspect = 0, []
    for n, line in enumerate(pathlib.Path(path).read_text().splitlines(), 1):
        m = MARKER.match(line)
        if m:
            placeholder += m.group(1).count("$")
        elif unread(*line.partition(";")[::2]):
            suspect.append(n)
    return placeholder, suspect


def report(src, original=None):
    """The one line a build prints beside a module that compared equal.

    Its shape is read by a campaign's own progress measure, so it is part
    of what this tool reports rather than a detail of how it prints.
    """
    placeholder, suspect = measure(src)

    if original is None:
        out = f"{placeholder} bytes placeholder"
    else:
        total = len(pathlib.Path(original).read_bytes())
        decoded = total - placeholder
        pct = 100.0 * decoded / total if total else 0.0
        out = (f"{placeholder} of {total} bytes placeholder, "
               f"{decoded} decoded ({pct:.1f}%)")
        if decoded < 0:
            out += "  <- MORE PLACEHOLDER THAN BYTES, the rule is wrong"

    if suspect:
        where = ", ".join(str(n) for n in suspect[:5])
        out += (f"  <- {len(suspect)} dc.b line(s) holding bytes the "
                f"placeholder rule did not count: {where}")
    return out


def main():
    if not 2 <= len(sys.argv) <= 3:
        print(__doc__)
        return 2
    print(report(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
