#!/usr/bin/env python3
"""Every OS call site in a 68000 image, with the call resolved.

    ostraps                  every trap site in the manifest
    ostraps --kind XBIOS     one API
    ostraps --images F@LOAD  an image not in the manifest

GEMDOS (`trap #1`), BIOS (`trap #13`) and XBIOS (`trap #14`) take their
function number from a word pushed on the stack, so a trap on its own says
nothing: the number is what names the call.

**The number is not found by scanning backwards for `3F3C`.** That is the
obvious method and it is unsound, silently. A back-scan takes the first
matching byte pair, which may be an unrelated immediate, a fragment of a
longer instruction's operand, or a push belonging to the routine before
the `rts` — and a wrong answer looks exactly like a right one, because
what it prints is a plausible function name. A campaign recorded two such
findings before noticing.

So this decodes **forward** from a candidate instruction boundary and keeps
only the boundaries whose instruction stream lands exactly on the trap —
the same "try each and report what agrees" that `xrefs.resolve()` uses
instead of assuming one operand distance. The push is then found by walking
back through *instructions*, not bytes, stopping at the first control-flow
boundary so the walk cannot wander into a neighbouring routine.

A compiled-C binary reaches the OS through a **thunk**: one shared stub per
API that stashes the return address, traps, and jumps back. Its trap has no
push before it, because the number was pushed by whichever routine called
the stub. Those sites are reported THUNKED, and `--callers` resolves the
callers through `xrefs` and reads the number at each.
"""

import argparse
import sys
from collections import namedtuple
from itertools import takewhile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402
sys.path.insert(0, state.pylib())
import capstone  # noqa: E402
from xrefs import (branch_hits, load_images,  # noqa: E402
                   operand_hits, parse_addr, pcrel_hits, resolve)

# trap #N encodes as 0x4E4N. Only the three the OS uses are named; a game's
# own trap vectors are its business and this tool has nothing to say.
TRAPS = {0x4E41: "GEMDOS", 0x4E4D: "BIOS", 0x4E4E: "XBIOS"}

# Function numbers, from TOSHYP (http://toshyp.atari.org/).
#
# **These are the calls an Atari ST traps**, and the boundary is measured
# rather than assumed: each API's dispatch table was read out of
# `tos-1.04-uk.rom`. BIOS is 0-11, twelve pointers at $FC081A. XBIOS is
# 0-39 plus 41 and 64, from the 65-entry table at $FC084C — every other
# entry from 40 up is one bare `rts` at $FC0652. GEMDOS occupies $00-$57
# sparsely, dispatched six bytes per entry from $FE856A, and the numbers
# absent below are that table's EINVFN stub.
#
# Later systems are deliberately absent: XBIOS's Mega STE, TT and Falcon
# calls, including the DMA sound at 128+; and the GEMDOS numbers later
# TOS and MiNT assign — above $57, and also **inside** the sparse range,
# where $15 Srealloc and $44 Mxalloc sit between numbers named here.
#
# So an `unnamed` report means *outside the set an ST traps*, and never
# *no such call*. Reading it the other way banks an unverified negative.
# Naming them would be worse: this repository has measured against no
# machine that dispatches them, and a plausible unverified name beside an
# address is the failure every other reader here refuses.
#
# Two entries are named that TOS 1.04 stubs — XBIOS 1 Ssbrk and GEMDOS
# $14 Maddalt. Both are documented calls of the machine rather than of
# one ROM, and a campaign meeting either wants the name and not a number.
#
# An unlisted number reports as unnamed rather than being passed over:
# "trap #1" with nothing beside it reads as uninteresting when it means
# unknown, which is the gap this tool was filed against.
BIOS = {
    0: "Getmpb", 1: "Bconstat", 2: "Bconin", 3: "Bconout", 4: "Rwabs",
    5: "Setexc", 6: "Tickcal", 7: "Getbpb", 8: "Bcostat", 9: "Mediach",
    10: "Drvmap", 11: "Kbshift",
}
XBIOS = {
    0: "Initmous", 1: "Ssbrk", 2: "Physbase", 3: "Logbase", 4: "Getrez",
    5: "Setscreen", 6: "Setpalette", 7: "Setcolor", 8: "Floprd", 9: "Flopwr",
    10: "Flopfmt", 11: "Dbmsg", 12: "Midiws", 13: "Mfpint", 14: "Iorec",
    15: "Rsconf", 16: "Keytbl", 17: "Random", 18: "Protobt", 19: "Flopver",
    20: "Scrdmp", 21: "Cursconf", 22: "Settime", 23: "Gettime",
    24: "Bioskeys", 25: "Ikbdws", 26: "Jdisint", 27: "Jenabint",
    28: "Giaccess", 29: "Offgibit", 30: "Ongibit", 31: "Xbtimer",
    32: "Dosound", 33: "Setprt", 34: "Kbdvbase", 35: "Kbrate", 36: "Prtblk",
    37: "Vsync", 38: "Supexec", 39: "Puntaes",
    # Not contiguous with the block above, and the gap is real: read out
    # of TOS 1.04's own XBIOS dispatch table at $FC084C, every entry from
    # 40 to 63 is the bare `rts` stub at $FC0652 except 41, and 64 sits
    # past all of them. Numbering the tail densely would name two dozen
    # calls the ROM does not dispatch.
    41: "Floprate", 64: "Blitmode",
}
GEMDOS = {
    0x00: "Pterm0", 0x01: "Cconin", 0x02: "Cconout", 0x03: "Cauxin",
    0x04: "Cauxout", 0x05: "Cprnout", 0x06: "Crawio",
    0x07: "Crawcin", 0x08: "Cnecin", 0x09: "Cconws", 0x0A: "Cconrs",
    0x0B: "Cconis", 0x0E: "Dsetdrv", 0x10: "Cconos", 0x11: "Cprnos",
    0x12: "Cauxis", 0x13: "Cauxos", 0x14: "Maddalt",
    0x19: "Dgetdrv", 0x1A: "Fsetdta", 0x20: "Super",
    0x2A: "Tgetdate", 0x2B: "Tsetdate", 0x2C: "Tgettime", 0x2D: "Tsettime",
    0x2F: "Fgetdta", 0x30: "Sversion",
    0x31: "Ptermres", 0x36: "Dfree", 0x39: "Dcreate", 0x3A: "Ddelete",
    0x3B: "Dsetpath", 0x3C: "Fcreate", 0x3D: "Fopen", 0x3E: "Fclose",
    0x3F: "Fread", 0x40: "Fwrite", 0x41: "Fdelete", 0x42: "Fseek",
    0x43: "Fattrib", 0x45: "Fdup", 0x46: "Fforce", 0x47: "Dgetpath",
    0x48: "Malloc", 0x49: "Mfree", 0x4A: "Mshrink", 0x4B: "Pexec",
    0x4C: "Pterm", 0x4E: "Fsfirst", 0x4F: "Fsnext", 0x56: "Frename",
    0x57: "Fdatime",
}
NAMES = {"GEMDOS": GEMDOS, "BIOS": BIOS, "XBIOS": XBIOS}

# Where a backward walk must stop. Past one of these the previous
# instruction belongs to another path, and a push found beyond it vouches
# for nothing — which is exactly how a back-scan invents a call number.
BOUNDARIES = ("rts", "rte", "rtr", "jmp", "bra", "jsr", "bsr", "trap")
# Only an unconditional *end* of a routine marks the next one's start.
ENTRY_ENDS = ("rts", "rte", "rtr", "jmp", "bra")
# How far back a candidate instruction boundary is looked for. A push and
# a trap sit within a few instructions of each other in every shape seen.
LOOKBACK = 64

CANNOT_SEE = """
; NOT covered, and each of these hides a real call:
;   - a number computed rather than pushed as a literal — a variable, a
;     table lookup, a value already on the stack from a caller's caller
;   - a trap reached by a computed jump, so the stream above it is not
;     the path that ran
;   - the OS reached other than by trap: a jump through a vector the
;     program installed, or an XBIOS(255)-style back door
;   - a different number on another path: only unconditional boundaries
;     stop the walk, so a branch landing between the push and the trap
;     brings a value this cannot see
; This is a linear sweep, so a data word equal to 4E41/4E4D/4E4E reports
; as a trap site. Those come out UNDECODED or unnamed rather than named.
; Addressing modes read for the pushed number: immediate word only
; (`move.w #imm,-(a7)`). A push through a register or a longword push is
; reported as unresolved rather than guessed.
"""


# A word no 68000 instruction begins with, in the shape of a decoded one.
Word = namedtuple("Word", "address size mnemonic op_str")


def index_words(code, at):
    """Offsets of the index extension words of the instruction at `at`.

    Read from the opcode, because capstone's operand detail names a brief
    word with a zero displacement as the 68020's full format.
    """
    op = int.from_bytes(code[at:at + 2], "big")
    line, mode, reg, size = op >> 12, op >> 3 & 7, op & 7, op >> 6 & 3
    # No effective address in the low six bits: branches, moveq, register
    # shifts, and $4E40-$4E7F.
    if (line in (6, 7, 10, 15) or (line == 14 and size != 3)
            or op & 0xFFC0 == 0x4E40):
        return []
    pos = at + 2
    if line == 0 and not op & 0x100:        # an immediate or a bit number
        pos += 4 if size == 2 and op >> 9 & 7 != 4 else 2
    elif op & 0xFB80 == 0x4880 and mode > 1:        # movem's register mask
        pos += 2
    found = [pos] if mode == 6 or (mode, reg) == (7, 3) else []
    if line in (1, 2, 3) and op >> 6 & 7 == 6:      # move's destination
        if mode in (5, 6) or (mode == 7 and reg in (0, 2, 3)):
            pos += 2
        elif mode == 7:                     # absolute long, or an immediate
            pos += 4 if reg == 1 or line == 2 else 2
        found.append(pos)
    return found


def misread(code, at):
    """`(size, mnemonic, operands)` of the instruction at `at` where
    capstone gives another, or None.

    `sbcd -(Ay),-(Ax)` and `btst Dn,#imm` are given the word after them, the
    first as an operand it does not have and the second in its immediate.
    `roxr.b Dn,Dm` is written as `roxr.l #n,Dm`, which is another word.
    """
    op = int.from_bytes(code[at:at + 2], "big")
    x, y = op >> 9 & 7, op & 7
    if op & 0xF1F8 == 0x8108:
        return 2, "sbcd.b", f"-(a{y}), -(a{x})"
    if op & 0xF1F8 == 0xE030:
        return 2, "roxr.b", f"d{x}, d{y}"
    if op & 0xF1FF == 0x013C:
        bit = int.from_bytes(code[at + 2:at + 4], "big") & 0xFF
        return min(4, len(code) - at), "btst.b", f"d{x}, #${bit:x}"
    return None


def decode(cs, code, addr):
    """Every instruction in `code`, as a 68000 has them.

    `CS_MODE_M68K_000` also decodes some of the 68020: an index extension
    word with a scale or in the full format (bits 8 to 10, which a 68000's
    assembler leaves clear), `bftst` and `cas2`. Each has a size of its
    own, so everything after it starts on the wrong word. Here the first
    word comes out as `dc.w`, as capstone writes any other word it cannot
    decode, and the decode resumes at the next one.

    Three instructions of the 68000 it reads as something else, and
    `misread` says which. Here each comes out as the 68000 has it, and the
    decode resumes after it.
    """
    def word(at):
        return Word(addr + at, 2, "dc.w", f"${code[at:at + 2].hex()}")

    pos = 0
    while pos + 2 <= len(code):
        # In chunks: capstone decodes all it is asked for before the first
        # one is read, and each `dc.w` below starts it again.
        chunk = list(cs.disasm(code[pos:], addr + pos, count=32))
        if not chunk:           # some words stop capstone altogether
            yield word(pos)
            pos += 2
        for i in chunk:
            at = i.address - addr
            right = misread(code, at)
            if right:
                yield Word(i.address, *right)
                pos = at + right[0]
                break
            if i.mnemonic.split(".")[0] in ("bftst", "cas2") or any(
                    int.from_bytes(code[w:w + 2], "big") & 0x0700
                    for w in index_words(code, at) if w + 2 <= len(code)):
                yield word(at)
                pos = at + 2
                break
            yield i
            pos = at + i.size


def is_data(i):
    """A word that begins no instruction, so no path ran through it. A
    line-A word is one the ST traps as a call, and the path goes on."""
    return i.mnemonic == "dc.w" and not i.op_str.startswith("$a")


def stream(cs, code, addr):
    """The instructions from `addr`, up to the first word of data."""
    return list(takewhile(lambda i: not is_data(i), decode(cs, code, addr)))


def decoded_stream(cs, data, load, trap_off):
    """Instructions ending exactly on the trap, or None.

    Tries each earlier boundary and keeps the earliest whose forward decode
    lands on the trap. A start that drifts past it decoded something else,
    which is the whole failure this avoids.
    """
    target = load + trap_off
    for back in range(LOOKBACK, 0, -2):
        start = trap_off - back
        if start < 0:
            continue
        run = stream(cs, data[start:trap_off + 2], load + start)
        if run and run[-1].address == target and run[-1].mnemonic == "trap":
            return run
    return None


def pushed_number(run):
    """The word pushed for the trap that ends `run`, or None.

    Walks back through instructions, not bytes, and stops at the first
    control-flow boundary or word of data.
    """
    for i in reversed(run[:-1]):
        if i.mnemonic == "move.w" and i.op_str.endswith("-(a7)") \
                and i.op_str.startswith("#$"):
            return int(i.op_str.split(",")[0][2:], 16)
        if is_data(i) or i.mnemonic.split(".")[0] in BOUNDARIES:
            return None
    return None


def stub_entry(run):
    """Where the routine containing this trap begins.

    The instruction after the previous routine's unconditional end, with
    alignment padding skipped. `jsr` is deliberately not such an end: the
    instruction after a call is mid-routine by definition.

    None when the window shows no such boundary, and saying so is the
    point. The fallback available instead is the window's first
    instruction — trap minus LOOKBACK, never a routine start — which sends
    a reader looking for callers of a mid-routine address.
    """
    for n in range(len(run) - 2, -1, -1):
        if run[n].mnemonic.split(".")[0] in ENTRY_ENDS:
            for m in range(n + 1, len(run)):
                if run[m].mnemonic != "nop":      # skip alignment padding
                    return run[m].address
            return None
    return None


def named(kind, number):
    if number is None:
        return "?"
    table = NAMES[kind]
    return table.get(number, f"${number:X} unnamed")


def sites(cs, data, load):
    """(address, kind, number, run) for every trap the OS uses."""
    out = []
    for off in range(0, len(data) - 1, 2):
        kind = TRAPS.get(int.from_bytes(data[off:off + 2], "big"))
        if not kind:
            continue
        run = decoded_stream(cs, data, load, off)
        out.append((load + off, kind, pushed_number(run) if run else None, run))
    return out


def callers(images, target):
    """Every site reaching `target`, by the way it reaches it."""
    found = []
    for path, load, data in images:
        for off, name in pcrel_hits(data, load, target):
            found.append((load + off, name, path, load, data))
        for off, name, _ in branch_hits(data, load, target):
            found.append((load + off, name, path, load, data))
        for off, _, odd in operand_hits(data, load, target):
            if odd:
                continue
            # Through xrefs.resolve(), not `off - 2`. That distance is 2,
            # 4 or 6 depending on the opcode, and assuming 2 is what put
            # twelve bad citations into a ledger. An operand no form
            # explains is a table entry, and a table entry is not a caller
            # — promoting one and printing a function name beside it is
            # the guessing this tool exists to retire.
            for insn, kind in resolve(data, off):
                found.append((load + insn, kind, path, load, data))
    return sorted(found)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", nargs="*", action="append", metavar="PATH@LOAD")
    ap.add_argument("--kind", choices=sorted(TRAPS.values()),
                    help="only this API")
    ap.add_argument("--callers", action="store_true",
                    help="for a THUNKED site, resolve who calls the stub")
    ap.add_argument("--at", help="only the trap at this address")
    args = ap.parse_args()
    args.images = sum(args.images or [], [])

    images = load_images(args.images)
    if not images:
        raise SystemExit("no images to scan")
    cs = capstone.Cs(capstone.CS_ARCH_M68K, capstone.CS_MODE_M68K_000)
    only = parse_addr(args.at) if args.at else None

    total = thunked = undecoded = 0
    for path, load, data in images:
        found = [s for s in sites(cs, data, load)
                 if (args.kind is None or s[1] == args.kind)
                 and (only is None or s[0] == only)]
        if not found:
            continue
        print(f"=== {path.name} (load ${load:05X}) ===")
        for address, kind, number, run in found:
            total += 1
            if number is not None:
                print(f"  ${address:05X}  {kind:6} {named(kind, number)}")
                continue
            why = "THUNKED" if run else "UNDECODED"
            if run:
                thunked += 1
            else:
                undecoded += 1
            print(f"  ${address:05X}  {kind:6} {why} — the number is not "
                  f"pushed in this stream")
            if not (args.callers and run):
                continue
            # The stub's entry is structural, not "the first address in the
            # window anything reaches" — the window starts up to LOOKBACK
            # back, so that answer is whatever local branch target came
            # first. A stub begins after the previous routine's boundary.
            entry = stub_entry(run)
            if entry is None:
                print("      stub entry not identified in this window, so "
                      "callers cannot be resolved from it")
                continue
            reaching = callers(images, entry)
            if not reaching:
                print(f"      stub entry ${entry:05X}, no caller reaches it")
                continue
            print(f"      stub entry ${entry:05X}, {len(reaching)} caller(s)")
            for site, how, cpath, cload, cdata in reaching:
                coff = site - cload
                crun = None
                # The caller pushes the number then calls the stub, so the
                # stub entry is where its own stream ends.
                for back in range(LOOKBACK, 0, -2):
                    if coff - back < 0:
                        continue
                    r = stream(cs, cdata[coff - back:coff + 4],
                               cload + coff - back)
                    if r and any(i.address == site for i in r):
                        crun = [i for i in r if i.address <= site]
                        break
                n = pushed_number(crun) if crun else None
                print(f"      via ${site:05X} {how:16} {named(kind, n)}")
        print()

    print(f"; {total} trap site(s), {thunked} taking the number from a\n"
          f"; caller, {undecoded} where no instruction stream reaches the\n"
          f"; trap — those are usually data that looks like one")
    print(CANNOT_SEE.strip())


if __name__ == "__main__":
    main()
