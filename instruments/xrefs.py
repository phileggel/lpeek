#!/usr/bin/env python3
"""Every reference to an address in a 68000 image, by the way it refers.

    xrefs '$XXXXX'
    xrefs 0xXXXXX --images path/PROGRAM.BIN@0xLOAD

Reports operand references (classified by the opcode in front of them),
Bcc/BSR displacements, `jsr/jmp/lea/pea d16(pc)`, and hits with no opcode
— a table entry or record.
Every run ends with what the scan cannot reach, because the project's
recurring defect is a negative stated without one.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state

MANIFEST = state.path("images.json")

# opcode word -> (bytes from opcode to the absolute-long operand, meaning).
#
# The distance is the whole point. A `move.b #imm,(abs).L` keeps its
# operand at +4 and a `move.l #imm` at +6, so a fixed two-byte lookback
# misses both and prints an immediate-to-absolute write as "data or table
# entry" with the OPERAND address in the site column — a citation that
# looks exactly like a good one. Anything not in this table reports as
# data, never as a guessed instruction.
def resolve(data, off):
    """Every instruction start that could own the operand at `off`.

    Tries each distance the table knows; more than one match means the
    bytes are ambiguous without disassembling from a known start, and the
    caller prints all of them rather than picking.
    """
    out = []
    for dist in (2, 4, 6):
        if off < dist:
            continue
        word = int.from_bytes(data[off - dist:off - dist + 2], "big")
        for at, name in FORMS.get(word, ()):
            if at == dist:
                out.append((off - dist, name))
    return out


def parse_addr(text):
    text = text.strip()
    if text.startswith("$"):
        return int(text[1:], 16)
    return int(text, 0)


def load_images(specs):
    """`path@load` pairs, or the manifest when none are given.

    A manifest with no `images` is a refusal naming the key, not a
    KeyError: the manifest also carries `ranges`, which `citecheck.py`
    reads, so a campaign that has declared a region but dumped nothing yet
    has a valid manifest this tool cannot scan.
    """
    if not specs:
        if not state.FOUND:
            sys.exit(state.nowhere())
        if not MANIFEST.exists():
            sys.exit(f"no --images given and no manifest at {MANIFEST}")
        specs = json.loads(MANIFEST.read_text()).get("images")
        if not specs:
            sys.exit(f"no --images given and no `images` in {MANIFEST}")
    out = []
    for spec in specs:
        path, _, load = spec.rpartition("@")
        if not path:
            sys.exit(f"expected path@load, got {spec!r}")
        p = Path(path)
        if not p.is_absolute():
            p = state.root() / p
        if not p.exists():
            print(f"; skipping {p} — not present", file=sys.stderr)
            continue
        out.append((p, parse_addr(load), p.read_bytes()))
    return out


# What a campaign does about two images that share addresses, said by
# whatever refuses to choose between them.
APART = ("  Where they hold the same bytes, list them once in images.json. Else "
         "give\n  one a base of its own that no other image reaches, and write "
         "its addresses\n  there. See lpeek's README, `re/images.json`.")


def shared(images):
    """The first two of `(load, bytes, name)` that share addresses, as
    `(name, name, the first address)`, or None. An overlap of any two is
    one of two neighbours in address order."""
    found = sorted(image for image in images if image[1])
    for (lo, data, a), (hi, _, b) in zip(found, found[1:]):
        if hi < lo + len(data):
            return a, b, hi
    return None


def load_ranges(manifest=None):
    """`(first, last, text)` per `ranges` entry: regions with no dumped file.

    A campaign can cite a DATA or BSS segment constantly and have never
    dumped it. `citecheck` needs these to tell an address from a number;
    this file needs them to say that a target inside one was never
    scanned, which is a different statement from finding no reference.

    Here rather than in each caller, so the manifest keeps one reader per
    key.
    """
    where = manifest or MANIFEST
    if not where.exists():
        return []
    try:
        declared = json.loads(where.read_text()).get("ranges") or []
    except (OSError, ValueError) as why:
        sys.exit(f"cannot read the image manifest at {where}:\n  {why}")
    out = []
    for spec in declared:
        first, sep, last = str(spec).partition("..")
        if not sep:
            sys.exit(f"{where}: a `ranges` entry is `$START..$END`, got "
                     f"{spec!r}")
        try:
            out.append((parse_addr(first), parse_addr(last), str(spec)))
        except ValueError as why:
            sys.exit(f"{where}: cannot read range {spec!r}: {why}")
    return out


def operand_hits(data, load, target):
    """Positions holding the address as a big-endian long."""
    needle = target.to_bytes(4, "big")
    hits = []
    i = -1
    while True:
        i = data.find(needle, i + 1)
        if i < 0:
            break
        if i % 2:
            # Not an operand on a 68000, but still a byte pattern.
            hits.append((i, None, True))
            continue
        word = int.from_bytes(data[i - 2:i], "big") if i >= 2 else None
        hits.append((i, word, False))
    return hits


CONDITIONS = ["bra", "bsr", "bhi", "bls", "bcc", "bcs", "bne", "beq",
              "bvc", "bvs", "bpl", "bmi", "bge", "blt", "bgt", "ble"]


def branch_hits(data, load, target):
    """Bcc/BSR displacements resolving to the address.

    Both encodings: `6x dd`, and `6x 00 dddd`. The $FF form is 68020.
    """
    hits = []
    for off in range(0, len(data) - 3, 2):
        word = int.from_bytes(data[off:off + 2], "big")
        if word >> 12 != 6:
            continue
        disp8 = word & 0xFF
        if disp8 == 0:
            ext = int.from_bytes(data[off + 2:off + 4], "big", signed=True)
            dest = load + off + 2 + ext
            size = 4
        elif disp8 == 0xFF:
            continue
        else:
            dest = load + off + 2 + (disp8 - 256 if disp8 > 127 else disp8)
            size = 2
        if dest == target:
            name = CONDITIONS[(word >> 8) & 0xF]
            hits.append((off, name, size))
    return hits


# Fixed-opcode d16(PC) forms: a signed word displacement at +2, measured
# from the extension word rather than from the opcode.
#
# A hand-written binary calls through absolute longs, so this was invisible
# and looked like a corner case. A binary compiled from C does not: in one
# campaign's image `jsr d16(pc)` outnumbered `jmp (abs).L` several times, so
# the tool reported "0 references" for essentially every routine in it —
# while m68dis, in this same repository, printed the callers on screen.
def indexed_sites(data):
    """{register or None: site count} for every indexed operand.

    None is the PC-relative indexed family, which belongs to no register.
    """
    out = {}
    for off in range(0, len(data) - 3, 2):
        for reg, _ in INDEXED.get(
                int.from_bytes(data[off:off + 2], "big"), ()):
            out[reg] = out.get(reg, 0) + 1
    return out


def dispatch_sites(data):
    """{register: [(offset, mnemonic, displacement)]} for every `jsr/jmp
    d16(An)` — the CALL half of the one table, not a second copy of it."""
    return {reg: [(off, name, disp) for off, name, disp, how in sites
                  if how == "CALL"]
            for reg, sites in _all_sites(data).items()
            if any(how == "CALL" for *_, how in sites)}


def dispatch_hits(data, load, target, bases):
    """d16(An) sites reaching `target`, for the registers whose base is known."""
    hits = []
    for reg, sites in dispatch_sites(data).items():
        if reg not in bases:
            continue
        for off, name, disp in sites:
            if bases[reg] + disp == target:
                hits.append((off, f"{name} d16(a{reg})"))
    return hits


# d16(An) as a *data* operand: a variable reached through a base register.
#
# The address is never in the instruction — it is the register plus a
# displacement, computed at run time — so a query for the address finds
# nothing however hard it sweeps. Only a campaign's --base resolves one,
# and until it does these are counted rather than guessed at.
#
# Two things this table exists to get right, both of which a
# displacement-at-+2 assumption gets wrong:
#
#   The displacement is not always the first extension word. MOVEM puts
#   its register mask first; the immediate group and the static bit ops
#   put the immediate first; a MOVE to d16(An) puts the whole source EA
#   first. Assuming +2 misses every one of them, and for MOVEM and MOVE
#   those are the *write* sites — the direction a locator must not miss.
#
#   Direction is a property of the opcode, not of the field. `tst.w
#   d16(a4)` reads its EA and `clr.w d16(a4)` writes it, and both encode
#   it in the same six bits.
#
# READ / WRITE / RMW is what the instruction does to the memory. ADDR is
# `lea`/`pea`, which take the address without touching what is there.
#
# One opword maps to a *list*, because one instruction can carry the form
# twice: `move.w d16(a4),d16(a4)` is `$396C`, a read of one variable and a
# write of another, at two different extension words. Keyed one-to-one, the
# second entry overwrites the first and half those sites disappear.
DATA_EA = {}


def _add(word, entry):
    DATA_EA.setdefault(word, []).append(entry)


def _ea_words(mode, reg, size):
    """Extension words an effective address consumes before the next one."""
    if mode == 7:
        return {0: 1, 1: 2, 2: 1, 3: 1, 4: 2 if size == "l" else 1}.get(reg, 0)
    return 1 if mode in (5, 6) else 0


def _forms(ea):
    """(opword, extension-word index, direction, name) for every opcode that
    names a memory operand through this effective-address field.

    One description of the opcode map, applied to each addressing mode, so
    a family covered for one mode cannot be missing for another. `{ea}` in
    the name is filled in by the caller.

    `ext` is how many extension words the instruction places *before* this
    operand's own — the number a fixed +2 gets wrong for MOVEM, the
    immediate group and the static bit ops.
    """
    for code, size in ((0, "b"), (1, "w"), (2, "l")):
        for hi, name, how in ((0x4A, "tst", "READ"), (0x42, "clr", "WRITE"),
                              (0x44, "neg", "RMW"), (0x46, "not", "RMW")):
            yield (hi << 8) | (code << 6) | ea, 0, how, f"{name}.{size} {{ea}}"
        # The immediate group writes its operand before the address.
        for op, name in ((0, "ori"), (1, "andi"), (2, "subi"), (3, "addi"),
                         (5, "eori"), (6, "cmpi")):
            yield ((op << 9) | (code << 6) | ea,
                   2 if size == "l" else 1,
                   "READ" if name == "cmpi" else "RMW",
                   f"{name}.{size} {{ea}}")
        yield 0x4000 | code << 6 | ea, 0, "RMW", f"negx.{size} {{ea}}"
    # lea/pea take the address, they do not read through it.
    yield 0x4840 | ea, 0, "ADDR", "pea {ea}"
    for dreg in range(8):
        yield 0x41C0 | dreg << 9 | ea, 0, "ADDR", f"lea {{ea}} -> a{dreg}"
    # MOVEM: the register mask is the first extension word.
    for bit, width in ((0x0000, "w"), (0x0040, "l")):
        yield 0x4880 | bit | ea, 1, "WRITE", f"movem.{width} regs,{{ea}}"
        yield 0x4C80 | bit | ea, 1, "READ", f"movem.{width} {{ea}},regs"
    # Static bit ops put the bit number first; dynamic ones put it in a
    # register, so nothing precedes the operand.
    for op, name in ((0x0800, "btst"), (0x0840, "bchg"),
                     (0x0880, "bclr"), (0x08C0, "bset")):
        yield op | ea, 1, ("READ" if name == "btst" else "RMW"), \
            f"{name} #n,{{ea}}"
    for op, name in ((0x0100, "btst"), (0x0140, "bchg"),
                     (0x0180, "bclr"), (0x01C0, "bset")):
        for dreg in range(8):
            yield op | dreg << 9 | ea, 0, \
                ("READ" if name == "btst" else "RMW"), f"{name} Dn,{{ea}}"
    # The ALU group, both directions.
    for base, name in ((0xD000, "add"), (0x9000, "sub"), (0xC000, "and"),
                       (0x8000, "or"), (0xB000, "cmp/eor")):
        read, write = name.split("/") if "/" in name else (name, name)
        for dreg in range(8):
            for code, size in ((0, "b"), (1, "w"), (2, "l")):
                yield (base | dreg << 9 | code << 6 | ea, 0, "READ",
                       f"{read}.{size} {{ea}},Dn")
                yield (base | dreg << 9 | (code + 4) << 6 | ea, 0, "RMW",
                       f"{write}.{size} Dn,{{ea}}")
            if base in (0xD000, 0x9000, 0xB000):
                an = {0xD000: "adda", 0x9000: "suba", 0xB000: "cmpa"}[base]
                for code, size in ((3, "w"), (7, "l")):
                    yield (base | dreg << 9 | code << 6 | ea, 0, "READ",
                           f"{an}.{size} {{ea}},An")
    # divu/divs share OR's opword space at opmode 3 and 7; mulu/muls AND's.
    for base, pair in ((0x8000, ("divu", "divs")), (0xC000, ("mulu", "muls"))):
        for dreg in range(8):
            for code, name in ((3, pair[0]), (7, pair[1])):
                yield (base | dreg << 9 | code << 6 | ea, 0, "READ",
                       f"{name}.w {{ea}},Dn")
    for dreg in range(8):
        yield 0x4180 | dreg << 9 | ea, 0, "READ", "chk.w {ea},Dn"
    # addq/subq carry their immediate in the opword, not after it.
    for base, name in ((0x5000, "addq"), (0x5100, "subq")):
        for data in range(8):
            for code, size in ((0, "b"), (1, "w"), (2, "l")):
                yield (base | data << 9 | code << 6 | ea, 0, "RMW",
                       f"{name}.{size} #n,{{ea}}")
    for cond in range(16):
        yield 0x50C0 | cond << 8 | ea, 0, "WRITE", "scc {ea}"
    # Memory shifts and rotates: one bit, word only.
    for kind, name in enumerate(("as", "ls", "rox", "ro")):
        for way, arrow in ((0, "r"), (1, "l")):
            yield (0xE0C0 | kind << 9 | way << 8 | ea, 0, "RMW",
                   f"{name}{arrow} {{ea}}")
    yield 0x4800 | ea, 0, "RMW", "nbcd {ea}"
    yield 0x4AC0 | ea, 0, "RMW", "tas {ea}"
    yield 0x40C0 | ea, 0, "WRITE", "move sr,{ea}"
    yield 0x44C0 | ea, 0, "READ", "move {ea},ccr"
    yield 0x46C0 | ea, 0, "READ", "move {ea},sr"
    # CALL rather than ADDR: a jump through this operand is dispatch, and
    # the report counts dispatch separately from data because a campaign
    # reads the two for different reasons.
    yield 0x4E80 | ea, 0, "CALL", "jsr {ea}"
    yield 0x4EC0 | ea, 0, "CALL", "jmp {ea}"
    # MOVE with this EA as its source: the source's own extension words
    # come first, so its displacement is at index 0.
    for op, size in ((1, "b"), (3, "w"), (2, "l")):
        for dmode in range(8):
            for dreg in range(8):
                # An-direct is MOVEA, which has no byte form; as a
                # destination only abs.w/abs.l follow mode 7.
                if dmode == 1 and size == "b":
                    continue
                if dmode == 7 and dreg > 1:
                    continue
                yield ((op << 12) | dreg << 9 | dmode << 6 | ea, 0, "READ",
                       f"move.{size} {{ea}} ->")


def _data_ea():
    for reg in range(8):
        ea = 0o50 | reg                       # mode 5, this register
        text = f"d16(a{reg})"
        for word, ext, how, name in _forms(ea):
            _add(word, (reg, ext, how, name.format(ea=text)))
        # MOVE *to* d16(An). Only this mode can be a destination, so it is
        # not in _forms — and the source EA goes first, which is what a
        # fixed +2 gets wrong.
        for op, size in ((1, "b"), (3, "w"), (2, "l")):
            for smode in range(8):
                for sreg in range(8):
                    if smode == 1 and size == "b":
                        continue
                    if smode == 7 and sreg > 4:
                        continue
                    _add((op << 12) | reg << 9 | 5 << 6 | smode << 3 | sreg,
                         (reg, _ea_words(smode, sreg, size), "WRITE",
                          f"-> move.{size} d16(a{reg})"))
        # movep is the one form whose EA field is An-direct rather than
        # mode 5, so a generator keyed on the mode never reaches it.
        for dreg in range(8):
            for code, how, width in ((4, "READ", "w"), (5, "READ", "l"),
                                     (6, "WRITE", "w"), (7, "WRITE", "l")):
                _add(dreg << 9 | code << 6 | 0o10 | reg,
                     (reg, 0, how, f"movep.{width} d16(a{reg})"))


_data_ea()


# Where an absolute-long operand sits relative to its opcode, for every
# opcode that can name one. Generated from the same description as the
# other addressing modes, because a hand-listed version of this had a
# wrong distance in it: `move.l d16(An),(abs).L` was recorded at 6 bytes
# and the operand is at 4 — the source displacement is one word whatever
# the operand size — so those writes reported as "data or table entry"
# instead of naming the instruction.
FORMS = {}


def _abs_forms():
    for word, ext, how, name in _forms(0o71):        # mode 7 reg 1, abs.l
        FORMS.setdefault(word, []).append(
            (2 + ext * 2, name.format(ea="(abs).L")))
    # MOVE *to* an absolute long: the source EA goes first, and how many
    # words it takes is what a fixed distance gets wrong.
    for op, size in ((1, "b"), (3, "w"), (2, "l")):
        for smode in range(8):
            for sreg in range(8):
                if smode == 1 and size == "b":
                    continue
                if smode == 7 and sreg > 4:
                    continue
                FORMS.setdefault(
                    (op << 12) | 1 << 9 | 7 << 6 | smode << 3 | sreg,
                    []).append((2 + _ea_words(smode, sreg, size) * 2,
                                f"-> move.{size} (abs).L"))


_abs_forms()


# d16(PC) — the same opcode map as `d16(An)`, through the PC-relative
# effective address instead. A hand-written binary reaches its data this
# way constantly, and a table naming only `jsr/jmp/pea/lea` covered 11 of
# the 399 opwords that can encode it.
#
# PC-relative is readable only: the 68000 has no PC-relative destination,
# so the write and read-modify-write families are dropped here.
# `tst` and `cmpi` gained a PC-relative operand on the 68020. On a 68000
# they are not instructions, so an entry for one could only ever match
# data.
_PCREL_IS_68020 = ("tst.", "cmpi.")
PCREL = {}
for _word, _ext, _how, _name in _forms(0o72):
    if _how not in ("READ", "ADDR", "CALL"):
        continue
    if _name.startswith(_PCREL_IS_68020):
        continue
    PCREL.setdefault(_word, []).append((_ext, _name.format(ea="d16(pc)")))


def pcrel_hits(data, load, target):
    """PC-relative operands resolving to the address.

    The displacement is measured from the extension word that holds it,
    which is not always the first: the immediate group and the static bit
    ops put their operand ahead of it.
    """
    hits = []
    for off in range(0, len(data) - 3, 2):
        for ext, name in PCREL.get(
                int.from_bytes(data[off:off + 2], "big"), ()):
            at = off + 2 + ext * 2
            if at + 2 > len(data):
                continue
            disp = int.from_bytes(data[at:at + 2], "big", signed=True)
            if load + at + disp == target:
                hits.append((off, name))
    return hits


# The indexed forms, d8(An,Xn) and d8(PC,Xn). Counted, never resolved: the
# operand is a base plus a *scaled index held in a register*, so the target
# depends on two run-time facts and not one. `--base` cannot close that,
# and guessing the index would mean inventing a model of the binary.
#
# Counting is still the point. These are the largest single blind spot in
# both a compiled and a hand-written image, and a zero that does not
# mention them is a negative nobody can weigh.
# These tables overlap on purpose: `move.b $1012(pc),$20(a0)` has two
# memory operands, so it appears in PCREL for its source and in DATA_EA
# for its destination. Each entry describes one operand, so a site counted
# in both is counted once per operand and not twice for the same one.
INDEXED = {}
for _reg in range(8):
    for _word, _ext, _how, _name in _forms(0o60 | _reg):
        INDEXED.setdefault(_word, []).append(
            (_reg, _name.format(ea=f"d8(a{_reg},Xn)")))
for _word, _ext, _how, _name in _forms(0o73):
    if _how in ("READ", "ADDR", "CALL") and not _name.startswith(_PCREL_IS_68020):
        INDEXED.setdefault(_word, []).append(
            (None, _name.format(ea="d8(pc,Xn)")))


# jsr/jmp d16(An) — dispatch through a base register. 0x4EA8|n and 0x4EE8|n.
#
# Unlike d16(PC), the destination is not in the instruction: it depends on
# what An holds, which is a whole-program fact. So these are counted and
# reported as an unresolved gap rather than guessed at — a query that says
# "N displacements exist here and I cannot resolve them" turns a false
# negative into a visible hole, which is the whole job of the footer below.
#
# A campaign that knows the base can supply it with --base aN=$ADDR,
# and then they resolve exactly.


def _all_sites(data):
    """{register: [(offset, name, displacement, direction)]} for every
    `d16(An)` operand, dispatch and data alike."""
    out = {}
    for off in range(0, len(data) - 3, 2):
        for reg, ext, how, name in DATA_EA.get(
                int.from_bytes(data[off:off + 2], "big"), ()):
            at = off + 2 + ext * 2
            if at + 2 > len(data):
                continue
            disp = int.from_bytes(data[at:at + 2], "big", signed=True)
            out.setdefault(reg, []).append((off, name, disp, how))
    return out


def data_sites(data):
    """The data half: everything `_all_sites` found that is not a call."""
    return {reg: [s for s in sites if s[3] != "CALL"]
            for reg, sites in _all_sites(data).items()
            if any(s[3] != "CALL" for s in sites)}


def data_hits(data, load, target, bases):
    """d16(An) data sites reaching `target`, for registers whose base is known."""
    hits = []
    for reg, sites in data_sites(data).items():
        if reg not in bases:
            continue
        for off, name, disp, how in sites:
            if bases[reg] + disp == target:
                hits.append((off, f"{name} [{how}]"))
    return hits


# The memory forms the 68000 gives exactly one size and spells nowhere in
# the mnemonic. A sweep that scores them 0 drops them: `ror d16(a4)`
# touches two bytes, so it covers an odd address it never names, and the
# run then reports a negative over bytes it did not examine.
#
# Word forms only, because only a word can cover an address it does not
# name. The byte-wide sizeless forms — the bit operations, `nbcd`, `tas`,
# `Scc` — reach their own start and nothing else, so naming them here would
# change no answer and no count: both readers of this size discard them,
# one at `>= 2` and the other at a range that cannot hold a second address.
SIZELESS = {
    "asl": 2, "asr": 2, "lsl": 2, "lsr": 2,
    "rol": 2, "ror": 2, "roxl": 2, "roxr": 2,
}


def _access_size(name):
    """Bytes the operand touches.

    The mnemonic's own suffix where it has one, and `SIZELESS` where the
    instruction has a single size the name does not carry.

    Zero means *no data access at that address*, which is why `lea`, `pea`,
    `jmp` and `jsr` are absent from both. `lea` and `pea` compute the
    address and touch nothing there; `jmp` and `jsr` do fetch it, as the
    next instruction rather than as data, and a sweep answering "what reads
    this variable" is not asking about that.
    """
    for suffix, size in ((".b", 1), (".w", 2), (".l", 4)):
        if suffix in name:
            return size
    head = name.split()[0]
    # Every `move` reaching here is a status-register form — `sr` and `ccr`
    # in either direction — because the suffix test above has already taken
    # the sized ones. All of them are word, read and write alike.
    if head == "move":
        return 2
    return SIZELESS.get(head, 0)


def wider_hits(data, target, bases):
    """Sites whose access *covers* `target` without naming it.

    A displacement sweep answers about the address written down, not about
    the bytes touched. Three forms reach a target they never name: a
    `movem` whose register list is long enough to span it, a `.l`
    beginning at `target - 2` whose second word is the target, and a
    `movep`, which moves one byte per *word* and so touches every other
    byte from its displacement.

    `movep` is why the check cannot stop at `target - 2`: a contiguous
    access has that one overlapping start, since a word cannot begin at an
    odd address, but `movep.l` also reaches `target - 4` and `target - 6`.

    Only the registers `bases` names are examined; `wider_arms` reports
    what was and was not, per arm, so the two are read on the same footing.
    """
    hits = []
    for off in range(0, len(data) - 3, 2):
        for reg, ext, how, name in DATA_EA.get(
                int.from_bytes(data[off:off + 2], "big"), ()):
            if reg not in bases:
                continue
            at = off + 2 + ext * 2
            if at + 2 > len(data):
                continue
            disp = int.from_bytes(data[at:at + 2], "big", signed=True)
            start = bases[reg] + disp
            size = _access_size(name)
            if "movem" in name:
                # The mask is the first extension word, so it sits before
                # the displacement rather than after it.
                mask = int.from_bytes(data[off + 2:off + 4], "big")
                covered = range(start, start + size * bin(mask).count("1"))
            elif "movep" in name:
                # One byte per word: `.w` touches two bytes, `.l` four,
                # each two apart.
                covered = range(start, start + size * 2, 2)
            elif size:
                # Every size, not just `.l`: a `.w` covers an *odd* target
                # from `target - 1`, and an interior byte is exactly what a
                # query checks one at a time.
                covered = range(start, start + size)
            else:
                continue
            # A start equal to the target is an ordinary hit too.
            if start != target and target in covered:
                hits.append((off, name, covered))
    return hits


def wider_arms(data):
    """{register: {arm: count}} over every `d16(An)` site a wide access
    could use — `movem`, `movep`, and `.l`, which reaches `target - 2`.

    The sweep only walks registers `--base` names, so a negative is
    unreadable without the count of what it could not look at. Counting
    `movem` alone would understate that by the two larger arms.
    """
    out = {}
    for off in range(0, len(data) - 1, 2):
        for reg, _ext, _how, name in DATA_EA.get(
                int.from_bytes(data[off:off + 2], "big"), ()):
            if "movem" in name:
                arm = "movem"
            elif "movep" in name:
                arm = "movep"
            elif _access_size(name) >= 2:
                # `.w` covers an odd target from `target - 1`, so it is an
                # arm like the others. `.b` reaches only its own start,
                # which is an ordinary hit, so it is not one.
                arm = ".l" if _access_size(name) == 4 else ".w"
            else:
                continue
            out.setdefault(reg, {})[arm] = out.setdefault(reg, {}).get(arm, 0) + 1
    return out


CANNOT_SEE = """
; A linear sweep, so both directions can be wrong: a `6xxx` word inside
; data or inside another instruction's operands is reported as a branch,
; and a 32-bit data value equal to the address is reported as an operand.
; Check the ones that matter.
;
; NOT covered, and each of these has hidden a real reference before:
;   - a fall-through, where the instruction above runs into this address
;     and nothing names it at all
;   - a computed target: a jump table, an index scaled into a base, a
;     dispatch on a mode byte
;   - a write through an address register, or a block copy carrying the
;     address as data rather than as an operand
;   - anything reached as `d16(An)` — a call or a variable — unless
;     --base gives that register's value. In compiled code this is both
;     the dominant call form and where every global lives, and the counts
;     are printed above: treat a negative as unproven until each is
;     accounted for. They will rarely be zero, since a linear sweep finds
;     stray opcode words in data
;   - a --base hit is a SWEEP hit like the rest: the bytes matched an
;     opcode at an even offset, which data does too. "resolved" means the
;     displacement plus the base you gave equals the target, not that an
;     instruction is there
;   - a base copied into another register first. `movea.l a4,a0` and then
;     `d16(a0)` reaches the same variable under a register no --base
;     names, and nothing here tracks that
{wider}
;   - the indexed `d8(An,Xn)` and `d8(pc,Xn)` families, where a scaled
;     index held in a register is added at run time. The count above is
;     all this tool can honestly say about them: the target depends on
;     two run-time facts, so --base closes one and not the other
; Name which of these you did not reach rather than calling the list
; complete. PLAYBOOK.md has worked examples of the first three.
"""
# The wider-access bullet, in the two states the run can be in. The
# covering sweep reads displacements against the registers `--base` names,
# so what is still unreachable depends on whether any were given — and one
# unconditional paragraph is false in whichever run it does not describe.
#
# The convention this serves is that a reader quotes the cannot-see line
# rather than calling a negative complete, so a bullet disowning work the
# same run performed costs a campaign a proven negative.
WIDER_UNSWEPT = """\
;   - a WIDER access that covers the address without naming it: a
;     `movem.l` list spanning it, or a `.l` at target-2 whose second word
;     is the target. Nothing here resolves a displacement without --base,
;     so this answers about the address written down and not about the
;     bytes touched"""
WIDER_SWEPT = """\
;   - a WIDER access through a register no --base names, or through one of
;     the modes carrying no displacement: `(aN)`, `(aN)+` and `-(aN)`. The
;     covering sweep above reads displacements against the registers you
;     supplied, so those are what it reaches; the rest appear in neither
;     the swept count nor the covering list"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("address", help="$-hex (quote it), 0x-hex or decimal")
    ap.add_argument("--images", nargs="*", action="append", default=None,
                    metavar="PATH@LOAD", help="image and its load address")
    ap.add_argument("--base", action="append", default=[],
                    metavar="aN=ADDR",
                    help="a base register's value, so d16(aN) resolves")
    ap.add_argument("--context", type=int, default=6,
                    help="bytes either side of a data hit (default 6)")
    args = ap.parse_args()
    args.images = sum(args.images or [], [])

    target = parse_addr(args.address)
    bases = {}
    for spec in args.base:
        reg, _, value = spec.partition("=")
        reg = reg.strip().lower()
        # a8/a9 parse as digits and then match no register, so a typo
        # would look like a base was supplied and resolve nothing.
        if not (len(reg) == 2 and reg[0] == "a" and reg[1] in "01234567") \
                or not value:
            sys.exit(f"expected aN=ADDR with N in 0-7, got {spec!r}")
        try:
            bases[int(reg[1])] = parse_addr(value)
        except ValueError:
            sys.exit(f"--base {spec!r}: {value!r} is not an address")
    images = load_images(args.images)
    if not images:
        sys.exit("no images to scan")

    # A base for a register with no d16(aN) site resolves nothing and says
    # nothing: the report then lists the *other* registers as unresolved,
    # so the flag reads as "checked" over a query that checked nothing.
    if bases:
        present = set()
        for _, _, data in images:
            present |= set(dispatch_sites(data)) | set(data_sites(data))
        idle = sorted(set(bases) - present)
        if idle:
            named = ", ".join(f"a{r}" for r in idle)
            sys.exit(
                f"--base names {named}, which has no d16(aN) site in any "
                "image scanned.\n  Nothing would resolve and the report "
                "would not say so. Check the register,\n  or drop the flag."
            )

    total = 0
    for path, load, data in images:
        ops = operand_hits(data, load, target)
        brs = branch_hits(data, load, target)
        pcs = pcrel_hits(data, load, target)
        dsp = dispatch_hits(data, load, target, bases)
        dat = data_hits(data, load, target, bases)
        if not ops and not brs and not pcs and not dsp and not dat:
            continue
        print(f"=== {path.name} (load ${load:05X}) ===")
        for off, word, odd in ops:
            at = load + off
            if odd:
                print(f"  ${at:05X}  operand at an ODD offset — data, not code")
                continue
            starts = resolve(data, off)
            if len(starts) == 1:
                insn, kind = starts[0]
                print(f"  ${load + insn:05X}  {kind:24} operand at ${at:05X}")
            elif starts:
                print(f"  operand at ${at:05X} matches more than one form —")
                for insn, kind in starts:
                    print(f"    ${load + insn:05X}? {kind}")
            else:
                lo = max(0, off - args.context)
                around = data[lo:off + 4 + args.context].hex().upper()
                w = f"${word:04X}" if word is not None else "----"
                print(f"  ${at:05X}  data or table entry (preceding word {w})")
                print(f"           bytes {around}")
        for off, name, size in brs:
            print(f"  ${load + off:05X}  {name:16} {size}-byte displacement")
        for off, name in pcs:
            # :18, because `lea d16(pc) -> a0` is 17 and would otherwise
            # break alignment with the branch rows printed above it.
            print(f"  ${load + off:05X}  {name:18} pc-relative displacement")
        for off, name in dsp:
            print(f"  ${load + off:05X}  {name:18} resolved by a supplied base")
        for off, name in dat:
            print(f"  ${load + off:05X}  {name:34} resolved by a supplied base")
        total += len(ops) + len(brs) + len(pcs) + len(dsp) + len(dat)
        print()

    print(f"; {total} reference(s) to ${target:05X}")

    # A negative is not finished until the bytes are accounted for, not
    # just the address: the sweep above matches displacements that name
    # the target, and an access can cover it without naming it.
    if bases:
        wide, swept, unswept = [], {}, {}
        for path, load, data in images:
            wide += [(load + off, name, cov)
                     for off, name, cov in wider_hits(data, target, bases)]
            for reg, arms in wider_arms(data).items():
                side = swept if reg in bases else unswept.setdefault(reg, {})
                for arm, n in arms.items():
                    side[arm] = side.get(arm, 0) + n
        named = ", ".join(f"a{r}" for r in sorted(bases))
        if wide:
            print(f"; {len(wide)} wider access(es) cover ${target:05X} "
                  "without naming it:")
            for at, name, covered in wide:
                extent = f"${covered[0]:05X}..${covered[-1]:05X}"
                stride = " every 2nd byte" if covered.step == 2 else ""
                print(f";   ${at:05X}  {name:34} {extent}{stride}")
        else:
            # `d16(aN)` and the named registers, both said out loud: this
            # sweep walks no absolute, indexed or pc-relative wide access,
            # and reaches no register --base did not name.
            per_arm = ", ".join(f"{n} {a}" for a, n in sorted(swept.items()))
            print(f"; no wider d16({named}) access covers ${target:05X}: "
                  f"{sum(swept.values())} site(s) swept ({per_arm}), none "
                  f"covering; nothing else begins in ${target - 6:05X}.."
                  f"${target - 1:05X}")
        # A negative over the registers you named is not a negative over
        # the image. Say what was never looked at, per arm, or the line
        # reads as the second thing.
        if unswept:
            detail = "; ".join(
                "a%d %s" % (r, ", ".join(f"{n} {a}" for a, n in sorted(arms.items())))
                for r, arms in sorted(unswept.items()))
            print(f";   NOT swept: {detail} — no --base names those "
                  "registers")
        print(";   NOT swept in any case: absolute, indexed and "
              "pc-relative wide accesses")

    # A region the campaign declared but never dumped is a region no
    # reference can be found *in*. That qualifies every answer, not only a
    # query whose target happens to fall inside one: the address being
    # looked for is elsewhere, but code that mentions it may sit here.
    undumped = [text for first, last, text in load_ranges()
                if not any(load < last and first < load + len(data)
                           for _, load, data in images)]
    if undumped:
        print("; declared but never dumped, so nothing in "
              + ", ".join(undumped) + " was scanned:")
        print(";   a reference from inside one of those cannot appear above, "
              "however this query ends.")

    # The gap, counted rather than described. A campaign wrote "the BIOS
    # path appears unused" on the strength of a run that could not see
    # most of that binary's calls; a number here is what makes a negative
    # visibly unproven.
    for path, load, data in images:
        calls, reads = dispatch_sites(data), data_sites(data)
        rows, resolved = [], []
        for reg in sorted(set(calls) | set(reads)):
            call, read = calls.get(reg, []), reads.get(reg, [])
            disps = len({d for _, _, d in call} | {d for _, _, d, _ in read})
            if reg in bases:
                reach = len([1 for _, _, d in call
                             if bases[reg] + d == target])
                reach += len([1 for _, _, d, _ in read
                              if bases[reg] + d == target])
                resolved.append((reg, len(call), len(read), reach))
                continue
            rows.append((len(call) + len(read), reg, len(call), len(read),
                         disps))
        # Computed before the guard: an image can carry indexed operands and
        # no d16(An) at all, and skipping the whole footer would then say
        # nothing about the largest blind spot in it.
        idx = indexed_sites(data)
        if not rows and not resolved and not idx:
            continue
        print(f"; d16(aN) through a base register in {path.name}:")
        for _, reg, ncall, nread, disps in sorted(rows, reverse=True):
            # Real use reuses its displacements — one image runs several
            # dispatch sites to each of them. A sweep's stray words in data
            # do not: they come out near one displacement each, so saying so
            # keeps the register that matters from being buried.
            total_sites = ncall + nread
            noise = "  (count and spread look like sweep noise)" \
                if total_sites <= 8 and total_sites < disps * 2 else ""
            print(f";   a{reg}  {ncall:5} dispatch, {nread:5} data site(s), "
                  f"{disps:4} displacement(s) UNRESOLVED{noise}")
        if rows:
            # The site counts above partition — each site is filed under one
            # register — but the displacement column does not: a value used
            # under two registers is a set entry under each. Printed in a
            # column it invites addition, and has been added into an
            # evidence file as a total.
            print(";   the displacement column is per register and does "
                  "not sum; the site counts do")
        for reg, ncall, nread, reach in sorted(resolved):
            print(f";   a{reg}  {ncall:5} dispatch, {nread:5} data site(s) "
                  f"checked against ${bases[reg]:05X}, {reach} reaching this "
                  "address")
        if rows:
            print(";   Pass --base aN=$ADDR for a register holding a fixed "
                  "base; a negative is unproven until each is accounted for.")
        # The indexed forms get a count and nothing else. Their target is a
        # base plus a scaled index held in a register, so --base cannot
        # close them and no flag here should pretend to.
        if idx:
            shown = ", ".join(
                f"{'pc' if reg is None else f'a{reg}'} {count}"
                for reg, count in sorted(
                    idx.items(), key=lambda kv: -kv[1])[:6])
            print(f";   indexed d8(An,Xn)/d8(pc,Xn), never resolvable here: "
                  f"{shown}")
    print(CANNOT_SEE.format(
        wider=WIDER_SWEPT if bases else WIDER_UNSWEPT).strip())


if __name__ == "__main__":
    main()
