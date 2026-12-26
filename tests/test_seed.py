"""The seed config, and the root the tools that read it derive."""

import shutil
import unittest

from support import KIT, Suite, python, run


class Seeded(Suite):

    def camp(self, mount):
        root = self.tmp()
        kit = root / mount
        kit.mkdir(parents=True)
        for f in KIT.glob("*.py"):
            shutil.copy(str(f), str(kit))
        shutil.copytree(str(KIT / "pylib"), str(kit / "pylib"))
        (root / "re").mkdir(exist_ok=True)
        (root / "src" / "game").mkdir(parents=True)
        (root / "src/game/a.rs").write_text("fn a() {}\n")
        run("git", "init", "-q", root)
        run("git", "-C", root, "symbolic-ref", "HEAD", "refs/heads/main")
        return root

    def config(self, root, body):
        (root / "re" / "project.json").write_text(body)

    def commit(self, root):
        run("git", "-C", root, "add", "-A")
        run("git", "-C", root, "-c", "user.email=t@t", "-c", "user.name=t",
            "commit", "-qm", "seed")


class TestSeedConfig(Seeded):
    """The seed config holds placeholders, so an unedited copy resolves to
    nothing and refuses on first use. A real layout there would be one
    campaign's, and a campaign that copied it without editing would scan a
    scope smaller than the file claims without being told."""

    def seeded(self):
        root = self.camp("re/toolkit")
        shutil.copy(str(KIT / "templates/project.json"),
                    str(root / "re" / "project.json"))
        self.commit(root)
        return root

    def test_citecheck_refuses_the_unedited_seed(self):
        root = self.seeded()
        got = python(root / "re/toolkit/citecheck.py", cwd=root)
        out = got.stdout + got.stderr
        if got.returncode == 0:
            v = "ACCEPTED-THE-UNEDITED-SEED"
        elif "no rule_paths entry exists" in out:
            v = "REFUSED"
        else:
            v = f"FAILED-DIFFERENTLY: {out}"
        self.check("the seed config refuses until a campaign edits it",
                   "REFUSED", v)

    def test_commentlint_refuses_the_same_seed(self):
        """A seed that makes one tool stop and the other print `ok` is
        worse than the layout it replaced: the campaign fixes the loud one
        and keeps the quiet one, and `commentlint --record` banks the empty
        scan as the ratchet floor.

        With `asm/` already decoded: a seed keeping one real glob would match there and
        report `ok` over `asm/` alone.
        """
        root = self.seeded()
        (root / "asm").mkdir(exist_ok=True)
        (root / "asm/boot.s").write_text(
            "; h\n nop\n; a\n; a\n; a\n; a\n; a\n nop\n")
        got = python(root / "re/toolkit/commentlint.py", cwd=root)
        out = got.stdout + got.stderr
        if got.returncode == 0:
            v = "REPORTED-OK-OVER-A-PARTIAL-SCOPE"
        elif "no comment_sources glob matches" in out:
            v = "REFUSED"
        else:
            v = f"FAILED-DIFFERENTLY: {out}"
        self.check("...and commentlint refuses the same seed, asm decoded "
                   "and all", "REFUSED", v)

    def test_one_matching_glob_is_enough(self):
        """A campaign may legitimately carry a pattern that is empty
        today, and refusing there would fail an ordinary clean run. The
        config is stated rather than inherited from the seed, which is all
        placeholders — a case leaning on the seed matching something
        breaks when the seed stops matching anything."""
        root = self.seeded()
        (root / "asm").mkdir(exist_ok=True)
        (root / "asm/boot.s").write_text(
            "; h\n nop\n; a\n; a\n; a\n; a\n; a\n nop\n")
        self.config(root,
                    '{"rule_paths": ["src/game/"], "comment_sources": '
                    '[["asm/*.s", [";"]], ["nowhere/*.rs", ["//"]]]}\n')
        got = python(root / "re/toolkit/commentlint.py", cwd=root)
        out = got.stdout + got.stderr
        self.check("...and runs when one glob matches, empty siblings and "
                   "all", "RAN",
                   "RAN" if got.returncode == 0 and "ok:" in out
                   else f"REFUSED-A-LIVE-SCOPE: {out}")


class TestRootDerivation(Seeded):
    """The root comes from `__file__`, not from where state resolved.

    These guard against a *state-derived* root: `state.DIR` is the
    campaign root itself in one branch, so `state.DIR.parent` climbs above
    the campaign and sweeps a sibling, and `RE_STATE` would move the
    scanned tree along with the state directory. Both shapes read as
    reasonable and neither is.
    """

    CONFIG = ('{"rule_paths":["asm/"],'
              '"comment_sources":[["**/*.s",[";"]]]}\n')
    BOOT = "; h\n nop\n; a\n; a\n; a\n; a\n; a\n nop\n"
    OTHER = "; h\n nop\n; z\n; z\n; z\n; z\n; z\n nop\n"

    def test_it_scans_its_own_campaign_not_a_sibling(self):
        import os
        root = self.tmp()
        kit = root / "campC" / "toolkit"
        kit.mkdir(parents=True)
        for f in KIT.glob("*.py"):
            shutil.copy(str(f), str(kit))
        (root / "campC/asm").mkdir(parents=True)
        (root / "campD/asm").mkdir(parents=True)
        (root / "apart").mkdir()
        (root / "campC/project.json").write_text(self.CONFIG)
        (root / "apart/project.json").write_text(self.CONFIG)
        (root / "campC/asm/boot.s").write_text(self.BOOT)
        (root / "campD/asm/other.s").write_text(self.OTHER)
        got = python(kit / "commentlint.py", "--list", cwd=root / "campC")
        out = got.stdout + got.stderr
        if "campD" in out:
            v = "SWEPT-A-SIBLING-CAMPAIGN"
        elif "asm/boot.s" in out:
            v = "STAYED-IN-THE-CAMPAIGN"
        else:
            v = f"FOUND-NOTHING: {out}"
        self.check("commentlint scans its own campaign, not a sibling",
                   "STAYED-IN-THE-CAMPAIGN", v)

        # A path printed as `campC/asm/boot.s` means the root climbed above
        # the campaign; relative to it the path is `asm/boot.s`. Matching
        # the suffix alone would pass either way.
        env = dict(os.environ, RE_STATE=str(root / "apart"))
        got = python(kit / "commentlint.py", "--list", cwd=root / "campC",
                     env=env)
        out = got.stdout + got.stderr
        if "campC/" in out:
            v = f"RE_STATE-MOVED-THE-SCAN: {out}"
        elif "asm/boot.s" in out:
            v = "SCAN-UNMOVED"
        else:
            v = f"FOUND-NOTHING: {out}"
        self.check("...and RE_STATE moves state, not the tree scanned",
                   "SCAN-UNMOVED", v)

    def test_a_campaign_directory_named_re(self):
        """The layout that separates "the toolkit is mounted under re/"
        from "the campaign is called re". The `re/` sibling exists in the
        first case and not the second; testing the parent's *name* alone
        climbs out of the campaign and sweeps its neighbours."""
        root = self.tmp()
        kit = root / "re" / "toolkit"
        kit.mkdir(parents=True)
        for f in KIT.glob("*.py"):
            shutil.copy(str(f), str(kit))
        (root / "re/re").mkdir(parents=True)
        (root / "re/asm").mkdir(parents=True)
        (root / "sibling/asm").mkdir(parents=True)
        (root / "re/re/project.json").write_text(self.CONFIG)
        (root / "re/asm/boot.s").write_text(self.BOOT)
        (root / "sibling/asm/evil.s").write_text(self.OTHER)
        got = python(kit / "commentlint.py", "--list", cwd=root / "re")
        out = got.stdout + got.stderr
        if "sibling/" in out:
            v = "CLIMBED-OUT-OF-A-CAMPAIGN-NAMED-re"
        elif "asm/boot.s" in out:
            v = "STAYED-IN-THE-CAMPAIGN"
        else:
            v = f"FOUND-NOTHING: {out}"
        self.check("commentlint handles a campaign directory named re",
                   "STAYED-IN-THE-CAMPAIGN", v)


if __name__ == "__main__":
    unittest.main()
