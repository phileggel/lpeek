"""`m68dis --symbols`: the names of routines in a listing.

The file is the one hatarigato's `load_symbols` takes, so what that
refuses is refused here: one read in part gives a listing that looks
complete.
"""

import unittest

from support import TOOLS, Suite, python

BASE = 0x10000
# Each form that gives an address, and the address it gives.
FORMS = [
    ("4EB9 0001 2000", "jsr", 0x12000),
    ("4EB8 1000", "jsr", 0x1000),
    ("4EF8 F000", "jmp", 0xFFF000),             # a word is sign-extended
    ("4EB9 FF01 2000", "jsr", 0x12000),         # twenty-four bits on the bus
    ("4EBA 0010", "jsr", None),
    ("6100 0010", "bsr.w", None),
    ("6010", "bra.b", None),
    ("6700 0010", "beq.w", None),
    ("51C8 0010", "dbra", None),
    ("41F9 0001 2000", "lea.l", 0x12000),
    ("43FA 0010", "lea.l", None),
    ("4879 0001 2000", "pea.l", 0x12000),
    ("487A 0010", "pea.l", None),
]
# Operands that hold the same digits and give no address of their own.
PLAIN = [
    ("207C 0001 2000", "movea.l"),
    ("2039 0001 2000", "move.l"),
    ("41FB 0010", "lea.l"),
    # A form only a 68020 has is data, whatever its first word says.
    ("41FB 0110", "dc.w"),
]
CODE = bytes.fromhex("4EB9 0001 0008 4E71 4E75 60FC".replace(" ", ""))
REFUSED = [
    ("two words", "10008 one\n", "are needed"),
    ("an address that is not hexadecimal", "1000g T one\n",
     "no hexadecimal address"),
    ("an address above 24 bits", "1000000 T one\n", "above the 24 bits"),
    ("a lone CR between two lines", "10008 T one\r10006 T two\n",
     "are needed"),
    ("a control character between two words", "10008\x1cT\x1fone\n",
     "are needed"),
    ("an unknown type", "10008 U one\n", "no type that Hatari takes"),
    ("a name Hatari would cut", "10008 T one@2\n", "ASCII characters"),
    ("a name of 129 characters", f"10008 T {'n' * 129}\n",
     "ASCII characters"),
    ("a name given twice", "10008 T one\n10006 T one\n", "is there twice"),
    ("an address given twice", "10008 T one\n10008 T two\n",
     "has the address of 'one'"),
]


class Symbols(Suite):

    def listing(self, code, symbols=None, room=b"\x4e\x71" * 8,
                length=None):
        """The listing of `code`, positional, and its exit status."""
        d = self.tmp()
        # Room after it, so that no line says the file ended.
        (d / "code.bin").write_bytes(code + room)
        args = [d / "code.bin", "0", str(length or len(code)),
                str(BASE)]
        if symbols is not None:
            (d / "names").write_bytes(symbols.encode())
            args += ["--symbols", d / "names"]
        # An image list of its own: the manifest is a campaign's.
        args += ["--images", f"{d / 'code.bin'}@{BASE:#x}"]
        got = python(TOOLS / "m68dis.py", *args)
        return got.returncode, got.stdout, got.stderr


class TestSymbolsRead(Symbols):

    def test_each_form_that_gives_an_address(self):
        for text, mnemonic, given in FORMS:
            code = bytes.fromhex(text.replace(" ", ""))
            if given is None:                   # relative to the PC
                given = BASE + 2 + 0x10
            status, out, err = self.listing(
                code, f"{given:08x} T a_routine\n")
            self.check(f"m68dis --symbols names the operand of {text}",
                       f"{mnemonic:<9} ", out + err, status)
            self.check(f"...beside it, in {text}", " ; a_routine",
                       out.splitlines()[0] if out else err)

    def test_an_operand_that_gives_no_address(self):
        for text, mnemonic in PLAIN:
            code = bytes.fromhex(text.replace(" ", ""))
            names = "".join(f"{a:x} T n{a:x}\n" for a in
                            (0x12000, BASE + 0x12, 0x41FB))
            status, out, err = self.listing(code, names)
            first = out.splitlines()[0] if out else err
            self.check(f"m68dis --symbols leaves {text} plain", "PLAIN",
                       "PLAIN" if mnemonic in first and ";" not in first
                       else f"SAID: {first}", status)

    def test_a_name_goes_before_its_instruction(self):
        status, out, err = self.listing(
            CODE, "# by hand\n\n10000 T start\n00010008 t wait_here\n")
        self.check("m68dis --symbols names a routine where it begins",
                   "start:\n00010000  jsr       $10008.l ; wait_here\n"
                   "00010006  nop       \nwait_here:\n00010008  rts",
                   out, status)

    def test_a_name_inside_an_instruction_is_said(self):
        status, out, err = self.listing(
            CODE, "fffe T before\n10002 T inside\n20000 T far\n")
        self.check("m68dis --symbols says a name that begins no line",
                   "; inside: no instruction of this listing begins at $10002",
                   out, status)
        self.check("...and only one the listing covers", "ONLY-THAT-ONE",
                   "ONLY-THAT-ONE" if out.count("; ") == 1 else out)
        # The last instruction may end past the window.
        status, out, err = self.listing(CODE, "10004 T inside\n", length=2)
        self.check("...in the last instruction too", "; inside: no instruction",
                   out, status)
        status, out, err = self.listing(CODE + b"\x4e", "1000c T odd\n",
                                        room=b"")
        self.check("...and at an odd last byte", "; odd: no instruction",
                   out, status)

    def test_at_takes_it_too(self):
        d = self.tmp()
        (d / "code.bin").write_bytes(CODE)
        (d / "names").write_text("10008 T wait_here\n")
        got = python(TOOLS / "m68dis.py", "--at", "$10000", "--symbols",
                     d / "names", "--images", f"{d / 'code.bin'}@$10000")
        self.check("m68dis --at takes --symbols", "$10008.l ; wait_here",
                   got.stdout + got.stderr, got.returncode)

    def test_without_it_nothing_changes(self):
        status, out, err = self.listing(CODE)
        self.check("m68dis without --symbols prints what it did",
                   "AS-BEFORE", "AS-BEFORE" if out == (
                       "00010000  jsr       $10008.l\n"
                       "00010006  nop       \n"
                       "00010008  rts       \n"
                       "0001000a  bra.b     $10008\n") else out, status)


class TestSymbolsRefused(Symbols):

    def test_what_load_symbols_refuses(self):
        for what, line, why in REFUSED:
            status, out, err = self.listing(CODE, "# names\n" + line)
            self.check(f"m68dis --symbols refuses {what}", why, err,
                       0 if status and not out else 1)
            self.check(f"...with its line, for {what}",
                       f"line {line.count(chr(10)) + 1}:", err)

    def test_a_file_with_nothing_in_it(self):
        status, out, err = self.listing(CODE, "# nothing\n\n")
        self.check("m68dis --symbols refuses a file with no symbol",
                   "it holds no symbol", err, 0 if status else 1)


if __name__ == "__main__":
    unittest.main()
