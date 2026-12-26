"""Where this project's reverse-engineering state lives.

lpeek is instruments and nothing else: every file in it serves another game
unchanged. What a campaign has *established* — which binaries
have a load address, which addresses a review confirmed, what this project
calls a game rule — is not an instrument, and does not belong here however
convenient it is to open a file beside the tool that reads it.

It lives in the campaign's `re/`, so that the instruments carry no project
state, and a tool holding a value it should be asking for is visible as an
import that is not this one.

The instruments of the installed plugin stand in no campaign, and take the
one that holds the working directory. A copy mounted in a campaign never
asks the working directory: its state directory is beside it, or is its
parent where the copy is under `re/`.

    RE_STATE=/somewhere citecheck    # override

Each candidate has to carry evidence that it is a campaign. Accepting the
parent directory of a copy on `is_dir()` alone is accepting every parent
that has ever existed: the last candidate becomes unreachable, a bare
clone resolves its state directory to whatever happens to sit above the
checkout, and `citecheck.py --record` writes a ledger there. Reads tolerate
a wrong answer; a write does not, so `path()` still answers anything and
`require()` is what a writer asks.
"""

import json
import os
from pathlib import Path
from shlex import quote

_HERE = Path(__file__).resolve().parent

# A directory named re/ is the documented mount and needs nothing in it — a
# campaign on its first day has no ledger yet. Anywhere else has to show one
# of these before it is treated as a campaign's state directory.
EVIDENCE = ("project.json", "verified.json", "images.json", "commentlint.json")


def pylib():
    """The folder that Capstone is imported from.

    The copy beside these files is a Linux x86-64 build. A machine that
    needs another keeps it in its own folder: an update of the plugin
    replaces everything here. Of another version it is refused: that one may
    decode an instruction in another way, and no listing would show it.
    """
    # `expanduser` leaves the `~` where there is no home folder to give.
    own = Path(os.path.expanduser("~/.local/share/lpeek/pylib"))
    if not (own / "capstone").is_dir():
        return str(_HERE / "pylib")
    mine, theirs = _capstone(_HERE / "pylib"), _capstone(own)
    if theirs != mine:
        raise SystemExit(
            f"Capstone in {own} is recorded as "
            f"{theirs or 'no version'}, and lpeek reads with {mine}.\n"
            "  To replace it:\n"
            f"    rm -r {quote(str(own))}\n"
            f"    pip install --target {quote(str(own))} capstone=={mine}")
    return str(own)


def _capstone(folder):
    """The version of the package in `folder`, from the name pip gives its
    record: the module gives itself the number of an older one."""
    return ", ".join(sorted(p.name[len("capstone-"):-len(".dist-info")]
                            for p in folder.glob("capstone-*.dist-info")))


def _mounted():
    """Whether these files stand in a campaign, by any of the shapes below.

    A repository around them is one too: `RE_STATE` can hold the state of a
    campaign that has no `re/`. An installed plugin stands in none.
    """
    parent = _HERE.parent
    return ((parent / "re").is_dir() or parent.name == "re"
            or (parent / ".git").exists()
            or any((parent / name).exists() for name in EVIDENCE))


def _around():
    """The campaign that holds the working directory, or None.

    A state file in its `re/` is what shows it: a folder that only happens
    to be called `re` is no campaign. The search ends at the repository the
    working directory is in, so that a project standing inside a campaign's
    folder is refused rather than read as that campaign.
    """
    here = Path.cwd()
    for folder in (here, *here.parents):
        if any((folder / "re" / name).exists() for name in EVIDENCE):
            return folder
        if (folder / ".git").exists():
            break
    return None


# The campaign the working directory gives, where no mount gives one.
AROUND = None if _mounted() else _around()

# A folder of the campaign, whose repository is the one to read. None where
# there is no campaign.
INSIDE = _HERE.parent if _mounted() else AROUND


def _install(tag):
    """The commands that put a version in place, whatever was there.

    Removed first, and not updated: a copy of `main` calls itself by the
    last version, so an update to that version finds nothing to do.
    """
    return (" from the campaign's folder, before the next session:\n"
            f"    claude plugin marketplace add phileggel/lpeek@{tag} "
            "--scope project\n"
            "    claude plugin uninstall lpeek@lpeek --scope project\n"
            "    claude plugin install lpeek@lpeek --scope project")


def _pinned(campaign):
    """Refuse unless these files are the version that the campaign pins.

    A campaign pins a version by the `ref` of the lpeek marketplace in its
    settings, and nothing installs it when that changes: `claude plugin
    update` itself answers that the old one is the latest. What an
    instrument reports moves with its version, so a report by another one
    than the campaign's commit names is a wrong answer that reads like a
    clean one.
    """
    manifest = _HERE / ".claude-plugin" / "plugin.json"
    mine = "v" + json.loads(manifest.read_text())["version"]
    where = campaign / ".claude" / "settings.json"
    try:
        pin = (json.loads(where.read_text())
               ["extraKnownMarketplaces"]["lpeek"]["source"]["ref"])
    except (OSError, ValueError, LookupError, TypeError) as why:
        raise SystemExit(
            f"{where} pins no version of lpeek ({type(why).__name__}: {why})."
            f"\n  This says it is {mine}. To pin that version,"
            + _install(mine))
    if pin != mine:
        raise SystemExit(
            f"this is lpeek {mine}, and {where} pins {pin}.\n"
            "  To install the version pinned," + _install(pin))


if AROUND:
    _pinned(AROUND)


def _locate():
    override = os.environ.get("RE_STATE")
    if override:
        return Path(override), True
    if AROUND:
        return AROUND / "re", True
    # Mounted at the root, so state is the sibling re/.
    candidate = _HERE.parent / "re"
    if candidate.is_dir():
        return candidate, True
    # Mounted under re/, so state is the parent. Being *named* re/ is itself
    # the evidence: a campaign on its first day has no state file yet, and
    # telling it to remount — when it is mounted exactly as documented — is
    # advice that cannot be followed, since the way out would be to create
    # the file that --record was being run to write.
    candidate = _HERE.parent
    if candidate.name == "re" or any(
            (candidate / name).exists() for name in EVIDENCE):
        return candidate, True
    # No campaign anywhere: a bare clone, or the smoke suite. Resolve inside
    # these files so a read finds nothing and a write cannot land outside it.
    return _HERE, False


DIR, FOUND = _locate()


def nowhere():
    """What an instrument says when there is no campaign to read."""
    return (f"no campaign found from {Path.cwd()}, nor around {_HERE}.\n"
            "  Run it from the campaign's folder, the one whose re/ holds "
            "project.json, or\n  from a folder below it. Refusing to read "
            "from a guess.")


def root():
    """The campaign root, which every path in its config is relative to.

    Not always the parent of these files: mounted under `re/`, that parent is a
    *subdirectory*, and a path taken from it silently matches nothing.
    Derived from `__file__` and nothing else — `DIR` is not the campaign's
    `re/` in every branch it resolves, and `RE_STATE` moves where state
    lives without moving the tree to scan.
    With no mount, it is the campaign that holds the working directory.

    Call it on use, never at import, for the reason `config` gives.
    """
    if INSIDE is None:
        raise SystemExit(nowhere())
    if AROUND:
        return AROUND
    if (_HERE.parent / "re").is_dir():
        # Beside `re/`. First, because a campaign may itself be named
        # `re`, where the name test below would climb out of it.
        return _HERE.parent
    if _HERE.parent.name == "re":
        # `RE_STATE` can hold the state of a campaign itself named `re`,
        # and only a state file here tells that from the mount under `re/`.
        # `RE_STATE` naming this directory says it is the state.
        if (os.environ.get("RE_STATE")
                and DIR.resolve() != _HERE.parent
                and not any((_HERE.parent / name).exists()
                            for name in EVIDENCE)):
            raise SystemExit(
                f"cannot tell whether {_HERE.parent} is the campaign or its "
                "state directory:\n  RE_STATE is set and it holds no state "
                "file. Refusing to read from a guess.\n"
                "  Unset RE_STATE, or put these files beside an re/ "
                "directory.")
        return _HERE.parent.parent
    return _HERE.parent


def path(name):
    """Where `name` would be. May not exist, and may be nowhere in particular."""
    return DIR / name


def _document():
    """The campaign's project.json as `(doc, where)`, or `(None, where)`.

    `None` is "no file", and nothing else. A file that exists and cannot be
    parsed refuses here for every key, mandatory or not: a reader that fell
    back to its built-in answer would report a smaller set than the
    campaign wrote, and a smaller set is the shape nothing downstream can
    tell from a correct one.
    """
    where = path("project.json")
    try:
        return json.loads(where.read_text()), where
    except FileNotFoundError:
        return None, where
    except (OSError, ValueError) as why:
        raise SystemExit(f"cannot read {where}:\n  {why}")


SHAPES = {list: "a list", dict: "an object", bool: "true or false"}


def _shaped(doc, key, where, shape=list):
    # A scalar written by hand is the silent shape: a string iterates into
    # characters, so the tool reading it gets nine entries that match
    # nothing rather than an error.
    if not isinstance(doc[key], shape):
        raise SystemExit(
            f"{where}: {key!r} must be {SHAPES[shape]}, not a "
            f"{type(doc[key]).__name__}.\n"
            "  See lpeek's README, `The campaign's project.json`."
        )
    return doc[key]


def config(key):
    """A required key from the campaign's project.json, or a refusal.

    One reader for every key: `citecheck` wants `rule_paths`,
    `commentlint` wants `comment_sources`, and two copies of this would be
    two answers to "what does a missing key mean". This module owns where a
    campaign's state is; which of its keys are mandatory is the same
    question.

    No defaults. A default here names a layout inside a consuming project,
    which the one rule forbids, and it is a branch with no consumer: every
    campaign states these keys, so a fallback is untested by construction.

    Call it on use, never at import. At import a refusal makes `import
    citecheck` fail in a bare clone, takes `invented.py` with it, and turns
    the suite's import check into a campaign check.
    """
    if not FOUND:
        raise SystemExit(nowhere())
    doc, where = _document()
    if doc is None:
        raise SystemExit(
            f"no campaign config at {where}.\n"
            f"  It must set {key!r}. See lpeek's README, "
            "`The campaign's project.json`."
        )
    if key not in doc:
        raise SystemExit(
            f"{where} has no {key!r}.\n"
            "  See lpeek's README, `The campaign's project.json`."
        )
    return _shaped(doc, key, where)


def optional(key, shape=list):
    """A key the format leaves optional: its list, or `[]` where it is absent.
    One the format makes an object is asked for with `shape=dict`, and one it
    makes a yes or a no with `shape=bool`, absent being the no.

    Absent is an answer here rather than a refusal, and that is what
    separates this door from `config`. The distinction is the *format's*,
    not a convenience: a key one campaign declares and the other does not
    has an empty case that carries every run of one of them, where a key
    every campaign states has a fallback no campaign reaches.

    What is present is held to `config`'s standard. Only absence is
    tolerated, so a campaign that wrote the key and got its shape wrong is
    told, rather than being read as a campaign that never wrote it.
    """
    doc, where = _document()
    if doc is None or key not in doc:
        return shape()
    return _shaped(doc, key, where, shape)


def require(name):
    """Where to write `name`. Refuses when there is no campaign to write to."""
    if not FOUND:
        raise SystemExit(
            f"{nowhere()}\n  Or set RE_STATE. Nothing was written to {name}."
        )
    # RE_STATE is taken on trust above, so this is where a typo in it lands.
    if not DIR.is_dir():
        raise SystemExit(f"state directory {DIR} does not exist")
    return DIR / name
