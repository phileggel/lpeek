"""`asmdecode.py`: a region of `dc.b` written as source of the same bytes.

The assembler is a stand-in, as for `asmbuild`: it knows the few
instructions of one module, and fails the way an assembler fails. What is
held here is what the tool does around it: which lines it replaces, what
it names, what it keeps as data, and that a refusal leaves the file as it
was. That a 68000's instructions come back as their bytes is what a
campaign's own assembler says, on its own module.
"""

import json
import os
import shutil
import unittest

from support import KIT, Suite

# Enough of vasm for the module below: two passes, the instructions that
# the module holds but `swap`, and the first error alone, with its line:
# vasm too stops before it has given them all. A bit
# instruction takes no size, and a short address is written in full, as
# for vasm. `tst.w` is written twice and `reset` as nothing: an
# assembler that makes an instruction longer than it was, or shorter.
STUB = r'''#!/usr/bin/env python3
import pathlib
import re
import sys

args = sys.argv[1:]
if "-no-opt" not in args:
    sys.exit("stub: called without -no-opt, so byte-identity proves nothing")
out = pathlib.Path(args[args.index("-o") + 1])
src = pathlib.Path(args[-1])
folders = [pathlib.Path(a[2:]) for a in args if a.startswith("-I")]
symbols, errors = {}, []


def value(text):
    text = re.sub(r"\.[lw]$", "", text.strip())
    if text.startswith("-"):
        return -value(text[1:])
    if text.startswith("$"):
        return int(text[1:], 16)
    return symbols[text]


def be(number, size):
    return (number & (256 ** size - 1)).to_bytes(size, "big")


FORMS = [
    (r"nop$", 2, lambda m, pc: b"\x4E\x71"),
    (r"rts$", 2, lambda m, pc: b"\x4E\x75"),
    (r"move\.w\t(\S+)\(a4\),d1$", 4,
     lambda m, pc: b"\x32\x2C" + be(value(m[1]), 2)),
    (r"move\.w\t(\S+),d0$", 6, lambda m, pc: b"\x30\x39" + be(value(m[1]), 4)),
    (r"beq\.b\t(\S+)$", 2,
     lambda m, pc: b"\x67" + be(value(m[1]) - pc - 2, 1)),
    (r"cmpi\.b\t#(\S+),d0$", 4,
     lambda m, pc: b"\x0C\x00\x00" + be(value(m[1]), 1)),
    (r"jsr\t(\S+)\(pc\)$", 4,
     lambda m, pc: b"\x4E\xBA" + be(value(m[1]) - pc - 2, 2)),
    (r"jsr\t(\S+)$", 6, lambda m, pc: b"\x4E\xB9" + be(value(m[1]), 4)),
    (r"btst\t#(\S+),d0$", 4,
     lambda m, pc: b"\x08\x00\x00" + be(value(m[1]), 1)),
    (r"lea\.l\t\$FFFF8240\.w,a0$", 4, lambda m, pc: b"\x41\xF8\x82\x40"),
    (r"move\.l\t#(\S+),d0$", 6, lambda m, pc: b"\x20\x3C" + be(value(m[1]), 4)),
    (r"tst\.w\td0$", 4, lambda m, pc: b"\x4A\x40\x4A\x40"),
    (r"reset$", 0, lambda m, pc: b""),
    (r"dbra\td0,(\S+)$", 4,
     lambda m, pc: b"\x51\xC8" + be(value(m[1]) - pc - 2, 2)),
    (r"movem\.l\t(\S+)\(pc\),d0-d1$", 6,
     lambda m, pc: b"\x4C\xFA\x00\x03" + be(value(m[1]) - pc - 4, 2)),
    (r"movem\.w\t(\S+)\(pc,d0\.w\),d0-d1$", 6,
     lambda m, pc: b"\x4C\xBB\x00\x03\x00" + be(value(m[1]) - pc - 4, 1)),
    (r"btst\t#(\S+),(\S+)\(pc\)$", 6,
     lambda m, pc: b"\x08\x3A\x00" + be(value(m[1]), 1)
     + be(value(m[2]) - pc - 4, 2)),
    (r"btst\t#(\S+),(\S+)\(pc,d0\.w\)$", 6,
     lambda m, pc: b"\x08\x3B\x00" + be(value(m[1]), 1) + b"\x00"
     + be(value(m[2]) - pc - 4, 1)),
    (r"addq\.l\t#\$8,a7$", 2, lambda m, pc: b"\x50\x8F"),
    (r"asl\.l\t#\$8,d0$", 2, lambda m, pc: b"\xE1\x80"),
    (r"dc\.b\t(\S+)$", 1, None), (r"dc\.w\t(\S+)$", 2, None),
    (r"dc\.l\t(\S+)$", 4, None),
]


def lines_of(path):
    for n, line in enumerate(path.read_text().split("\n"), 1):
        code = line.split(";", 1)[0].rstrip()
        include = re.match(r'\tinclude\t"(.+)"$', code)
        if include:
            for folder in folders + [path.parent]:
                if (folder / include[1]).is_file():
                    yield from lines_of(folder / include[1])
        else:
            yield path, n, code


def assemble(final):
    pc, base, image = 0, None, bytearray()
    for path, n, code in lines_of(src):
        label = re.match(r"(\w+):", code)
        if label:
            if not final and label[1] in symbols:
                errors.append((path, n, f"symbol <{label[1]}> redefined"))
            symbols[label[1]] = pc
            code = code[label.end():]
        equate = re.match(r"(\w+)\s+equ\s+(\S+)$", code)
        if equate:
            symbols[equate[1]] = value(equate[2])
            continue
        code = code.strip()
        if code.startswith("org\t"):
            pc = value(code[4:])
            base = pc if base is None else base
            continue
        if not code:
            continue
        for pattern, size, encode in FORMS:
            found = re.match(pattern, code)
            if not found:
                continue
            if encode is None:
                parts = found[1].split(",")
                made = b"".join(be(value(p), size) for p in parts) if final \
                    else bytes(size * len(parts))
            else:
                made = encode(found, pc) if final else bytes(size)
            break
        else:
            if not final:
                errors.append((path, n, f"unknown mnemonic <{code.split()[0]}>"))
            continue
        image += made
        pc += len(made)
    return bytes(image)


try:
    assemble(False)
    image = assemble(True)
except KeyError as why:
    errors.append((src, 1, f"undefined symbol <{why.args[0]}>"))
if errors:
    sys.exit("\n".join(f'error 2 in line {n} of "{path}": {why}'
                       for path, n, why in errors[:1]))
out.write_bytes(image)
'''

EQUATES = ("Slot\tequ\t$1034\nbssFlag\tequ\t-$10\nSIZE\tequ\t$1034\n"
           "Nil\tequ\t$0\nEight\tequ\t$8\n")

# `nop` is decoded; the rest is seeded. The region is $1004 up to $1032:
# the first row keeps two bytes ahead of it, and two follow in the third.
HEAD = ('\tinclude\t"equates.i"\n'
        "\torg\t$1000\n"
        "Before:\n"
        "\tnop\n")
SEEDED = ("\tdc.b\t$4E,$71,$30,$39,$00,$00,$10,$34,$67,$06,$0C,$00,$FF,$05,"
          "$48,$40\t; $01002\n"
          "\tdc.b\t$32,$2C,$FF,$F0,$4E,$B9,$00,$00,$10,$00,$4E,$BA,$FF,$E2,"
          "$08,$00\t; $01012\n"
          "\tdc.b\t$00,$00,$41,$F8,$82,$40,$20,$3C,$00,$00,$10,$34,$A0,$00,"
          "$4E,$75,$12,$34\t; $01022\n")
TAIL = "\tdc.b\t$FF,$FF\t; $01034\n"
MODULE = HEAD + SEEDED + TAIL
IMAGE = bytes.fromhex("4E71" "4E71" "303900001034" "6706" "0C00FF05" "4840"
                      "322CFFF0" "4EB900001000" "4EBAFFE2" "08000000"
                      "41F88240" "203C00001034" "A000" "4E75" "1234" "FFFF")
REGION = ("asm/m.s", "$1004", "$1032", "Take")

# What the region becomes with no `asmdecode` in the configuration. The
# byte immediate has its unused byte set, and the stand-in knows no
# `swap`: both stay rows of bytes, under the instruction.
DECODED = ("Take:\n"
           "\tmove.w\t$1034.l,d0\n"
           "\tbeq.b\tTakeAt01012\n"
           "; cmpi.b #$5,d0, which the assembler does not write as these "
           "bytes\n"
           "\tdc.b\t$0C,$00,$FF,$05\t; $0100C\n"
           "; swap d0, which the assembler does not write as these bytes\n"
           "\tdc.b\t$48,$40\t; $01010\n"
           "TakeAt01012:\n"
           "\tmove.w\t-$10(a4),d1\n"
           "\tjsr\tBefore\n"
           "\tjsr\tBefore(pc)\n"
           "\tbtst\t#$0,d0\n"
           "\tlea.l\t$FFFF8240.w,a0\n"
           "\tmove.l\t#$1034,d0\n"
           "\tdc.w\t$A000\n"
           "\trts\n")
WRITTEN = (HEAD + "\tdc.b\t$4E,$71\t; $01002\n" + DECODED
           + "\tdc.b\t$12,$34\t; $01032\n" + TAIL)

NAMES = [["asm/equates.i", "absolute",
          r"^(?P<name>Slot|Nil)\s+equ\s+(?P<value>\$[0-9A-F]+)"],
         ["asm/equates.i", "a4",
          r"^(?P<name>bss\w+)\s+equ\s+(?P<value>-?\$[0-9A-F]+)"]]


class Decoded(Suite):

    def seeded(self, module=MODULE, asked=None):
        project = {} if asked is None else {"asmdecode": asked}
        camp = self.campaign(project=json.dumps(project), images=None,
                             verified=None)
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        stub = camp.root / "vasmstub"
        stub.write_text(STUB)
        stub.chmod(0o755)
        camp.write("asm/modules.txt", "m  media/m.bin\n")
        camp.write("asm/equates.i", EQUATES)
        camp.write("asm/m.s", module)
        (camp.root / "media").mkdir()
        (camp.root / "media" / "m.bin").write_bytes(IMAGE)
        return camp

    def run_tool(self, camp, name, *args, vasm=None):
        env = dict(os.environ, VASM=vasm or str(camp.root / "vasmstub"))
        return camp.tool(name, *args, env=env)

    def decode(self, camp, *args, **kw):
        args = args or REGION
        return self.run_tool(camp, "asmdecode.py", *args, **kw)

    def source(self, camp):
        return (camp.root / "asm" / "m.s").read_bytes().decode("latin-1")

    def small(self, *rows, **kw):
        """A campaign whose module is these rows of bytes, from $1000."""
        at, module = 0x1000, '\tinclude\t"equates.i"\n\torg\t$1000\n'
        for row in rows:
            some = bytes.fromhex(row)
            module += "\tdc.b\t{}\t; ${:05X}\n".format(
                ",".join(f"${b:02X}" for b in some), at)
            at += len(some)
        return self.seeded(module=module, **kw)

    def refusal(self, name, want, camp, *args, **kw):
        """A check whose subject is a refusal: its words, a red exit that
        is no crash, and the file as it was."""
        before = self.source(camp)
        got, out = self.decode(camp, *args, **kw)
        kept = (self.refused(got) == "refused" and "Traceback" not in out
                and "\n  Nothing was written." in out
                and self.source(camp) == before)
        self.check(name, want, out, 0 if kept else 1)


class TestItWritesTheRegion(Decoded):

    def test_the_stand_in_assembles_the_module(self):
        # Without this, every check below could pass on a stand-in that
        # lays down nothing.
        got, out = self.run_tool(self.seeded(), "asmbuild.py",
                                 "asm/modules.txt")
        self.check("the stand-in for the assembler gives the module's "
                   "bytes", "  m         ok   52 of 54 bytes placeholder",
                   out, got.returncode)

    def test_the_lines_it_writes(self):
        camp = self.seeded()
        got, out = self.decode(camp)
        self.check("asmdecode says what it wrote, and what it kept as data",
                   "Take: 16 lines at $1004-$1031, 2 instruction(s) kept as "
                   "dc.b", out, got.returncode)
        self.check("asmdecode writes the region, a label on its entry and "
                   "on the place a branch goes to", "as expected",
                   "as expected" if self.source(camp) == WRITTEN
                   else self.source(camp), got.returncode)
        self.check("asmdecode keeps the partial dc.b line at each end, "
                   "with its own address",
                   "\tdc.b\t$4E,$71\t; $01002\nTake:", self.source(camp),
                   0 if "\trts\n\tdc.b\t$12,$34\t; $01032\n"
                   in self.source(camp) else 1)
        built, said = self.run_tool(camp, "asmbuild.py", "asm/modules.txt")
        self.check("asmbuild finds the module identical once a region is "
                   "written, and still counts the bytes of what is kept",
                   "  m         ok   12 of 54 bytes placeholder",
                   said, built.returncode)

    def test_print_leaves_the_file_alone(self):
        camp = self.seeded()
        got, out = self.decode(camp, "--print", *REGION)
        self.check("asmdecode --print writes the lines to standard output",
                   DECODED, got.stdout, got.returncode)
        self.check("...and leaves the file alone", "untouched",
                   "untouched" if self.source(camp) == MODULE else "written",
                   got.returncode)

    def test_from_a_folder_below_the_root(self):
        camp = self.seeded()
        vasm = str(camp.root / "vasmstub")
        camp.root, root = camp.root / "asm", camp.root
        got, out = self.decode(camp, "m.s", *REGION[1:], vasm=vasm)
        camp.root = root
        self.check("asmdecode writes the same lines from a folder below "
                   "the root", "as expected",
                   "as expected" if self.source(camp) == WRITTEN else out,
                   got.returncode)

    def test_from_below_with_names(self):
        camp = self.seeded(asked={"names": NAMES})
        vasm = str(camp.root / "vasmstub")
        camp.root, root = camp.root / "asm", camp.root
        got, out = self.decode(camp, "m.s", *REGION[1:], vasm=vasm)
        camp.root = root
        self.check("asmdecode reads the equates from the campaign's root, "
                   "from a folder below it", "\tmove.w\tSlot,d0\n",
                   self.source(camp), got.returncode)

    def test_a_counted_branch(self):
        camp = self.small("4E7151C8FFFC4E75")
        got, out = self.decode(camp, "asm/m.s", "$1000", "$1008", "Take")
        self.check("asmdecode names the place a counted branch goes to",
                   "Take:\n\tnop\n\tdbra\td0,Take\n\trts\n",
                   self.source(camp), got.returncode)
        self.check("asmdecode says nothing of data where it kept none",
                   "Take: 4 lines at $1000-$1007\n", out, got.returncode)

    def test_a_place_behind_a_word_of_the_instruction(self):
        # The displacement is the third word of each: a list of registers
        # or the number of a bit stands before it.
        camp = self.small("4E714E71" "4CFA0003FFFA" "4CBB000300F4"
                          "083A0003FFEE" "083B000300E8" "4E75")
        got, out = self.decode(camp, "asm/m.s", "$1000", "$101E", "Take")
        self.check("asmdecode labels the place that an instruction takes "
                   "from the program counter, behind a word of its own",
                   "\tnop\nTakeAt01002:\n\tnop\n"
                   "\tmovem.l\tTakeAt01002(pc),d0-d1\n"
                   "\tmovem.w\tTakeAt01002(pc,d0.w),d0-d1\n"
                   "\tbtst\t#$3,TakeAt01002(pc)\n"
                   "\tbtst\t#$3,TakeAt01002(pc,d0.w)\n\trts\n",
                   self.source(camp), got.returncode)

    def test_rows_with_another_count_of_digits(self):
        module = ("\torg\t$1000\n\tdc.b\t$4E,$71,$4E,$71,$67,$FC,$4E,$75,"
                  "$12,$34\t; $001000\n")
        camp = self.seeded(module=module)
        got, out = self.decode(camp, "asm/m.s", "$1000", "$1008", "Take")
        self.check("asmdecode writes an address with the digits that the "
                   "dc.b lines give theirs",
                   "TakeAt001002:\n\tnop\n\tbeq.b\tTakeAt001002\n\trts\n"
                   "\tdc.b\t$12,$34\t; $001008\n", self.source(camp),
                   got.returncode)

    def test_an_assembler_that_makes_an_instruction_shorter(self):
        camp = self.small("4E714E70")
        got, out = self.decode(camp, "asm/m.s", "$1000", "$1004", "Take")
        self.check("asmdecode keeps as bytes the instruction that the "
                   "assembler ends the module short of",
                   "Take:\n\tnop\n; reset, which the assembler does not "
                   "write as these bytes\n\tdc.b\t$4E,$70\t; $01002\n",
                   self.source(camp), got.returncode)

    def test_two_instructions_that_the_assembler_refuses(self):
        # It names one at a time, and the second stands a line lower once
        # the first is kept under its comment.
        camp = self.small("48404E7148404E75")
        got, out = self.decode(camp, "asm/m.s", "$1000", "$1008", "Take")
        self.check("asmdecode keeps each instruction that the assembler "
                   "refuses, whichever it names first",
                   "\tdc.b\t$48,$40\t; $01000\n\tnop\n; swap d0, which the "
                   "assembler does not write as these bytes\n"
                   "\tdc.b\t$48,$40\t; $01004\n\trts\n", self.source(camp),
                   got.returncode)

    def test_a_line_end_of_two_bytes_on_one_line(self):
        module = MODULE.replace("Before:\n", "Before:\r\n")
        camp = self.seeded()
        (camp.root / "asm" / "m.s").write_bytes(module.encode())
        got, out = self.decode(camp)
        self.check("asmdecode leaves each line that it does not replace "
                   "with the end it has", "as expected",
                   "as expected" if self.source(camp)
                   == WRITTEN.replace("Before:\n", "Before:\r\n")
                   else self.source(camp), got.returncode)

    def test_line_ends_of_two_bytes(self):
        camp = self.seeded(module=MODULE.replace("\n", "\r\n"))
        (camp.root / "asm" / "m.s").write_bytes(
            MODULE.replace("\n", "\r\n").encode())
        got, out = self.decode(camp)
        self.check("asmdecode ends each line as the source ends its own",
                   "as expected",
                   "as expected" if self.source(camp)
                   == WRITTEN.replace("\n", "\r\n") else self.source(camp),
                   got.returncode)

    def test_a_long_that_has_the_value_of_a_label(self):
        camp = self.seeded(module=HEAD + SEEDED + "Table:\n" + TAIL)
        got, out = self.decode(camp)
        self.check("asmdecode gives an address the label that the source "
                   "has for it", "\tmove.w\tTable,d0\n", self.source(camp),
                   got.returncode)
        self.check("asmdecode leaves as a number a long that has the value "
                   "of a label", "\tmove.l\t#$1034,d0\n", self.source(camp),
                   got.returncode)

    def test_a_region_that_holds_what_was_kept(self):
        camp = self.seeded()
        self.decode(camp)
        self.refusal("asmdecode refuses a region that holds an instruction "
                     "kept as bytes, and names its comment",
                     "is not dc.b from end to end: '; swap d0, which",
                     camp, "asm/m.s", "$100C", "$1012", "Again")

    def test_two_labels_at_one_address(self):
        camp = self.seeded(module=MODULE.replace("Before:\n",
                                                 "Before:\nAgain:\n"))
        got, out = self.decode(camp)
        self.check("asmdecode takes the first label that the source has "
                   "for an address", "\tjsr\tBefore\n\tjsr\tBefore(pc)\n",
                   self.source(camp), got.returncode)

    def test_a_region_that_is_whole_lines(self):
        camp = self.seeded(module=HEAD + SEEDED.replace(
            "$4E,$71,$30", "$4E,$71\t; $01002\n\tdc.b\t$30").replace(
            "$48,$40\t; $01002", "$48,$40\t; $01004") + TAIL)
        got, out = self.decode(camp)
        self.check("asmdecode leaves no empty dc.b line ahead of a region "
                   "that starts a line",
                   "\tdc.b\t$4E,$71\t; $01002\nTake:\n\tmove.w",
                   self.source(camp), got.returncode)


class TestWhatTheCampaignAsks(Decoded):

    def test_the_line_that_opens_a_label(self):
        camp = self.seeded(asked={"label": "{name}:\t\t; ${addr}"})
        got, out = self.decode(camp)
        self.check("asmdecode writes the address beside a label where the "
                   "campaign asks for it", "Take:\t\t; $01004\n",
                   self.source(camp), got.returncode)
        self.check("...on a label inside the region too",
                   "TakeAt01012:\t\t; $01012\n", self.source(camp),
                   got.returncode)

    def test_the_names_of_the_variables(self):
        camp = self.seeded(asked={"names": NAMES})
        got, out = self.decode(camp)
        self.check("asmdecode names a variable at an address as the "
                   "equates do", "\tmove.w\tSlot,d0\n", self.source(camp),
                   got.returncode)
        self.check("...and where its address is taken",
                   "\tmove.l\t#Slot,d0\n", self.source(camp),
                   got.returncode)
        self.check("asmdecode leaves as it is a number that is no long, "
                   "whatever the equates name", "\tbtst\t#$0,d0\n",
                   self.source(camp), got.returncode)
        self.check("asmdecode names a variable off a register as the "
                   "equates do", "\tmove.w\tbssFlag(a4),d1\n",
                   self.source(camp), got.returncode)
        built, said = self.run_tool(camp, "asmbuild.py", "asm/modules.txt")
        self.check("...and asmbuild finds the module identical",
                   "  m         ok   12 of 54 bytes placeholder", said,
                   built.returncode)

    def test_an_address_that_has_a_label_and_a_name(self):
        camp = self.seeded(module=HEAD + SEEDED + "Table:\n" + TAIL,
                           asked={"names": NAMES})
        got, out = self.decode(camp)
        self.check("asmdecode gives an address its label ahead of the name "
                   "that the equates have for it", "\tmove.w\tTable,d0\n",
                   self.source(camp), got.returncode)

    def test_two_names_of_one_value(self):
        names = [["asm/equates.i", "absolute",
                  r"^(?P<name>Slot|SIZE)\s+equ\s+(?P<value>\$[0-9A-F]+)"]]
        camp = self.seeded(asked={"names": names})
        got, out = self.decode(camp)
        self.check("asmdecode takes the first name that the equates have "
                   "for a value", "\tmove.w\tSlot,d0\n", self.source(camp),
                   got.returncode)

    def test_a_count_that_has_the_value_of_a_name(self):
        names = [["asm/equates.i", "absolute",
                  r"^(?P<name>Eight)\s+equ\s+(?P<value>\$[0-9A-F]+)"]]
        camp = self.small("508FE180203C000000084E75",
                          asked={"names": names})
        got, out = self.decode(camp, "asm/m.s", "$1000", "$100C", "Take")
        self.check("asmdecode leaves as a number the count that a quick "
                   "instruction or a shift holds, and names the long beside "
                   "them", "\taddq.l\t#$8,a7\n\tasl.l\t#$8,d0\n"
                   "\tmove.l\t#Eight,d0\n", self.source(camp),
                   got.returncode)

    def test_a_list_of_no_register(self):
        camp = self.small("48E700004E75", asked={"names": NAMES})
        got, out = self.decode(camp, "asm/m.s", "$1000", "$1006", "Take")
        self.check("asmdecode gives no name to a list of registers",
                   "; movem.l #$0,-(a7), which", self.source(camp),
                   got.returncode)

    def test_equates_that_are_no_text(self):
        camp = self.seeded(asked={"names": [["asm/latin.i", "a4",
                                             NAMES[1][2]]]})
        (camp.root / "asm" / "latin.i").write_bytes(b"; d\xE9cod\xE9\n")
        self.refusal("asmdecode refuses equates that are not UTF-8",
                     "'names' of 'asmdecode' gives asm/latin.i", camp)

    def test_an_equate_that_the_pattern_leaves_out(self):
        # SIZE has the value of Slot and is written after it: a pattern
        # that took every equate would still say Slot, so the pattern is
        # turned to take SIZE alone.
        names = [["asm/equates.i", "absolute",
                  r"^(?P<name>SIZE)\s+equ\s+(?P<value>\$[0-9A-F]+)"]]
        camp = self.seeded(asked={"names": names})
        got, out = self.decode(camp)
        self.check("asmdecode takes a name from the equates that the "
                   "pattern matches, and from no other",
                   "\tmove.w\tSIZE,d0\n", self.source(camp), got.returncode)

    def test_what_is_asked_in_another_shape(self):
        for what, asked, want in (
                ("whose label line opens with no name", {"label": "; {addr}"},
                 "must be a line that opens with {name}:"),
                ("that is no object", [], "'asmdecode' must be"),
                ("whose label line is no text", {"label": 5},
                 "must be a line that opens with {name}:"),
                ("with a name that is no list", {"names": [5]},
                 "is not [path, base, regex]"),
                ("with a path that is no text",
                 {"names": [[5, "a4", NAMES[1][2]]]},
                 "is not [path, base, regex]"),
                ("whose names are no list", {"names": "asm/equates.i"},
                 "'names' of 'asmdecode' must be a list"),
                ("with a name of two parts", {"names": [["asm/equates.i",
                                                        "a4"]]},
                 "is not [path, base, regex]"),
                ("with a base that is no register",
                 {"names": [[NAMES[0][0], "d0", NAMES[0][2]]]},
                 "is not [path, base, regex]"),
                ("with a pattern that names no value",
                 {"names": [[NAMES[0][0], "a4", r"^(?P<name>\w+)"]]},
                 "is not [path, base, regex]"),
                ("with a pattern that is none",
                 {"names": [[NAMES[0][0], "a4", "(?P<name>"]]},
                 "is not [path, base, regex]"),
                ("with equates that are not there",
                 {"names": [["asm/none.i", "a4", NAMES[1][2]]]},
                 "gives asm/none.i"),
                ("with a value that is no number",
                 {"names": [[NAMES[0][0], "a4",
                             r"^(?P<name>\w+)\s+(?P<value>equ)"]]},
                 "is no number")):
            self.refusal("asmdecode refuses a configuration " + what, want,
                         self.seeded(asked=asked))


class TestItRefuses(Decoded):

    def test_a_region_that_ends_inside_an_instruction(self):
        self.refusal("asmdecode refuses a region that ends inside an "
                     "instruction",
                     "the region ends at $1008, inside the instruction at "
                     "$1004", self.seeded(), "asm/m.s", "$1004", "$1008",
                     "Take")

    def test_an_assembler_that_makes_an_instruction_longer(self):
        # What follows the first `tst.w` is then compared with other bytes
        # than its own, and keeping it as data changes nothing: it ends.
        module = "\torg\t$1000\n\tdc.b\t$4A,$40,$4A,$40,$4E,$75\t; $01000\n"
        self.refusal("asmdecode refuses, and ends, where no instruction "
                     "kept as data gives the bytes back",
                     "at $1004, the source would not assemble to the bytes "
                     "it gives today", self.seeded(module=module),
                     "asm/m.s", "$1000", "$1006", "Take")

    def test_an_instruction_that_the_module_ends_inside(self):
        self.refusal("asmdecode refuses a region whose last instruction "
                     "the module ends inside",
                     "the region ends at $1004, inside the instruction at "
                     "$1002", self.small("4E716000"), "asm/m.s", "$1000",
                     "$1004", "Take")

    def test_rows_of_zeroes_past_the_module(self):
        module = ("\torg\t$1000\n\tdc.b\t$4E,$71,$4E,$75\t; $01000\n"
                  "\tdc.b\t$00,$00,$00,$00\t; $02000\n")
        self.refusal("asmdecode refuses dc.b lines of zeroes at an address "
                     "past the module", "do not hold what asm/m.s assembles "
                     "to there", self.seeded(module=module), "asm/m.s",
                     "$2000", "$2004", "Take")

    def test_rows_at_an_address_before_the_module(self):
        module = ("\torg\t$1010\n\tdc.b\t$4E,$71,$4E,$71,$4E,$75,$4E,$71,"
                  "$4E,$71,$4E,$71,$4E,$71,$4E,$71\t; $01000\n")
        self.refusal("asmdecode refuses dc.b lines at an address before "
                     "the module", "do not hold what asm/m.s assembles to "
                     "there", self.seeded(module=module), "asm/m.s", "$1000",
                     "$1006", "Take")

    def test_no_campaign(self):
        camp = self.seeded()
        source = camp.root / "asm" / "m.s"
        camp.root, root = self.tmp(), camp.root
        got, out = self.decode(camp, source, *REGION[1:],
                               vasm=str(root / "vasmstub"))
        camp.root = root
        self.check("asmdecode refuses outside a campaign, and says that "
                   "it wrote nothing", "\n  Nothing was written.", out,
                   0 if self.refused(got) == "refused"
                   and "Traceback" not in out
                   and self.source(camp) == MODULE else 1)

    def test_rows_that_do_not_follow_each_other(self):
        module = MODULE.replace("; $01012", "; $01014")
        self.refusal("asmdecode refuses dc.b lines that do not follow each "
                     "other, and names the line",
                     "asm/m.s:6: the dc.b line says $1014 where the lines "
                     "before it end at $1012", self.seeded(module=module))

    def test_a_source_that_is_not_there(self):
        self.refusal("asmdecode refuses a source that is not there",
                     "cannot read asm/none.s", self.seeded(), "asm/none.s",
                     "$1004", "$1032", "Take")

    def test_a_source_that_is_no_text(self):
        camp = self.seeded()
        (camp.root / "asm" / "m.s").write_bytes(
            MODULE.replace("Before:", "Before:\t; d\xE9cod\xE9")
            .encode("latin-1"))
        self.refusal("asmdecode refuses a source that is not UTF-8",
                     "cannot read asm/m.s", camp)

    def test_rows_that_give_an_offset(self):
        self.refusal("asmdecode takes no dc.b line that gives an offset "
                     "and no address", "no dc.b line of asm/m.s holds $1004",
                     self.seeded(module=MODULE.replace("; $0", "; +$0")))

    def test_a_region_that_holds_data(self):
        self.refusal("asmdecode refuses a region that holds a word that is "
                     "no instruction", "$1032 holds $1234, a word that is no "
                     "instruction", self.seeded(), "asm/m.s", "$1004",
                     "$1034", "Take")

    def test_a_region_that_is_not_dc_b_from_end_to_end(self):
        module = MODULE.replace("$48,$40\t; $01002\n",
                                "$48,$40\t; $01002\nMiddle:\n")
        self.refusal("asmdecode refuses a region that is not dc.b from end "
                     "to end, and names the line",
                     "asm/m.s:6: $1004-$1031 is not dc.b from end to end: "
                     "'Middle:'", self.seeded(module=module))

    def test_a_region_that_is_decoded_already(self):
        self.refusal("asmdecode refuses a region that no dc.b line holds",
                     "no dc.b line of asm/m.s holds $1000", self.seeded(),
                     "asm/m.s", "$1000", "$1002", "Take")

    def test_a_region_at_an_odd_address(self):
        self.refusal("asmdecode refuses a region at an odd address",
                     "$1005 up to $1032 is no region", self.seeded(),
                     "asm/m.s", "$1005", "$1032", "Take")

    def test_a_region_that_ends_before_it_starts(self):
        self.refusal("asmdecode refuses a region that ends before it "
                     "starts", "$1032 up to $1004 is no region",
                     self.seeded(), "asm/m.s", "$1032", "$1004", "Take")

    def test_a_region_that_ends_at_an_odd_address(self):
        self.refusal("asmdecode refuses a region that ends at an odd "
                     "address", "$1004 up to $1031 is no region",
                     self.seeded(), "asm/m.s", "$1004", "$1031", "Take")

    def test_a_region_of_nothing(self):
        self.refusal("asmdecode refuses a region of no byte",
                     "$1004 up to $1004 is no region", self.seeded(),
                     "asm/m.s", "$1004", "$1004", "Take")

    def test_a_name_that_the_source_has(self):
        self.refusal("asmdecode refuses a result that does not assemble, "
                     "with the assembler's words",
                     "symbol <Before> redefined", self.seeded(), "asm/m.s",
                     "$1004", "$1032", "Before")

    def test_a_source_that_does_not_assemble(self):
        self.refusal("asmdecode refuses a source that does not assemble "
                     "with the table of its labels",
                     "asm/m.s does not assemble with the table of its "
                     "labels after it:\nerror 2 in line 9",
                     self.seeded(module=MODULE + "\tBOGUS\n"))

    def test_rows_whose_addresses_are_not_the_module_s(self):
        module = HEAD.replace("$1000", "$2000") + SEEDED + TAIL
        self.refusal("asmdecode refuses dc.b lines whose addresses are not "
                     "the module's", "do not hold what asm/m.s assembles to "
                     "there", self.seeded(module=module))

    def test_no_assembler(self):
        self.refusal("asmdecode refuses with no assembler, and does not "
                     "skip", "no_such_assembler_anywhere not found",
                     self.seeded(), vasm="no_such_assembler_anywhere")

    def test_a_name_that_is_no_label(self):
        self.refusal("asmdecode refuses a name that is no label",
                     "'Take it' is no name for a label", self.seeded(),
                     "asm/m.s", "$1004", "$1032", "Take it")

    def test_an_address_that_is_none(self):
        self.refusal("asmdecode refuses an address that is none",
                     "an address is written $1A2B or 0x1A2B", self.seeded(),
                     "asm/m.s", "start", "$1032", "Take")

    def test_a_source_outside_the_campaign(self):
        camp = self.seeded()
        other = self.tmp() / "m.s"
        other.write_text(MODULE)
        self.refusal("asmdecode refuses a source outside the campaign",
                     "is not in", camp, other, "$1004", "$1032", "Take")

    def test_another_call(self):
        camp = self.seeded()
        got, out = self.decode(camp, "asm/m.s", "$1004", "$1032")
        self.check("asmdecode prints how it is called, and writes nothing, "
                   "for a call it does not know", "asmdecode --print", out,
                   0 if got.returncode == 2 and self.source(camp) == MODULE
                   else 1)


if __name__ == "__main__":
    unittest.main()
