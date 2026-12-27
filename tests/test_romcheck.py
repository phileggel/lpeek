"""`romcheck.py`: the machine is the one that `re/machine.json` records.

Every way it can be wrong reads the same: `ok` over a machine that is
another one. So each check plants one difference between the record and
the disk, and asks for the line that names it and for the exit status.

No ROM is here: an image is the few bytes of a system header, made up.
"""

import hashlib
import json
import os
import struct
import unittest

from support import Suite

RECORDED = "2.6.1"


def image(emutos=False, size=64):
    """An image with the header of a TOS 1.04 of 6 April 1989, UK."""
    data = bytearray(size)
    struct.pack_into(">H", data, 0x02, 0x0104)
    struct.pack_into(">I", data, 0x08, 0xFC0000)
    struct.pack_into(">I", data, 0x18, 0x04061989)
    struct.pack_into(">H", data, 0x1C, 0x0007)
    if emutos:
        data[0x2C:0x30] = b"ETOS"
    return bytes(data)


def entry(name, data):
    return {"file": name, "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data)}


class Machine(Suite):

    def machine(self, manifest="recorded", disk=None, **change):
        """A campaign whose record lists two ROMs, and the files of `disk`."""
        camp = self.campaign()
        tos, etos = image(), image(emutos=True)
        if manifest == "recorded":
            manifest = {"oracle": "roms/tos.img",
                        "emulator": {"version": RECORDED},
                        "roms": [entry("roms/tos.img", tos),
                                 entry("roms/etos.img", etos)]}
            manifest.update(change)
        if manifest is not None:
            camp.write("re/machine.json", json.dumps(manifest))
        files = {"roms/tos.img": tos, "roms/etos.img": etos}
        files.update(disk or {})
        (camp.state / "roms").mkdir()
        for name, data in files.items():
            if data is not None:
                (camp.state / name).write_bytes(data)
        return camp

    def hatari(self, version=RECORDED):
        """A stand-in that answers `--version` as Hatari does."""
        exe = self.tmp() / "hatari"
        exe.write_text("#!/bin/sh\necho 'Hatari v%s - the Atari ST, STE, TT "
                       "and Falcon emulator.'\n" % version)
        exe.chmod(0o755)
        return str(exe)

    def romcheck(self, camp, *args, hatari=None, cwd=None):
        env = dict(os.environ, HATARI=hatari or self.hatari())
        if cwd is None:
            return camp.tool("romcheck.py", *args, env=env)
        camp.root, root = cwd, camp.root
        try:
            return camp.tool("romcheck.py", *args, env=env)
        finally:
            camp.root = root

    def problem(self, name, want, camp, **kw):
        """A check whose subject is a problem: the line, and a red exit."""
        got, out = self.romcheck(camp, **kw)
        self.check(name, want, out, 0 if got.returncode == 1 else 1)


class TestTheMachineRecorded(Machine):

    def test_it_is_the_one_recorded(self):
        camp = self.machine()
        got, out = self.romcheck(camp)
        self.check("romcheck passes the build of Hatari that is recorded",
                   "  ok        hatari 2.6.1\n", out, got.returncode)
        self.check("romcheck names each ROM from its own header",
                   "  ok        roms/etos.img: EmuTOS, which reports TOS "
                   "1.04 of 1989-04-06, UK\n", out, got.returncode)
        self.check("romcheck says which ROM the captures are made on",
                   "  oracle    roms/tos.img", out, got.returncode)

    def test_from_a_folder_below_the_root(self):
        camp = self.machine()
        got, out = self.romcheck(camp, cwd=camp.state / "roms")
        self.check("romcheck reads the same record from a folder below the "
                   "root", "  ok        roms/tos.img: TOS 1.04 of "
                   "1989-04-06, UK\n", out, got.returncode)

    def test_no_rom_is_set_for_the_captures(self):
        camp = self.machine(oracle=None)
        got, out = self.romcheck(camp)
        self.check("romcheck says that no ROM is set for the captures",
                   "  oracle    not set", out, got.returncode)


class TestAnotherMachine(Machine):

    def test_a_rom_that_is_missing(self):
        camp = self.machine(disk={"roms/tos.img": None})
        self.problem("romcheck names a ROM that is missing",
                     "  MISSING   roms/tos.img", camp)

    def test_a_rom_of_another_content(self):
        # The same size, so that the size cannot be what speaks.
        camp = self.machine(disk={"roms/tos.img": image(emutos=True)})
        self.problem("romcheck names a ROM of another content",
                     "  CONTENT   roms/tos.img", camp)
        self.problem("...and says which ROM is there, from its header",
                     "It is EmuTOS, which reports TOS 1.04", camp)

    def test_a_rom_of_another_size(self):
        camp = self.machine(disk={"roms/tos.img": image(size=128)})
        self.problem("romcheck names a ROM of another size",
                     "  SIZE      roms/tos.img: 64 bytes recorded, 128 "
                     "found", camp)

    def test_a_file_too_short_to_be_a_rom(self):
        camp = self.machine(disk={"roms/tos.img": b"short"})
        self.problem("romcheck says that a file is too short for a header",
                     "It is 5 bytes, too short for the header of a TOS",
                     camp)

    def test_a_set_rom_that_is_not_listed(self):
        camp = self.machine(oracle="roms/other.img")
        self.problem("romcheck names a set ROM that is not listed",
                     "  ORACLE    'roms/other.img' is none of the ROMs "
                     "listed", camp)

    def test_a_newer_build_of_hatari(self):
        self.problem("romcheck tells a newer build of Hatari",
                     "  HATARI    2.10.0 is installed, newer than 2.6.1",
                     self.machine(), hatari=self.hatari("2.10.0"))

    def test_an_older_build_of_hatari(self):
        self.problem("romcheck tells an older build of Hatari",
                     "  HATARI    2.4.1 is installed, older than 2.6.1",
                     self.machine(), hatari=self.hatari("2.4.1"))

    def test_a_hatari_that_gives_no_version(self):
        exe = self.tmp() / "hatari"
        exe.write_text("#!/bin/sh\necho nothing\n")
        exe.chmod(0o755)
        self.problem("romcheck names a Hatari that gives no version",
                     "--version gives no version to read", self.machine(),
                     hatari=str(exe))

    def test_a_hatari_that_the_variable_names_and_is_not_there(self):
        self.problem("romcheck names a $HATARI that does not start",
                     "which $HATARI names, does not start", self.machine(),
                     hatari=str(self.tmp() / "none"))


class TestHatariIsNotInstalled(Machine):

    def test_the_build_is_said_not_to_be_checked(self):
        camp = self.machine()
        env = dict(os.environ, PATH=str(self.tmp()))
        env.pop("HATARI", None)
        got, out = camp.tool("romcheck.py", env=env)
        self.check("romcheck says that the build was not checked where "
                   "Hatari is not installed",
                   "  unchecked hatari is not installed here", out,
                   got.returncode)
        self.check("...and still checks the ROMs",
                   "  ok        roms/tos.img", out, got.returncode)


class TestItRefuses(Machine):

    def refusal(self, name, want, camp, *args):
        got, out = self.romcheck(camp, *args)
        self.check(name, want, out + self.refused(got),
                   0 if "refused" in self.refused(got) else 1)
        return out

    def test_a_campaign_with_no_record(self):
        out = self.refusal("romcheck refuses a campaign with no "
                           "re/machine.json, with what to write",
                           "It holds `roms`, an entry for each ROM",
                           self.machine(manifest=None))
        self.check("...and never says that the machine is right",
                   "nothing was checked", out, 1 if "  ok " in out else 0)

    def test_a_record_that_lists_no_rom(self):
        self.refusal("romcheck refuses a record that lists no ROM",
                     "'roms' must hold an object for each ROM",
                     self.machine(roms=[]))

    def test_a_record_with_no_build_of_hatari(self):
        self.refusal("romcheck refuses a record with no build of Hatari",
                     "'emulator' must be an object",
                     self.machine(emulator=None))

    def test_a_size_written_as_text(self):
        roms = [dict(entry("roms/tos.img", image()), bytes="64")]
        self.refusal("romcheck refuses a size written as text",
                     "'bytes' must be a number", self.machine(roms=roms))

    def test_no_campaign(self):
        camp = self.campaign(verified=None)
        self.refusal("romcheck refuses where there is no campaign",
                     "no campaign found from", camp)


class TestShow(Machine):

    def test_it_prints_what_the_image_says(self):
        camp = self.machine()
        got, out = self.romcheck(camp, "--show", "re/roms/etos.img")
        self.check("romcheck --show prints the digest to record",
                   "  sha256     " + hashlib.sha256(
                       image(emutos=True)).hexdigest(), out, got.returncode)
        self.check("...and that an image is EmuTOS, whatever version it "
                   "reports", "  os_version 0x0104\n  os_date    "
                   "1989-04-06\n  os_beg     $FC0000\n  os_conf    0x0007\n"
                   "  country    UK\n  emutos     true", out, got.returncode)

    def test_an_image_that_is_not_there(self):
        camp = self.machine()
        got, out = self.romcheck(camp, "--show", "re/roms/none.img")
        self.check("romcheck --show refuses an image that is not there",
                   "cannot read re/roms/none.img", out + self.refused(got),
                   0 if "refused" in self.refused(got) else 1)


if __name__ == "__main__":
    unittest.main()
