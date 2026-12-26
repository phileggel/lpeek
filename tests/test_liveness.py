"""The one check that needs a real emulator."""

import os
import shutil
import unittest

from support import KIT, Suite, python


class TestLiveness(Suite):
    """Opt-in: it needs a real emulator, a display and a TOS image this
    repository cannot ship. Skipped rather than silently absent, because
    the assumption it pins — that a debugger command stops the machine —
    is one PLAYBOOK's whole method rests on, and it is false for a
    detached Hatari.

        TOS=/path/to/tos.rom python3 -m unittest ...
    """

    def test_the_debugger_halts_only_with_a_tty(self):
        tos = os.environ.get("TOS")
        if not tos:
            self.skipped("liveness", "set TOS=/path/to/tos.img to run it "
                                     "(needs a ROM and a display)")
        elif not shutil.which("hatari"):
            self.skipped("liveness", "hatari not on PATH")
        elif not os.environ.get("DISPLAY"):
            self.skipped("liveness", "no DISPLAY — hatari needs one")
        else:
            got = python(KIT / "tests" / "liveness.py", "--tos", tos,
                         "--scratch", self.tmp())
            self.check("liveness",
                       "as documented", got.stdout + got.stderr,
                       got.returncode)


if __name__ == "__main__":
    unittest.main()
