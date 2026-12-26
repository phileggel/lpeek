#!/usr/bin/env python3
"""Execution coverage from Hatari's instruction trace.

Hatari's *profiler* cannot be read back over the command FIFO. `profile on`
sent that way does enable it, but a `profile save` sent the same way always
reports "0 (of active 0) CPU addresses" while collection is demonstrably
live. Any `hatari-debug` command also discards what has been collected so
far — the keypress, shortcut and option families do not — and whether that
is what the read reports is undetermined. Hatari's `trace
cpu_disasm` has no such problem — every executed instruction is logged,
with the program counter opening the line: bare in current builds
(measured on 2.6.1), after a ": "-terminated prefix in older ones, and
both shapes are read. That makes it the working
route to execution coverage, which is what reaches code static disassembly
cannot: handlers installed into variables at runtime, and computed jumps.

Volume is the cost: roughly 250k lines per emulated second. Trace in short
windows around one action.
"""

import re
from pathlib import Path

# Anchored to the line structure, not to a delimiter alone: a mid-line hex
# run in the disassembly text is an operand ($-prefixed) or a memory value
# (bracketed), and neither sits at the start of a line or directly after a
# ": " prefix. Measured over a 476k-line 2.6.1 log: the ": " arm fires
# zero times there, so it reads only the older builds it exists for.
PC = re.compile(r"(?:^|: )([0-9a-f]{8}) ", re.M)


class Window:
    """Records the log's size on entry so only new lines are parsed.

    No debugger command may run while a window is open. The debugger's
    `d` and `r` render through the same disassembler as the trace, so
    their lines are byte-identical to executed instructions and no
    pattern can tell the two apart — addresses a `d` merely read ahead
    of execution would count as coverage.
    """

    def __init__(self, emulator, what="cpu_disasm"):
        self.emu = emulator
        self.what = what
        self.log = Path(emulator.log)
        self.start = 0

    def __enter__(self):
        self.start = self.log.stat().st_size
        self.emu.trace(self.what)
        return self

    def __exit__(self, *exc):
        self.emu.trace("none")
        return False

    def text(self):
        # Sliced as bytes, because `start` is a byte count from stat() and
        # a decoded string's indices drift past any byte the decoder had
        # to replace. The emulator's stdout flushes in blocks, not lines,
        # so the offset can land inside a line — and the tail of a split
        # line wears a whole line's shape, an operand cut free of its `$`
        # reading as an executed PC. The byte before the offset says
        # whether it is a line start; when it is not, everything up to the
        # next newline belongs to the line the pre-window log began.
        data = self.log.read_bytes()
        lead = self.start
        if 0 < lead <= len(data) and data[lead - 1:lead] != b"\n":
            cut = data.find(b"\n", lead)
            lead = len(data) if cut < 0 else cut + 1
        return data[lead:].decode(errors="replace")

    def addresses(self, start=None, end=None):
        seen = {int(m.group(1), 16) for m in PC.finditer(self.text())}
        if start is None:
            return seen
        return {a for a in seen if start <= a < end}


def runs(addresses, gap=12):
    """Contiguous spans, which is how a reader spots a whole routine."""
    out = []
    for a in sorted(addresses):
        if out and a - out[-1][1] <= gap:
            out[-1][1] = a
        else:
            out.append([a, a])
    return [(lo, hi) for lo, hi in out]
