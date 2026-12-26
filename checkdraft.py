#!/usr/bin/env python3
"""What a text meant for lpeek's public issues says of the campaign's game.

    checkdraft FILE

It refuses a draft that holds a title of the user's list, a path into a home
folder, a path that the campaign's configuration gives, or an address: one that
the configuration gives, in any spelling, and any other that is written as one
and is not the machine's own.

The titles are those `gates/checkgeneric.py` reads: `LPEEK_GAMES`, or the file
`lpeek/games` of the user's configuration. The list has to hold this campaign's
title, which nothing here can know.

**A draft that passes is not one that says nothing.** A count, a layout, a byte,
four digits alone, a file's name with no extension, or a description that only
one game fits has no shape to search for: the skill that files the issue has them
read by eye.
"""

import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parent / "gates"))
import state  # noqa: E402
from checkgeneric import GAMES, LISTED  # noqa: E402
from citecheck import MACHINE  # noqa: E402
from xrefs import parse_addr  # noqa: E402

# What is written as an address: `$918`, `0x41A20` or `41A20h`; a label that ends
# in one, `L41A20` or `loc_41A20`, but not the name of a processor; and digits
# alone where they are eight with the first two at 0, as `m68dis` and `xrefs`
# print one, or five or six that mix figures and letters. Any other digits alone
# are one where the configuration gives it.
ADDRESS = re.compile(
    r"(?:\$|0x)(?P<marked>[0-9a-f]{3,8})(?![0-9a-z])"
    r"|\b(?P<suffixed>[0-9][0-9a-f]{2,7})h\b"
    r"|(?:\b[a-z]|(?-i:(?<=[a-z])(?=[A-F0-9]{4,6}\b))|_)(?!680[0-6]0\b)"
    r"(?P<label>(?=[a-f]*[0-9])[0-9a-f]{4,6})\b"
    r"|\b(?P<listed>00[0-9a-f]{6}|(?=[a-f]*[0-9])(?=[0-9]*[a-f])[0-9a-f]{5,6})"
    r"\b"
    r"|\b(?P<digits>[0-9a-f]{4,8})\b", re.I)
HOME = re.compile(r"/(?:home|users)/\w|~/(?!\.(?:config|local)/)")
# The folders of `re/` that every campaign has.
COMMON = ("re/", "re/tools/", "re/verify/", "re/issues/")


def plain(text):
    """`text` as it is compared: no case, no accent, no invisible character."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if unicodedata.category(c) not in ("Mn", "Cf"))


def title(name):
    """A title, whatever stands between its words: a wrap, a quote, a star."""
    return r"[\W_]*".join(map(re.escape, re.findall(r"[^\W_]+", plain(name))))


def path(name):
    """A path, with either slash, and wrapped after one or not."""
    parts = [re.escape(p) for p in plain(name).split("/") if p not in ("", ".")]
    return (r"(?<![^\W_])" + r"[\s>]*[\\/][\s>\\/]*".join(parts)
            + r"(?![^\W_])")


def strings(value):
    """Every string of a configuration, its `_` keys being comments."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if not key.startswith("_"):
                yield from strings(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from strings(inner)
    elif isinstance(value, str):
        yield value


def configured():
    """`(paths, spans)` that the campaign's configuration gives, a span being
    the first and the last address of a range, or one address twice."""
    paths, spans = set(), set()
    for where in (state.path("project.json"), state.path("images.json")):
        try:
            doc = json.loads(where.read_text(encoding="utf-8"))
        except (OSError, ValueError) as why:
            raise SystemExit(f"cannot read {where}: {why}\n  Refusing to pass "
                             "a draft against a configuration that was not "
                             "read.")
        for text in strings(doc):
            image, _, load = text.rpartition("@")
            if image:
                spans.add((parse_addr(load),) * 2)
                paths.add(image)
                if "." in Path(image).name:
                    paths.add(Path(image).name)
                text = str(Path(image).parent) + "/"
            ends = [int(a, 16) for a in re.findall(r"\$([0-9A-Fa-f]+)", text)]
            if ends:
                spans.add((ends[0], ends[-1]))
            # A regex is no path, and a glob is one up to the folder that its
            # first wildcard is in.
            elif "\\" not in text and "^" not in text:
                fixed = re.split(r"[*?\[]", text)[0]
                if fixed != text:
                    fixed = fixed[:fixed.rfind("/") + 1]
                fixed = re.sub(r"^(\./)+", "", fixed)
                # A name alone, `asm/` or `README.md`, is anybody's.
                if "/" in fixed.strip("/") and fixed not in COMMON:
                    paths.add(fixed)
    # An image loaded at 0 does not make every 0 an address.
    return paths, spans - {(0, 0)}


def is_address(m, spans):
    kind = m.lastgroup
    value = int(m.group(kind), 16)
    if any(value in span for span in spans):
        return True
    if kind == "digits":
        return len(m.group(kind)) > 4 and any(
            first <= value <= last for first, last in spans)
    return not any(first <= value <= last for first, last, _ in MACHINE)


def found(text):
    """`[(line, kind, what)]` for all that the draft may not hold."""
    paths, spans = configured()
    compared = plain(text)
    hits = [(compared, m, kind) for kind, patterns in (
                ("TITLE", map(title, GAMES)), ("PATH", map(path, paths)),
                ("HOME", [HOME.pattern]))
            for pattern in patterns for m in re.finditer(pattern, compared)]
    hits += [(text, m, "ADDRESS") for m in ADDRESS.finditer(text)
             if is_address(m, spans)]
    return sorted((where.count("\n", 0, m.start()) + 1, kind,
                   " ".join(m.group(0).split())) for where, m, kind in hits)


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    if state.INSIDE is None:
        raise SystemExit(state.nowhere())
    if not GAMES:
        raise SystemExit(
            f"no title to look for: LPEEK_GAMES holds none, and neither does\n"
            f"  {LISTED}, one on a line.\n  Refusing to pass a draft that "
            "nobody compared with a title.")
    draft = Path(argv[1])
    try:
        text = draft.read_text(encoding="utf-8")
    except (OSError, ValueError) as why:
        raise SystemExit(f"cannot read {draft}: {why}")
    if not text.strip():
        raise SystemExit(f"{draft} is empty.")
    hits = found(text)
    for line, kind, what in hits:
        print(f"  {kind:9s} line {line}  {what!r}")
    if hits:
        print(f"\n{len(hits)} hit(s): this draft is not for a public issue. A "
              "number that is no address\nis refused where the configuration "
              "gives the same one: write it otherwise.")
        return 1
    print(f"no title of the {len(GAMES)} listed, no path and no address. A "
          "count, a layout, a byte\nor a description that names the game "
          "otherwise is for a reader to find.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
