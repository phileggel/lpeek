#!/usr/bin/env python3
"""Every caller of a routine, with what each one pushes before the call.

    callargs ADDRESS [--before N]

For each `jsr` and `bsr` that comes to ADDRESS: each value it pushes, where
the routine finds it, and the instruction that pushes it. The offset is the
one off the frame register where the routine starts with `link`, and off a7
as the routine starts where it does not.

`--before N` prints the N instructions before each call too, for a routine
that takes its arguments in registers.

A call is followed through a jump table, `jsr d16(a5)` to a `jmp`, where
`register_values` in the campaign's `project.json` gives the register. The
table's own `jmp` is no caller.

**The pushes are read back from the call, on the one path that runs straight
into it.** Where the caller drops as many bytes after the call, the list is all
of them. Else it ends with the instruction where the reading stops. At a branch,
or where one comes in, it is INCOMPLETE: another path may push something else,
or more. So it is where an argument is written on the stack and not pushed. At
another call, or where the stack is moved, what was pushed before is for that
call as often as for this one, and is not listed.

**Not seen**: a write on the stack through another register, and a path that
comes in between two pushes by a jump whose target the program computes. A call
that the decoding passes over is named where it holds the address of the
routine, not where it goes through a slot. Where images share addresses, a slot
is read in the image of the call, or else in the first that holds it.
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reach  # noqa: E402
from m68dis import _CS  # noqa: E402
from ostraps import callers, decode, is_data  # noqa: E402
from uncited import listed, register_values  # noqa: E402
from xrefs import CONDITIONS, parse_addr  # noqa: E402

CALLS = ("jsr", "bsr")
# What leaves the path: nothing runs from one of these into the next
# instruction.
ENDS = ("rts", "rte", "rtr", "jmp", "bra", "illegal")
PUSHES = ("move", "clr", "pea")
# An operand `(a7)` these only look at.
READS = ("tst", "cmp", "cmpi", "cmpa", "btst")
MOVED = re.compile(r"-\(a7\)|(?<!\()a7(?!\))")
WRITTEN = re.compile(r"(^|, )(-?\$\w+)?\(a7[^)]*\)$")


def name(insn):
    return insn.mnemonic.split(".")[0]


def branches(insn):
    return name(insn).startswith("db") or (
        insn.mnemonic[0] == "b" and name(insn) not in (
            "bsr", "bra", "btst", "bset", "bclr", "bchg"))


class Program:
    """The images, decoded from their first byte to their last.

    `code` is `[(name, instructions)]`. `into` is `{address: [(call or jump,
    its instruction, the slot it goes through)]}` for the targets the bytes
    state, or `register_values` does. `computed` counts, by form, the calls
    and jumps whose target nothing gives.
    """

    def __init__(self):
        found = listed()
        self.images = [(path, load, data) for load, data, path in found]
        held = [(load, data) for load, data, _ in found]
        self.values = register_values(held)
        self.code, self.into, self.computed = [], {}, {}
        for load, data, path in found:
            # Its own bytes first: an overlay shares its addresses.
            own = [(load, data)] + [h for h in held if h != (load, data)]
            insns = list(decode(_CS, data, load))
            self.code.append((path, insns))
            for insn in insns:
                if not (name(insn) in CALLS + ("jmp", "bra")
                        or branches(insn)):
                    continue
                here = reach.step(own, insn.address, self.values)
                if here.blind:
                    self.computed.setdefault(here.blind, []).append(
                        insn.address)
                for target in here.calls + here.jumps:
                    self.goes(insn, target, own)

    def goes(self, insn, target, images):
        """Notes that `insn` goes to `target`, and on through each slot."""
        slot, met = None, set()
        while target not in met:
            met.add(target)
            self.into.setdefault(target, []).append((insn, slot))
            slot = target
            target = reach.slot(images, slot, self.values)
            if target is None:
                break


def pushed(insns, at, into):
    """`(rows, stop, whole)`: what is pushed on the way to `insns[at]`, the
    last push first, as `(address, mnemonic, source, bytes)`; why the reading
    stops; and whether that is all this path gives. It is None where an
    instruction writes on the stack in place: what the routine finds there is
    no push, and no count of bytes shows it."""
    rows = []
    while True:
        here = insns[at].address
        # A call comes to the start of a routine, and nothing else does
        # where what stands before it runs no further.
        joins = [i for i, _ in into.get(here, ()) if name(i) not in CALLS
                 or (at and name(insns[at - 1]) not in ENDS)]
        if joins:
            return rows, "$%08X, where $%08X comes in" % (
                here, joins[0].address), False
        if at == 0:
            return rows, "the first byte of the image", True
        at -= 1
        insn = insns[at]
        said = "$%08X, %s %s" % (insn.address, insn.mnemonic, insn.op_str)
        if is_data(insn):
            return rows, said + ", which is no instruction", False
        if branches(insn):
            return rows, said, False
        if name(insn) in ENDS + CALLS + ("trap", "dc"):
            return rows, said, True
        source, _, into_ = insn.op_str.rpartition(", ")
        if "(a7)+" in insn.op_str or "-(a7)" in source:
            return rows, said, True
        if name(insn) in PUSHES and (name(insn) == "pea"
                                     or into_ == "-(a7)"):
            if name(insn) == "pea":
                source = insn.op_str
            elif name(insn) == "clr":
                source = "0"
            rows.append((insn.address, insn.mnemonic, source,
                         4 if insn.mnemonic[-2:] in (".l", "ea") else 2))
        elif WRITTEN.search(insn.op_str) and name(insn) not in READS:
            return rows, said + ", which writes on the stack", None
        elif name(insn) in ("link", "unlk") or MOVED.search(insn.op_str):
            return rows, said, True


def dropped(insns, at):
    """The bytes that the instruction after the call at `insns[at]` takes off
    the stack, or None where it does something else."""
    found = re.match(r"add[aq]?\.[wl] #\$(\w+), a7$|lea\.l \$(\w+)\(a7\), a7$",
                     "%s %s" % (insns[at + 1].mnemonic, insns[at + 1].op_str)
                     if at + 1 < len(insns) else "")
    return int(found.group(1) or found.group(2), 16) if found else None


def frame(images, target):
    """`(register, first offset, how)`: where the routine finds what was
    pushed last."""
    held = [i for i in images if i[1] <= target < i[1] + len(i[2])]
    if not held:
        return "a7", 4, "as it starts: it is in no image, so its link is unseen"
    path, load, data = held[0]
    where = "" if len(held) == 1 else (
        " in %s, one of the %d images that hold this address"
        % (path, len(held)))
    first = next(iter(decode(_CS, data[target - load:][:8], target)), None)
    if first is not None and name(first) == "link":
        return first.op_str[:2], 8, "after its link" + where
    return "a7", 4, "as it starts" + where


def passed_over(program, target, walked=()):
    """Names what looks like a call or a jump to `target`, and stands where
    no instruction starts in the decoding of its image, nor in `walked`."""
    seen = {(path, i.address) for path, insns in program.code for i in insns}
    lost = sorted({(at, kind, path) for at, kind, path, *_ in
                   callers(program.images, target)
                   if (path, at) not in seen and at not in walked
                   and kind.split()[0] in ("jsr", "jmp", *CONDITIONS)})
    for at, kind, path in lost:
        print("; $%08X looks like %s to $%08X, and the decoding of %s passes "
              "over it:\n;   data, or code that follows data. Read it with "
              "m68dis --at" % (at, kind, target, path))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("address", help="$-hex (quote it), 0x-hex or decimal")
    ap.add_argument("--before", type=int, default=0, metavar="N",
                    help="print the N instructions before each call too")
    args = ap.parse_args()
    try:
        target = parse_addr(args.address)
    except ValueError:
        sys.exit(f"{args.address!r} is not an address.")
    program = Program()
    register, first, how = frame(program.images, target)
    calls, jumps, slots = [], [], set()
    for insn, slot in program.into.get(target, ()):
        if name(insn) not in CALLS:
            jumps.append(insn)
            continue
        calls.append((insn, slot))
        slots.add(slot)
    print("%d call(s) to $%08X; offsets are off %s %s"
          % (len(calls), target, register, how))
    through = {id(insn): slot for insn, slot in calls}
    for path, insns in program.code:
        for at, insn in enumerate(insns):
            if id(insn) not in through:
                continue
            slot = through[id(insn)]
            print("\n  $%08X  %s %s   %s%s" % (
                insn.address, insn.mnemonic, insn.op_str, path,
                "" if slot is None else ", through the slot at $%08X" % slot))
            for i in insns[max(0, at - args.before):at]:
                print("      %08x  %-8s %s" % (i.address, i.mnemonic,
                                               i.op_str))
            rows, stop, whole = pushed(insns, at, program.into)
            offset = first
            for addr, mnemonic, source, size in rows:
                print("      $%-4X %-7s %-24s from $%08X" % (
                    offset, mnemonic, source, addr))
                offset += size
            taken = dropped(insns, at)
            if rows and offset - first == taken and whole is not None:
                print("      all %d byte(s) that the caller drops after the "
                      "call" % taken)
                continue
            print("      %s %s" % (
                "%d byte(s) since" % (offset - first) if whole
                else "INCOMPLETE before", stop))
            if taken is not None:
                print("      the caller drops %d byte(s) after the call"
                      % taken)
    print()
    jumps = sorted({i.address for i in jumps} - slots)
    if jumps:
        print("; %d jump(s) come to it too, with what they or their callers "
              "pushed: %s" % (len(jumps),
                              ", ".join("$%08X" % a for a in jumps)))
    passed_over(program, target)
    if calls:
        print("; NOT seen: a write on the stack through another register. A "
              "value listed above,\n;   under \"all\" too, may then be an "
              "older one")
    print("; NOT seen: a call through a slot of a jump table, where the "
          "decoding passes over it")
    ends = sorted((load, load + len(data)) for _, load, data in
                  program.images)
    if any(a[1] > b[0] for a, b in zip(ends, ends[1:])):
        print("; Images share addresses: a slot is read in the image of the "
              "call, or else in the\n;   first that holds it. A call may go "
              "elsewhere through the slot of another image")
    for form, at in sorted(program.computed.items()):
        print("; NOT listed: %d %s, whose target the program computes"
              % (len(at), form))
    if program.computed:
        print(";   any may come to it, or in between two pushes listed above")
    if any(re.match(r"js?[rm]p? d16", form) for form in program.computed):
        print(";   `register_values` in project.json, the value of a register "
              "that never changes,\n;   has each d16 off it followed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
