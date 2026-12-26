"""The seed config, and the root the tools that read it derive."""

import unittest

from support import KIT, Suite


class TestSeedConfig(Suite):
    """The seed config holds placeholders, so an unedited copy resolves to
    nothing and refuses on first use. A real layout there would be one
    campaign's, and a campaign that copied it without editing would scan a
    scope smaller than the file claims without being told."""

    def seeded(self):
        camp = self.campaign((KIT / "templates/project.json").read_text())
        camp.write("src/game/a.rs", "fn a() {}\n")
        camp.commit("seed")
        return camp

    def test_citecheck_refuses_the_unedited_seed(self):
        camp = self.seeded()
        got, out = camp.tool("citecheck.py")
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
        camp = self.seeded()
        camp.write(
            "asm/boot.s",
            "; h\n nop\n; a\n; a\n; a\n; a\n; a\n nop\n")
        got, out = camp.tool("commentlint.py")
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
        camp = self.seeded()
        camp.write(
            "asm/boot.s",
            "; h\n nop\n; a\n; a\n; a\n; a\n; a\n nop\n")
        (camp.state / "project.json").write_text(
                    '{"rule_paths": ["src/game/"], "comment_sources": '
                    '[["asm/*.s", [";"]], ["nowhere/*.rs", ["//"]]]}\n')
        got, out = camp.tool("commentlint.py")
        self.check("...and runs when one glob matches, empty siblings and "
                   "all", "RAN",
                   "RAN" if got.returncode == 0 and "ok:" in out
                   else f"REFUSED-A-LIVE-SCOPE: {out}")


class TestRootDerivation(Suite):
    """The tree that is scanned is the campaign's, and not a folder above it:
    that one holds its neighbours too."""

    CONFIG = ('{"rule_paths":["asm/"],'
              '"comment_sources":[["**/*.s",[";"]]]}\n')
    BOOT = "; h\n nop\n; a\n; a\n; a\n; a\n; a\n nop\n"
    OTHER = "; h\n nop\n; z\n; z\n; z\n; z\n; z\n nop\n"

    def scanned(self, name):
        """What commentlint lists of a campaign of this name, beside another
        folder with as much to say."""
        root = self.tmp()
        camp = self.campaign(self.CONFIG, at=root / name)
        camp.write("asm/boot.s", self.BOOT)
        (root / "sibling/asm").mkdir(parents=True)
        (root / "sibling/asm/other.s").write_text(self.OTHER)
        _, out = camp.tool("commentlint.py", "--list")
        if "other.s" in out:
            return "SWEPT-A-SIBLING"
        # Relative to the campaign, or the root climbed above it.
        if "asm/boot.s" in out and f"{name}/asm" not in out:
            return "STAYED-IN-THE-CAMPAIGN"
        return f"FOUND-NOTHING: {out}"

    def test_it_scans_its_own_campaign_not_a_sibling(self):
        self.check("commentlint scans its own campaign, not a sibling",
                   "STAYED-IN-THE-CAMPAIGN", self.scanned("camp"))

    def test_a_campaign_directory_named_re(self):
        """A campaign may itself be called `re`, and hold its own `re/`."""
        self.check("commentlint handles a campaign directory named re",
                   "STAYED-IN-THE-CAMPAIGN", self.scanned("re"))


if __name__ == "__main__":
    unittest.main()
