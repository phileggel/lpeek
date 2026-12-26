"""What a 68000 program can run, from the entry points its caller gives.

A library, not a tool: nothing here has a command line, and nothing here
knows where the bytes or the entries came from. The caller hands over
images and addresses; the walk hands back every instruction a path
reaches, the routine each belongs to, who calls each routine, and every
place it had to stop.

**Recursive descent, not a sweep.** A linear decode runs through data and
reads it as instructions. Here an instruction exists because a path
arrived at it: from an entry, by falling through, by a branch, or by a
call. What no path reaches is not decoded at all.

**Where it stops is part of the answer.** A `jsr (a0)`, a `jmp` through a
table, a call through a base register: the target is a value the program
computes, and the walk does not guess it. Each such place is returned,
because a routine reached only through one is missing from everything
else this returns, and a caller that prints a list without them prints a
negative it cannot support.

**What it takes on trust**, and reports nowhere, because the bytes do
not say otherwise: a `trap` comes back, though the one that ends the
program does not, and what follows it is then read as code; a return
goes to its caller, though a routine may push an address and return to
it. A path never runs from one image into the next.
"""

from collections import namedtuple

from m68dis import _CS, PAD
from ostraps import decode, is_data

# `falls`: the next instruction runs after this one. `jumps` and `calls`
# are the targets the bytes state. `blind` is why the walk stops here, or
# None.
Step = namedtuple("Step", "size falls jumps calls blind")

# `steps` {address: Step}, `owner` {address: its routine's entry},
# `callers` {entry: [the address of each call or jump to it]}, `blind`
# [(address, why)], in address order.
Reach = namedtuple("Reach", "steps owner callers blind")

RETURNS = (0x4E75, 0x4E73, 0x4E77)      # rts, rte, rtr
ILLEGAL = 0x4AFC                        # takes its exception, never the next
CUT = "an instruction the image ends inside"
DATA = "a word that is no instruction"


def image_of(images, addr):
    """The `(load, data)` holding `addr`, or None."""
    for image in images:
        if image[0] <= addr < image[0] + len(image[1]):
            return image
    return None


# How a `jsr` or `jmp` names a target the bytes do not hold, by the mode
# of its operand, and the bytes each form takes.
THROUGH = {2: ("(a%d)", 2), 5: ("d16(a%d)", 4), 6: ("d8(a%d,xn)", 4)}


def step(images, addr):
    """The instruction at `addr`, as the walk needs it.

    Sizes are capstone's, through the one decoder every reader here
    shares. Targets are read from the opcode's own bits: a printed operand
    is text to parse, and the bits are what the machine reads.

    The length of an instruction that carries a target is counted here
    too. capstone does not refuse an instruction the buffer ends inside:
    it reports the bytes that are left as the size, and a target read from
    them is whatever word came last.
    """
    load, data = image_of(images, addr)
    off = addr - load
    insn = next(iter(decode(_CS, data[off:off + PAD + 2], addr)), None)
    if insn is None or is_data(insn):
        return Step(0, False, (), (), DATA)

    def word(at):
        return int.from_bytes(data[off + at:off + at + 2], "big", signed=True)

    def whole(size):
        return off + size <= len(data)

    op = int.from_bytes(data[off:off + 2], "big")
    if op in RETURNS or op == ILLEGAL:
        return Step(2, False, (), (), None)
    if op & 0xF000 == 0x6000:                   # bra, bsr, bcc
        short = op & 0xFF
        size = 2 if short else 4
        if not whole(size):
            return Step(0, False, (), (), CUT)
        target = addr + 2 + (short - 0x100 if short & 0x80 else short
                             if short else word(2))
        cond = (op >> 8) & 0xF
        if cond == 1:
            return Step(size, True, (), (target,), None)
        return Step(size, cond != 0, (target,), (), None)
    if op & 0xF0F8 == 0x50C8:                   # dbcc
        if not whole(4):
            return Step(0, False, (), (), CUT)
        # `dbt` never loops: its condition is always true.
        loops = (op >> 8) & 0xF != 0
        return Step(4, True, (addr + 2 + word(2),) if loops else (), (), None)
    if op & 0xFF80 == 0x4E80:                   # jsr, jmp
        call, ea = not op & 0x40, op & 0x3F
        if ea == 0x39:
            said, size = None, 6
        elif ea in (0x38, 0x3A):
            said, size = None, 4
        elif ea == 0x3B:
            said, size = "d8(pc,xn)", 4
        else:
            said, size = THROUGH[ea >> 3][0] % (ea & 7), THROUGH[ea >> 3][1]
        if not whole(size):
            return Step(0, False, (), (), CUT)
        if said:
            return Step(size, call, (), (),
                        "%s %s" % ("jsr" if call else "jmp", said))
        if ea == 0x39:
            target = int.from_bytes(data[off + 2:off + 6], "big")
        elif ea == 0x38:
            target = word(2)
        else:
            target = addr + 2 + word(2)
        # A 68000 puts twenty-four bits on the bus.
        target &= 0xFFFFFF
        if call:
            return Step(size, True, (), (target,), None)
        return Step(size, False, (target,), (), None)
    return Step(insn.size, True, (), (), None)


def walk(images, entries):
    """Everything the entries reach, as a `Reach`.

    `images` is `[(load, bytes)]`, no two sharing an address; `entries`
    are even addresses inside them. Both are the caller's to establish.
    """
    steps, blind, called, after = {}, [], {}, {}
    todo = list(entries)
    while todo:
        addr = todo.pop()
        if addr in steps:
            continue
        here = steps[addr] = step(images, addr)
        # Where a path goes from here without calling: what a routine is
        # made of, and the same paths the walk itself took.
        onward = after[addr] = []
        if here.blind:
            blind.append((addr, here.blind))
        for target in here.calls:
            called.setdefault(target, []).append(addr)
        for target in list(here.jumps) + list(here.calls):
            if target & 1:
                blind.append((addr, "an odd address"))
            elif image_of(images, target) is None:
                blind.append((addr, "an address outside every image"))
            else:
                todo.append(target)
                if target in here.jumps:
                    onward.append(target)
        if here.falls:
            # An instruction cut by the end of its image ends there too,
            # with the size capstone gave it, so this is where it shows.
            if image_of(images, addr + here.size) is image_of(images, addr):
                todo.append(addr + here.size)
                onward.append(addr + here.size)
            else:
                blind.append((addr, "the end of its image"))

    # A routine is an entry or the target of a call, where an instruction
    # stands. Each reaches what it can without calling, and stops at
    # another routine's entry: a jump or a fall into one is a call that
    # does not come back.
    routines = sorted(r for r in set(entries) | set(called)
                      if r in steps and steps[r].size)
    callers = {r: set(called.get(r, ())) for r in routines}
    reached = {}
    for entry in routines:
        todo, seen = [entry], set()
        while todo:
            addr = todo.pop()
            if addr in seen or not steps[addr].size:
                continue
            seen.add(addr)
            reached.setdefault(addr, []).append(entry)
            for target in after[addr]:
                if target in callers and target != entry:
                    callers[target].add(addr)
                else:
                    todo.append(target)
    # An instruction two routines reach belongs to the one it stands in:
    # the nearest entry at or below it, and failing that the nearest
    # above. A routine that jumps into the body of another does not take
    # that body with it.
    owner = {}
    for addr, by in reached.items():
        below = [r for r in by if r <= addr]
        owner[addr] = max(below) if below else min(by)
    return Reach(steps, owner, {r: sorted(c) for r, c in callers.items()},
                 sorted(blind))


def spans(reach):
    """`{address: routines}` for every byte of every instruction walked.

    An address inside an instruction is still an address of its routine:
    a citation names an operand as often as an opcode. A byte is held
    once however many instructions the walk read over it: a jump into an
    operand reads the same bytes at two alignments.
    """
    held = {}
    for addr, entry in reach.owner.items():
        for byte in range(addr, addr + reach.steps[addr].size):
            held.setdefault(byte, set()).add(entry)
    return held
