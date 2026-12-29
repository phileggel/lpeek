#!/usr/bin/env python3
"""Check every cited address lands on an instruction start.

    citeaddr [path ...]    # defaults to citeaddr_paths
    citeaddr --verbose     # ...and how far it reaches
    citeaddr --disasm      # ...naming what each citation
                                              #    that resolves lands on
    citeaddr --disasm --changed
                                              # ...only the lines this tree
                                              #    adds over HEAD

The commonest citation defect is an address that is real, nearby and
about something else — the argument six bytes before the one meant, or a
spot inside a `move.l` immediate. `citecheck` cannot see it: an address
near a line is what it checks for. The asm byte-compare cannot either,
because comments assemble to nothing.

**What it can decide, and what it cannot.** A byte-exact asm tree carries
address-marked lines, and between two marks whose interior is pure
instructions the byte range is known: disassembling it from the image
gives every instruction start inside, so a citation into that range is
either in the set or it is wrong — a decision, not a heuristic. Outside
the decoded ranges nothing here can say, and those citations are passed
over rather than judged.

**A region's last byte is a legitimate citation** — an extent names one —
so an address whose successor is an instruction start passes. A citation
that deliberately names a spot *inside* an instruction says so with
`citeaddr:mid` on the same line; a number that is not an address at all
(a sentinel, a displacement) carries `citeaddr:value`.

The campaign's `project.json` supplies what varies per game:

    citeaddr_anchors   [[asm-path, regex], ...] — the regex matches an
                       address-marked line and names the address in a
                       (?P<addr>...) group, hex digits with no `$`. A
                       (?P<bytes>...) group, where the line itself emits
                       bytes (a seeded `dc.b` row), holds the payload the
                       mark's own extent is counted from — spelled one
                       `$XX` per byte, which is what makes it countable.
    citeaddr_paths     every file that carries an address claim. A themed
                       notes file left off this list is a claim nothing
                       checks. Under a folder, a file git ignores is not
                       read, and the run says how many were left out. A
                       file named outright always is, and so is a folder
                       an ignore pattern names itself.
    citeaddr_data      statement prefixes that emit non-instruction bytes,
                       added to the assembler's own `dc.` / `ds.` / `even`
                       — a campaign's data macro reads as an instruction
                       otherwise, and its bytes would be decoded as code.

The mark that ends a data row, a line that opens on one of those
prefixes as they are spelled, is judged against the spans of its own
listing alone: it says where the row's bytes are, and is no citation of
another module that loads there too.

A span runs from one anchor to the next. A data statement carrying its
own address mark truncates the span there — the instructions before it
are still decodable — and one carrying no mark drops the span, because
nothing says where the instructions stop.

**A marked data row is not an anchor.** A tree whose labels anchor and
whose `dc.b` rows carry trailing marks needs one anchors entry, for the
labels: the rows truncate through the data rule above, and their marks
carry the extent. The `(?P<bytes>)` form exists for the other
convention, where seeded rows are the *only* address marks in the file
and the instructions live between them. Entries that attest overlapping
ranges are welcome — coverage is the union, and a byte decoded under two
entries is one byte.

Exit 1 on any address that falls inside a decoded span and is not an
instruction start.
"""

import bisect
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gitscope  # noqa: E402
import state  # noqa: E402
from m68dis import instruction_from, starts_between  # noqa: E402
from xrefs import APART, load_images, shared  # noqa: E402

CITE = re.compile(r"\$([0-9A-Fa-f]{4,8})\b")
# The assembler's own data directives. A campaign adds its macros through
# `citeaddr_data`; these need no declaring because every 68k assembler
# spells them the same way.
DATA_BUILTIN = ("dc.", "ds.", "even")
# A trailing address mark on a data statement, so a truncated span still
# knows where its instructions stop. Either case, as the anchor regexes
# and the payload are: a mark this pattern missed would not merely go
# unread — it would drop the span it should truncate, and the lost
# coverage reads as a smaller clean tree.
#
# A lone `$hex` ending a data line's comment is byte-for-byte this
# grammar, so prose wearing that shape is read as a mark: below the open
# anchor it refuses loudly, and inside the window it truncates where the
# prose says. No pattern can separate the two intents; a comment naming a
# value on a data line keeps words after it.
TAIL_MARK = re.compile(r";\s*\$([0-9A-Fa-f]+)\s*$")
# The payload convention: one `$XX` per emitted byte. The extent is
# counted from it, so a payload in any other spelling — decimal bytes, a
# `dc.w` list — would count wrong and open the span over the row's own
# data. A matched payload that does not fit is a refusal, not a zero.
PAYLOAD = re.compile(r"\$[0-9A-Fa-f]{2}(?:,\$[0-9A-Fa-f]{2})*$")
ESCAPES = ("citeaddr:mid", "citeaddr:value")
# How far either side of a flagged line an escape is still worth naming.
# A wrap puts the marker on the line immediately after the token, so one
# is the whole distance. Two already reaches past a neighbouring citation
# to *its* marker, and names an escape that could not have come off this
# line.
NEAR = 1
# Comment openers per suffix: an operand's `$` claims nothing, so in asm
# only the comment is read.
COMMENT_ONLY = {".s": ";", ".i": ";"}


def anchor_sources():
    """[(asm path, compiled regex)], from the campaign's config."""
    out = []
    for entry in state.config("citeaddr_anchors"):
        if (not isinstance(entry, list) or len(entry) != 2
                or not all(isinstance(x, str) and x for x in entry)):
            raise SystemExit(
                f"citeaddr_anchors entry {entry!r} is not [asm-path, regex]."
                "\n  See lpeek's README, `The campaign's project.json`.")
        path, pattern = entry
        try:
            rx = re.compile(pattern)
        except re.error as why:
            raise SystemExit(
                f"citeaddr_anchors regex for {path} does not compile:\n"
                f"  {why}")
        if "addr" not in rx.groupindex:
            raise SystemExit(
                f"citeaddr_anchors regex for {path} has no (?P<addr>...) "
                "group,\n  so no line can yield an address.")
        out.append((state.root() / path, rx))
    return out


def data_prefixes():
    extra = state.optional("citeaddr_data")
    if not all(isinstance(t, str) and t.strip() for t in extra):
        raise SystemExit(
            "citeaddr_data must be a list of non-empty statement prefixes, "
            f"got {extra!r}.")
    return DATA_BUILTIN + tuple(t for t in extra if t not in DATA_BUILTIN)


def spans(path, rx, data):
    """`(ranges, matched)` for one asm file: every pure-instruction byte
    range, and how many lines the anchor regex matched at all.

    An anchor opens a range at its address — after its own payload where
    the anchor line emits bytes, one `$XX` per byte — and the next anchor
    closes it. A data statement between the two truncates at its own
    trailing mark, or drops the range where it carries none.

    Anchors must not run backwards. An address below the one before it is
    a contradiction between the file's order and its marks, and absorbing
    it silently reports a smaller tree as a clean one — the same shape as
    a wrong root.
    """
    out, open_at, matched, last = [], None, 0, -1

    def close(hi):
        if open_at is not None and hi > open_at:
            out.append((open_at, hi))

    for n, line in enumerate(path.read_text(errors="replace").splitlines(),
                             1):
        m = rx.match(line)
        if m:
            matched += 1
            addr = int(m.group("addr"), 16)
            if addr < last:
                raise SystemExit(
                    f"{path}:{n}: anchor ${addr:X} is below the "
                    f"${last:X} before it.\n  The file's order and its "
                    "marks disagree, and nothing decoded under that\n  "
                    "disagreement can be trusted.")
            close(addr)
            payload = (m.group("bytes")
                       if "bytes" in rx.groupindex else None)
            if payload is not None and not PAYLOAD.fullmatch(payload):
                raise SystemExit(
                    f"{path}:{n}: payload {payload!r} is not one $XX per "
                    "byte, so its extent\n  cannot be counted — and a "
                    "wrong count opens the span over the row's own "
                    "data.")
            open_at = addr + payload.count("$") if payload else addr
            last = open_at
            continue
        body = line.lstrip()
        if open_at is not None and any(body.startswith(p) for p in data):
            tail = TAIL_MARK.search(line)
            if tail:
                mark = int(tail.group(1), 16)
                if mark < open_at:
                    raise SystemExit(
                        f"{path}:{n}: data mark ${mark:X} is below the "
                        f"open anchor at ${open_at:X}.\n  The file's "
                        "order and its marks disagree.")
                close(mark)
                last = mark
            open_at = None
    return out, matched


def union(spans_):
    """The spans as a sorted, non-overlapping set of byte ranges.

    Two anchor entries may attest overlapping ranges — the same file
    anchored two ways does — and each pair still speaks only for bytes
    the asm marks. What the tool covers is the set, not the sum: a byte
    decoded under two entries is one byte, and summing raw spans reports
    coverage that does not exist.
    """
    out = []
    for lo, hi in sorted(spans_):
        if out and lo <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def inside(a, spans_, los):
    """Membership in a sorted, non-overlapping span list, by one bisect.

    `los` is the spans' start addresses, precomputed once. The campaign's
    tree asks this for every cited token, so the lookup sits on the
    tool's hot path — and `union()`'s ordering is what makes one bisect
    a complete answer.
    """
    i = bisect.bisect_right(los, a) - 1
    return i >= 0 and a < spans_[i][1]


def starts(spans_, images):
    """Every instruction address inside the decoded spans, with the spans
    split into backed and unbacked.

    Decoded span by span, never over a merged run: an anchor is a known
    instruction start the decode must begin at, and a linear pass across
    an anchor boundary would instead arrive there on whatever framing the
    bytes before it left off.

    A span no image covers decodes nothing and is reported by the caller:
    passing its citations unjudged is correct, doing so silently is not.
    """
    known, backed, unbacked = {}, [], []
    for lo, hi in spans_:
        cover = next(((path, load, data) for path, load, data in images
                      if load <= lo and hi <= load + len(data)), None)
        if cover is None:
            unbacked.append((lo, hi))
            continue
        _, load, data = cover
        backed.append((lo, hi))
        # The bytes, not the path: a caption reads them once per run
        # rather than re-opening the image for every address.
        for start in starts_between(data, load, lo, hi):
            known.setdefault(start, (load, data))
    return known, backed, unbacked


def git_name(path, top):
    """`path` as git names it, or None when it lies outside the repository.

    Relative to the git top level, which is not the campaign root where
    the campaign is a subdirectory of a larger repository. A caller
    matching `git diff`'s names against its own would match nothing there
    and caption an empty set — which reads exactly like a commit that
    touched no citation.

    None rather than a refusal: a campaign may list a file outside its own
    tree, and a citation there is part of no commit.
    """
    try:
        return str(path.resolve().relative_to(top))
    except ValueError:
        return None


def escape_near(lines, n):
    """Whether an escape sits close to line `n` without being on it.

    An escape exempts the line it is written on, because a citation is a
    line's claim and a paragraph holds several. Prose wrapped after the
    fact separates the two: the token lands on one line and the marker on
    the next, and the flag then reads exactly as it does for a citation
    nobody meant to exempt.

    `n` is 1-based, and the line itself is excluded — `claims` has already
    skipped a line carrying one, so an escape found here is on a
    neighbour.

    **A neighbour citing an address of its own is not this.** Its escape
    exempts its own token, and a paragraph where one citation is
    deliberately exempt and the next is wrong is the ordinary case, not a
    wrap. Only an escape with no citation beside it is loose enough to
    have come off the flagged line.
    """
    lo = max(0, n - 1 - NEAR)
    near = lines[lo:n - 1] + lines[n:n + NEAR]
    return any(esc in text and not CITE.search(text)
               for text in near for esc in ESCAPES)


def encloses(a, ordered, known):
    """`(start, what is there)` for the instruction `a` falls inside.

    `a` sits in a decoded, backed span whose every start is in `known`,
    so the greatest start at or below `a` is one bisect away with nothing
    to decode to find it.

    Where two anchor entries attest overlapping ranges with *disagreeing*
    framings, the greatest start at or below `a` can be the other entry's.
    Both framings are the campaign's claim about the same bytes, and
    nothing here can rank them.

    What it reads separates the two ways a flagged citation goes wrong. A
    plausible enclosing instruction says the address is a real one named a
    few bytes off. An enclosing instruction with no bearing on the line
    says the number is not an address at all, and wants the escape rather
    than a correction.

    None where the bytes decode to nothing, which is the one case with
    nothing to say that is not a guess.
    """
    i = bisect.bisect_right(ordered, a) - 1
    if i < 0:
        return None
    start = ordered[i]
    load, data = known[start]
    said = instruction_from(data, load, start)
    return (start, said) if said else None


def claims(path, text, data, own):
    """(line number, line, address) per citation the file makes.

    The mark that ends a data row says where the row's own bytes are, so
    it is a claim about `own`, the spans of this listing, and about no
    other module that loads there too.
    """
    opener = COMMENT_ONLY.get(path.suffix.lower())
    los = [lo for lo, _ in own]
    for n, line in enumerate(text.splitlines(), 1):
        if any(esc in line for esc in ESCAPES):
            continue
        claim = line.partition(opener)[2] if opener else line
        if opener and line.lstrip().startswith(data):
            mark = TAIL_MARK.search(line)
            if mark and not inside(int(mark.group(1), 16), own, los):
                claim = line[:mark.start()].partition(opener)[2]
        for tok in CITE.findall(claim):
            yield n, line, int(tok, 16)


def main():
    # Read off before the positionals, which are paths.
    args = sys.argv[1:]
    verbose = "--verbose" in args
    disasm = "--disasm" in args
    changed = "--changed" in args
    args = [a for a in args
            if a not in ("--verbose", "--disasm", "--changed")]
    targets = args or state.config("citeaddr_paths")

    # The git read happens only when asked for. A campaign checking a tree
    # it has not committed still gets the verdict, and the tool acquires no
    # repository of its own to be wrong about.
    top, added = None, None
    if changed:
        top = gitscope.toplevel()
        added = gitscope.added_lines(None)
    paths = []
    for t in targets:
        p = state.root() / t
        # A target that is not there reads no claims, and a run over
        # nothing prints the same clean verdict as a run over a tree with
        # nothing wrong. A mistyped `citeaddr_paths` entry, or a mistyped
        # flag arriving here as a path, is the way that happens.
        if not p.exists():
            raise SystemExit(
                f"{p} is not there, so no claim in it was read.\n"
                "  Refusing rather than reporting a clean tree over a path "
                "that does not exist.\n"
                "  A mistyped flag lands here too: only --verbose, "
                "--disasm and --changed are read off.")
        paths.append(p)
    # What git ignores under a listed folder is a capture, a log, an
    # emulator's command file: an address in it is no claim, and it is on
    # one machine only. A file named outright is read whatever git says.
    files, passed, unasked = [], set(), {}
    for p in paths:
        if not p.is_dir():
            files.append(p)
            continue
        unread, why = gitscope.ignored(p)
        if why:
            unasked.setdefault(why, []).append(p)
        base = os.path.realpath(str(p))
        for q in sorted(q for q in p.rglob("*") if q.is_file()):
            if os.path.join(base, str(q.relative_to(p))) in unread:
                passed.add(q)
            else:
                files.append(q)
    # A file one entry passed over and another read was read, and one
    # file is one whatever name each entry reached it by.
    left_out = len({os.path.realpath(str(q)) for q in passed}
                   - {os.path.realpath(str(f)) for f in files})

    data = data_prefixes()
    ranges, listed = [], {}
    for path, rx in anchor_sources():
        if not path.is_file():
            raise SystemExit(f"citeaddr_anchors names {path}, which is not "
                             "a file.")
        found, matched = spans(path, rx, data)
        if not matched:
            raise SystemExit(
                f"no anchor in {path} matched its regex — a stale pattern "
                "reads as a\n  tree with nothing to check, which is the "
                "wrong kind of clean.")
        if not found:
            raise SystemExit(
                f"{matched} anchor(s) in {path} matched but none closed a "
                "span — one mark\n  bounds nothing, so there is nothing "
                "here to check either.")
        ranges.extend(found)
        listed.setdefault(os.path.realpath(str(path)), []).extend(found)

    images = load_images(None)
    both = shared((load, blob, path.name) for path, load, blob in images)
    if both:
        raise SystemExit(
            "%s and %s share addresses from $%08X.\n"
            "  Refusing to judge: an address there is in two programs, and "
            "nothing here\n  can say which one a citation means.\n%s"
            % (*both, APART))
    known, backed, unbacked = starts(ranges, images)
    covered = sum(hi - lo for lo, hi in union(backed))
    decoded, undecoded = union(ranges), union(unbacked)
    dec_los = [lo for lo, _ in decoded]
    und_los = [lo for lo, _ in undecoded]
    # A raw span's end is a mark the asm states, so the extent rule keeps
    # every one of them — the union erases an end where two spans touch,
    # and that end is still the address an extent legitimately cites.
    ends = {hi for _, hi in ranges}
    # Sorted once: `encloses` bisects it per flagged citation, and the set
    # does not change while the files are read.
    ordered = sorted(known)
    bad = 0
    for f in files:
        try:
            text = f.read_text()
        except (UnicodeDecodeError, OSError):
            continue  # a binary or unreadable asset claims nothing
        lines = text.splitlines()
        own = union(listed.get(os.path.realpath(str(f)), []))
        for n, line, a in claims(f, text, data, own):
            if not inside(a, decoded, dec_los):
                continue  # undecoded here, or not an address at all
            if inside(a, undecoded, und_los):
                continue  # decodable in principle, but no image to read
            if a in known or a + 1 in known or a + 1 in ends:
                # It resolves, so nothing here can say whether the line
                # means *this* instruction or the one beside it. Naming
                # what is there puts that in front of whoever wrote it.
                if not disasm or a not in known:
                    continue
                if added is not None:
                    name = git_name(f, top)
                    if name is None or n not in added.get(name, ()):
                        continue
                load, blob = known[a]
                said = instruction_from(blob, load, a)
                if said:
                    print(f"  {f.relative_to(state.root())}:{n}: "
                          f"${a:08X}  {said}")
                continue
            print(f"  {f.relative_to(state.root())}:{n}: ${a:08X} is not an "
                  f"instruction start")
            found = encloses(a, ordered, known)
            if found:
                print(f"      inside ${found[0]:08X}  {found[1]}")
            if escape_near(lines, n):
                print("      an escape sits on an adjacent line and not "
                      "on this one — it is read on the")
                print("      line holding the token, so a wrapped "
                      "paragraph splits the two")
            bad += 1
    for lo, hi in undecoded:
        print(f"  ${lo:08X}..${hi:08X}: no image covers this span, so its "
              f"citations were not judged")
    for why, where in unasked.items():
        # As the campaign would write it, wherever it is, and in whatever
        # bytes the disk holds it under.
        named = ", ".join(os.path.relpath(str(p), str(state.root()))
                          for p in where)
        print("  git could not say what it ignores under %s (%s),\n  so "
              "every file there was read"
              % (os.fsencode(named).decode("utf-8", "replace"), why))
    if left_out:
        print(f"  {left_out} file(s) that git ignores under a listed "
              f"folder were not read")
    # The verdict, and nothing that reads as progress.
    #
    # How much this tool can speak for is its own reach, and a campaign's
    # coverage measure counts something else — a classified data table is
    # read, and has no instruction grid for a citation to be checked
    # against. Printed side by side in the same vocabulary the two invite
    # a comparison that has no answer, and the gap between them widens
    # with every table a campaign classifies correctly.
    print(f"citeaddr: {bad} citation(s) inside a checkable span landing "
          f"elsewhere")
    if verbose:
        print(f"  reach: {len(known)} instruction starts over {covered} "
              f"bytes under an instruction grid")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
