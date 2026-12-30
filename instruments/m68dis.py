#!/usr/bin/env python3
"""Disassemble 68000 code.

    m68dis.py --at '$XXXXX' [--length 0x90]     an address; nothing to get wrong
    m68dis.py FILE [OFFSET] [LENGTH] [BASE]     a raw window into a file
    either form, --symbols FILE                 with the names of routines

Prefer `--at`. The positional form takes an offset and a base as two
independent numbers that must satisfy `base == load + offset`, and a
listing built from a pair that does not is **correct code at wrong
addresses**: it decodes cleanly, it is internally consistent, its branch
targets agree with its own labels, and nothing in it looks wrong. One was
caught only because a second window over the same bytes disagreed, after
a routine had already been cited ten bytes off.

`--at` gives one number instead of two, so there is nothing to disagree.
The image and its load address come from `re/images.json`, which the
project already keeps because `xrefs.py` needs the same fact.

When the positional form names an image the manifest knows, the two
numbers are checked against it and a mismatch is refused rather than
printed. When it names one the manifest does not know, nothing can check
it, and the tool says so on stderr rather than implying otherwise.

`path@load` in the manifest means **byte 0 of the file sits at `load`**.
That holds for a RAM dump or a headerless image, and not for a GEMDOS
`.PRG`, whose 28-byte header precedes TEXT — list one and `--at` will
disassemble the header as code, cleanly, at the address you asked for.
`--at` cannot show its working the way a hand-computed offset did, so the
contract has to be right before the image is listed.

`--symbols` takes the file that hatarigato's `load_symbols` takes: a line
each, `address type name`, the address in hexadecimal, as `nm` prints it.
The addresses are those of the listing. A name goes on a line of its own
before the instruction it begins, and in a comment beside each `jsr`,
`jmp`, `bsr`, branch, `lea` and `pea` whose operand is its address. A file
`load_symbols` would refuse is refused here.
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402
sys.path.insert(0, state.pylib())
import capstone  # noqa: E402
from xrefs import APART, MANIFEST, load_images, parse_addr  # noqa: E402

# The OS call tables live in ostraps.py, which is the tool about OS
# calls; a second copy here is how two tools come to disagree about
# what $4A means. It knows BIOS too, which this file never did.
from ostraps import BIOS, GEMDOS, XBIOS, decode, pushed_number  # noqa: E402


def known_images(specs):
    """The images to reconcile against, or none because there are none.

    Strict about failure, deliberately. Swallowing an error here to keep a
    manifest-less run working also turns the base check off on a typo in
    `--images`, and prints the wrong listing at exit 0. A safety check that
    disables itself on a typo is worse than no check, because the output
    looks exactly as it does on a day nothing is wrong.
    """
    if specs:
        images = load_images(specs)         # exits on a spec it cannot parse
        if len(images) != len(specs):
            raise SystemExit(
                "not every --images path could be read, so the base could "
                "not be checked. Refusing rather than disassembling with "
                "the check silently off.")
        return images
    if not MANIFEST.exists():
        return []
    try:
        return load_images(None)
    except (ValueError, KeyError) as e:
        raise SystemExit(f"{MANIFEST} could not be read: {e!r}")


def window(args):
    """(path, offset, length, base), with the two numbers reconciled.

    Returns one consistent window however it was asked for, so the caller
    never holds an offset and a base that disagree.
    """
    images = known_images(args.images)
    if args.at is not None:
        if args.rest:
            raise SystemExit(
                "--at resolves the file itself, so %s is a second answer to "
                "the same question. Drop it, or use the positional form."
                % " ".join(args.rest))
        target = parse_addr(args.at)
        hits = [(p, load, len(d)) for p, load, d in images
                if load <= target < load + len(d)]
        if len(hits) > 1:
            named = ", ".join(f"{p.name}@${load:05X}" for p, load, _ in hits)
            raise SystemExit(
                f"${target:05X} is in more than one image: {named}\n"
                f"  ST overlays share addresses by construction, so name "
                f"one with --images PATH@LOAD.\n{APART}")
        if hits:
            path, load, _ = hits[0]
            off = target - load
            # Say which bytes answered. The positional form at least had
            # the filename on the command line; --at would otherwise leave
            # no trace of where a listing came from, in the tool whose
            # output becomes citations.
            note = f"; {path.name} @ ${load:05X}, file offset {off:#x}"
            return path, off, args.length or 0x200, target, note
        if not images and not state.FOUND:
            raise SystemExit(state.nowhere())
        known = ", ".join(f"{p.name}@${load:05X}" for p, load, _ in images)
        raise SystemExit(
            f"${target:05X} is in none of the images: {known or 'none listed'}\n"
            f"  Add the image to {MANIFEST}, or pass --images PATH@LOAD.")

    if not args.rest:
        raise SystemExit("give --at ADDRESS, or a file to read")
    path = Path(args.rest[0])
    nums = [int(a, 0) for a in args.rest[1:]]
    off = nums[0] if nums else 0
    length = args.length or (nums[1] if len(nums) > 1 else 0x200)
    stated = nums[2] if len(nums) > 2 else None

    # The manifest knows this file's load address, so the base is not a
    # free number: derive it, and refuse a stated one that disagrees.
    for image, load, _ in images:
        if image.resolve() == path.resolve():
            derived = load + off
            if stated is not None and stated != derived:
                raise SystemExit(
                    f"offset {off:#x} in {path.name} (load ${load:05X}) is "
                    f"address ${derived:05X}, not ${stated:05X}.\n"
                    f"  A listing built from the pair you gave would decode "
                    f"cleanly at addresses that are "
                    f"{abs(stated - derived)} byte(s) wrong.\n"
                    f"  Use --at '${derived:05X}' and let the offset follow"
                    f" — single-quoted, or the shell eats the $.\n"
                    f"  To label this image at a different base deliberately,"
                    f" restate it: --images {path}@<base>.")
            return path, off, length, derived, None

    # Nothing to reconcile against, so say the check did not run. Two free
    # numbers and no manifest is the shape that most needs saying: an
    # omitted base is the safe one.
    if stated is None and off:
        print(f"; no load address for {path.name}: labelling from ${off:05X}, "
              f"which is the file offset and not an address. Add it to "
              f"{MANIFEST.name} or pass a base.", file=sys.stderr)
    elif stated is not None:
        print(f"; {path.name} is in no image list, so ${stated:05X} was taken "
              f"on trust: nothing here can tell whether it matches offset "
              f"{off:#x}.", file=sys.stderr)
    return path, off, length, off if stated is None else stated, None


# The longest instruction `decode` prints, measured over all 65536 opcodes:
# a 68000's own maximum, an immediate long to an absolute long. Sized
# short, a window ends inside one and capstone fills the missing operands
# from whatever follows, silently.
PAD = 10

# One decoder for the module. Constructing one costs a failed
# `from . import ccapstone` every time, which a caller reading thousands
# of addresses pays thousands of times; the handle carries no per-call
# state, so sharing it changes nothing but the count.
_CS = capstone.Cs(capstone.CS_ARCH_M68K, capstone.CS_MODE_M68K_000)


def starts_between(data, load, lo, hi):
    """Instruction start addresses over [lo, hi), decoded from image bytes.

    Sound only over a span whose interior is pure instructions, which is
    the caller's claim to make from its asm: a linear decode over data
    yields plausible starts that certify nothing. A `dc.w` counts as a
    start too — the decoder has gaps the machine does not, and in a run
    the caller vouches for, the word after it is the next instruction
    either way. The window is PAD-extended for the
    reason `main` gives: a final instruction short of its extension
    words reads invented operands and under-reports its size.
    """
    code = data[lo - load:hi - load + PAD]
    out = set()
    for i in decode(_CS, code, lo):
        if i.address >= hi:
            break
        out.add(i.address)
    return out


def instruction_from(data, load, addr):
    """`mnemonic operands` for the instruction beginning at `addr`, or None.

    The image's bytes, already in hand. A caller holding them reads any
    number of addresses out of one copy; `instruction_at` is the same
    answer for a caller holding only a path.

    None covers every case where this reader has nothing to say — an
    address outside the image, bytes that decode to nothing — because a
    caller prints what it was given and must not print a guess dressed as
    a reading.

    **It cannot prove alignment.** A 68000 instruction stream carries no
    framing a decoder can recover from an arbitrary byte, so a decode
    starting mid-instruction yields something plausible and wrong. This
    reports what is at an address; it never certifies that an instruction
    begins there.
    """
    off = addr - load
    if off < 0:
        return None
    code = data[off:off + PAD + 2]
    if len(code) < 2:
        return None
    for i in decode(_CS, code, addr):
        said = f"{i.mnemonic} {i.op_str}".strip()
        # Capstone does not refuse an instruction whose extension words
        # fall outside the buffer: it invents them and under-reports the
        # size, so an overrun cannot be found from the size alone. What it
        # does show is whether the decode ran to the last byte available,
        # and that is the state where an overrun and a fit are the same
        # picture — the buffer is only short at the end of the file,
        # because `PAD` is sized above the longest instruction, so this
        # says "the bytes ran out here" without a second test.
        #
        # An instruction ending exactly at the last byte is captioned too.
        # It is indistinguishable from one truncated there, and the
        # conservative side of that is the one that does not certify.
        if i.size >= len(code):
            said += "   ; the image ends here, so any operands past it "
            said += "are invented"
        return said
    return None


def instruction_at(path, load, addr):
    """`instruction_from`, for a caller holding a path rather than bytes.

    None on a file it cannot open, for the same reason the core returns
    None: the caller prints what it is given.
    """
    try:
        return instruction_from(path.read_bytes(), load, addr)
    except OSError:
        return None


# What `load_symbols` takes: the types Hatari knows, the longest name, and
# the characters it cuts a name at.
SYMBOL_TYPES = set("TtWwDdRrBbAa")
SYMBOL_NAME = 128
SYMBOL_CUTS = "$?@;"


def load_symbols(path):
    """`{address: name}`, or a refusal naming the line.

    All of the file or none of it: one read in part gives a listing that
    looks complete.
    """
    try:
        # From the bytes: a text read would end a line at a lone CR.
        text = Path(path).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as why:
        raise SystemExit(f"{path}: {why}")
    # Python splits words at these four, and `load_symbols` does not.
    text = re.sub("[\x1c-\x1f]", "\0", text)
    symbols, names = {}, set()
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip() or line.startswith("#"):
            continue
        words = line.split()
        why = None
        if len(words) != 3:
            why = "an address, a type and a name are needed"
        elif not re.fullmatch("[+]?[0-9a-fA-F]+", words[0]):
            why = f"{words[0]!r} is no hexadecimal address"
        elif int(words[0], 16) >= 1 << 24:
            why = f"{words[0]} is above the 24 bits of the machine's"
        elif words[1] not in SYMBOL_TYPES:
            why = f"{words[1]!r} is no type that Hatari takes"
        elif (len(words[2]) > SYMBOL_NAME
                or not re.fullmatch("[!-~]+", words[2])
                or set(words[2]) & set(SYMBOL_CUTS)):
            why = (f"{words[2]!r}: a name has {SYMBOL_NAME} ASCII characters "
                   f"at most, and none of {' '.join(SYMBOL_CUTS)}")
        elif words[2] in names:
            why = f"{words[2]!r} is there twice"
        elif int(words[0], 16) in symbols:
            why = (f"{words[2]!r} has the address of "
                   f"{symbols[int(words[0], 16)]!r}")
        if why:
            raise SystemExit(f"{path}: line {n}: {why}")
        symbols[int(words[0], 16)] = words[2]
        names.add(words[2])
    if not symbols:
        raise SystemExit(f"{path}: it holds no symbol")
    return symbols


# An operand that is one address and nothing else, as capstone prints it: a
# branch's, after the counter of a `dbcc`, or before the register of a `lea`.
ADDRESS = re.compile(r"(?:d\d, )?\$([0-9a-f]+)(\.[wl]|\(pc\))?(?:, a\d)?")


def address_given(i, op):
    """The address the operand of `i` gives, when `i` goes there or takes
    it: `op` is its first word. None for any other instruction."""
    if i.mnemonic == "dc.w" or not (
            op & 0xF000 == 0x6000               # bra, bsr, bcc
            or op & 0xF0F8 == 0x50C8            # dbcc
            or op & 0xFF80 == 0x4E80            # jsr, jmp
            or op & 0xF1C0 == 0x41C0            # lea
            or op & 0xFFC0 == 0x4840):          # pea
        return None
    said = ADDRESS.fullmatch(i.op_str)
    if not said:
        return None
    addr = int(said.group(1), 16)
    if said.group(2) == ".w" and addr & 0x8000:
        addr |= 0xFF0000
    # A 68000 puts twenty-four bits on the bus.
    return addr & 0xFFFFFF


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rest", nargs="*", metavar="FILE [OFFSET] [LENGTH] [BASE]")
    ap.add_argument("--at", help="an address; the image and offset follow")
    ap.add_argument("--length", type=lambda s: int(s, 0),
                    help="bytes to disassemble (default 0x200)")
    ap.add_argument("--images", nargs="*", action="append", metavar="PATH@LOAD",
                    help="image and its load address; the manifest otherwise")
    ap.add_argument("--symbols", metavar="FILE",
                    help="names of routines, a line each: address type name")
    args = ap.parse_args()
    args.images = sum(args.images or [], [])
    symbols = load_symbols(args.symbols) if args.symbols is not None else {}
    path, off, length, base, note = window(args)
    if note:
        print(note)
    # Read past the window and print only what starts inside it.
    #
    # Capstone does not refuse an instruction whose extension words fall
    # outside the buffer: it invents them AND under-reports the size, so
    # the overrun cannot be detected afterwards. `303C 00FF` is
    # `move.w #$ff,d0`, four bytes; hand Capstone the first two and it
    # returns `move.w #$aaaa,d0` with size 2. An immediate poisoned that
    # way announces itself; a displacement does not — `60 00 00 2C` is a
    # `bra.w` with a +0x2C displacement, so the target is instruction + 2
    # + 0x2C; truncated it reads as a branch somewhere else entirely,
    # which is plausible, wrong and silent.
    #
    # `PAD` is sized to the longest instruction `decode` prints, so a
    # window padded by it always has the real operands for anything
    # starting inside it.
    raw = path.read_bytes()
    code = raw[off : off + length + PAD]
    short = max(0, (off + length + PAD) - len(raw))
    recent, begun = [], set()
    pos = 0
    if short:
        print(f"; the window reaches the end of the file — the last {short} "
              f"bytes of padding are missing, so a final instruction may "
              f"still read invented operands")
    for i in decode(_CS, code, base):
        if i.address - base >= length:
            break
        note = ""
        if i.mnemonic == "trap":
            n = int(i.op_str.replace("#$", "").replace("#", ""), 16)
            api = {1: GEMDOS, 13: BIOS, 14: XBIOS}.get(n)
            if api is not None:
                # ostraps' walk, not "the last immediate seen": that
                # latched onto any earlier move, across rts and across
                # routines, and with the full tables it turned a vague
                # "; XBIOS" into a confident wrong "; Setcolor".
                number = pushed_number(recent + [i])
                kind = {1: "GEMDOS", 13: "BIOS", 14: "XBIOS"}[n]
                note = (f" ; {api[number]}" if number in api
                        else f" ; {kind}")
        at = i.address - base
        given = address_given(i, int.from_bytes(code[at:at + 2], "big"))
        if given in symbols:
            note = f" ; {symbols[given]}"
        if i.address in symbols:
            print(f"{symbols[i.address]}:")
            begun.add(i.address)
        recent.append(i)
        print(f"{i.address:08x}  {i.mnemonic:<9} {i.op_str}{note}")
        pos = i.address - base + i.size
    # A name no line begins at: the listing, or the file, is off there.
    end = base + max(pos, min(length, len(code)))
    for addr in sorted(set(symbols) - begun):
        if base <= addr < end:
            print(f"; {symbols[addr]}: no instruction of this listing begins "
                  f"at ${addr:05X}")
    if pos < length and pos < len(code):        # an odd last byte
        print(f"{base + pos:08x}  dc.w ${code[pos:].hex()}")


if __name__ == "__main__":
    main()
