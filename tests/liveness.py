#!/usr/bin/env python3
"""Does the emulator stay stopped after a debugger command?

    python3 tests/liveness.py --tos /path/to/tos.img
    python3 tests/liveness.py --tos /path/to/tos.img --mode attached

The whole "manufacture state, don't play to it" method assumes an emulator
that halts: break, poke, read back, run one frame. It turns out that
depends on something nothing in this repository sets — whether Hatari's
**stdin is a tty**. With a pipe or /dev/null there is nowhere for the
debugger to prompt, so a breakpoint counts matches and emulation continues.

`hatari.py` never sets stdin, so it inherits the caller's. A driver run by
hand from a terminal halts; the same driver run from a script or a harness
does not, on the same Hatari and the same ROM. Both observations are
correct, which is why this measures rather than assumes.

Measured on 2.4.1 and 2.6.1, TOS 1.04 and EmuTOS 1.4 — identical in all
four. The version is not the variable; this asserts that, so the day it
stops being true something says so.

It also asserts `exectrace.PC` parses this build's cpu_disasm output. The
format is the emulator's to choose and has differed across builds, so the
smoke suite's canned log can only prove the shapes already known — a real
trace is what says the current build still emits one of them.

Needs a TOS image, which this repository cannot ship: its owner provides
one, and `--tos` or $TOS is how it gets here. That is also
why the smoke suite skips this rather than running it.
"""

import argparse
import os
import pty
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exectrace  # noqa: E402
import hatari  # noqa: E402
import memory  # noqa: E402

# OS system variables, not a game's: the 200 Hz counter, and the MFP
# Timer C vector whose handler increments it every 5 ms.
HZ200 = 0x4BA
TIMER_C_VECTOR = 0x114
# Below this the machine is stopped; a running ST gains ~200/s, and every
# configuration measured so far sits at 160-170 once savebin overhead is
# counted in the wall clock.
RUNNING = 20


class Attached(hatari.Emulator):
    """hatari.py's launch, with a pty on stdin and nothing else changed."""

    def launch(self, grab=False, sound=False):
        self.shots.mkdir(parents=True, exist_ok=True)
        if os.path.exists(self.fifo):
            os.unlink(self.fifo)
        master, slave = pty.openpty()
        self.master = master
        os.set_blocking(master, False)
        subprocess.Popen(
            ["hatari", "--tos", self.tos, "--machine", "st", "--memsize", "1",
             "--fast-boot", "on", "--sound", "off", "--cmd-fifo", self.fifo,
             "--screenshot-dir", str(self.shots), "--statusbar", "off",
             "--confirm-quit", "off"],
            stdin=slave,
            stdout=open(self.log, "w"), stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        for _ in range(100):
            if os.path.exists(self.fifo):
                return
            time.sleep(0.1)
        raise RuntimeError("hatari did not create the fifo")


def rate(emu, settle=1.0):
    """$4BA ticks per wall second, measured across two savebins."""
    start = time.time()
    before = memory.long(emu, HZ200)
    time.sleep(settle)
    return (memory.long(emu, HZ200) - before) / (time.time() - start)


def serviced(emu, scratch):
    """Does the fifo still answer? It does not while Hatari sits at a prompt."""
    probe = Path(scratch) / "liveness-probe.bin"
    if probe.exists():
        probe.unlink()
    emu.savebin(probe, HZ200, 4)
    for _ in range(15):
        time.sleep(0.2)
        if probe.exists() and probe.stat().st_size >= 4:
            return True
    return False


def capture_span(emu):
    """Emulated ticks across the three savebins grab_frame issues.

    Zero means a capture is atomic. Anything else is how far apart its
    three pieces were taken, which is what tears a moving screen.
    """
    scratch = Path(emu.shots)
    before = memory.long(emu, HZ200)
    emu.savebin(scratch / "vid.bin", 0xFF8200, 16)
    emu.savebin(scratch / "bmp.bin", 0x78000, 32000)
    emu.savebin(scratch / "pal.bin", 0xFF8240, 32)
    return memory.long(emu, HZ200) - before


def observe(mode, tos, scratch, boot):
    """(halts, findings) for one launch mode."""
    cls = Attached if mode == "attached" else hatari.Emulator
    emu = cls(tos=tos, shots_dir=f"{scratch}/shots-{mode}",
              fifo=f"{scratch}/fifo-{mode}", log=f"{scratch}/hatari-{mode}.log")
    emu.launch()
    time.sleep(boot)
    try:
        free = rate(emu)
        print(f"  {mode:<9} free-running          {free:7.1f}/s")
        if free < RUNNING:
            raise SystemExit(
                f"{mode}: the machine was not running before anything was "
                f"asked of it ({free:.1f}/s) — boot time too short?")

        # The trace line format is this build's to choose, and only a real
        # emulator can vouch that exectrace.PC still reads it: the smoke
        # suite's canned log proves the regex against the formats already
        # known, never against the one the next build emits.
        with exectrace.Window(emu) as window:
            time.sleep(0.5)
        pcs = window.addresses()
        print(f"  {mode:<9} cpu_disasm PCs        {len(pcs):7d}")
        if not pcs:
            raise SystemExit(
                f"{mode}: trace cpu_disasm produced no PC exectrace.PC "
                "can read — this build's line format is one it does not "
                "know")

        # A debugger command, and no `c`. PLAYBOOK says nothing advances.
        emu.debug("r")
        time.sleep(0.3)
        after_r = rate(emu)
        print(f"  {mode:<9} after `r`, no `c`     {after_r:7.1f}/s")

        vector = memory.long(emu, TIMER_C_VECTOR)
        emu.debug("a $%x" % vector)
        time.sleep(1.5)          # the handler runs every 5 ms
        halts = not serviced(emu, scratch)
        print(f"  {mode:<9} breakpoint on ${vector:06X}  "
              f"{'HALTS' if halts else 'does not halt'}")

        span = None
        if not halts:
            span = capture_span(emu)
            print(f"  {mode:<9} 3-savebin capture     +{span} ticks "
                  f"({span / 200:.2f}s emulated)")
        return halts, span
    finally:
        emu.quit()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tos", default=os.environ.get("TOS"),
                    help="a TOS or EmuTOS image; $TOS is the default")
    ap.add_argument("--mode", choices=("detached", "attached", "both"),
                    default="both")
    ap.add_argument("--scratch", default="/tmp", help="where to put scratch files")
    ap.add_argument("--boot", type=float, default=10.0,
                    help="seconds to let the ROM boot")
    args = ap.parse_args()

    if not args.tos:
        raise SystemExit("no TOS image: pass --tos, or set $TOS")
    if not Path(args.tos).is_file():
        raise SystemExit(f"no such TOS image: {args.tos}")

    modes = ("detached", "attached") if args.mode == "both" else (args.mode,)
    print(f"tos: {args.tos}")
    seen = {}
    for mode in modes:
        seen[mode] = observe(mode, args.tos, args.scratch, args.boot)
        print()

    # What the docs claim, and the only thing this file asserts.
    expected = {"detached": False, "attached": True}
    wrong = [f"{m}: expected {'a halt' if expected[m] else 'no halt'}, "
             f"got {'a halt' if seen[m][0] else 'no halt'}"
             for m in modes if seen[m][0] != expected[m]]
    if wrong:
        print("NOT as documented:")
        for line in wrong:
            print(f"  {line}")
        print("\nhatari.py, PLAYBOOK.md and this file disagree with the "
              "emulator. Re-derive before changing any of them.")
        return 1

    print("as documented: a tty on stdin is what makes the debugger halt")
    if seen.get("detached") and seen["detached"][1]:
        print(f"  and a detached capture still spans "
              f"{seen['detached'][1]} ticks — not atomic")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
