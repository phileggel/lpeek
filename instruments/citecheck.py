#!/usr/bin/env python3
"""Lists what a commit changed and which asm address each change cites.

The mechanical half of an asm review. Every ported rule is supposed to
trace to an address, and anything that cannot is supposed to carry the
an untraced marker — but a citation on the *routine* is not a
citation on the *line*, and a change can sit under a correct-looking
comment while diverging from it. This finds the lines a reviewer has to
check and, more usefully, the ones nothing vouches for at all.

    citecheck            the working tree vs HEAD
    citecheck HEAD       the last commit
    citecheck abc123     any commit
    citecheck --record HEAD
                                               bank what that commit's
                                               review confirmed

It reports, per added line of game logic:
  CITED    the addresses in or above the line — a HINT, not a filter. The
           comment heading the line's paragraph is now the only thing that
           can vouch for it, but a line can still cite an address and drop
           half of what it does. Every row here has to be read against the
           binary
  MARKED   carries an untraced marker — INVENTED:, or any token the
           campaign adds through `untraced_markers` — so it is
           deliberately untraced and says so
  UNCITED  neither — the case that needs a human or a model to decide

CITED addresses are split against the ledger in re/verified.json. An address
is *settled* only while the claim made about it is the one that was
checked, so the ledger keys on a hash of that claim — the cited line plus
the comment naming the address — and not on the address alone. Re-citing
a settled address for a new reason therefore comes back as CHANGED.
Nothing is banked automatically: --record is run once a review has
actually confirmed the commit.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gitscope
import state
import xrefs  # noqa: E402 — for `images.json`, so that key keeps one reader

LEDGER = state.path("verified.json")
MANIFEST = state.path("images.json")
# "not computed yet", distinct from a computed None or ().
_UNSET = object()


_PATHS = _UNSET


def rule_paths():
    """Where game rules live, from the campaign's config. Read once, on use.

    Presentation and host plumbing are exempt: CLAUDE.md only demands a
    citation for behaviour. A command surface is mostly plumbing but does
    carry rules — which installation a screen action targets, which record
    names an alert — so a campaign usually lists it.

    On use, not at import: `state.config` refuses when the key is missing,
    and at import that refusal would make `import citecheck` fail in a bare
    clone, taking `invented.py` with it.
    """
    global _PATHS
    if _PATHS is _UNSET:
        entries = state.config("rule_paths")
        # A bare string is silent: `tuple("src/game/")` is nine
        # one-character entries, none matches any path, and the root guard
        # below passes anyway because `root / "/"` is `/`, which exists.
        if not all(isinstance(entry, str) and entry for entry in entries):
            raise SystemExit(
                "rule_paths must be a list of path strings, got "
                f"{entries!r}.\n  See lpeek's README, `The campaign's "
                "project.json`."
            )
        _PATHS = tuple(entries)
    return _PATHS


# A line vouched for by something other than an address: made up, and
# saying so.
#
# Built in rather than declared, because `INVENTED:` is the method's and
# every campaign has it. A campaign with nothing to add declares nothing.
BUILTIN_MARKERS = ("INVENTED:",)
_MARKERS = _UNSET


def markers():
    """Every token meaning deliberately untraced. Read once, on use.

    `BUILTIN_MARKERS` plus whatever `untraced_markers` adds. One token
    cannot carry two things that behave oppositely: a stand-in for a rule
    nobody has read yet is debt and falls to zero as the rules land, while
    a port's own permanent host layer never falls. A campaign measuring the
    first needs its own token for the second, and the vocabulary for that
    is the campaign's — lpeek knows only that both are untraced.

    One list for `citecheck` and `invented`, from one key, so the two
    cannot report different untraced sets.

    On use, not at import, for the reason `rule_paths` gives.
    """
    global _MARKERS
    if _MARKERS is _UNSET:
        extra = state.optional("untraced_markers")
        # An empty or blank token is in every line, so one entry marks the
        # whole diff — and a report claiming nothing is untraced and one
        # claiming everything is both read as a clean run.
        if not all(isinstance(t, str) and t.strip() for t in extra):
            raise SystemExit(
                "untraced_markers must be a list of non-empty tokens, got "
                f"{extra!r}.\n  See lpeek's README, `The campaign's "
                "project.json`."
            )
        # A campaign that names the built-in too gets it once: the list is
        # printed, and `INVENTED: + INVENTED:` reads as a defect.
        _MARKERS = BUILTIN_MARKERS + tuple(
            t for t in extra if t not in BUILTIN_MARKERS)
    return _MARKERS


# What stands before a token that is a word of its own: the start of the
# text or a character no name holds, then any underscores. `_INVENTED:_`
# is the token under Markdown's emphasis, and `VIEW_PORT:` a longer name.
ALONE = r"(?:^|[^A-Za-z0-9_])_*"


def marked(text):
    """Whether `text` carries an untraced marker as a word of its own.

    A token inside a longer word is that word: `PORT:` is in `VIEWPORT:`,
    and a line that merely names such a constant is not untraced. Found
    there, it would class a rule line MARKED, which cites nothing and is
    read by nobody. A token that opens with a character no name holds
    carries its own boundary, and is found wherever it is written.

    One test for `citecheck` and `invented`, so the two cannot disagree
    on which lines are marked.
    """
    return any(
        re.search((ALONE if re.match("[A-Za-z0-9_]", m) else "")
                  + re.escape(m), text)
        for m in markers())


# A *token*, not an address: four to eight hex digits after a `$` is a
# shape, and plenty of things wear it. `address_space()` is what decides.
#
# Eight is the width `m68dis` and `xrefs` print, and a citation is most
# often pasted from one of them, so a narrower bound reads a campaign's own
# tools as unciteable.
#
# The right-edge guard is what makes any bound safe. Without it the pattern
# matches a *prefix* of a longer run, and a prefix is a ledger key: two
# addresses sharing their leading digits bank one entry, so reviewing
# either reports the other SETTLED — a citation vouching for a routine
# nobody read. Declining to match a run this tool cannot read as an address
# is the correct answer; truncating it to one that looks legal is not.
ADDRESS = re.compile(r"\$[0-9A-Fa-f]{4,8}(?![0-9A-Fa-f])")
# A number that is not an address carries this beside it, and `citeaddr`
# honours the same token — the ledger's worth is that everything in it was
# read, and a 16-bit sentinel was never read as an address.
#
# `citeaddr:mid` is deliberately not here. It marks a real address cited
# inside an instruction, which is still an address a review read.
VALUE_ESCAPE = "citeaddr:value"
# The Atari ST's fixed address space, as (first, last, what it is).
#
# RAM is deliberately absent, and that absence is the whole design. Which
# RAM addresses are real is a campaign's question — answered by its images
# and its declared ranges — and a blanket RAM range would readmit every
# non-address this check exists to catch: `$0C0E` is two packed bytes
# and sits squarely in RAM, indistinguishable from a code address by
# any rule that does not know where the code was loaded.
#
# Written as ints, not `$` strings, so `checkgeneric.py`'s ADDRESS check
# does not read a machine constant as a baked-in game address.
MACHINE = (
    (0x000000, 0x0003FF, "exception vectors"),
    (0x000400, 0x0007FF, "system variables"),
    (0xE00000, 0xEFFFFF, "TOS ROM, 1.06 and later"),
    (0xFA0000, 0xFBFFFF, "cartridge"),
    (0xFC0000, 0xFEFFFF, "TOS ROM, 1.00 to 1.04"),
    (0xFF8000, 0xFFFFFF, "hardware registers"),
    # The same registers, at the other address a citation of them carries.
    # Absolute-short addressing holds a 16-bit displacement and
    # sign-extends it, so a register above 8000 is reached by a word with
    # bit 15 set and prints with the top sixteen bits filled — the form
    # `m68dis` emits, and therefore the form a comment is pasted from. On a
    # 68000 the top eight address lines do not leave the chip, so the two
    # spellings are one location.
    #
    # Per block, rather than mirroring the span above, because a
    # sign-extended *constant* wears the same shape: -1, -4 and the
    # negative masks a listing is full of print with the top bits filled
    # too, and a blanket mirror banks every one of them as an address
    # someone read. The blocks put the common ones outside, and that is the
    # whole of what any range can do here — a constant numerically equal to
    # a register *is* that register's value, so nothing separates them and
    # this arm does not claim to. Blanket is affordable in the direct form,
    # where a 24-bit mask is a rarity. The blocks are the machine's, so no
    # campaign declares them.
    (0xFFFF8000, 0xFFFF93FF, "video, DMA, sound and blitter, sign-extended"),
    (0xFFFFFA00, 0xFFFFFC3F, "MFP, ACIA and RTC, sign-extended"),
)
_SPACE = _UNSET
# Lines that carry no rule, per language.
#
# Keyed on the file extension, because `rule_paths` is config and a
# campaign can name a file in any language. A Rust-shaped filter over a JS
# file reports every `const`, every draw call and every `await invoke(...)`
# as UNCITED, which buries the signal.
#
# Conservative in both directions:
#
#   A wrong UNCITED is loud and costs a reader a minute. A wrong TRIVIAL is
#   **silent** — the line leaves the report altogether, the same danger
#   class as a wrong CITED. So these arms take declarations, signatures,
#   imports and bare returns, and stop there. A line carrying an operator,
#   a comparison or a literal states something, whatever it looks like.
#
#   Closing punctuation is anchored to end-of-line. Unanchored, `^\s*\}`
#   also matches `} else if damage > 3 {`, dropping a condition — which is
#   a rule if anything is.
#
# An unknown extension gets `_ANY` alone, so an unrecognised language
# reports too much rather than too little.
_ANY = (
    r"^\s*[)}\]]+[;,]?\s*$",
    r"^\s*\{\s*$",
    r"^\s*$",
    # A comment states nothing *itself* — it vouches for the paragraph
    # under it, which `citation_window` handles. Spelled with COMMENT's own
    # source, so the two cannot disagree about what a comment is.
    r"^\s*(//|/\*|\*/|#(?!\[)|;|--(?=\s|$))",
    # A name and a comma states nothing, so a Tauri command joining
    # `invoke_handler!` cannot be padded with an address it has no
    # business citing.
    r"^\s*[A-Za-z_]\w*,\s*$",
)
_RUST = _ANY + (
    r"^\s*(//|/\*|\*/|#!?\[)",
    r"^\s*(pub\s+)?(use|mod)\s+",
    r"^\s*(pub\s+)?(struct|enum|impl|fn|const|static|let|type)\s+\w+[,;]?\s*$",
    # A signature, with no body on the line: `[^{}]*` is what keeps a
    # one-line `fn f() { x + 1 }` out.
    r"^\s*(pub(\([^)]*\))?\s+)?"
    r"(async\s+|const\s+|unsafe\s+|extern\s+\"[^\"]*\"\s+)*"
    r"fn\s+\w+[^{}]*\{?\s*$",
    # Propagation punctuation: `Ok(())` and `Ok(x)` make no claim about
    # the binary. Only a line that is *entirely* propagation is visible
    # here — a line that merely gains a trailing `?` arrives as a whole
    # added line, and pairing it with the line it replaced needs a reader
    # this one is not.
    r"^\s*(Ok\(\(\)\)|Ok\(\w+\))[,;]?\s*$",
    r"^\s*return(\s+\w+)?\s*;?\s*$",
    # `} else {` is structure; `} else if damage > 3 {` is a rule. The
    # absent `if` is the whole difference.
    r"^\s*\}?\s*else\s*\{?\s*$",
)
_JS = _ANY + (
    r"^\s*(//|/\*|\*/|\*\s)",
    # `import` states nothing. `export` is not the same, and only its
    # value-free shapes are exempt: `^\s*export\s+` alone also matches
    # `export const MAX_HP = 12;`, which is a game constant.
    r"^\s*import\b",
    r"^\s*export\s*\{",
    r"^\s*(export\s+(default\s+)?)?(async\s+)?"
    r"function\s+\w+\s*\([^()]*\)\s*\{?\s*$",
    r"^\s*(export\s+)?(const|let|var)\s+\w+\s*=\s*"
    r"(async\s*)?\([^()]*\)\s*=>\s*\{?\s*$",
    r"^\s*(const|let|var)\s+\w+\s*;?\s*$",
    r"^\s*return\s*;\s*$",
    r"^\s*return\s+\w+\s*;?\s*$",
    r"^\s*(break|continue)\s*;?\s*$",
    r"^\s*\}?\s*else\s*\{?\s*$",
)
_PY = _ANY + (
    r"^\s*#",
    r"^\s*(import|from)\s+\w",
    r"^\s*(async\s+)?def\s+\w+\s*\([^()]*\)\s*(->[^:]*)?:\s*$",
    r"^\s*class\s+\w+[^:]*:\s*$",
    r"^\s*(pass|return|break|continue)\s*$",
    r"^\s*(else|try|finally)\s*:\s*$",
    r"^\s*return\s+\w+\s*$",
)
TRIVIAL = {
    ".rs": re.compile("|".join(_RUST)),
    ".py": re.compile("|".join(_PY)),
    None: re.compile("|".join(_ANY)),
}
for _ext in (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts"):
    TRIVIAL[_ext] = re.compile("|".join(_JS))
# A test body asserts a rule, it does not state one — but only where the
# tests live in the rule file. Anchored: an unanchored `#[test]` also
# matches a comment mentioning it, and everything after that vanishes from
# the report in silence.
#
# No JS arm: a port's JS tests live in their own `.test.mjs`, which is not
# a rule path, so `describe(`/`it(` here would only risk swallowing a
# handler named the same way.
IN_TEST = {
    ".rs": re.compile(r"^\s*(pub\s+)?mod\s+tests\b|^\s*#\[(test|cfg\(test)"),
    ".py": re.compile(r"^\s*class\s+Test\w*\b|^\s*(async\s+)?def\s+test_\w*"),
}


def cited(window):
    """The address tokens a citation window claims, less those it marks.

    A marker exempts the token nearest before it, and only where nothing
    alphanumeric separates the two — the convention is written with the
    marker against its token, and the separation test is what keeps a real
    address safe. A line that names an address and marks a value it spells
    in host syntax puts the address nearest the marker, so a rule reaching
    past a word exempts the address instead. The two shapes are `token
    words marker` either way, and nothing syntactic tells them apart.

    **Where they cannot be told apart the token is kept**, which is what
    this tool does with no marker at all: banking a value is a wrong entry
    somebody can find, dropping an address discards a review's work. The
    marker that did not take is reported, so the choice is not silent.

    Read over the whole citation window rather than line by line, so a
    marker wrapped onto the next line still sits against its token: the
    join and the comment opener it steps over are not words.

    `citeaddr:mid` is deliberately not a marker here. It names a real
    address cited inside an instruction, which a review still read.
    """
    tokens = [(m.start(), m.end(), m.group())
              for m in ADDRESS.finditer(window)]
    exempt = set()
    for mark in re.finditer(re.escape(VALUE_ESCAPE), window):
        before = [i for i, (at, _, _) in enumerate(tokens) if at < mark.start()]
        if not before:
            continue
        last = before[-1]
        if not re.search(r"[0-9A-Za-z]", window[tokens[last][1]:mark.start()]):
            exempt.add(last)
    return [tok for i, (_, _, tok) in enumerate(tokens) if i not in exempt]


def kept_by(lines):
    """`[(token, the gap that stopped it, which line the marker is on)]`.

    `cited` keeps the token where a word separates it from the marker,
    because a value and an address are written alike there. Which of the
    two it is only the campaign knows, so the set is reported rather than
    discarded — and reported as something to read, never as an edit to
    make: against a real address the marker would exempt a settled
    citation, which is what keeping the token avoids.

    The index is the marker's own line in `lines`, not the cited line. A
    citation window is several lines deep and the marker is usually not on
    the one the finding names, so a row pointing at the finding sends a
    reader to a line holding neither marker nor token.
    """
    window = " ".join(lines)
    at, starts = 0, []
    for text in lines:
        starts.append(at)
        at += len(text) + 1
    tokens = [(m.start(), m.end(), m.group())
              for m in ADDRESS.finditer(window)]
    out = []
    for mark in re.finditer(re.escape(VALUE_ESCAPE), window):
        before = [i for i, (a, _, _) in enumerate(tokens) if a < mark.start()]
        if not before:
            continue
        last = before[-1]
        gap = window[tokens[last][1]:mark.start()]
        if re.search(r"[0-9A-Za-z]", gap):
            on = max(i for i, s in enumerate(starts) if s <= mark.start())
            out.append((tokens[last][2], gap.strip(), on))
    return out


def trivial(path, body):
    """Does this line carry no rule at all, in the language it is written in?"""
    return bool(TRIVIAL.get(Path(path).suffix, TRIVIAL[None]).match(body))


def opens_tests(path, body):
    """Does this line open a test body? Only in a language whose tests live
    in the rule file itself."""
    arm = IN_TEST.get(Path(path).suffix)
    return bool(arm and arm.match(body))
# How much context to ask git for, and so the most lines a citation can sit
# above the line it vouches for.
LOOKBACK = 8
# What starts a comment, in the languages a port is written in.
#
# The exclusions matter more than the inclusions, because a code line
# spelled like a comment lets the block above it reach the line below —
# reintroducing the borrowing this function exists to stop:
#   `*`      a block-comment continuation and a Rust/C deref, alike
#   `#[`     a Rust attribute, and a Tauri port is full of them
#   `--x`    a decrement, against `-- ` for a Lua/SQL comment
# Still admitted and still ambiguous: `#include`/`#define` in C, and a
# bare `;` statement. Neither appears in a Rust/JS/Python port, which is
# what the campaigns write; if one ever does, exclude it here rather than
# discovering it as a wrong CITED.
COMMENT = re.compile(r"^\s*(//|/\*|#(?!\[)|;|--(?=\s|$))")


def window_start(tail, above):
    """Where `above` begins inside `tail`, so its lines can be numbered.

    A citation window is the comment block heading a *run*, so the code
    lines between that block and the cited line are not in it. Its length
    therefore says nothing about how far above the line it sits, and a
    marker's line derived that way is wrong by the number of lines
    skipped — naming a function signature where a reader expects a
    marker.

    Searched from the end because `citation_window` walks back from
    there: an identical earlier block is not the one it returned.
    """
    if not above:
        return len(tail)
    for k in range(len(tail) - len(above), -1, -1):
        if tail[k:k + len(above)] == above:
            return k
    return len(tail)


def citation_window(context):
    """The comment block heading this line's paragraph, and nothing else.

    A relationship, not a distance. A fixed lookback picks up a
    *neighbour*: an unrelated paragraph within N lines lends its addresses
    to code it says nothing about, and the only defence is padding every
    block until it fills the window.

    So: walk back over the run of code this line belongs to, and take the
    contiguous comment block heading it. A blank line ends the run, which
    is what stops an unrelated paragraph reaching down; a comment vouches
    for the whole paragraph beneath it, not only its first line, because a
    rule written as four lines under one comment is still one rule.

    A trailing comment on a code line is in no other line's window, so
    `x = 1;  // INVENTED:` exempts only its own line — that shape is
    silent, which makes it worse than the noise.

    What this does NOT close: a blank line ends a run, a closing brace does
    not, so a comment on one branch of an if/else still lends its addresses
    to the branch below. Stopping at a declaration instead would be worse
    than the gap — a `///` block reaching through its own `pub fn ...() {`
    into the body is the normal, correct case.

    A wrong UNCITED is loud and costs a reader a minute. A wrong CITED is
    silent and puts an entry in `verified.json` meaning "a review read
    this", which nobody read.
    """
    i = len(context) - 1
    while i >= 0 and context[i].strip() and not COMMENT.match(context[i]):
        i -= 1
    window = []
    while i >= 0 and context[i].strip() and COMMENT.match(context[i]):
        window.append(context[i])
        i -= 1
    return window[::-1]


# Markdown's unit is the paragraph. Prose puts one claim in a sentence and
# wraps it at whatever column, so the address vouching for a claim sits on
# whichever line the wrap happened to leave it on — and a per-line reader
# reports every continuation of a well-cited paragraph as citing nothing.
#
# Two kinds of boundary, and they are not the same kind. A list item, a
# table row and a block quote *open* a claim, so a wrapped one carries its
# citation on its first line and the continuations belong to it. A heading
# or a fence opens a section rather than a claim, and letting a heading
# vouch for everything beneath it would settle a page from one line.
# A list marker needs its space, which is what keeps `- item` an opener and
# leaves `---` to be read as the rule it is.
#
# A pipe anywhere makes the line a table row, because the leading one is
# optional in the common dialect and a row without it would otherwise read
# as prose continuing the row above — the shape where a header's address
# vouches for every row beneath it. The cost of taking the wide rule is a
# prose line with a pipe inside a code span, which reports UNCITED: one
# line in the 2065 of a real campaign's notes, and loud where the miss is
# silent.
MD_OPENS = re.compile(r"^\s*([-*+]\s|\d+[.)]\s|>)|.*\|")
# Headings in both spellings. Markdown underlines a heading as readily as
# it prefixes one, and one underline character is enough; a run of dashes
# is also a thematic break and the fence of a front-matter block. Every one
# is a boundary, and none of them vouches for the text beneath it.
# `<` covers the HTML block, comment included, which is how a section is
# separated where a heading would be too loud. An ATX heading needs no
# text, so its space is optional.
MD_ENDS = re.compile(
    r"^\s*(#{1,6}(\s|$)|```|~~~|<|(-+|=+|\*{3,}|_{3,})\s*$)")


def markdown_window(context, body):
    """The rest of the paragraph above this line.

    Bounded by the diff's own context, so a paragraph wrapped over more
    lines than that yields the part of itself the diff showed. That is a
    smaller window and never a wrong one: a missing line can only withhold
    a citation, and an UNCITED a reader dismisses costs a minute, where a
    CITED nobody read costs a ledger entry.
    """
    # A line that opens a claim opens its own, so nothing above belongs to
    # it. The next bullet and the next table row are the shapes this
    # decides: each stops the walk *and* starts one, and crediting one with
    # its predecessor's address marks a row that claims nothing as read.
    #
    # A boundary is nobody's claim at all. A fence, a rule and a heading
    # state nothing that an address could vouch for, and the prose they
    # follow must not lend them one any more than they lend it downward.
    if MD_OPENS.match(body) or MD_ENDS.match(body):
        return []
    i = len(context) - 1
    window = []
    while i >= 0 and context[i].strip() and not MD_OPENS.match(context[i]) \
            and not MD_ENDS.match(context[i]):
        window.append(context[i])
        i -= 1
    # The opener this run continues, which is where a wrapped item keeps
    # the address its continuations depend on.
    #
    # A boundary wins over an opener where a line is both. A heading may
    # carry a pipe, and the pipe rule is deliberately wide — so without
    # this the widened rule hands back the one line the boundary rule
    # exists to withhold, and a heading vouches for its whole section.
    if (i >= 0 and context[i].strip() and MD_OPENS.match(context[i])
            and not MD_ENDS.match(context[i])):
        window.append(context[i])
    return window[::-1]


def below(path):
    """What comes of `path` below each `rule_paths` entry that holds it: a
    directory entry, or a file entry exactly, which leaves nothing.

    Not `startswith`, which also matches a sibling whose name merely begins
    the same way: an entry for `x.rs` claimed `x.rs.orig` and `x.rs~`, so a
    merge conflict's leftovers became rule source and `--record` could bank
    an address from a file that is not in the build.
    """
    for entry in rule_paths():
        folder = entry if entry.endswith("/") else entry + "/"
        if path == entry or path.startswith(folder):
            yield path[len(folder):]


def in_rule_paths(path):
    """Is `path` a rule file?"""
    return any(True for _ in below(path))


def test_file(path):
    """Is `path` a Rust file of tests: `tests.rs`, or under a folder
    `tests/`?

    Asked of what comes below the `rule_paths` entry. A folder of that
    name above it is where the campaign stands, and a file that an entry
    names itself is a rule file whatever its name.
    """
    names = [rest.split("/") for rest in below(path)]
    return path.endswith(".rs") and bool(names) and all(
        n[-1] == "tests.rs" or "tests" in n[:-1] for n in names)


def check_rule_paths(top):
    """Refuse when no `rule_paths` entry exists under the derived root.

    One condition covers three failures — a wrong root, a stale config, a
    typo'd path — and each of them otherwise yields what a clean tree
    prints: `no changed rule lines` here, a count of 0 in `invented`.

    The sharpest case is a campaign that is a plain subdirectory of a
    larger repository: `--show-toplevel` ascends past the campaign, git
    reports paths as `outer/camp/src/game/...`, no entry matches, and
    nothing errors.

    Existence, not a match against the diff. A campaign may legitimately
    have changed nothing under a rule path, and refusing there would make
    an ordinary clean run a failure.
    """
    root = Path(top)
    if any((root / entry.rstrip("/")).exists() for entry in rule_paths()):
        return
    listed = "".join(f"    {entry}\n" for entry in rule_paths())
    raise SystemExit(
        f"no rule_paths entry exists under {root}:\n{listed}"
        "  Either the campaign's project.json rule_paths is stale, or that\n"
        "  root is not the campaign root — a campaign nested inside a\n"
        "  larger repository reaches this. Refusing to report a clean\n"
        "  answer over a tree these paths cannot see."
    )


# An entry that no file could ever match, so that a port could arrive unseen:
# from another root, a pattern, a slip of the space bar, or the seed's own.
NOWHERE = re.compile(r"^$|^[\s/]|\s$|[*?\[{\\]|REPLACE-ME")


def no_port_yet():
    """Say that there is no port, where the campaign declares it: whether it
    did.

    The declaration is refused where an entry of `rule_paths` exists, under
    the campaign's root or git's, which `citecheck` reads them from, and
    where that cannot be established: it would hide a port.
    """
    if not state.optional("no_port_yet", bool):
        return False
    entries = rule_paths()
    bad = [e for e in entries if NOWHERE.search(e)]
    if bad or not entries:
        raise SystemExit(
            "'no_port_yet' needs rule_paths to say where the port will be, "
            f"and it holds {bad[0] if bad else 'nothing'!r}.\n"
            "  Without it, nothing here would see the port arrive.")
    for root in {state.root(), Path(gitscope.toplevel())}:
        for entry in entries:
            try:
                (root / entry).stat()
            except (FileNotFoundError, NotADirectoryError):
                # A file where the entry says a folder is there all the same.
                if not (root / entry.rstrip("/")).is_file():
                    continue
            except OSError as why:
                raise SystemExit(f"cannot tell whether the port is there:\n"
                                 f"  {why}")
            raise SystemExit(
                f"the port is there: {entry} exists under {root}.\n"
                "  Remove 'no_port_yet' from the campaign's project.json.")
    print(f"no port yet, as the campaign declares: nothing was checked.\n"
          f"  None of these exists under {state.root()}: "
          f"{', '.join(entries)}")
    return True


def _map_address_space():
    """Every range a cited address may fall in, or None when nothing maps one.

    Three sources, and the campaign's two are what make this a filter
    rather than a formality:

      `images` in re/images.json   each image's load address and length,
                                   read through `xrefs.load_images` so that
                                   key keeps one reader and not two
      `ranges` in re/images.json   `$START..$END` for a region with no
                                   dumped file. A campaign can cite a live
                                   DATA or BSS segment it has never
                                   dumped, and an images-only filter
                                   rejects those citations
      `MACHINE`                    fixed by the hardware, so no campaign
                                   declares it

    None, not an empty list: "I could not check" and "they all failed" are
    different statements. The report says which, and `record` refuses
    rather than banking on trust.
    """
    if not MANIFEST.exists():
        return None
    try:
        doc = json.loads(MANIFEST.read_text())
    except (OSError, ValueError) as why:
        raise SystemExit(
            f"cannot read the image manifest at {MANIFEST}:\n  {why}\n"
            "  Fix or remove it. Refusing to check addresses against a map "
            "this tool cannot read."
        )
    spans = list(MACHINE)
    # Explicit specs, and only when there are some: `load_images([])` falls
    # back to re-reading the manifest itself, which is the path that raised
    # KeyError on a manifest holding only `ranges`.
    specs = doc.get("images") or []
    if specs:
        found = xrefs.load_images(specs)
        # load_images skips a file that is not present, with a note on
        # stderr, because a partial scan is still useful. A partial map is
        # not: the missing image takes its span with it, and every correct
        # citation into it then reports SUSPECT — a wrong answer from a
        # note on another stream. `m68dis.py` refuses the same shape.
        if len(found) != len(specs):
            raise SystemExit(
                f"{MANIFEST} names {len(specs)} image(s) and {len(found)} "
                "are present.\n  Refusing to check addresses against a "
                "partial map: every citation into a\n  missing image would "
                "report SUSPECT."
            )
        for path, load, data in found:
            spans.append((load, load + len(data) - 1, path.name))
    # Through xrefs, so `ranges` keeps one reader like `images` does.
    for first, last, _ in xrefs.load_ranges(MANIFEST):
        spans.append((first, last, "declared range"))
    return spans


def image_spans():
    """[(first, last, path, load)] for the images the manifest names.

    Separate from `address_space()`, which keeps only what a span is
    *called*. Reading bytes needs the file and its load address, and two of
    the three sources have neither: a declared range is a segment the
    campaign never dumped, and a MACHINE span is the hardware's. An address
    inside one of those is a legitimate citation with nothing to read at
    it, which is a different answer from an address in no span at all.
    """
    if not MANIFEST.exists():
        return []
    try:
        specs = json.loads(MANIFEST.read_text()).get("images") or []
    except (OSError, ValueError):
        return []
    # Only with specs in hand. `load_images([])` treats an empty list as
    # "no list given" and goes back to the manifest for one, exiting when
    # it finds no `images` key — and a manifest holding only `ranges` is a
    # campaign citing segments it has never dumped, which is a run with
    # nothing to disassemble rather than a run that cannot proceed.
    if not specs:
        return []
    return [(load, load + len(data) - 1, path, load)
            for path, load, data in xrefs.load_images(specs)]


def address_space():
    """`_map_address_space()`, computed once."""
    global _SPACE
    if _SPACE is _UNSET:
        _SPACE = _map_address_space()
    return _SPACE


def suspect(found):
    """The tokens in `found` that fall in no mapped range.

    The ledger's whole worth is that everything in it was read, and an
    entry that is not an address was not read as one. A packed column/row
    pair, or a 32-bit mask written in prose, wears the same shape as an
    address and is not one.
    """
    spans = address_space()
    if spans is None:
        return []
    return [text for text in found
            if not any(lo <= int(text[1:], 16) <= hi for lo, hi, _ in spans)]


def diff(rev):
    """`gitscope.diff` over the rule paths, with this tool's config read
    first.

    Both refusals belong ahead of the git work rather than beside the
    tokens: that site is reached only by a diff that already holds an
    added rule line, so a campaign whose config is wrong would be told on
    some runs and not others.
    """
    check_rule_paths(gitscope.toplevel())
    markers()
    return gitscope.diff(rev, context=LOOKBACK, keep=in_rule_paths)


def unchecked(rev):
    """Changed files this tool did not look at, because they are not rule
    paths."""
    return [p for p in gitscope.changed_files(rev) if not in_rule_paths(p)]


def comment_sources(top):
    """`(files, None)`, or `(None, why)` when the config cannot supply them.

    The reason travels with the refusal because one message cannot cover
    both faults: an absent key and a present key holding a pattern `glob`
    will not take are different things to go and fix, and a reader told
    the shape is wrong checks the shape, finds it right, and stops.

    None rather than a refusal, and that asymmetry is deliberate. This key
    is `commentlint`'s; it feeds one *extra* line of this tool's report,
    and every other answer here is complete without it. Refusing the whole
    run because a key belonging to another instrument is absent or
    misshapen would stop a campaign reporting its citations over a report
    line it never asked for. The caller says it could not name them.

    Read here rather than by importing `commentlint`: one instrument
    importing another makes every run of this one depend on that module
    resolving, and a campaign runs the two separately.
    """
    try:
        entries = state.config("comment_sources")
    except SystemExit:
        return None, "comment_sources is absent, unreadable, or not a list"
    root = Path(top)
    reached = set()
    for entry in entries:
        if not (isinstance(entry, (list, tuple)) and entry
                and isinstance(entry[0], str) and entry[0]):
            return None, f"comment_sources entry {entry!r} is not [glob, [prefixes]]"
        try:
            found = list(root.glob(entry[0]))
        except Exception:
            # Broad on purpose, and the breadth is the contract rather
            # than caution. Shape is not compilability: `glob` rejects an
            # absolute pattern and `"."` with `NotImplementedError` and
            # `IndexError`, and a pattern of a few hundred segments
            # exhausts the stack for a `RecursionError` — one class of
            # hand-written mistake, arriving as unrelated exceptions. A
            # list of them is a list that the next Python version edits.
            # Nothing this key can hold may discard a citation report
            # that is already computed, so nothing raised here escapes.
            return None, (f"comment_sources glob {entry[0]!r} is not a "
                          "pattern this tool can apply under the root")
        reached.update(q.relative_to(root).as_posix()
                       for q in found if q.is_file())
    if not reached:
        # A stale config, not an empty answer. Reaching nothing under the
        # root and reaching nothing *that changed* print the same line —
        # so a campaign whose globs no longer match reads "none of the
        # unread files carry citations" and is wrong every run.
        # `commentlint` refuses on this exact config; here it costs the
        # one line the key feeds.
        return None, f"no comment_sources glob matches under {root}"
    return reached, None


def report_unchecked(rev):
    """A count, and the names of the ones that carry citations.

    The count is what stops `no changed rule lines` reading as "the diff
    is clean" rather than "I was not looking there".

    Naming *every* skipped file is the wrong shape — a diff routinely
    carries build output and docs, and burying the line under them trains
    a reader to skip it. So only one class is named: the files a campaign
    lists under `comment_sources` but not under `rule_paths`. Those carry
    address claims and are not rule source, which is exactly the pair a
    reader cannot tell apart from a count. `rule_paths` is a subset of
    `comment_sources` in practice, so this class is the difference between
    them and nothing else.
    """
    tests = [p for p in gitscope.changed_files(rev) if test_file(p)]
    if tests:
        print(f"\n== TESTS — {len(tests)} changed Rust file(s) of tests, which "
              "state no rule, so their lines were not read")
    skipped = unchecked(rev)
    if not skipped:
        return
    print(f"\n== NOT CHECKED — {len(skipped)} changed file(s) outside "
          "rule_paths, so their lines were not read")
    reached, why = comment_sources(gitscope.toplevel())
    if reached is None:
        print(f"   which of them carry comments this campaign reads is not "
              f"known here:\n     {why}")
        return
    cited = sorted(set(skipped) & reached)
    if cited:
        print(f"   {len(cited)} of them the campaign reads for comments, so "
              "they carry citations nothing here checked:")
        for path in cited:
            print(f"     {path}")




def test_lines(rev, path):
    """The line numbers of `path` that sit inside a test body.

    From the whole file at the revision under review, never from the
    hunk. A hunk carries `LOOKBACK` lines of context, and a test module
    opens thousands of lines above the line a diff adds to it — so a state
    rebuilt from the hunk reports a helper inside the module, and a line
    added in the middle of a test, as rule lines.

    A file that cannot be read is a refusal. Falling back to the hunk
    would report those same lines, on some runs and not others.

    Numbered as git numbers it, which is by line feed alone: the bytes
    are split on `\\n` and nothing else, and a byte that is not UTF-8 is
    replaced rather than refused, because only the line it sits on is
    wanted and never its text.
    """
    if Path(path).suffix not in IN_TEST:
        return frozenset()
    top = gitscope.toplevel()
    if rev:
        data = gitscope.git("show", f"{rev}:{path}", cwd=top, raw=True)
    else:
        try:
            data = (Path(top) / path).read_bytes()
        except OSError as why:
            raise SystemExit(
                f"{path}: cannot read: {why}\n  Refusing to report: where "
                "its test bodies are is read from the whole file,\n  and "
                "without it a line inside one is reported as a rule line.")
    inside, out = False, set()
    for n, body in enumerate(data.decode("utf-8", "replace").split("\n"), 1):
        if opens_tests(path, body):
            inside = True
        elif re.match(r"^\S", body) and "}" not in body:
            inside = False
        if inside:
            out.add(n)
    return out


def review(rev):
    path, context, findings = None, [], []
    lineno, tests, heading = 0, frozenset(), False
    # By line feed alone, as git counts: `splitlines` also breaks at a
    # form feed, and every extra piece walks `lineno` one further from
    # the file's own numbering.
    for line in diff(rev).split("\n"):
        # `\ No newline at end of file` is git's remark and no line of
        # either file.
        if line.startswith("\\"):
            continue
        # Position, not shape: an added line beginning `++ ` renders as
        # `+++ ` and is a header to look at. Read as one it yields no
        # path, and every later added line in that file goes unread while
        # the report says the diff held no rule lines.
        if line.startswith("diff --git "):
            heading, path = True, None
            continue
        if heading:
            if line.startswith("+++ "):
                path, context = gitscope.header_path(line), []
                if path and test_file(path):
                    path = None
                # Test bodies assert rules, they do not state them.
                tests = (test_lines(rev, path)
                         if path and in_rule_paths(path) else frozenset())
                heading = False
            continue
        m = gitscope.HUNK.match(line)
        if m:
            context = []
            lineno = int(m.group(1))
            continue
        if not path or not in_rule_paths(path):
            continue
        body = line[1:]
        if line.startswith("+"):
            if not trivial(path, body) and lineno not in tests:
                tail = context[-LOOKBACK:]
                above = (markdown_window(tail, body)
                         if path.lower().endswith(".md")
                         else citation_window(tail))
                # The first window line's own number, so a marker inside
                # it can be named. `context` holds the lines before this
                # one, so `tail[k]` is `lineno - len(tail) + k`.
                above_at = lineno - len(tail) + window_start(tail, above)
                near = " ".join(above + [body])
                if marked(near):
                    kind, cites, junk = "MARKED", [], []
                else:
                    found = sorted(set(cited(near)))
                    junk = suspect(found)
                    cites = [a for a in found if a not in junk]
                    # A line whose only citation was not an address is a
                    # line nothing vouches for, and it says so loudly.
                    kind = "CITED" if cites else "UNCITED"
                findings.append(
                    (f"{path}:{lineno}", body.strip(), kind, cites, above,
                     junk, above_at)
                )
        if not line.startswith("-"):
            context.append(body)
            lineno += 1
    return findings


def subject(rev):
    # From the top level like every other read. `log` looks
    # cwd-indifferent; CLAUDE.md requires those too.
    return gitscope.git("log", "-1", "--format=%s", rev or "HEAD",
                        cwd=gitscope.toplevel()).strip()


def anchor(rev, cited):
    """The address a rule commit's subject claims, checked against the diff.

    A subject names the routine the change implements. If no changed line
    cites it, the headline is not what landed — the case this catches is a
    commit titled for the routine it *meant* to touch. Where no changed
    rule line cites an address, there is no routine for a subject to name.
    """
    named = set(ADDRESS.findall(subject(rev)))
    if not named:
        return ("no anchor in the subject — name the routine it implements"
                if cited else None)
    loose = sorted(a for a in named if a.upper() not in {c.upper() for c in cited})
    if loose:
        return "anchor %s is cited by no changed line" % ", ".join(loose)
    return None


def squash(text):
    return " ".join(text.split())


def claims(findings):
    """address -> hash of every claim the commit makes about it.

    The claim is the cited line together with the comment lines that name
    the address — not the whole lookback window, or an untouched
    neighbour moving would fake a change and send the reviewer back over
    ground it has already covered.
    """
    fragments = {}
    for _, body, kind, cites, above, _, _ in findings:
        if kind != "CITED":
            continue
        for address in cites:
            justification = [c for c in above if address in c]
            fragments.setdefault(address, []).append(
                squash(body) + "|" + squash(" ".join(justification))
            )
    return {
        address: hashlib.sha1("\n".join(sorted(parts)).encode()).hexdigest()[:12]
        for address, parts in fragments.items()
    }


def load_ledger():
    """The banked claims, or `{}` because there is no ledger yet.

    Absent and unreadable are not the same thing, and reading them alike
    loses a review history: a malformed file parsed as `{}` returns every
    settled entry to the report, and `--record` then writes the current
    commit's addresses *over* the file, under a message that reads like
    success.

    A campaign on its first day has no ledger, so absence stays silent. A
    file this tool cannot read is a refusal: reporting against a ledger it
    does not understand is a wrong answer, and banking into one destroys
    the only record of what a review confirmed.
    """
    try:
        banked = json.loads(LEDGER.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as why:
        raise SystemExit(
            f"cannot read the ledger at {LEDGER}:\n  {why}\n"
            "  Fix or remove it. Refusing to report against a ledger this "
            "tool cannot read,\n  and refusing to overwrite one."
        )
    if not isinstance(banked, dict):
        raise SystemExit(
            f"the ledger at {LEDGER} is a {type(banked).__name__}, not an "
            "object of address -> claim.\n  Refusing to report against it, "
            "and refusing to overwrite it."
        )
    for address, entry in banked.items():
        if not isinstance(entry, dict) or "claim" not in entry:
            raise SystemExit(
                f"the ledger at {LEDGER} has a malformed entry for "
                f"{address}: {entry!r}.\n  Every entry is "
                "{'claim': ..., 'commit': ...}. Refusing to report against "
                "it,\n  and refusing to overwrite it."
            )
    return banked


def record(rev):
    # A ledger entry stamps the commit its claim was read at, and the
    # working tree is not one: with no rev the review reads the tree
    # against HEAD, so the stamp would name a sha that does not hold the
    # lines it vouches for.
    if not rev:
        raise SystemExit(
            "--record needs a rev. The review just read the working tree, "
            "and the ledger\n  stamps each claim with the commit it was "
            "read at — which the tree is not.\n  Commit first, then "
            "`--record HEAD`."
        )
    state.require(LEDGER.name)
    # A read may degrade with a caveat; a write may not. The ledger means
    # "a review read this address", so a token no map could check must not
    # enter it. state.py draws the same line between path() and require().
    if address_space() is None:
        raise SystemExit(
            f"no image manifest at {MANIFEST}, so an address cannot be told "
            "from a number.\n  Add it — `images` as path@load, `ranges` as "
            "$START..$END for a region\n  with no dumped file — and run this "
            "again. Refusing to bank unchecked citations."
        )
    findings = review(rev)
    made = claims(findings)
    if not made:
        print("nothing to record")
        return
    # Before the sha: a ledger this tool cannot read stops the write, and
    # that is the cheaper thing to discover first.
    ledger = load_ledger()
    # Peeled to the commit, because an annotated tag has a sha of its own:
    # unpeeled, the ledger stamps the tag object, which `tag -d` can erase
    # while the commit holding the lines lives on.
    sha = gitscope.git("rev-parse", "--short", rev + "^{commit}",
               cwd=gitscope.toplevel()).strip()
    for address, digest in made.items():
        ledger[address] = {"claim": digest, "commit": sha}
    # require(), not path(): banking a review into a directory state.py had
    # to guess at is how a ledger ends up outside the campaign that owns it.
    state.require(LEDGER.name).write_text(
        json.dumps(ledger, indent=1, sort_keys=True) + "\n")
    print(f"recorded {len(made)} addresses as verified at {sha}")


def report_kept_markers(findings):
    """Where a `citeaddr:value` marker was read and did not take.

    Named by the line the marker is written on, so the row points at what
    a reader has to judge. A MARKED line is skipped: it cites nothing by
    construction, so no token of its is banked and there is nothing to
    report about it.
    """
    seen = set()
    for where, body, kind, _, above, _, above_at in findings:
        if kind == "MARKED":
            continue
        path, _, lineno = where.rpartition(":")
        for token, gap, on in kept_by(above + [body]):
            # `on` indexes the window, whose first line is `above_at`;
            # the last entry is the cited line itself.
            at = int(lineno) if on == len(above) else above_at + on
            seen.add((f"{path}:{at}", token, gap))
    if seen:
        print(f"\n== MARKER NOT TAKEN ({len(seen)}) — a word separates "
              f"{VALUE_ESCAPE} from the nearest token, which stays cited. "
              "Read it: a value wants the marker moved against it, a real "
              "address wants nothing")
        for at, token, gap in sorted(seen):
            print(f"  {at.rsplit('/', 1)[-1]}  {token} then {gap!r}")


def report_suspect(findings):
    """The `$`-tokens that are in no mapped range, and where they were written.

    Named, not dropped. "That is not an address" is the useful half of the
    answer, and without it a reader only sees a line come back UNCITED for
    no visible reason.

    With no map at all the report says so instead: a check that did not run
    must not read as a check that passed.
    """
    if address_space() is None:
        print(f"\n== NOT VALIDATED — no image manifest at {MANIFEST}, so "
              "every $-token was taken on trust")
        return
    where_seen = {}
    for where, _, _, _, _, junk, _ in findings:
        for text in junk:
            where_seen.setdefault(text, []).append(where)
    if where_seen:
        print(f"\n== SUSPECT ({len(where_seen)}) — matched $-token, in no "
              "mapped range, so not cited by anything")
        for text in sorted(where_seen):
            seen = where_seen[text]
            brief = [w.rsplit("/", 1)[-1] for w in seen]
            shown = ", ".join(brief[:4])
            if len(brief) > 4:
                shown += f" +{len(brief) - 4} more"
            print(f"  {text}  {shown}")


def disassembly(addresses):
    """{address: text} for the ones an image covers.

    Absent from the mapping means nothing was read there — the caller says
    so rather than printing a blank, since a citation with no bytes behind
    it is exactly what a reader is being asked to notice.

    Nothing is banked. The text is derivable from the image and the
    address, and a campaign that re-dumps its image would find a stored
    copy silently describing the bytes it used to have.
    """
    spans = image_spans()
    if not spans:
        return {}
    import m68dis  # here, so a run without --disasm needs no capstone

    out = {}
    for text in addresses:
        addr = int(text[1:], 16)
        held = [(path, load) for first, last, path, load in spans
                if first <= addr <= last]
        if len(held) > 1:
            out[text] = "(in more than one image: %s)" % ", ".join(
                path.name for path, _ in held)
        elif held:
            path, load = held[0]
            # Covered but unreadable is not uncovered. The last byte of
            # an image has no word to decode, and reporting that as "no
            # image covers this" tells a reader to go looking for a
            # manifest entry that is already there.
            out[text] = m68dis.instruction_at(path, load, addr) or (
                "(%s covers this address, with too little after it to "
                "decode)" % path.name)
    return out


def main():
    args = sys.argv[1:]
    # Read off before the positional, which is a rev.
    disasm = "--disasm" in args
    args = [a for a in args if a != "--disasm"]
    recording = bool(args) and args[0] == "--record"
    if no_port_yet():
        if recording:
            raise SystemExit("--record: nothing was recorded.")
        return
    if recording:
        record(args[1] if len(args) > 1 else None)
        return
    rev = args[0] if args else None
    findings = review(rev)
    if not findings:
        print("no changed rule lines")
        report_unchecked(rev)
        return

    uncited = [f for f in findings if f[2] == "UNCITED"]
    marked = [f for f in findings if f[2] == "MARKED"]
    if uncited:
        print(f"== UNCITED ({len(uncited)}) — nothing vouches for these")
        for where, body, _, _, _, _, _ in uncited:
            print(f"  {where}: {body[:88]}")

    # Grouped by ADDRESS, not by line. Ten lines citing the same two
    # addresses are two things to read, not ten — listing per line made a
    # review of a mechanical sweep as long as one of a new rule.
    by_address = {}
    for where, _, kind, cites, _, _, _ in findings:
        if kind != "CITED":
            continue
        for address in cites:
            by_address.setdefault(address, []).append(where)

    ledger, made = load_ledger(), claims(findings)
    fresh, settled = [], []
    for address in sorted(by_address):
        banked = ledger.get(address)
        if banked and banked["claim"] == made.get(address):
            settled.append((address, banked["commit"]))
        else:
            fresh.append((address, "CHANGED" if banked else "NEW"))

    if fresh:
        print(f"\n== CITED ({len(fresh)} addresses to verify)")
        # Over the fresh addresses only, which is what makes the flag
        # affordable: a tree's whole citation set runs to four figures,
        # and a commit's new ones to a handful.
        said = disassembly([a for a, _ in fresh]) if disasm else {}
        for address, why in fresh:
            where = by_address[address]
            brief = [w.rsplit("/", 1)[-1] for w in where]
            more = f" +{len(brief) - 4} more" if len(brief) > 4 else ""
            shown = ", ".join(brief[:4]) + more
            print(f"  {address}  {why:7} {shown}")
            if disasm:
                print("             %s" % (
                    said.get(address) or "(no image covers this address)"))
        if disasm:
            print("  The instruction at an address, not proof one begins "
                  "there:\n  a decode starting mid-instruction is plausible "
                  "and wrong.")
    if settled:
        print(f"\n== SETTLED ({len(settled)}) — same claim, already confirmed")
        print("  " + ", ".join(f"{a} ({c})" for a, c in settled))

    if marked:
        print(f"\n== MARKED ({len(marked)}) — deliberately untraced")
        for where, body, _, _, _, _, _ in marked:
            print(f"  {where}: {body[:88]}")

    report_suspect(findings)
    report_kept_markers(findings)

    if rev:
        loose = anchor(rev, set(by_address))
        if loose:
            print(f"\n== ANCHOR — {loose}")

    report_unchecked(rev)

    print(
        f"\n{len(findings)} rule lines, {len(by_address)} distinct addresses "
        f"({len(fresh)} to verify, {len(settled)} settled), "
        f"{len(uncited)} with nothing vouching for them"
    )


if __name__ == "__main__":
    # The decision, spelled out: **findings exit 0**, because citecheck
    # reports rather than gates and a campaign's pre-commit hook shells out
    # to it. Only a refusal is non-zero.
    #
    # This line does not enforce that: `main()` returns None, so
    # `sys.exit` sees 0, and a refusal raises SystemExit, which terminates
    # with 1 from wherever it is raised. It is here to state the contract
    # at the entry point, not because it is load-bearing.
    sys.exit(main())
