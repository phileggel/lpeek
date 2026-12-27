#!/usr/bin/env python3
"""Who calls a routine over several levels, what it calls, and the way
from one address to another.

    callpath ADDRESS --callers N
    callpath ADDRESS --callees N
    callpath FROM TO

Each line is a routine and the instructions that go to it, or in `--callers`
the ones by which it goes to the routine above it. A jump into another routine
counts, being a call that does not come back. A routine is opened once, at the
level nearest to ADDRESS. What `--callees` and a path start from is walked by
itself: code that a jump alone reaches from there is part of what jumps to it.

A call through a jump table is followed where `register_values` in the
campaign's `project.json` gives the table's register.

`--callers` walks from every call in the images, and from `entry_points` where
`project.json` gives them. Code that neither reaches has no caller to go up
to: the line gives its first instruction, which a table or a register may hold.
A call that both pass over is named where it holds ADDRESS, or the
start of the routine that ADDRESS is in, and not where it goes through a slot.

**What is not found is not absent.** The report ends with each instruction
whose target the program computes: in what was walked, for `--callees` and a
path, and in the whole program for `--callers`, since any of them may lead to
the routine asked for. A path that is not found is UNKNOWN while there is one.
Where every call on the way is resolved there is none by calls and jumps, which
is not to say none: an interrupt handler is reached through a vector.
"""

import argparse
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reach  # noqa: E402
import state  # noqa: E402
from callargs import (CALLS, ENDS, Program, name,  # noqa: E402
                      passed_over)
from ostraps import is_data  # noqa: E402
from uncited import entries, images, register_values  # noqa: E402
from xrefs import parse_addr  # noqa: E402


UNSEEN = """; NOT seen: a routine whose address is put in a vector, given to the
;   system or pushed for an `rts`, and what a `trap` runs. `xrefs` finds where
;   an address is named"""


def address(text, held):
    try:
        found = parse_addr(text)
    except ValueError:
        sys.exit(f"{text!r} is not an address.")
    if found & 1 or reach.image_of(held, found) is None:
        sys.exit(f"${found:08X} is an odd address, or in no image: nothing "
                 "can be walked from it, nor to it.")
    return found


def behind(addr, slots):
    """The routine that a slot of a table leads to, and any other address as
    it is."""
    met = {addr}
    while slots.get(addr, addr) not in met:
        print("; $%08X is a slot of a table, to $%08X" % (addr, slots[addr]))
        addr = slots[addr]
        met.add(addr)
    return addr


def goes(walked, addr):
    """`[(address, whether by a call)]`: where the walk goes from the
    instruction at `addr`. A slot of a table is the routine behind it."""
    here = walked.steps[addr]
    found = [(walked.slots.get(t, t), True) for t in here.calls]
    found += [(t, False) for t in here.jumps]
    if here.falls:
        found.append((addr + here.size, False))
    return [(t, call) for t, call in found if t in walked.steps]


def edges(walked):
    """`[(routine, instruction, the routine it goes to)]`: each call, and each
    way out of one routine into another, wherever in it that comes."""
    return [(entry, addr, walked.owner[target])
            for addr, entry in sorted(walked.owner.items())
            for target, call in goes(walked, addr) if target in walked.owner
            and (call or walked.owner[target] != entry)]


def holding(walked, addr):
    """The address of the walked instruction that `addr` is in, or None."""
    return next((addr - back for back in range(0, 10, 2)
                 if addr - back in walked.steps
                 and back < max(walked.steps[addr - back].size, 1)), None)


def listing(start, levels, near):
    """Prints `start` and, `levels` deep, what `near` gives for each. A
    routine is opened once, where it is the nearest to `start`."""
    depths, todo = {start: 0}, [start]
    for entry in todo:
        for other in near(entry) if depths[entry] < levels else ():
            if other not in depths:
                depths[other] = depths[entry] + 1
                if not isinstance(other, str):
                    todo.append(other)
    met = {start}

    def below(entry, depth):
        for other, sites in sorted(near(entry).items(),
                                   key=lambda pair: str(pair[0])):
            named = isinstance(other, str)
            opens = not named and depths[other] < levels and near(other)
            here = opens and other not in met and depths[other] == depth
            print("%s%s  at %s%s" % (
                "    " * depth, other if named else "$%08X" % other,
                ", ".join("$%08X" % s for s in sites),
                "  (opened elsewhere)" if opens and not here else ""))
            if here:
                met.add(other)
                below(other, depth + 1)

    print("$%08X" % start)
    below(start, 1)


def way(walked, start, end):
    """The `[(instruction, where it goes)]` of a way with the fewest calls
    and changes of routine, or None."""
    came, todo = {}, deque([(start, None)])
    while todo:
        addr, link = todo.popleft()
        if addr in came:
            continue
        came[addr] = link
        if addr == end:
            found = []
            while came[addr] is not None:
                before, counts = came[addr]
                if counts:
                    found.append((before, addr))
                addr = before
            return found[::-1]
        for target, call in goes(walked, addr):
            counts = call or walked.owner.get(target) != walked.owner.get(addr)
            (todo.append if counts else todo.appendleft)(
                (target, (addr, counts)))
    return None


def unresolved(stops):
    for addr, why in stops:
        print(";   $%08X  %s" % (addr, why))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("address", help="$-hex (quote it), 0x-hex or decimal")
    ap.add_argument("to", nargs="?", help="where a path should lead")
    ap.add_argument("--callers", type=int, metavar="N",
                    help="who calls it, N levels up")
    ap.add_argument("--callees", type=int, metavar="N",
                    help="what it calls, N levels down")
    args = ap.parse_args()
    if sum(x is not None for x in (args.to, args.callers, args.callees)) != 1:
        ap.error("give one of TO, --callers and --callees")
    if (args.callers or args.callees or 1) < 1 or 0 in (args.callers,
                                                        args.callees):
        ap.error("N is one level or more")
    held = [(load, data) for load, data, _ in images()]
    values = register_values(held)
    start = address(args.address, held)

    if args.callers:
        return callers(start, args.callers, held, values)
    walked = reach.walk(held, [start], values)
    start = behind(start, walked.slots)
    if args.callees:
        down = {}
        for entry, site, other in edges(walked):
            down.setdefault(entry, {}).setdefault(other, []).append(site)
        listing(start, args.callees, lambda e: down.get(e, {}))
        print("; %d stop(s) in the %d routine(s) that it reaches at any "
              "depth:" % (len(walked.blind), len(walked.callers)))
        unresolved(walked.blind)
        print(UNSEEN)
        return 0
    end = address(args.to, held)
    into = holding(walked, walked.slots.get(end, end))
    if into is not None:
        print("$%08X" % start)
        for site, target in way(walked, start, into):
            print("    at $%08X, to $%08X" % (site, target))
        print("; $%08X is in the last of these. No way takes fewer calls: "
              "there may be others.\n; Each call and each `trap` on it is "
              "taken to come back" % end)
        return 0
    if walked.blind:
        print("UNKNOWN: no path from $%08X to $%08X in what the bytes state, "
              "and one may go\nthrough any of these %d stop(s):"
              % (start, end, len(walked.blind)))
        unresolved(walked.blind)
        return 1
    print("none by a call, a jump or a branch: from $%08X they reach %d "
          "routine(s), each has\na target that the bytes state, and none "
          "leads to $%08X" % (start, len(walked.callers), end))
    print(UNSEEN)
    return 1


def apart(insns, at, into, walked):
    """The first instruction of the code that holds `insns[at]`, for code
    that the walk does not reach: back to what it does reach, to data, or to
    the end of another path that no jump from further up goes over."""
    while at:
        before, here = insns[at - 1], insns[at].address
        if before.address in walked.owner or is_data(before) or (
                name(before) in ENDS and not any(
                    i.address < here for i, _ in into.get(here, ()))):
            break
        at -= 1
    return insns[at].address


def padding(insns, at):
    """Whether `insns[at]` fills the room before a routine: zeros, which read
    as an instruction, or a `nop` that nothing runs into."""
    if (insns[at].mnemonic, insns[at].op_str) == ("ori.b", "#$0, d0"):
        return True
    while at >= 0 and name(insns[at]) == "nop":
        at -= 1
        if at < 0 or is_data(insns[at]) or name(insns[at]) in ENDS:
            return True
    return False


def callers(start, levels, held, values):
    program = Program()
    # A slot of a table is no routine: whoever calls it calls the one behind.
    # Where the `jmp` has its address in the call itself, it is a routine.
    slots = {slot: target for target, sites in program.into.items()
             for insn, slot in sites
             if slot is not None and "(a" in insn.op_str}
    starts = [t for t in program.into if not t & 1 and t not in slots
              and reach.image_of(held, t)
              and any(name(i) in CALLS for i, _ in program.into[t])]
    if state.optional("entry_points"):
        starts += entries(held)
    where = {insn.address: (insns, at) for _, insns in program.code
             for at, insn in enumerate(insns)}
    # A target inside an instruction of what the rest reaches was read out of
    # data, and would take the end of that routine for its own.
    apart_from = [t for t in starts if t not in where]
    starts = [t for t in starts if t in where]
    walked = reach.walk(held, starts, values)
    starts += [t for t in apart_from if holding(walked, t) is None]
    walked = reach.walk(held, starts, values)
    start = behind(start, slots)
    if holding(walked, start) not in walked.owner:
        walked = reach.walk(held, starts + [start], values)
    if holding(walked, start) not in walked.owner:
        sys.exit("$%08X holds no instruction, so nothing calls it." % start)
    first = walked.owner[holding(walked, start)]
    if first != start:
        print("$%08X is in $%08X" % (start, first))

    up = {}
    for entry, site, other in edges(walked):
        up.setdefault(other, {}).setdefault(entry, []).append(site)
    # What the walk does not reach, as the images decode from end to end.
    targets = {}
    for target, sites in program.into.items():
        for insn, slot in sites:
            if target not in slots and (slot is None or slot in slots):
                targets.setdefault(insn.address, []).append(target)
    for _, insns in program.code:
        for at, insn in enumerate(insns):
            if (insn.address in walked.steps or insn.address in slots
                    or is_data(insn)):
                continue
            found = targets.get(insn.address, [])
            if name(insn) not in ENDS and at + 1 < len(insns) \
                    and not padding(insns, at):
                found = found + [insns[at + 1].address]
            for other in {walked.owner[t] for t in found if t in walked.owner}:
                up.setdefault(other, {}).setdefault(
                    "code from $%08X, which the walk does not reach,"
                    % apart(insns, at, program.into, walked), []).append(
                        insn.address)

    listing(first, levels, lambda e: up.get(e, {}))
    for target in sorted({first, start}):
        passed_over(program, target, walked.steps)
    stops = sorted((at, form) for form, sites in program.computed.items()
                   for at in sites)
    print("; %d call(s) and jump(s) whose target the program computes: any "
          "may lead there" % len(stops))
    unresolved(stops)
    print("; The images are decoded from end to end, data too: a caller above "
          "may be text or\n;   a table that reads as code. Look at each with "
          "m68dis --at")
    print("; Code that the walk does not reach is called through what is "
          "listed here, or is\n;   the rest of a routine, past a jump of "
          "this list: it is not dead for that")
    print("; NOT seen, where neither the walk nor the decoding comes to it: "
          "a call through a\n;   slot of a jump table, and any call to "
          "another address than %s" % " or ".join(
              "$%08X" % a for a in sorted({first, start})))
    print(UNSEEN)
    return 0


if __name__ == "__main__":
    sys.exit(main())
