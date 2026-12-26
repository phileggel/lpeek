#!/usr/bin/env python3
"""What a campaign depends on the emulator still doing.

    python3 tests/contract.py --tos /path/to/tos.img

Five claims, run against a ROM and a blank floppy with no game anywhere.
Each is something every instrument here assumes and none of them checks:
the debugger answers, the machine executes, a capture has real content, the
video base is where the registers say, and a pattern poked into screen
memory reads back through `grab_frame` at the right indices.

**Run it after a Hatari upgrade.** If the five hold, what a campaign
depends on did not move; if one fails, the campaign's next capture is
wrong in a way its own suite cannot see, because every fixture it owns was
recorded through the same assumption.

The last claim is the one that matters. Manufacture-state-and-read-back is
the whole method, and it is a loop: a poke that does not land, or a read
that does not see it, makes every captured frame a description of a
machine state that never existed.

**A blank formatted floppy, not an empty drive.** An ST with no disk never
reaches a desktop — TOS sits in its boot-sector retry over MFP GPIP bit 5
and the screen stays uniformly colour 0, so every capture is 32000 zero
bytes. That looks exactly like a broken capture and is not one, and
`--drive-a off` does not help.

Not part of the smoke suite, for the same reason `liveness.py` is not: it
needs a ROM this repository cannot ship. `liveness.py` answers a different
question — whether the debugger halts, which depends on stdin being a tty
— and this assumes that answer rather than re-deriving it.
"""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hatari  # noqa: E402
import screen  # noqa: E402

# TOS's 200 Hz timer counter. System, not a game's: it advances whenever
# the machine is executing at all, which is what makes it the cheapest
# possible witness that something is running.
TIMER = 0x4BA

# TOS's `_v_bas_ad`, the screen base it set. An independent witness to the
# same fact the shifter registers state, which is the only way to claim
# they agree: `base_of` reading the registers and a capture reading them
# again recompute one number and agree with themselves — the failure
# `hatari.base_of` names, where "the guard that is supposed to catch it
# recomputes the identical wrong number".
V_BAS_AD = 0x44E

# 16 bytes at the start of the bitmap: the first 32 pixels of row 0 with
# all four planes set, so those pixels must read back as index 15. Poking
# a whole frame would pass on a read that returned the poke's own buffer.
POKE = [0xFF] * 16
POKE_PIXELS = 32
POKE_INDEX = 15

# Distinct from a failure: nothing was checked, and nothing is wrong.
SKIPPED = 2


class Report:
    """Every claim named and counted, whichever way it went.

    A claim that is skipped silently reads exactly like one that held, and
    this file exists to be run when somebody already suspects the ground
    moved.
    """

    def __init__(self):
        self.bad = 0

    def claim(self, name, ok, detail=""):
        print(f"  {'ok  ' if ok else 'FAIL'}  {name}"
              f"{'  ' + detail if detail else ''}")
        if not ok:
            self.bad += 1
        return ok


def blank_disk(path):
    """A formatted, non-bootable 720K floppy, or None with a reason.

    Derived rather than tracked: it is 737280 bytes of nothing in
    particular, and a binary in the repository that a script can write is
    a binary somebody has to trust.
    """
    if path.exists():
        return path, None
    if not shutil.which("mkfs.vfat"):
        return None, ("mkfs.vfat not found — install dosfstools, or put a "
                      f"formatted 720K image at {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\0" * (1440 * 512))
    done = subprocess.run(["mkfs.vfat", "-F", "12", "-n", "BLANK",
                           "-S", "512", "-s", "2", "-h", "0", "-g", "2/9",
                           str(path)], capture_output=True, text=True)
    if done.returncode != 0:
        # Not `missing_ok=`, which is 3.8 and the floor here is 3.7 — a
        # stdlib call parses fine on both and fails only when run.
        if path.exists():
            path.unlink()
        return None, f"mkfs.vfat failed: {done.stderr.strip()}"
    return path, None


def peek(emu, address, length, name):
    """`length` bytes at `address`, big-endian, or None.

    Spooled through `_debugger_dir`, because the debugger splits its
    command line on whitespace and rejects a path holding a space. A read
    that fails that way comes back as a missing file, and a claim reading
    it reports the emulator as broken when only the scratch path was.
    """
    out = Path(emu._debugger_dir()) / name
    if out.exists():
        out.unlink()
    emu.savebin(str(out), address, length)
    for _ in range(40):
        if out.exists() and out.stat().st_size == length:
            return int.from_bytes(out.read_bytes(), "big")
        time.sleep(0.05)
    return None


class Vanished(Exception):
    """A claim took longer than `--patience` allows."""


def watchdog(seconds):
    """Arm a timer around the next claim, so an unbounded wait is a failure
    with a name.

    It is a backstop and nothing beneath it needs one: every wait a claim
    can enter carries a deadline of its own, and each is far shorter than
    `--patience`'s 120 seconds — `hatari.send` refuses after
    `hatari.SEND_TIMEOUT`, `pc()` after 4s, `peek` after 2s, `grab_frame`
    after 20s. What reaches this alarm is a `--patience` set below one of
    those, and a run that names the emulator gone is then naming the flag.

    Re-armed before each claim rather than set once around the run. A
    single alarm is a *whole-run budget*: it counts the boot wait and the
    deliberate sleep in claim 2, so a healthy emulator on a slow machine
    is reported gone, and having fired once it is spent.
    """
    def fired(_sig, _frame):
        raise Vanished(
            f"no answer to one read within {seconds}s — the emulator is "
            "gone, or wedged")
    signal.signal(signal.SIGALRM, fired)
    signal.alarm(seconds)


def measured(work):
    """`(ok, detail)` from `work`, or a failure carrying the reason.

    Several of these calls raise by design when the emulator does not
    answer — `grab_frame` after its own wait, `_video_base` when the
    registers cannot be read. Uncaught, the first one ends the run with a
    traceback and the claims below it are never reported at all, which
    reads exactly like a run that was never made: no verdict, no counts,
    and the operator is left to infer which half held.

    Both kinds of absent emulator reach this. One that has died refuses
    out of `hatari.send`, naming the fifo nothing is reading; one merely
    stopped still holds the fifo open, so the write lands and the read
    fails on its own deadline. Either way the claim carries the sentence,
    and `Vanished` — which the alarm alone raises — is passed through so
    the run stops rather than reporting four more claims nothing answered.
    """
    try:
        return work()
    except Vanished:
        raise
    except Exception as why:                     # noqa: BLE001
        return False, str(why)


def has_reader(fifo):
    """Whether anything is still holding the fifo open to read.

    Asked twice, and both times so that an emulator already gone is said
    rather than inferred. Before the first claim it names a ROM that died
    during boot, which is the common failure and deserves a sentence of
    its own. In the cleanup path it decides only whether a note is
    printed: `hatari.Emulator.quit` runs either way and is safe either way
    — it takes the refusal `send` raises over a fifo nothing reads, and
    reaps whatever `launch` started — but a run that said nothing would
    end without recording that the emulator had stopped answering.
    """
    try:
        os.close(os.open(str(fifo), os.O_WRONLY | os.O_NONBLOCK))
        return True
    except OSError:
        return False


def run(tos, scratch, boot, patience):
    report = Report()
    scratch = Path(scratch)
    disk, why = blank_disk(scratch / "contract-blank.st")
    if disk is None:
        # Absent apparatus skips and says so, the same contract every
        # other tool here keeps. Exiting non-zero would tell a justfile
        # that the emulator moved, when only a package is missing.
        print(f"  SKIP  every claim — {why}")
        return SKIPPED

    emu = hatari.Emulator(tos, scratch, disk_a=str(disk),
                          fifo=str(scratch / "contract-fifo"),
                          log=str(scratch / "contract-hatari.log"))
    print(f"hatari: {emu.version()}  ({emu.resolved()})")
    print(f"tos:    {tos}")
    print(f"disk:   {disk}")

    try:
        emu.launch()
        # Armed after the boot wait: the emulator is asked nothing during
        # it, so counting it measures the machine this runs on.
        time.sleep(boot)
        # Named before the first read rather than discovered inside it: a
        # ROM that dies during boot is the common case, and it deserves a
        # sentence rather than the watchdog's timeout.
        if not has_reader(emu.fifo):
            report.claim("the emulator survived boot", False,
                         "it created the fifo and stopped reading it")
            return 1

        # 1 — the debugger answers at all. Everything below is a debugger
        # read, so a failure here makes the rest unreadable rather than
        # false.
        watchdog(patience)
        try:
            pc = emu.pc()
            answered = report.claim("the debugger answers", pc is not None,
                                    f"pc ${pc:06X}" if pc else "")
        except Vanished:
            raise
        except Exception as why:                 # noqa: BLE001
            answered = report.claim("the debugger answers", False, str(why))
        if not answered:
            print("\n  nothing below can be read without it — stopping")
            return 1

        # 2 — the machine executes. Two reads a second apart; each stops it
        # briefly, so the delta under-counts and only the direction is
        # claimed. This is also the resume property: a machine that stayed
        # stopped after the first read would report no advance.
        watchdog(patience)

        def executes():
            a = peek(emu, TIMER, 4, "contract-timer.bin")
            time.sleep(1.0)
            b = peek(emu, TIMER, 4, "contract-timer.bin")
            # A read that produced nothing says the emulator did not
            # answer, which is not evidence about whether it executes —
            # and which read went quiet is the difference between a dead
            # debugger and one that stopped mid-claim.
            if a is None and b is None:
                return False, "the debugger answered neither read"
            if a is None or b is None:
                answered, quiet = (("second", "first") if a is None
                                   else ("first", "second"))
                return False, (f"the debugger answered the {answered} read "
                               f"but not the {quiet}")
            return b > a, f"${TIMER:X} {a} -> {b} over ~1s"

        report.claim("the machine executes, and resumes after a read",
                     *measured(executes))

        # 3 — a real frame. All-zero passes any "did a file appear" check
        # and is exactly what a machine with no boot disk hands back, so
        # the claim is about content.
        watchdog(patience)

        def content():
            pixels, _ = screen.load_idx(emu.grab_frame("contract-desktop"))
            distinct = len(set(pixels))
            return distinct > 1, f"{distinct} distinct indices"

        report.claim("a capture has content", *measured(content))

        # 4 — the video base is where the registers say. Claimed against
        # TOS's own `_v_bas_ad` rather than against itself: a base that is
        # merely nonzero passes while pointing 8K wrong, and claim 5 does
        # not catch that either, because the poke and the capture both go
        # through the same reading and a wrong base reads its own poke
        # back out of whatever RAM it landed in.
        watchdog(patience)
        # None until claim 4 establishes one. Initialised to an address,
        # this hands claim 5 a plausible-looking base that claim 4 has
        # just rejected — and $000000 is the exception-vector table, so
        # the poke lands there on a live machine.
        base = None

        def agrees():
            nonlocal base
            found = emu._video_base()
            told = peek(emu, V_BAS_AD, 4, "contract-vbas.bin")
            ok = found != 0 and found == told
            if ok:
                base = found
            return (ok, f"registers ${found:06X}, "
                    + (f"$44E ${told:06X}" if told is not None
                       else "$44E unreadable"))

        report.claim("the video base agrees with the registers",
                     *measured(agrees))

        # 5 — the poke/capture loop, which is the method itself.
        watchdog(patience)

        def reads_back():
            # Refused rather than attempted. With no established base the
            # poke and the capture agree on whatever number they both
            # recompute — at zero they read the poke straight back out of
            # low RAM and the loop reports `ok` having exercised neither
            # the screen nor the shifter.
            if base is None:
                return False, ("no base was established, so the loop was "
                               "not tested and nothing was written")
            emu.write_bytes(base, POKE)
            pixels, _ = screen.load_idx(emu.grab_frame("contract-poked"))
            got = set(pixels[:POKE_PIXELS])
            return (got == {POKE_INDEX},
                    f"first {POKE_PIXELS} pixels: {sorted(got)}")

        report.claim("a poke reads back through grab_frame",
                     *measured(reads_back))
    except Vanished as why:
        report.claim("the emulator kept answering", False, str(why))
        return 1
    finally:
        signal.alarm(0)
        # Always, whichever way the question goes. `quit` reaps what
        # `launch` started, and the run that most needs reaping is the one
        # whose emulator stopped answering — so a cleanup that skipped it
        # there would skip it exactly when it matters. The note is the
        # only thing the answer decides.
        if not has_reader(emu.fifo):
            print("  note  the emulator was gone before the quit")
        emu.quit()

    return 1 if report.bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tos", default=os.environ.get("TOS"),
                    help="a TOS or EmuTOS image; $TOS is the default")
    ap.add_argument("--scratch", default="/tmp",
                    help="where to put the disk, the fifo and the captures")
    ap.add_argument("--boot", type=float, default=10.0,
                    help="seconds to let the ROM reach a desktop")
    ap.add_argument("--patience", type=int, default=120,
                    help="seconds one read may take before the emulator "
                         "is called gone")
    args = ap.parse_args()

    if not args.tos:
        raise SystemExit("no TOS image: pass --tos, or set $TOS")
    if not Path(args.tos).is_file():
        raise SystemExit(f"no such TOS image: {args.tos}")

    bad = run(args.tos, args.scratch, args.boot, args.patience)
    if bad == SKIPPED:
        print("\nnothing was checked — the apparatus above is missing, "
              "and that is\nnot evidence either way about the emulator.")
        return 0
    print("\n" + ("what a campaign depends on did not move"
                  if not bad else
                  "the emulator no longer does what every instrument here "
                  "assumes.\nRe-derive before trusting a capture taken with "
                  "it."))
    return bad


if __name__ == "__main__":
    sys.exit(main())
