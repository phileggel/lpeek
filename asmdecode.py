#!/usr/bin/env python3
"""Writes a region of a module's `dc.b` as source that assembles to the same
bytes.

    asmdecode asm/MODULE.s '$START' '$END' Name
    asmdecode --print asm/MODULE.s '$START' '$END' Name

The region is the instructions from START up to END, which is the address
after the last one. `Name` goes on the entry, and `Name` with its address
on each place inside that an instruction of the region goes to or takes.
An address outside takes the label that the source has for it, or stays an
address. A number is never given a label: a long that has the value of
one is as readily a count. The partial `dc.b` line at each end is kept,
with its own address, and a new line ends as the line it replaces.

**It chooses no region.** That an extent is code, and where it ends, is
what the analysis established: a linear decode of data gives instructions
too.

**Every instruction is held to its own bytes.** The source is assembled as
it was and as it would be, and one that the assembler refuses or writes
in another way stays a `dc.b` line with its address, under a comment that
gives the instruction: a byte immediate whose unused byte is set, which no
source can say. The report counts them, and `placeholders` goes on
counting their bytes.

**Nothing is written** where the region ends inside an instruction, holds
a word that is no instruction, is not `dc.b` from end to end, or would not
assemble to the bytes that the source gives today. Nor where the source
does not assemble with a table of its labels after it, which is how each
is measured: a label in a conditional that is not taken, or an `end`
ahead of the last line, is a refusal. `--print` writes the
lines to standard output and leaves the file alone.

What a campaign writes its own way is asked of `asmdecode` in
`re/project.json`: the line that opens a label, and the equates that name
a variable. A variable is named where an instruction takes its address,
as an operand or as a long immediate, and off the register that the
equates are counted from.
"""

import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402
from asmbuild import VASM, assemble  # noqa: E402
from m68dis import _CS, PAD  # noqa: E402
from ostraps import decode, is_data  # noqa: E402
from placeholders import MARKER  # noqa: E402
from xrefs import parse_addr  # noqa: E402

README = "  See lpeek's README, `asmdecode` in `The campaign's project.json`."
LABEL = re.compile(r"^([A-Za-z_]\w*):", re.M)
# No name of a campaign's: it closes the table that measures the labels.
END = "lpeek_asmdecode_end"
ERROR = re.compile(r'^error \d+ in line (\d+) of "([^"]+)"', re.M)
REGISTERS = ["a%d" % n for n in range(8)]

HEX = re.compile(r"\$[0-9a-f]+")
PC = re.compile(r"\$([0-9A-F]+)(?=\(pc)")
LONG = re.compile(r"\$([0-9A-F]+)\.l")
SHORT = re.compile(r"\$([89A-F][0-9A-F]{3})\.w")
IMMEDIATE = re.compile(r"(?<=#)\$([0-9A-F]+)")
D16 = re.compile(r"(-?)\$([0-9A-F]+)\((a[0-7])\)")
# The assembler takes these with no size, and gives each the only one it has.
UNSIZED = re.compile(r"(btst|bset|bclr|bchg|exg|swap)\..")


def refuse(text):
    raise SystemExit(text + "\n  Nothing was written.")


def layout(source, text):
    """What `text` assembles to: `(image, base, {address: label})`.

    The labels are measured, not read: a table of them is assembled after
    the source, and the label that closes it gives the address of the
    first byte. A label read from a comment is where somebody said it was.
    """
    names = LABEL.findall(text)
    table = "".join(f"\tdc.l\t{name}\n" for name in names)
    made = built(source, f"{text}\n{END}:\n{table}\tdc.l\t{END}\n")
    if isinstance(made, str):
        refuse(f"{source} does not assemble with the table of its labels "
               f"after it:\n{made.rstrip()}\n  Where it assembles without "
               "that table, it holds a label that the assembler passes "
               "over, in a conditional that is not taken.")
    size = len(made) - 4 * (len(names) + 1)
    values = [int.from_bytes(made[at:at + 4], "big")
              for at in range(size, len(made), 4)]
    labels = {}
    for name, value in zip(names, values):
        labels.setdefault(value, name)
    return made[:size], values[-1] - size, labels


def built(source, text):
    """The bytes that `text` assembles to in the place of `source`, or the
    assembler's words."""
    with tempfile.TemporaryDirectory(prefix="asmdecode-") as tmp:
        src, out = Path(tmp) / source.name, Path(tmp) / "out.bin"
        src.write_text(text, encoding="utf-8")
        ok, why = assemble(VASM, src, out, f"-I{source.parent}")
        return out.read_bytes() if ok else why


def rows(lines):
    """`{line: (address, bytes as written, digits of the address)}` for each
    `dc.b` line that nobody has decoded and that says where it is."""
    found = {}
    for n, line in enumerate(lines):
        row = MARKER.match(line.rstrip("\r"))
        if row and not row.group(2):
            found[n] = (int(row.group(3), 16), row.group(1).split(","),
                        len(row.group(3)))
    return found


def held(source, lines, start, end):
    """The lines that hold the region: `(first, last, address of the first,
    their bytes as written, digits of an address)`."""
    seeded = rows(lines)

    def holder(addr):
        for n, (at, tokens, _) in seeded.items():
            if at <= addr < at + len(tokens):
                return n
        refuse(f"no dc.b line of {source} holds ${addr:X}: the region is "
               "decoded already, or is not in this module.")

    first, last = holder(start), holder(end - 1)
    at, tokens = seeded[first][0], []
    for n in range(first, last + 1):
        if n not in seeded:
            refuse(f"{source}:{n + 1}: ${start:X}-${end - 1:X} is not dc.b "
                   f"from end to end: {lines[n].strip()!r}")
        if seeded[n][0] != at + len(tokens):
            refuse(f"{source}:{n + 1}: the dc.b line says ${seeded[n][0]:X} "
                   f"where the lines before it end at ${at + len(tokens):X}.")
        tokens += seeded[n][1]
    return first, last, at, tokens, seeded[first][2]


def instructions(code, start, end):
    """The instructions of the region, each with its bytes, from what `code`
    gives from `start` to past `end`."""
    found = []
    for i in decode(_CS, code, start):
        if i.address >= end:
            break
        if is_data(i):
            refuse(f"${i.address:X} holds {i.op_str.upper()}, a word that is "
                   "no instruction: the region holds data, or does not "
                   "start on an instruction.")
        if i.address + i.size > end:
            refuse(f"the region ends at ${end:X}, inside the instruction at "
                   f"${i.address:X}.")
        at = i.address - start
        found.append((i, code[at:at + i.size]))
    return found


def setup():
    """What the campaign's `asmdecode` asks: `(label line, {base: {value:
    name}})`."""
    try:
        asked = state.optional("asmdecode", dict)
    except SystemExit as why:
        refuse(str(why))
    where = state.path("project.json")
    label = asked.get("label", "{name}:")
    names = asked.get("names", [])
    if not isinstance(label, str) or not label.startswith("{name}:"):
        refuse(f"{where}: 'label' of 'asmdecode' must be a line that opens "
               "with {name}:\n" + README)
    if not isinstance(names, list):
        refuse(f"{where}: 'names' of 'asmdecode' must be a list.\n" + README)
    given = {}
    for entry in names:
        try:
            path, base, pattern = entry
            pattern = re.compile(pattern, re.M)
            if (not isinstance(path, str)
                    or base not in REGISTERS + ["absolute"]
                    or not {"name", "value"} <= set(pattern.groupindex)):
                raise ValueError
        except (TypeError, ValueError, re.error):
            refuse(f"{where}: {entry!r} of 'names' of 'asmdecode' is not "
                   "[path, base, regex], the base an address register or "
                   "\"absolute\",\n  the regex naming (?P<name>...) and "
                   "(?P<value>...).\n" + README)
        try:
            text = (state.root() / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as why:
            refuse(f"{where}: 'names' of 'asmdecode' gives {path}:\n  {why}")
        for found in pattern.finditer(text):
            value = found.group("value").replace("$", "0x")
            try:
                value = int(value, 0)
            except ValueError:
                refuse(f"{path}: {found.group('value')!r}, the value of "
                       f"{found.group('name')}, is no number.")
            given.setdefault(base, {}).setdefault(value, found.group("name"))
    return label, given


def spelled(i, raw, label, names):
    """The line of `i` as the source writes it. `label` gives the name of
    an address, or None."""
    def place(addr):
        return label(addr) or f"${addr:X}"

    def variable(found):
        return names.get("absolute", {}).get(int(found.group(1), 16),
                                             found.group(0))

    def held_at(found):
        return label(int(found.group(1), 16)) or variable(found)

    def off(found):
        value = int(found.group(2), 16) * (-1 if found.group(1) else 1)
        name = names.get(found.group(3), {}).get(value)
        return f"{name}({found.group(3)})" if name else found.group(0)

    mnemonic = UNSIZED.sub(r"\1", i.mnemonic)
    op = HEX.sub(lambda m: m.group(0).upper(), i.op_str).replace(", ", ",")
    if not op:
        return "\t" + mnemonic
    word = int.from_bytes(raw[:2], "big")
    # A branch, whose last operand is where it goes.
    if word & 0xF000 == 0x6000 or word & 0xF0F8 == 0x50C8:
        head, comma, target = op.rpartition(",")
        return f"\t{mnemonic}\t{head}{comma}{place(int(target[1:], 16))}"
    # The decoder counts a displacement from the second word. It stands in
    # the third where a list of registers or the number of a bit comes
    # first: `movem` from memory, `btst #`.
    late = 2 if word & 0xFFBE == 0x4CBA or word & 0xFFFE == 0x083A else 0
    op = PC.sub(lambda m: place(int(m.group(1), 16) + late), op)
    op = LONG.sub(held_at, op)
    op = D16.sub(off, op)
    # A long that has the value of a variable's address is that address. One
    # that has the value of a label's is as readily a number, and so is the
    # count that a quick instruction or a shift holds in its first word.
    if (mnemonic.endswith(".l") and word >> 12 not in (0x5, 0xE)
            and not mnemonic.startswith("movem")):
        op = IMMEDIATE.sub(variable, op)
    op = SHORT.sub(r"$FFFF\1.w", op)
    return f"\t{mnemonic}\t{op}"


def decoded(source, text, start, end, name):
    """`(the new text, the lines of the region, how many are kept as
    data)`."""
    if start & 1 or end & 1 or end <= start:
        refuse(f"${start:X} up to ${end:X} is no region: an instruction "
               "starts at an even address, and the end is past the start.")
    lines = text.split("\n")
    first, last, at, tokens, digits = held(source, lines, start, end)
    image, base, labels = layout(source, text)
    # Past the end of the image, the decoder makes up the words that an
    # instruction lacks, and says that it is shorter: zeroes are given, so
    # that one cut by the end is seen to pass it.
    code = image[start - base:end - base + PAD] + bytes(PAD)
    written = bytes(int(t[1:], 16) for t in tokens[start - at:end - at])
    if start < base or image[start - base:end - base] != written:
        refuse(f"the dc.b lines of ${start:X}-${end - 1:X} do not hold what "
               f"{source} assembles to there: their addresses are not the "
               "module's, or the source ends before its last line.")
    found = instructions(code, start, end)
    opens, names = setup()
    # Every address that a line of the region would name, where one of its
    # instructions begins.
    asked = set()
    for i, raw in found:
        spelled(i, raw, asked.add, names)
    inside = asked & {i.address for i, _ in found} - {start}

    def label(addr):
        if addr == start:
            return name
        if addr in inside:
            return f"{name}At{addr:0{digits}X}"
        return labels.get(addr)

    def row(at, some):
        return (f"\tdc.b\t{','.join(some)}\t; ${at:0{digits}X}"
                if some else None)

    head = row(at, tokens[:start - at])
    tail = row(end, tokens[end - at:])
    # A new line ends as the first of those it replaces.
    cr = "\r" if lines[first].endswith("\r") else ""
    data = set()
    while True:
        body, line_of = [], {}
        for n, (i, raw) in enumerate(found):
            if i.address == start or i.address in inside:
                body.append(opens.replace("{name}", label(i.address))
                            .replace("{addr}", f"{i.address:0{digits}X}"))
            line_of[first + (head is not None) + len(body) + 1] = n
            said = spelled(i, raw, label, names)
            if n in data:
                body.append(f"; {' '.join(said.split())}, which the "
                            "assembler does not write as these bytes")
                said = row(i.address, [f"${b:02X}" for b in raw])
            body.append(said)
        new = lines[:first] + [r + cr for r in [head] + body + [tail]
                               if r is not None] + lines[last + 1:]
        made = built(source, "\n".join(new))
        if isinstance(made, str):
            bad = {line_of[int(n)] for n, path in ERROR.findall(made)
                   if Path(path).name == source.name and int(n) in line_of}
        elif made == image:
            return "\n".join(new), body, len(data)
        else:
            differs = next((n for n, (a, b) in enumerate(zip(made, image))
                            if a != b), min(len(made), len(image))) + base
            bad = {n for n, (i, _) in enumerate(found)
                   if i.address <= differs < i.address + i.size}
            made = (f"at ${differs:X}, the source would not assemble to the "
                    "bytes it gives today.")
        if not bad - data:
            refuse(f"{name} at ${start:X}-${end - 1:X} cannot be written:\n"
                   + made.rstrip())
        data |= bad


def main(argv):
    show = argv[1:2] == ["--print"]
    args = argv[2:] if show else argv[1:]
    if len(args) != 4:
        print(__doc__)
        return 2
    source = Path(args[0])
    if state.AROUND is None:
        refuse(state.nowhere())
    if state.AROUND not in source.resolve().parents:
        refuse(f"{source} is not in {state.AROUND}, the campaign that holds "
               "the working directory.")
    try:
        with open(source, encoding="utf-8", newline="") as held_open:
            text = held_open.read()
    except (OSError, UnicodeDecodeError) as why:
        refuse(f"cannot read {source}:\n  {why}")
    try:
        start, end, name = parse_addr(args[1]), parse_addr(args[2]), args[3]
    except ValueError:
        refuse(f"{args[1]} up to {args[2]}: an address is written $1A2B or "
               "0x1A2B.")
    if not LABEL.fullmatch(name + ":"):
        refuse(f"{name!r} is no name for a label.")
    if shutil.which(VASM) is None:
        refuse(f"{VASM} not found: without the assembler, nothing says that "
               "the region is written as its bytes.")
    new, body, data = decoded(source, text, start, end, name)
    if show:
        print("\n".join(body))
        return 0
    with open(source, "w", encoding="utf-8", newline="") as held_open:
        held_open.write(new)
    print(f"{name}: {len(body)} lines at ${start:X}-${end - 1:X}"
          + (f", {data} instruction(s) kept as dc.b" if data else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
