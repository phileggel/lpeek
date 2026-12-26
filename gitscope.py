"""Where the repository is, and what a revision changed in it.

A library, not a tool: nothing here has a command line. Every instrument
that reads git reads it through this module, so the root discipline is
written once.

**A wrong root is silent.** It does not error; it reports *clean*, and a
clean report is what a reader acts on. So every read here runs from
`git rev-parse --show-toplevel` rather than from the campaign directory,
and a root that cannot be established is a refusal.

The two are not the same directory. `state.INSIDE` is a folder of the
campaign: `<campaign>` in the `<campaign>/toolkit/` mount and from the
plugin, `<campaign>/re` in the `<campaign>/re/toolkit/` one, a subdirectory
of the git top level. `git diff` reports top-level-relative paths from any
cwd; `git ls-files` enumerates only the cwd's subtree and prints
cwd-relative names. Mixing the two reports an empty result that reads
like a pass.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)")


# What git takes from the environment in place of what a folder says. git
# sets these for a hook: a location given without its work tree makes the
# current directory the top level, another index makes every tracked file
# look untracked, and a switch on how a path is read makes git refuse the
# name it is asked about.
AMBIENT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
           "GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS",
           "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS")


def _environment():
    return {k: v for k, v in os.environ.items() if k not in AMBIENT}


def toplevel():
    """The git top level, or a refusal."""
    if state.INSIDE is None:
        # Whatever repository holds this file is not the one asked about.
        raise SystemExit(state.nowhere())
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                         cwd=state.INSIDE, env=_environment(),
                         capture_output=True, text=True)
    if top.returncode != 0:
        raise SystemExit(
            f"git rev-parse --show-toplevel failed (exit {top.returncode}) "
            f"in {state.INSIDE}:\n  {top.stderr.strip()}\n"
            "  Refusing to report: without a repository root every read "
            "comes back empty,\n  which is indistinguishable from a clean "
            "tree."
        )
    return top.stdout.strip()


def git(*args, cwd, ok=(0,), raw=False, stdin=None):
    """stdout, refusing when git failed. `raw` gives the bytes git wrote:
    text mode turns a lone carriage return into a line break, so a file
    read through it has more lines than git numbers.

    `--no-index` exits 1 for "there is a diff", and is the only caller
    that widens `ok`. `diff HEAD`, `ls-files`, `log` and `rev-parse` all
    exit 0 with output, so a non-zero status from those is a real failure.
    Discarded, it yields empty stdout, and a repository that cannot be
    read is then indistinguishable from one with nothing in it.
    """
    # The diff headers are parsed, so the shape a campaign's config can
    # give them is pinned rather than trusted. `quotePath=false` stops git
    # C-quoting a non-ASCII path; `header_path` still unquotes, because a
    # name holding a quote or a backslash is quoted whatever this says.
    #
    # The four prefix keys are pinned for a harder reason: each replaces
    # the `b/` that `header_path` reads, and a header it cannot read
    # yields no path, so every added line under it is dropped and the
    # report comes back **clean** — a campaign setting one is told its
    # tree has nothing in it. Measured on git 2.43, where `noprefix` and
    # `mnemonicPrefix` do exactly that and the suite binds both;
    # `srcPrefix` and `dstPrefix` arrive in 2.45 and are inert here, so
    # they are pinned unmeasured against the git that honours them.
    done = subprocess.run(["git",
                           "-c", "core.quotePath=false",
                           "-c", "diff.noprefix=false",
                           "-c", "diff.mnemonicPrefix=false",
                           "-c", "diff.srcPrefix=a/",
                           "-c", "diff.dstPrefix=b/",
                           *args],
                          cwd=cwd, input=stdin, env=_environment(),
                          capture_output=True, text=not raw)
    if done.returncode not in ok:
        raise SystemExit(
            "git %s failed (exit %d) in %s:\n  %s\n"
            "  Refusing to report: an empty read is indistinguishable from "
            "a clean tree." % (" ".join(args[:2]), done.returncode,
                               cwd,
                               (done.stderr.decode("utf-8", "replace")
                                if raw else done.stderr).strip())
        )
    return done.stdout


def header_path(line):
    """The file a `+++` line names, or None when it names no file.

    Every `+++` is consumed, not only the ones that parse: an unmatched
    header leaves the caller on the previous file, and the header itself
    begins with `+`, so it becomes an added line of that file. Two shapes
    reach this:

      `+++ /dev/null`   a deletion
      `+++ "b/..."`     git C-quotes a path that is not plain ASCII, and
                        appends a tab to one containing a space

    An unreadable header yields None and its lines are skipped rather than
    charged to the wrong file.
    """
    raw = line[4:]
    if raw.startswith('"'):
        try:
            body = raw[1:raw.rindex('"')]
            raw = (body.encode().decode("unicode_escape")
                   .encode("latin-1").decode("utf-8"))
        except (ValueError, UnicodeError):
            return None
    else:
        # git separates a path containing a space from the rest with a tab.
        raw = raw.split("\t", 1)[0]
    return raw[2:] if raw.startswith("b/") else None


def diff(rev, context=0, keep=None):
    """A revision's diff, or everything the working tree has that HEAD does
    not.

    Working-tree mode compares against **HEAD, not the index**, and folds
    in untracked files. Plain `git diff` is worktree-vs-index: blind to a
    file git has not been told about, and blind again once a change is
    fully staged — the state a pre-commit hook runs in. Both then print
    what a clean tree prints.

    Untracked files are diffed against `/dev/null` rather than staged with
    `add -N`, so reading cannot alter the index. `keep` filters them
    first; a binary it admits is still handed to git, which answers
    `Binary files ... differ` and emits no header.
    """
    top = toplevel()
    if rev:
        return git("diff", "-U%d" % context, rev + "^", rev, cwd=top)
    out = git("diff", "-U%d" % context, "HEAD", cwd=top)
    # -z because `ls-files` C-quotes a name that is not plain ASCII, and a
    # quoted name fails a caller's path test on its leading quote.
    untracked = git("ls-files", "--others", "--exclude-standard", "-z",
                    cwd=top).split("\0")
    for path in untracked:
        if not path or (keep is not None and not keep(path)):
            continue
        # A trailing slash is `ls-files` saying it will not enumerate what
        # is inside: an embedded git repository is one entry, and its files
        # are never listed. Diffing the directory exits 1 — the status that
        # otherwise means "there is a diff" — so read as a diff its
        # contents appear in no section of a report, neither checked nor
        # named as unchecked.
        #
        # A symlink to a directory is *not* this. It is listed without a
        # slash and its target's files are enumerated separately, so the
        # report is complete and its own exit 1 is left alone.
        if path.endswith("/"):
            raise SystemExit(
                f"{path} is a directory git lists but does not look "
                f"inside, in {top}.\n  Refusing to report: nothing here "
                "can read its files, and passing over it\n  would leave "
                "them out of both halves of the report.\n  Track it, "
                "ignore it, or remove the repository nested inside it.")
        # 1 is "there is a diff", which is the whole point of the call.
        out += git("diff", "--no-index", "-U%d" % context,
                   os.devnull, path, cwd=top, ok=(0, 1))
    return out


def ignored(folder):
    """`(names, why)`: the files under `folder` that git ignores, as
    absolute names, and why git could not say when it could not.

    Asked of the repository that holds the folder, found from the folder
    itself: a folder inside a submodule is the submodule's to answer for,
    and the repository above it refuses the question.

    A reason and not a refusal: a campaign that is not committed anywhere
    still has claims to check, and with nobody to ask what is ignored a
    caller reads every file, which reports too much and never too little.

    No name is given for a folder an ignore pattern names itself, where
    every file would be left out and nothing read reads as nothing wrong.
    A pattern that names a folder's contents (`shots/*`) does not name
    the folder, and its files are listed. Only untracked files are
    listed, so a tracked file is never among them, and git does not
    descend into a submodule or a nested repository.
    """
    real = os.path.realpath(str(folder))
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                             cwd=real, env=_environment(),
                             capture_output=True)
    except OSError as why:
        return set(), "git did not run: %s" % why.strerror
    if top.returncode != 0:
        said = top.stderr.decode("utf-8", "replace").strip().splitlines()
        return set(), said[0] if said else "git rev-parse failed"
    # Bytes throughout: a file name is whatever bytes the disk holds, and
    # `-z` is what makes git give and take them whole, unquoted.
    top = os.fsdecode(top.stdout).rstrip("\n")
    name = os.path.relpath(real, top)
    # Past the index, because one file forced into an ignored folder makes
    # git answer for that file and no longer for the folder. 1 is "not
    # ignored".
    if git("check-ignore", "--no-index", "-z", "--stdin", cwd=top,
           ok=(0, 1), raw=True, stdin=os.fsencode(name) + b"\0"):
        return set(), None
    names = git("ls-files", "--others", "--ignored", "--exclude-standard",
                "-z", "--", ":(literal)" + name, cwd=top, raw=True)
    return {os.path.join(top, os.fsdecode(n))
            for n in names.split(b"\0") if n}, None


def changed_files(rev):
    """Every path the diff covers, whatever the caller reads."""
    top = toplevel()
    # -z throughout: `--name-only` C-quotes a name holding a quote or a
    # backslash, and a quoted name fails a caller's path test on its
    # leading quote — so a file the caller did read would be counted as
    # one it did not, which is a false statement about its own coverage.
    if rev:
        names = git("diff", "--name-only", "-z", rev + "^", rev,
                    cwd=top).split("\0")
    else:
        names = git("diff", "--name-only", "-z", "HEAD", cwd=top).split("\0")
        names += git("ls-files", "--others", "--exclude-standard", "-z",
                     cwd=top).split("\0")
    return sorted({n for n in names if n})


def added_lines(rev, keep=None):
    """`{path: {line number}}` for every line the diff adds.

    Top-level-relative paths, because that is what `git diff` reports and
    what the headers here carry. A caller holding campaign-relative names
    resolves them against `toplevel()` rather than against its own root.

    A hunk header states the new file's starting line, and only added and
    context lines advance it — a removed line occupies no line number in
    the new file, so counting it walks every later number off by one.
    """
    out, path, lineno, heading = {}, None, 0, False
    for line in diff(rev, keep=keep).splitlines():
        # A header is recognised by its position, not by its shape. An
        # added line whose own text begins `++ ` renders as `+++ ` and
        # wears a header's shape exactly; read as one it yields no path,
        # and every later added line in that file is charged to nothing.
        # `diff --git` cannot be counterfeited the same way — a content
        # line carrying it renders with a `+` or `-` in front.
        if line.startswith("diff --git "):
            heading, path = True, None
            continue
        if heading:
            if line.startswith("+++ "):
                path = header_path(line)
                heading = False
            continue
        m = HUNK.match(line)
        if m:
            lineno = int(m.group(1))
            continue
        if line.startswith("-"):
            continue
        if path is not None and (keep is None or keep(path)):
            if line.startswith("+"):
                out.setdefault(path, set()).add(lineno)
        if line.startswith("+") or line.startswith(" "):
            lineno += 1
    return out
