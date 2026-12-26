"""The oracle side, with no emulator and no ROM.

What these pin is arithmetic and command strings — a stale file returned
as a fresh dump, a trace window re-reading lines from before it opened, a
capture assembled from the wrong video buffer. None of it needs Hatari,
and all of it is where a wrong answer would come from.

Each test carries one check name, and a failed assertion becomes that
check's FAIL rather than an error with no name: the report is what
`gates/checkparity.py` reads, so a check that vanishes on failure is a
check that vanishes.
"""

import contextlib
import fcntl
import io
import os
import pathlib
import sys
import threading
import time
import unittest

from support import KIT, Suite

sys.path.insert(0, str(KIT))
import exectrace  # noqa: E402
import hatari  # noqa: E402
import memory  # noqa: E402
import statediff  # noqa: E402
from hatari import PNG_END  # noqa: E402

# A complete PNG as far as screenshot() is concerned: it waits for the
# IEND chunk, because a name and a nonzero size both appear before the
# file is finished.
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + b"IEND\xae\x42\x60\x82"


class Oracle(Suite):
    """Runs a body of assertions and reports it under one check name."""

    def setUp(self):
        """Undo the monkeypatching these tests do, whatever happens.

        `hatari.subprocess` and `memory.time` are the *shared* modules,
        not per-module copies, so patching `Popen` or `sleep` changes them
        for everything that runs afterwards — including the suite's own
        way of running a tool. In the shell suite each block was its own
        process and the damage could not travel; in one process it does,
        and it arrives as an unrelated test failing.
        """
        import subprocess
        import time
        self.addCleanup(setattr, subprocess, "Popen", subprocess.Popen)
        self.addCleanup(setattr, time, "sleep", time.sleep)

    def verdict(self, name, token, body):
        try:
            body()
            said, status = token, 0
        except AssertionError as why:
            said, status = str(why) or "assertion failed", 1
        self.check(name, token, said, status)


class TestHatariCommands(Oracle):
    """The command a method builds is checkable without an emulator:
    override `send()` and read what would have gone down the fifo.

    Not a substitute for a scripted session — it proves the string, not
    that Hatari accepts it — but the offsets are positional and a wrong
    one is silent, which is the case worth pinning.
    """

    def test_commands(self):
        self.verdict("hatari builds the commands its debugger documents",
                     "hatari commands ok", lambda: self.body(self.tmp()))

    def body(self, TMP):
        class Recorder(hatari.Emulator):
            def __init__(self):
                super().__init__(tos="/nonexistent.img",
                                 shots_dir=TMP / "shots")
                self.shots.mkdir(parents=True, exist_ok=True)
                self.sent = []
                self.writes = True
                self.armed_at_first_wait = None

            # How many breakpoints were armed the first time a wait began.
            # The order of `sent` cannot answer that: `_await` and
            # `_assemble` send nothing, so arming three then waiting three
            # produces exactly the same list as arming and waiting
            # alternately. What changes is *when* the first wait starts.
            def _await(self, want, condition, timeout):
                if self.armed_at_first_wait is None:
                    self.armed_at_first_wait = len(
                        [s for s in self.sent if " :file " in s])
                return super()._await(want, condition, timeout)

            def send(self, *lines):
                self.sent.extend(lines)
                # Stand in for the emulator: whatever path the command
                # names is the path that gets written. That is the
                # contract screenshot() depends on, so the fake honours it
                # and nothing else.
                for line in lines:
                    if (line.startswith("hatari-debug screenshot ")
                            and self.writes):
                        pathlib.Path(line.split(" ", 2)[2]).write_bytes(PNG)
                    # savebin <path> $addr $len — at the size asked for,
                    # so a short-read check is honest.
                    if line.startswith("hatari-debug savebin "):
                        _, path, _addr, ln = line.split()[1:]
                        pathlib.Path(path).write_bytes(
                            bytes(int(ln.lstrip("$"), 16)))
                    # A capture breakpoint: run its command file at once,
                    # which is what :trace :file does on hit.
                    if " :file " in line and getattr(self, "fires", False):
                        recipe = pathlib.Path(line.split(" :file ", 1)[1])
                        for cmd in recipe.read_text().splitlines():
                            if cmd.startswith("savebin"):
                                _, path, _a, ln = cmd.split()
                                pathlib.Path(path).write_bytes(
                                    bytes(int(ln.lstrip("$"), 16)))

        emu = Recorder()
        emu.symbols("game.sym")
        assert emu.sent[-1] == "hatari-debug symbols game.sym", emu.sent[-1]

        # A *relocated* title: text alone, formatted the way savebin writes
        # an address so one file speaks one dialect. A title dumped at a
        # fixed load address needs no offset and passing one would relocate
        # it twice.
        emu.symbols("game.sym", text=0x31C00)
        assert emu.sent[-1] == "hatari-debug symbols game.sym $31c00", \
            emu.sent[-1]
        emu.symbols("game.sym", text="TEXT", data="DATA", bss="BSS")
        assert emu.sent[-1] == \
            "hatari-debug symbols game.sym TEXT DATA BSS", emu.sent[-1]

        # Hatari reads them positionally, so a gap would silently make
        # `data` the text offset and land every symbol somewhere wrong.
        def refused(**offsets):
            try:
                emu.symbols("game.sym", **offsets)
            except ValueError as e:
                return str(e)
            raise AssertionError(f"a gap was accepted: {offsets!r}")

        # Both gap shapes: one missing before a given offset, and one
        # missing in the middle. The second is what a refactor of the
        # slice would break first.
        assert "text" in refused(data=1)
        assert "data" in refused(text=1, bss=1)
        # The message is the only thing telling a caller what to add, so it
        # has to name every gap and not just the first.
        both = refused(bss=1)
        assert "text" in both and "data" in both, both

        # The path is the contract: the deprecated form could not say
        # where its file went and had to glob for it.
        shot = emu.screenshot("frame01")
        assert shot == emu.shots / "frame01.png", shot
        assert emu.sent[-1] == f"hatari-debug screenshot {shot}", emu.sent[-1]

        # Polling is real, not an accident of a fake that writes
        # synchronously: make the file appear only after the third wait.
        waits = []

        def instant(_):
            waits.append(1)
            # Half-written first: a real name and a real size, but no
            # IEND. A torn PNG reported as a capture is a defect blamed on
            # the port.
            if len(waits) == 1:
                (emu.shots / "frame02.png").write_bytes(
                    b"\x89PNG\r\n\x1a\n" + b"\x00" * 40)
            if len(waits) == 3:
                (emu.shots / "frame02.png").write_bytes(PNG)

        emu.writes = False
        hatari.time.sleep = instant
        got = emu.screenshot("frame02")
        assert got == emu.shots / "frame02.png", got
        assert got.read_bytes().endswith(PNG_END), \
            "returned a half-written capture"
        assert len(waits) >= 3, waits

        # The case a fake cannot fake: a previous capture still on disk
        # must not come back as a fresh one.
        stale = emu.shots / "frame03.png"
        stale.write_bytes(b"\x89PNG stale" + PNG_END)
        try:
            emu.screenshot("frame03")
        except RuntimeError:
            pass
        else:
            raise AssertionError("a stale capture was returned as fresh")
        assert not stale.exists(), "the stale file survived"

        # Which Hatari runs is selectable: PATH by default, $HATARI or
        # exe= to pin an older build for reproducing a capture taken under
        # it. The default must stay bare `hatari`, so assert both ends.
        assert hatari.Emulator(tos="/x", shots_dir=TMP,
                               exe="/pinned/hatari").exe == "/pinned/hatari"
        assert hatari.Emulator(tos="/x", shots_dir=TMP).exe == \
            hatari.DEFAULT_EXE

        launched = []

        def fake_popen(args, **kw):
            # subprocess.run() goes through Popen too, so this also
            # intercepts the `--version` call inside launch().
            launched.append(args)
            if "--cmd-fifo" in args:
                pathlib.Path(
                    args[args.index("--cmd-fifo") + 1]).write_text("")

            class Started:
                returncode = 0
                args = None

                def communicate(self, *a, **k):
                    return ("", "")

                def poll(self):
                    return 0

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def kill(self):
                    pass

            started = Started()
            started.args = args
            return started

        hatari.subprocess.Popen = fake_popen
        pinned = hatari.Emulator(tos="/x.img", shots_dir=TMP / "shots",
                                 fifo=str(TMP / "fifo-sel"),
                                 log=str(TMP / "sel.log"),
                                 exe="/pinned/hatari")
        pinned.launch()
        argv = [a for a in launched if "--cmd-fifo" in a][-1]
        assert argv[0] == "/pinned/hatari", argv[0]
        # The log has to name the build that answered, not just the argv: a
        # capture that disagrees is otherwise indistinguishable from the
        # emulator changing underneath, which has happened unannounced.
        head = (TMP / "sel.log").read_text()
        assert "/pinned/hatari" in head, head
        assert "version unknown" in head, head

        emu.writes = True
        # A campaign checked out under a path with a space in it. The
        # debugger splits its command line on whitespace and rejects such
        # a path, so the command must name somewhere else and the file
        # still arrive at the asked path.
        spaced = Recorder()
        spaced.shots = TMP / "with space" / "shots"
        spaced.shots.mkdir(parents=True, exist_ok=True)
        got = spaced.screenshot("frame04")
        assert got == spaced.shots / "frame04.png", got
        assert got.exists(), "the file never arrived at the spaced path"
        commanded = spaced.sent[-1].split(" ", 2)[2]
        assert " " not in commanded, commanded
        # ...and the other spool, which `screenshot()` does not exercise.
        where = spaced._debugger_dir()
        assert " " not in str(where), where
        assert where.is_dir(), where
        # The unspaced case must NOT spool: sending the capture elsewhere
        # when the real directory is usable would leave every frame
        # outside the campaign.
        assert emu._debugger_dir() == emu.shots, \
            (emu._debugger_dir(), emu.shots)

        emu.quit()
        assert emu.sent[-1] == "hatari-debug quit", emu.sent[-1]
        assert not any("hatari-shortcut" in s for s in emu.sent), \
            "a deprecated form"

        # A breakpoint that carries its own command file is what makes a
        # frame atomic. `:trace` is load-bearing — without it the
        # breakpoint tries to enter a debugger with no terminal to prompt
        # on.
        want = emu._arm("cap", 0x78000, "VBL = 900")
        cmd = emu.sent[-1]
        assert cmd.startswith(
            "hatari-debug b VBL = 900 :once :trace :file "), cmd
        recipe = pathlib.Path(cmd.split(" :file ", 1)[1]).read_text()
        assert recipe.count("savebin") == 3, recipe
        assert ("$ff8200" in recipe and "$78000" in recipe
                and "$ff8240" in recipe), recipe
        # The palette dump runs two bytes past the sixteen registers so it
        # carries $FF8260, the shifter mode. A dump of $20 leaves the mode
        # unread and the resolution guard with nothing to judge.
        assert "$ff8240 $22" in recipe, recipe
        assert recipe.rstrip().endswith("\nc"), recipe

        # A base that moved between planning and taking means the bitmap
        # came from the wrong buffer; that must raise, not return a frame.
        for name, blob in (("regs.bin", bytes([0, 0x09, 0, 0x99, 0, 0x99])),
                           ("frame.bin", bytes(32000)),
                           ("pal.bin", bytes(34))):
            want[name].write_bytes(blob)
        try:
            emu._assemble(want, "cap", 0x78000)
        except RuntimeError as e:
            assert "wrong buffer" in str(e), e
        else:
            raise AssertionError("a moved video base was accepted")

        # $FF8205 is the video address COUNTER, which tracks the beam;
        # only $FF8201/03 are the base. A dump taken mid-scan must decode
        # to the same address as one at rest — otherwise the bitmap is
        # read shifted, and the guard cannot notice because it recomputes
        # the same wrong number.
        at_rest = bytes([0, 0x0F, 0, 0x80] + [0] * 12)
        mid_scan = bytes([0, 0x0F, 0, 0x80, 0, 0x0F, 0, 0x42] + [0] * 8)
        assert hatari.Emulator.base_of(at_rest) == 0x0F8000, \
            hex(hatari.Emulator.base_of(at_rest))
        assert hatari.Emulator.base_of(mid_scan) == 0x0F8000, \
            hex(hatari.Emulator.base_of(mid_scan))
        for blob in (at_rest, mid_scan):
            want["regs.bin"].write_bytes(blob)
            want["frame.bin"].write_bytes(bytes(32000))
            want["pal.bin"].write_bytes(bytes(34))
            emu._assemble(want, "base-probe", 0x0F8000)

        # screen.py reads four bitplanes at 320x200 and cannot tell that
        # from two planes or one, so a medium-res or mono capture is 64000
        # plausible indices that framediff will then judge. Each non-zero
        # mode must refuse, and low res must still pass — a guard that
        # refused everything would be invisible in a suite whose fixtures
        # are all zeros.
        want["regs.bin"].write_bytes(at_rest)
        want["frame.bin"].write_bytes(bytes(32000))
        for mode, word in ((1, "medium"), (2, "high"), (3, "an unknown")):
            want["pal.bin"].write_bytes(bytes(32) + bytes([mode, 0]))
            try:
                emu._assemble(want, "shift-probe", 0x0F8000)
            except RuntimeError as e:
                assert word in str(e) and "$FF8260" in str(e), (mode, e)
            else:
                raise AssertionError(f"mode {mode} converted as low res")
        # The high bits of $FF8260 are not the mode: only bits 0-1 select
        # it, and a guard reading the whole byte refuses a low-res screen
        # on a machine that sets any of them.
        want["pal.bin"].write_bytes(bytes(32) + bytes([0xFC, 0]))
        emu._assemble(want, "shift-probe", 0x0F8000)

        # grab_sequence must arm EVERY breakpoint before any of them
        # fires: arming one costs about half a second and the machine runs
        # 25 VBLs in that time, so a loop that armed them one at a time
        # would ask for frames already gone. Order is the only observable.
        emu.sent.clear()
        emu.fires = True
        frames = emu.grab_sequence("seq", (900, 901, 902))
        assert [v for v, _ in frames] == [900, 901, 902], frames
        armed = [s for s in emu.sent if " :file " in s]
        assert len(armed) == 3, emu.sent
        assert emu.armed_at_first_wait == 3, (
            f"the first wait began with {emu.armed_at_first_wait} of 3 "
            "breakpoints armed; arming one at a time asks for frames the "
            "machine has already run past")
        assert all(f"VBL = {v}" in a
                   for v, a in zip((900, 901, 902), armed)), armed


class TestOracleFakes(Oracle):
    """`memory.dump` and `exectrace.Window` each need one object with one
    or two attributes, not an emulator."""

    def test_fakes(self):
        self.verdict(
            "memory, exectrace and the capture size floor run without an "
            "emulator", "oracle fakes ok", lambda: self.body(self.tmp()))

    def body(self, TMP):
        # The poll is a real wait; without this the short-read case costs
        # twelve seconds to prove one raise.
        memory.time.sleep = lambda _seconds: None
        memory.SCRATCH = str(TMP / "scratch-memory.bin")

        class Savebin:
            """The whole surface memory.dump needs: one method that writes
            a file."""

            def __init__(self, short=0):
                self.asked = []
                self.short = short

            def savebin(self, path, address, length):
                self.asked.append((address, length))
                pathlib.Path(path).write_bytes(
                    bytes((address + i) & 0xFF
                          for i in range(length - self.short)))

        emu = Savebin()
        got = memory.dump(emu, 0x1000, 8)
        assert got == bytes((0x1000 + i) & 0xFF for i in range(8)), got
        assert emu.asked[-1] == (0x1000, 8), emu.asked
        assert memory.word(emu, 0x0102) == 0x0203
        assert memory.long(emu, 0x0100) == 0x00010203
        assert memory.byte(emu, 0x0041) == 0x41
        # The request, not the value: the fake's content ascends from the
        # address, so index [0] is the same byte whatever length was asked
        # for, and a byte reader that banked two or four would pass on the
        # value alone.
        assert emu.asked[-1] == (0x0041, 1), emu.asked

        target = TMP / "dumped.bin"
        assert memory.dump(emu, 0x2000, 4, out=target) == target.read_bytes()

        class Deferred:
            """savebin that writes nothing, the way the real one behaves.

            The debugger command returns before Hatari has written a byte,
            so the poll is what waits for it. A fake that writes *during*
            savebin cannot show the race at all: its file is already
            correct on the first poll, and every guard against a stale one
            passes whether it is there or not.
            """

            def __init__(self):
                self.polls = 0

            def savebin(self, path, address, length):
                self.path = pathlib.Path(path)
                self.wanted = (address, length)

            def land(self, _seconds):
                self.polls += 1
                if self.polls >= 2:
                    address, length = self.wanted
                    self.path.write_bytes(
                        bytes((address + i) & 0xFF for i in range(length)))

        # A longer file already at the path satisfies the size floor on
        # the first poll, so without the unlink the previous capture is
        # handed back as this one — silently, and longer than was asked.
        late = Deferred()
        memory.time.sleep = late.land
        pathlib.Path(memory.SCRATCH).write_bytes(b"\xEE" * 64)
        assert memory.dump(late, 0x3000, 4) == bytes([0, 1, 2, 3])
        memory.time.sleep = lambda _seconds: None

        # A savebin that never produces the full length must raise, not
        # return a short read the caller then decodes as records.
        try:
            memory.dump(Savebin(short=1), 0x4000, 8)
        except RuntimeError as e:
            assert "never produced" in str(e), e
        else:
            raise AssertionError("a short savebin was accepted as a dump")

        class Traced:
            """A .log path and a .trace(); Window asks for nothing else."""

            def __init__(self, log):
                self.log = str(log)
                self.traced = []

            def trace(self, what):
                self.traced.append(what)

        log = TMP / "trace.log"
        # The line shapes are the emulator's, not invented: the bare-PC
        # lines are copied from a Hatari 2.6.1 cpu_disasm log, and the
        # "prefix:" line is the older shape whose PC follows a ": ". The
        # == $-operands and the bracketed memory value are the mid-line
        # hex runs that must NOT be read as PCs — a fixture without them
        # proves the regex against nothing it could overmatch.
        log.write_text("00001000 4e71                     nop\n")
        tracer = Traced(log)
        with exectrace.Window(tracer) as window:
            with open(log, "a") as handle:
                handle.write(
                    "0000abcd 3800                     move.w d0,d4\n"
                    "0000abd0 4e75                     rts  == $00fc4258\n"
                    "prefix: 0000ff00 4ed0             jmp (a0) == $0000ff00 "
                    "[deadbeef]\n")
            seen = window.addresses()
        # The log is opened once and never truncated, so a window that read
        # from byte zero would report every address the session ever
        # executed as this window's.
        assert 0x1000 not in seen, sorted(hex(a) for a in seen)
        assert seen == {0xABCD, 0xABD0, 0xFF00}, sorted(hex(a) for a in seen)
        assert tracer.traced == ["cpu_disasm", "none"], tracer.traced
        assert window.addresses(0xAB00, 0xAC00) == {0xABCD, 0xABD0}
        # Two addresses three bytes apart are one routine; one 21252 bytes
        # away is not. A gap that joined them would report a single run
        # covering code the trace never reached.
        assert exectrace.runs(seen) == [(0xABCD, 0xABD0), (0xFF00, 0xFF00)]
        assert exectrace.runs({0x10, 0x30}) == [(0x10, 0x10), (0x30, 0x30)]
        assert exectrace.runs({0x10, 0x1C}) == [(0x10, 0x1C)]

        # The emulator's stdout flushes in blocks, so a window can open
        # while the log holds half a line — and the fragment's
        # continuation is an operand cut free of its `$`, wearing a whole
        # line's shape. The slice must begin at the next full line.
        log = TMP / "trace-midline.log"
        log.write_text("00001000 6100 0234                bsr.w #$0234 == $")
        tracer = Traced(log)
        with exectrace.Window(tracer) as window:
            with open(log, "a") as handle:
                handle.write("00dead00 (T)\n"
                             "0000cafe 4e71                     nop\n")
            seen = window.addresses()
        assert 0xDEAD00 not in seen, sorted(hex(a) for a in seen)
        assert seen == {0xCAFE}, sorted(hex(a) for a in seen)

        class Quiet(hatari.Emulator):
            def send(self, *lines):
                pass

        # The size floor, not existence: Hatari creates the file when it
        # opens it, so a capture that polls on the name alone reads a
        # partial frame and raises IndexError out of planar_to_indexed
        # with nothing naming the cause.
        quiet = Quiet(tos="/nonexistent.img", shots_dir=TMP / "quiet-shots")
        parts = TMP / "await-parts"
        parts.mkdir(parents=True, exist_ok=True)
        want = {n: parts / n for n in hatari.Emulator.SIZES}
        for name, size in hatari.Emulator.SIZES.items():
            want[name].write_bytes(bytes(size))
        quiet._await(want, "VBL = 1", 0.4)
        for name, size in hatari.Emulator.SIZES.items():
            want[name].write_bytes(bytes(size - 1))
            try:
                quiet._await(want, "VBL = 1", 0.4)
            except RuntimeError as e:
                assert "no capture after" in str(e), e
            else:
                raise AssertionError(
                    f"a short {name} was accepted as a capture")
            want[name].write_bytes(bytes(size))


class TestStatediff(Oracle):
    """statediff takes two byte strings and nothing else. What it carries
    is arithmetic: which record a byte belongs to, which offset inside it,
    and which spans are excluded — and "record 3, offset $1A" sends
    somebody to a field, so a wrong one is a wrong instruction."""

    def test_statediff(self):
        self.verdict("statediff reports the record and offset a reader "
                     "acts on", "statediff ok", self.body)

    def body(self):
        a = bytes([0, 1, 2, 3, 10, 11, 12, 13, 20, 21, 22, 23])
        b = bytes([0, 1, 9, 3, 10, 99, 12, 13, 20, 21, 22, 98])

        # Offsets are per record, not per file: byte 5 of the buffer is
        # offset 1 of record 1, and reporting it as 5 sends a reader to
        # the wrong field.
        assert statediff.records(a, b, 4) == [
            ("0", 2, 2, 9), ("1", 1, 11, 99), ("2", 3, 23, 98)]

        # The label is the caller's name where there is one and the index
        # where there is not — a names list shorter than the record count
        # must not drop the records past its end.
        assert statediff.records(a, b, 4, names=["globals"]) == [
            ("globals", 2, 2, 9), ("1", 1, 11, 99), ("2", 3, 23, 98)]

        # skip is (offset, length) within EVERY record, not an absolute
        # span.
        assert statediff.records(a, b, 4, skip=[(1, 2)]) == [("2", 3, 23, 98)]
        assert statediff.records(a, b, 4, skip=[(3, 1)]) == [
            ("0", 2, 2, 9), ("1", 1, 11, 99)]

        # A trailing partial record is not compared: a shorter side would
        # otherwise index past its own end.
        assert statediff.records(a, b[:10], 4) == [
            ("0", 2, 2, 9), ("1", 1, 11, 99)]
        assert statediff.records(a, b, 5) == [("0", 2, 2, 9), ("1", 0, 11, 99)]

        # flat reports absolute offsets, biased by base, for a region with
        # no record structure.
        assert statediff.flat(a, b) == [(2, 2, 9), (5, 11, 99), (11, 23, 98)]
        assert statediff.flat(a, b, base=0x1000) == [
            (0x1002, 2, 9), (0x1005, 11, 99), (0x100B, 23, 98)]
        assert statediff.flat(a, b, skip=[(5, 1)]) == [(2, 2, 9), (11, 23, 98)]
        assert statediff.flat(a, a) == []

        # report returns the count it printed a header for, and says
        # "identical" rather than nothing when there is no difference. It
        # reads both shapes: `flat`'s rows are one field shorter than
        # `records`', so a reader that unpacks a fixed four raises
        # ValueError on every flat diff ever passed to it.
        assert statediff.report("empty", []) == 0
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            assert statediff.report("three", statediff.records(a, b, 4)) == 3
            assert statediff.report(
                "flat", statediff.flat(a, b, base=0x1000)) == 3
            assert statediff.report(
                "capped", statediff.flat(a, b), limit=1) == 3
        shown = said.getvalue()
        assert "record      0  +$02" in shown, shown
        assert "offset $001002" in shown, shown
        assert "... 2 more" in shown, shown


class TestReap(Oracle):
    """What `launch` starts, `quit` ends — with a real child process.

    A stub that records `terminate()` proves the call was made and not that
    anything died, which is the entire claim: a Hatari stopped at a modal
    error takes the quit command off the fifo and goes on running. So the
    child here is a real process that ignores everything it is sent, and
    what is asserted is that it is gone.
    """

    def test_quit_reaps(self):
        self.verdict("quit ends an emulator that ignores the command",
                     "reaped the survivor", lambda: self.reaps(self.tmp()))

    def test_failed_launch_reaps(self):
        self.verdict("a launch that never sees its fifo leaves nothing behind",
                     "failed launch cleaned up",
                     lambda: self.failed(self.tmp()))

    def test_quit_without_launch(self):
        self.verdict("quit is harmless where nothing was launched",
                     "no child to reap", lambda: self.unlaunched(self.tmp()))

    def stub(self, TMP, make_fifo=True):
        """`launch` wired to a real process that outlives its instructions.

        Returns the emulator and a callable answering whether the child is
        still up, asked of the operating system rather than of the handle.
        """
        started = []

        def fake_popen(args, **kw):
            if "--cmd-fifo" not in args:
                # subprocess.run() for `--version` comes through here too.
                return real_popen(args, **kw)
            if make_fifo:
                os.mkfifo(args[args.index("--cmd-fifo") + 1])
            kw.pop("stdout", None)
            kw.pop("stderr", None)
            child = real_popen(
                [sys.executable, "-c",
                 "import signal, time\n"
                 "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                 "time.sleep(300)"],
                **kw)
            started.append(child)
            return child

        real_popen = hatari.subprocess.Popen
        hatari.subprocess.Popen = fake_popen
        emu = hatari.Emulator(tos="/x.img", shots_dir=TMP / "shots",
                              fifo=str(TMP / "reap-fifo"),
                              log=str(TMP / "reap.log"))

        def up():
            if not started:
                return False
            child = started[0]
            # `poll` alone answers about a handle; this asks the system,
            # which is what "left an emulator behind" means.
            return os.path.isdir("/proc/%d" % child.pid) and child.poll() is None

        self.addCleanup(self.cleanup, started)
        return emu, up, started

    def cleanup(self, started):
        for child in started:
            try:
                child.kill()
                child.wait(timeout=5)
            except Exception:                        # noqa: BLE001
                pass

    def reaps(self, TMP):
        # SIGTERM is ignored by the child, so the reap only ends where it
        # escalates: the whole point is that asking politely is not enough.
        emu, up, started = self.stub(TMP)
        emu.launch()
        assert up(), "the stub child never started"
        drained = []

        def reader():
            with open(emu.fifo) as f:
                drained.append(f.read())

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        # Shortened so the check costs a second rather than ten. What is
        # under test is the escalation, not the size of the number: the
        # child ignores SIGTERM, so a reap that stopped at `terminate`
        # leaves it up whatever the wait was.
        self.patched("QUIT_TIMEOUT", 0.5)
        began = time.time()
        emu.quit()
        assert not up(), (
            "the emulator was still running %.1fs after quit()"
            % (time.time() - began))
        assert emu.proc is None, emu.proc

    def failed(self, TMP):
        emu, up, started = self.stub(TMP, make_fifo=False)
        # The fifo poll is 100 x 0.1s and none of that wait is the subject,
        # nor are the two the reap spends escalating past an ignored TERM.
        self.patched_sleep()
        self.patched("QUIT_TIMEOUT", 0.5)
        try:
            emu.launch()
        except RuntimeError as why:
            assert "fifo" in str(why), why
        else:
            raise AssertionError("launch returned with no fifo")
        assert not up(), "a launch that failed left its emulator running"

    def unlaunched(self, TMP):
        emu = hatari.Emulator(tos="/x.img", shots_dir=TMP / "shots",
                              fifo=str(TMP / "never"), log=str(TMP / "never.log"))
        assert emu.proc is None
        # No fifo, so `send` refuses and `quit` has to swallow it: a quit
        # over an emulator that is not there is the goal already met.
        emu.quit()

    def patched(self, name, value):
        was = getattr(hatari, name)
        self.addCleanup(setattr, hatari, name, was)
        setattr(hatari, name, value)

    def patched_sleep(self):
        import time as clock
        was = clock.sleep
        self.addCleanup(setattr, clock, "sleep", was)
        clock.sleep = lambda _s: None


class TestFifoBound(Oracle):
    """`send()` against a fifo, with no Hatari anywhere.

    A real fifo and a real reader thread: the wait being bounded is a
    property of the open, and a fake `send` cannot exercise the one line
    that does it. Three readers — present, absent, and one that lets go
    and comes back — which are the three states a driver meets.
    """

    def test_reader_present(self):
        self.verdict("send returns while something is reading the fifo",
                     "fifo write delivered", lambda: self.present(self.tmp()))

    def test_no_reader(self):
        self.verdict("send refuses a fifo nothing is reading",
                     "fifo refusal bounded", lambda: self.absent(self.tmp()))

    BULK = "send delivers a batch larger than the pipe buffer"

    def test_bulk_batch(self):
        # The capacity is read before `verdict`, never inside it: a body
        # that skips and returns raises nothing, and `verdict` reads
        # "raised nothing" as the check passing — so the same name would
        # print SKIP and then ok, and `gates/checkparity.py` reads the ok.
        TMP = self.tmp()
        emu, rd = self.bulk_pipe(TMP)
        capacity = self.pipe_capacity(rd)
        if capacity is None:
            self.skipped(self.BULK,
                         "this platform does not report a pipe capacity")
            return
        self.verdict(self.BULK, "fifo bulk batch whole",
                     lambda: self.bulk(emu, rd, capacity))

    def test_reader_reopens(self):
        self.verdict("send waits out a reader that closes and reopens",
                     "fifo reopen ridden out", lambda: self.reopen(self.tmp()))

    def sent(self, emu, *lines):
        """`emu.send`, with a refusal turned into a named failure.

        `verdict` converts an AssertionError into this check's FAIL and
        lets anything else through as an unnamed error — and an error
        prints no check name at all, so the name disappears from the
        report `gates/checkparity.py` reads. Every way `send` can fail over
        a fifo that IS being read is one of these checks going wrong, so
        all of them are caught: a refusal is a RuntimeError, and a write
        that will not complete is an OSError.
        """
        try:
            emu.send(*lines)
        except Exception as why:                     # noqa: BLE001
            raise AssertionError("send failed over a fifo that was read: "
                                 "%s: %s" % (type(why).__name__, why))

    # Every reader below is a daemon. One that fails leaves its thread
    # blocked in `open` for a writer that is not coming, and a non-daemon
    # thread is joined at interpreter shutdown — so the run prints its
    # FAIL and then hangs for ever, which is the failure this whole class
    # is about, moved from the tool into the fixture.

    def emulator(self, TMP, name):
        fifo = TMP / name
        os.mkfifo(str(fifo))
        return hatari.Emulator(tos="/nonexistent.img", shots_dir=TMP / "shots",
                               fifo=str(fifo), log=str(TMP / "log")), fifo

    def present(self, TMP):
        emu, fifo = self.emulator(TMP, "live")
        got = []

        def reader():
            with open(str(fifo)) as f:
                got.append(f.read())

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        self.sent(emu, "hatari-debug r", "hatari-debug quit")
        t.join(10)
        assert not t.is_alive(), "the reader never saw the batch"
        assert got == ["hatari-debug r\nhatari-debug quit\n"], got

    def absent(self, TMP):
        """Sent from a thread, so an unbounded wait is a failure.

        Called straight, a `send` that went back to blocking would hang the
        suite instead of failing it — and a hung suite reports nothing at
        all, which is the shape this whole entry is about.
        """
        emu, _ = self.emulator(TMP, "dead")
        out = []

        def attempt():
            try:
                emu.send("hatari-debug r")
                out.append(("returned", None))
            except Exception as why:                 # noqa: BLE001
                out.append((type(why).__name__, str(why)))

        t = threading.Thread(target=attempt, daemon=True)
        began = time.time()
        t.start()
        # Bounded, which is the whole point, and generously: what is
        # asserted is that the wait ends, not that the machine is fast.
        t.join(hatari.SEND_TIMEOUT * 5)
        assert not t.is_alive(), (
            "send was still waiting on a fifo with no reader after %.1fs"
            % (time.time() - began))
        kind, said = out[0]
        assert kind == "RuntimeError", out
        # The emulator, not the command: a driver told which command it was
        # on goes looking at the command.
        assert "hatari" in said, said
        assert "hatari-debug r" not in said, said

    def bulk_pipe(self, TMP):
        """An emulator, and the read end of its fifo held open.

        Held for the whole check, and it is the reader. Capacity belongs to
        the pipe behind the fifo, and that pipe is torn down and remade
        when the last descriptor on it closes — so a size set through a
        probe that is then closed is a size set on nothing.
        """
        emu, fifo = self.emulator(TMP, "bulk")
        rd = os.open(str(fifo), os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close, rd)
        os.set_blocking(rd, True)
        return emu, rd

    def bulk(self, emu, rd, capacity):
        """A batch bigger than the pipe buffer, against a reader that waits.

        What binds the blocking write. Every other batch here is tens of
        bytes and fits the pipe whole, so a non-blocking descriptor
        delivers them identically and the line that clears O_NONBLOCK
        could be deleted with all three still green. Past the buffer the
        two stop agreeing: the write has to wait for the reader to drain,
        which is a wait and not a failure.

        The size is **read off the pipe**, never assumed. A batch fixed at
        70K binds on a host whose capacity is the usual 65536 and silently
        stops binding on one where it is larger — passing for the reason
        the check exists to reject, which is the failure a fixture cannot
        report about itself.
        """
        # Comfortably past it, in as few lines as possible: `send` pauses
        # 0.02s per line for the reader to drain, so the same volume in
        # short lines costs the suite whole seconds of sleeping.
        wide = 1000
        lines = ["%04d %s" % (i, "x" * wide)
                 for i in range(capacity // wide + 5)]
        want = "".join(line + "\n" for line in lines)
        assert len(want) > capacity, (len(want), capacity)
        got = []

        def reader():
            # Not drained on arrival: the buffer has to fill for the
            # writer to meet the wait this check is about.
            time.sleep(0.5)
            buf = b""
            while len(buf) < len(want):
                chunk = os.read(rd, 65536)
                if not chunk:
                    break
                buf += chunk
            got.append(buf.decode())

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        try:
            self.sent(emu, *lines)
        finally:
            # Joined before cleanup can close the descriptor this reader
            # holds. A thread left inside `os.read` on a freed fd gets
            # EBADF, and the number is free for a later check's `open` to
            # be handed while this one is still looping on it.
            t.join(30)
        assert not t.is_alive(), "the reader never finished the batch"
        assert got == [want], (
            "%d bytes of %d arrived through a pipe holding %d"
            % (len(got[0]) if got else 0, len(want), capacity))

    # Linux's F_SETPIPE_SZ and F_GETPIPE_SZ. Spelled as numbers because
    # `fcntl` did not name them until 3.10 and the floor here is 3.7 — the
    # named form parses on both and raises AttributeError only when run.
    SETPIPE_SZ, GETPIPE_SZ = 1031, 1032

    def pipe_capacity(self, fd):
        """How many bytes the pipe holds, shrunk first, or None.

        Shrinking is what keeps the batch small: unprivileged processes may
        always reduce a pipe to one page, and a check that had to outgrow a
        megabyte would spend a minute of the suite's time doing it.
        """
        try:
            fcntl.fcntl(fd, self.SETPIPE_SZ, 4096)
        except OSError:
            pass                      # not permitted here; the size read
        try:                          # back below is still the true one
            return fcntl.fcntl(fd, self.GETPIPE_SZ)
        except (OSError, ValueError):
            return None

    def reopen(self, TMP):
        """A reader gone for longer than one retry, then back.

        The gap is deliberate and is what makes the retry bind: with the
        reader merely slow every open would succeed first time and the
        loop would never run. Absent for 300ms, the first open answers
        ENXIO and the send arrives only because it tried again.
        """
        emu, fifo = self.emulator(TMP, "flapping")
        got = []

        def reader():
            with open(str(fifo)) as f:
                got.append(f.read())
            time.sleep(0.3)
            with open(str(fifo)) as f:
                got.append(f.read())

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        self.sent(emu, "first")
        # Inside the gap the reader is between opens, so this send is the
        # one that has to ride ENXIO out.
        self.sent(emu, "second")
        t.join(10)
        assert not t.is_alive(), "the reader never saw the second batch"
        assert got == ["first\n", "second\n"], got


if __name__ == "__main__":
    unittest.main()
