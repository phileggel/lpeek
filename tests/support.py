"""What every test file here needs, and nothing else.

The suite is a **floor, not a correctness suite**: it catches import
errors, path errors and state-resolution regressions — the failures that
would otherwise surface weeks later in whichever campaign ran next. It
does not check that a disassembly is right; only a campaign can.

Two rules, written down because a suite that breaks either reports
success over the thing it was watching:

- **A check consults the exit status *and* an expected substring.** An
  empty substring matches anything, so a check fed one prints `ok import
  screen` over a module raising `ImportError`, run after run.
- **A skip is counted and named.** A check that quietly does nothing
  reads exactly like a check that passed.

Every check prints `  ok    <name>` on one line, which is the shell
suite's format and what `gates/checkparity.py` reads from both while the
conversion is in flight.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
GATES = KIT / "gates"

# Titles as the user's list gives them, and what each search for one has
# to find.
SPELLED = "Star Port,Zog,Kip"
SPELLINGS = (("in capitals", "STAR PORT"),
             ("wrapped onto the next line", "STAR\nport"),
             ("hyphenated", "Star-Port"),
             ("joined by an underscore", "Star_Port"),
             ("with two spaces", "Star  Port"),
             ("in one word", "starport"),
             ("in a quote", "Star\n> port"),
             ("in bold", "Star **Port**"),
             ("with a dot", "star.port"),
             ("split unseen", "Star\u200bPort"),
             ("split unseen in a word", "St\u200bar Port"),
             ("with an accent", "Zo\u0308g"),
             ("in mathematical capitals", "\U0001d419\U0001d40e\U0001d406"),
             ("with a dotless i", "K\u0131p"))


def run(*args, cwd=None, env=None):
    """A tool, run the way a campaign runs it.

    `capture_output` rather than `check`: a refusal is a result here, and
    every caller reads the status itself.
    """
    return subprocess.run([str(a) for a in args], cwd=cwd and str(cwd),
                          env=env, capture_output=True,
                          text=True)


def python(*args, **kw):
    """`python3 <args>`, so a test never depends on which `python` is
    first on PATH."""
    return run(sys.executable, *args, **kw)


class Campaign:
    """A campaign checkout under test: where it is, and how to drive it."""

    def __init__(self, root, kit, state):
        self.root, self.kit, self.state = root, kit, state

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def append(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as handle:
            handle.write(text)
        return p

    def git(self, *args):
        return run("git", "-C", self.root, *args)

    def commit(self, subject):
        self.git("add", "-A")
        return run("git", "-C", self.root, "-c", "user.email=t@t",
                   "-c", "user.name=t", "commit", "-qm", subject)

    def tool(self, name, *args, env=None):
        """A tool as a campaign runs it, from the campaign root."""
        done = run(sys.executable, self.kit / name, *args, cwd=self.root,
                   env=env)
        return done, done.stdout + done.stderr


class Suite(unittest.TestCase):
    """A test case whose checks are named the way the report names them.

    Each check runs in its own `subTest`, so a failure reports and the
    ones after it still run — the shell `check()` never aborted its
    section either, and a converted suite that does would lose the
    coverage the report claims.
    """

    def check(self, name, want, out, status=0):
        """Assert `status` is 0 and `want` is in `out`, and say so.

        Both halves, always. `want` must be non-empty: a check that
        asserts nothing about the output passes over a traceback.
        """
        if not want:
            raise ValueError(
                f"check {name!r} has no expected substring — a check that "
                "asserts only an exit status passes over a wrong answer")
        with self.subTest(name):
            ok = status == 0 and want in out
            print(f"  {'ok   ' if ok else 'FAIL '} {name}", flush=True)
            if not ok:
                head = " ".join(out.splitlines()[:3])
                self.fail(f"wanted exit 0 and {want}\n"
                          f"        got    exit {status}: {head}")

    def skipped(self, name, why):
        """Counted and reported, never silent."""
        print(f"  SKIP  {name} — {why}", flush=True)

    def tmp(self):
        """A scratch directory that removes itself when the test ends.

        Per test rather than per run: a fixture one test mutates is a
        fixture the next one reads in a state nobody wrote down.
        """
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(d), True)
        return d

    def campaign(self, mount="flat", project=None, images=None,
                 verified="{}", git=True):
        """A throwaway campaign in one of the two documented mounts, or with
        none.

        `flat` is `<campaign>/toolkit/` and `nested` is
        `<campaign>/re/toolkit/`. The second is the one that catches path
        bugs: there the toolkit's parent is `<campaign>/re`, a
        *subdirectory* of the git top level, so anything derived from
        `__file__` locates the campaign and not the repository.

        `plugin` mounts nothing: the instruments stand in a folder of their
        own, as an installed plugin's do, and find the campaign from the
        working directory.

        A change touching git, paths or the filesystem is not finished
        until it has run in all three.
        """
        root = self.tmp()
        kit = {"flat": root / "toolkit", "nested": root / "re/toolkit",
               "plugin": self.tmp() / "lpeek/0.0.0"}[mount]
        kit.mkdir(parents=True)
        for f in KIT.glob("*.py"):
            shutil.copy(str(f), str(kit))
        shutil.copytree(str(KIT / "gates"), str(kit / "gates"))
        if mount == "plugin":
            shutil.copytree(str(KIT / ".claude-plugin"),
                            str(kit / ".claude-plugin"))
            shutil.copytree(str(KIT / "bin"), str(kit / "bin"))
            self.pin(root, "v" + self.version())
        state = root / "re"
        state.mkdir(exist_ok=True)
        if project is not None:
            (state / "project.json").write_text(project)
        if images is not None:
            (state / "images.json").write_text(images)
        if verified is not None:
            (state / "verified.json").write_text(verified)
        camp = Campaign(root, kit, state)
        if git:
            camp.git("init", "-q")
        return camp

    def version(self):
        manifest = KIT / ".claude-plugin" / "plugin.json"
        return json.loads(manifest.read_text())["version"]

    def pin(self, root, ref):
        """The campaign's settings, as `claude plugin marketplace add
        phileggel/lpeek@REF --scope project` writes them."""
        (root / ".claude").mkdir(exist_ok=True)
        (root / ".claude" / "settings.json").write_text(json.dumps(
            {"extraKnownMarketplaces": {"lpeek": {"source": {
                "source": "github", "repo": "phileggel/lpeek",
                "ref": ref}}}}))

    def refused(self, done):
        """`refused` or `printed`, for a check whose subject is a refusal.

        A refusal's own message is not the assertion — a tool that fails
        for an unrelated reason prints something too. The verdict token
        appears in nothing either tool emits, so neither arm can pass on
        the subject's own complaint.
        """
        return "refused" if done.returncode != 0 else "printed"
