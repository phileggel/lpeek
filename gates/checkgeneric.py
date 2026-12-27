#!/usr/bin/env python3
"""The mechanical half of "nothing here knows a game".

    python3 checkgeneric.py           # report, exit 1 if anything is flagged
    python3 checkgeneric.py --list    # every hit, including allowed ones

It sorts; it does not judge. `generic-reviewer` reads what it sorts. A
clean run is not a pass — a tool can name no game and still assume one's
record layout.

What it flags, and why each one has cost real time:

  GAME      a title this repository has been extracted from or for. A
            constant left behind after a retarget reads as deliberate.
            The titles are not written here: `LPEEK_GAMES` holds them,
            separated by commas, or the file `lpeek/games` of the user's
            configuration, one on a line. With neither, GAME is not
            checked and the last line says so. A hit gives the file and
            the line, and never the title.
  HOSTPATH  an absolute path into someone's home directory. Works on one
            machine, fails silently on the next.
  STATE     a state file opened by name instead of through state.py.
            This is the one that makes a file uncopyable, and all three
            of citecheck/commentlint/xrefs did it before the split.
  PROJECT   an import of a consuming project's module.
  LAYOUT    a directory a consuming campaign happens to have. This is the
            one that names no game and is a game anyway: a tool grepping
            `src-tauri/src src/js` reads as generic to the four checks
            above, which all miss a bare relative path.
            Advisory in code, where a config default naming one is a
            judgement call; a failure in a document.
  ADDRESS   a 68000 address baked into code rather than read from config.
            Noisiest of the six: a usage example in a docstring is fine,
            so this one is reported for a reader and never fails alone.
"""

import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

# The repository this gate checks, which is its *parent*: these live in
# gates/ because no campaign runs them. Deriving the root from
# `.parent` would scan this folder alone — and a smaller tree does not
# error, it reports clean.
HERE = Path(__file__).resolve().parents[1]

# The `--list` header and the failure line carry an em-dash, so a stdout
# the locale decides is ascii kills the gate exactly when it has something
# to say. `errors` is named because `reconfigure` resets it to `strict`
# otherwise, and a path whose bytes are not UTF-8 arrives surrogate-
# escaped — which would move the crash from a file's content to its name.
# The guard is not version defensiveness: `sys.stdout` is None when fd 1
# is closed, and `python3 gates/checkgeneric.py >&-` must still exit 0.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

# Where the titles are kept when `LPEEK_GAMES` does not hold them.
LISTED = Path(os.environ.get("XDG_CONFIG_HOME")
              or Path.home() / ".config") / "lpeek" / "games"


def games():
    """The titles this repository has touched, from outside it.

    A title here would say which programs were read, to anyone who reads
    the repository. Add one when a campaign starts, so a constant left
    behind by a retarget is caught rather than inherited.
    """
    def titles(listed):
        return tuple(name.strip().lower()
                     for name in re.split(r"[,\n]", listed)
                     if name.strip())

    found = titles(os.environ.get("LPEEK_GAMES", ""))
    if not found and LISTED.is_file():
        try:
            # `utf-8-sig`: an editor's byte-order mark would otherwise be
            # part of the first title, which then matches nothing.
            found = titles(LISTED.read_text(encoding="utf-8-sig"))
        except (UnicodeDecodeError, OSError) as e:
            sys.exit("%s: cannot read: %s" % (LISTED, e))
    return found


def plain(text):
    """`text` as it is compared: no case, no accent, no invisible character."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if unicodedata.category(c) not in ("Mn", "Cf"))


def title(name):
    """A title, whatever stands between its words: a wrap, a quote, a star.
    One of a letter or two, or of none, is looked for as it is written."""
    words = re.findall(r"[^\W_]+", plain(name))
    if len(words) < 2 and len("".join(words)) < 3:
        return re.escape(plain(name))
    return r"[\W_]*".join(map(re.escape, words))


GAMES = games()
STATE_FILES = ("verified.json", "images.json", "commentlint.json",
               "project.json")
# Directories a consuming campaign has, spelled as a path rather than a
# name. Grows the same way GAMES does, as campaigns arrive.
LAYOUTS = (r"\bsrc-tauri\b", r"\bsrc/js\b", r"\bsrc/game\b")

# Not source, wherever they appear — including inside a template.
NEVER = {".git", "__pycache__"}
# Vendored. It earns the skip by what it is at the repository root, so a
# `docs/pylib/` is not it and is read like any other document.
SKIP_DIRS = {"pylib"}
# Fixture-bearing: it holds paths, addresses and state files on purpose,
# and a title never. Earned at the root too, so a `templates/tests/` seed
# is read like any other template file.
FIXTURES = "tests"
# A template is copied into a campaign, so every file in it is subject
# whatever its extension. So is everything else: a campaign name is a
# campaign name in a document as much as in a constant, and prose is where
# one survives longest because no run of anything reads it.
TEMPLATES = "templates"

CHECKS = [
    # With no title the pattern would match the empty string at every
    # position.
    *([("GAME", re.compile("|".join(map(title, GAMES)), re.I))]
      if GAMES else []),
    ("HOSTPATH", re.compile(r"/home/[a-z]|/Users/[a-z]")),
    ("STATE", re.compile(r"""["'](%s)["']""" % "|".join(
        f.replace(".", r"\.") for f in STATE_FILES))),
    # A consuming project's own modules. `re` is deliberately absent: it is
    # also the stdlib regex module, and a check that fires on every file is
    # a check nobody reads.
    ("PROJECT", re.compile(r"^\s*(from|import)\s+(src|game|verify)\b", re.M)),
    ("LAYOUT", re.compile(r"|".join(LAYOUTS))),
    # Eight digits, guarded on the right. A word boundary is not a right
    # edge for this shape: hex digits are word characters, so `\b` after
    # the last one fails against the next digit of a longer run and the
    # whole match backtracks away — an address in the form `m68dis` and
    # `xrefs` print is then invisible to the check that exists to find it.
    ("ADDRESS", re.compile(r"\$[0-9A-Fa-f]{4,8}(?![0-9A-Fa-f])")),
]
# Naming a state file is correct when it is being *asked for*; the defect is
# reaching for it directly. state.py defines the names, checkgeneric lists
# them, and everything else must route through state.path().
STATE_OK = re.compile(r"state\.(path|require|DIR)\b")
# Keyed on the path from the repository root, not the bare filename: a
# name-keyed exemption would excuse any file that happened to be called
# this, anywhere in the tree.
ALLOWED = {("STATE", "instruments/state.py"),
           ("STATE", "gates/checkgeneric.py"),
           ("LAYOUT", "gates/checkgeneric.py")}
# Advisory: reported for a reader, never a failure on its own. A usage line
# is not a baked-in constant, and a documented config default naming one
# campaign's layout is a judgement `generic-reviewer` makes, not a gate.
ADVISORY = {"ADDRESS", "LAYOUT"}
# ...except inside a template, where an address is presumed a campaign's —
# the machine's own registers included, because the presumption is worth
# more than the false positives it costs. A template that must name an
# address spells it as a placeholder: `$XXXXX` and its kind do not match,
# X being no hex digit. LAYOUT stays advisory even here, because
# `project.json` is the seed a campaign edits first and
# `templates/README.md` says so.
TEMPLATE_ADVISORY = {"LAYOUT"}


# Prose this repository writes about itself. An address here is a citation
# inside an explanation, which is what the explanation is for; in code the
# same shape is a baked-in constant, which is the defect. Reporting every
# `$XXXXXX` a changelog states doubles the advisory list — 25 hits to 53,
# 28 of them in prose and nearly all machine facts — and no pattern separates a game's
# address from the machine's, so the check could only ever advise here.
# GAME, HOSTPATH, STATE and PROJECT bind everywhere. LAYOUT binds in
# prose and advises in code; ADDRESS alone stops at the edge of code.
CODE = (".py", ".sh")
# ADDRESS alone is blind outside code. LAYOUT is not: its tuple holds a
# path because a campaign chose it, so one in a document is that
# campaign's and not an illustration — in code it can be either, which is
# what keeps it advisory there.
PROSE_BLIND = {"ADDRESS"}


def advisory(kind, rel):
    if kind not in ADVISORY:
        return False
    if rel.startswith(TEMPLATES + "/"):
        return kind in TEMPLATE_ADVISORY
    if kind == "LAYOUT" and not rel.endswith(CODE):
        return False
    return True


def reads(kind, rel):
    """Whether `kind` is looked for in `rel` at all.

    A template is a campaign's future tree, so every check reads it
    whatever the extension. A fixture is read for a title and nothing
    else.
    """
    if rel.startswith(FIXTURES + "/"):
        return kind == "GAME"
    if kind not in PROSE_BLIND or rel.startswith(TEMPLATES + "/"):
        return True
    return rel.endswith(CODE)


def tracked():
    """Every path this repository ships, plus every one it might.

    What is in the repository is what git tracks; a file git ignores is a
    tool's cache or somebody's local settings, and reading those makes the
    gate fail on a machine rather than on a defect — `ruff` writes its own
    `.gitignore` inside `.ruff_cache`, so the tree looks clean while an
    `rglob` walks straight into it. Untracked-but-not-ignored files are
    read, because a leaked file is a leak the moment it is written and not
    the moment it is committed.

    A git that cannot answer is a refusal. An empty listing is
    indistinguishable from a clean tree, which is the failure this whole
    gate exists to prevent.
    """
    # Bytes, not text: a filename need not be UTF-8, and decoding one
    # strictly raises here — naming this scanner's line rather than the
    # file. `os.fsdecode` is what pathlib does, so a name that survives an
    # `rglob` survives this too.
    done = subprocess.run(
        ["git", "-C", str(HERE), "ls-files", "--cached", "--others",
         "--exclude-standard", "-z"],
        capture_output=True)
    if done.returncode != 0:
        sys.exit("cannot list %s with git: %s\n  Refusing to report a "
                 "clean tree from a listing that failed."
                 % (HERE, done.stderr.decode("utf-8", "replace").strip()))
    names = [os.fsdecode(n) for n in done.stdout.split(b"\0") if n]
    if not names:
        sys.exit("git listed no files under %s.\n  Refusing: an empty "
                 "reading is indistinguishable from a clean tree." % HERE)
    return sorted(HERE / n for n in names)


def sources():
    for path in tracked():
        # A link is shipped as the path it points at, so it is read as
        # that text and never followed.
        if not path.is_file() and not path.is_symlink():
            continue
        parts = path.relative_to(HERE).parts
        if NEVER & set(parts) or parts[0] in SKIP_DIRS:
            continue
        yield path


def shown(rel):
    """A file's name, unless it says a title. The log of `Quality` is public,
    and the list of titles is not."""
    title = dict(CHECKS).get("GAME")
    if title and title.search(plain(rel)):
        return "a file named after a listed title"
    return rel


def scan():
    hits, titled = [], set()
    for path in sources():
        rel = str(path.relative_to(HERE))
        # A template carries any extension, so an undecodable file is an
        # ordinary addition rather than a broken one. Refusing is right —
        # a file nobody can read is a file nobody has checked — but
        # UnicodeDecodeError carries no filename, so say which one.
        try:
            # Named, not the locale's: with PEP 538 coercion and PEP 540
            # UTF-8 mode both off, the default decodes as ascii and 24 of
            # the 25 files here carry non-ASCII, so the refusal would name
            # a file that is not the problem.
            text = (os.readlink(str(path)) if path.is_symlink()
                    else path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, OSError) as e:
            sys.exit("%s: cannot read: %s" % (shown(rel), type(e).__name__))
        for kind, pattern in CHECKS:
            if (kind, rel) in ALLOWED or not reads(kind, rel):
                continue
            lines = text.split("\n")
            if kind == "GAME":
                # Over the whole text, because the title wraps.
                compared = plain(text)
                for m in pattern.finditer(compared):
                    n = compared.count("\n", 0, m.start()) + 1
                    hits.append((kind, rel, n, "", ""))
                    titled.update((rel, n + more) for more in
                                  range(m.group(0).count("\n") + 1))
                continue
            for n, line in enumerate(lines, 1):
                if kind == "STATE" and STATE_OK.search(line):
                    continue
                # Every match on the line: one line naming two addresses
                # is two findings, and reporting the first understates a
                # worked example, which is where they come in pairs.
                for m in pattern.finditer(line):
                    hits.append((kind, rel, n, line.strip(), m.group(0)))
    # Whatever else is found on a title's line, the line is not said.
    return [(kind, rel, n, "not shown", "a listed title" if kind == "GAME"
             else "not shown") if kind == "GAME" or (rel, n) in titled
            else (kind, rel, n, line, hit)
            for kind, rel, n, line, hit in hits]


def main():
    verbose = "--list" in sys.argv
    hits = scan()
    hard = [h for h in hits if not advisory(h[0], h[1])]
    soft = [h for h in hits if advisory(h[0], h[1])]

    for label, group in (("", hard), ("advisory — read, do not fail", soft)):
        if not group or (group is soft and not verbose and not hard):
            continue
        if label:
            print(f"\n== {label} ==")
        for kind, rel, n, line, hit in group:
            print(f"  {kind:9s} {shown(rel)}:{n}  {hit!r}")
            if verbose:
                print(f"            {line}")

    if hard:
        print(f"\n{len(hard)} hit(s) — a tool here may not know a game.")
    else:
        print(f"clean: {len(list(sources()))} file(s), "
              f"{len(soft)} advisory hit(s)")
    if not GAMES:
        print("  GAME was not checked: LPEEK_GAMES holds no title, and "
              f"neither does\n  {LISTED}")
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
