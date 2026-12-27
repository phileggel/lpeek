"""`romcheck.py`: the machine is the one that `machine` records.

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
from pathlib import Path

from support import Suite

RECORDED = "2.6.1"


def image(emutos=b"", size=64):
    """An image with the header of a TOS 1.04 of 6 April 1989, UK, and
    after it what makes it an EmuTOS."""
    data = bytearray(size)
    struct.pack_into(">H", data, 0x02, 0x0104)
    struct.pack_into(">I", data, 0x08, 0xFC0000)
    struct.pack_into(">I", data, 0x18, 0x04061989)
    struct.pack_into(">H", data, 0x1C, 0x0007)
    data[0x2C:0x2C + len(emutos)] = emutos
    return bytes(data)


def entry(name, data):
    return {"file": name, "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data)}


class Machine(Suite):

    def machine(self, record="recorded", disk=None, **change):
        """A campaign whose record lists two ROMs, and the files of `disk`."""
        tos, etos = image(), image(emutos=b"ETOS")
        if record == "recorded":
            record = {"oracle": "re/roms/tos.img",
                      "emulator": {"version": RECORDED},
                      "roms": [entry("re/roms/tos.img", tos),
                               entry("re/roms/etos.img", etos)]}
            record.update(change)
        camp = self.campaign(project=json.dumps(
            {} if record is None else {"machine": record}))
        files = {"re/roms/tos.img": tos, "re/roms/etos.img": etos}
        files.update(disk or {})
        (camp.state / "roms").mkdir()
        for name, data in files.items():
            if data is not None:
                (camp.root / name).write_bytes(data)
        return camp

    def hatari(self, version=RECORDED, says=None):
        """A stand-in that answers `--version` as Hatari does."""
        exe = self.tmp() / "hatari"
        exe.write_text("#!/bin/sh\necho '%s'\n" % (
            says or "Hatari v%s - the Atari ST, STE, TT and Falcon "
            "emulator." % version))
        exe.chmod(0o755)
        return str(exe)

    def romcheck(self, camp, *args, hatari=None, cwd=None):
        env = dict(os.environ,
                   HATARI=self.hatari() if hatari is None else hatari)
        if cwd is None:
            return camp.tool("romcheck.py", *args, env=env)
        camp.root, root = cwd, camp.root
        try:
            return camp.tool("romcheck.py", *args, env=env)
        finally:
            camp.root = root

    def problem(self, name, want, camp, **kw):
        """A check whose subject is a problem: its line, the count that
        ends a report, and the exit of a report."""
        got, out = self.romcheck(camp, **kw)
        told = ("problem(s): the machine is not the one" in out
                and got.returncode == 1)
        self.check(name, want, out, 0 if told else 1)

    def refusal(self, name, want, camp, *args):
        got, out = self.romcheck(camp, *args)
        self.check(name, want, out + self.refused(got),
                   0 if "refused" in self.refused(got)
                   and "Traceback" not in out else 1)
        return out


class TestTheMachineRecorded(Machine):

    def test_it_is_the_one_recorded(self):
        camp = self.machine()
        exe = self.hatari()
        got, out = self.romcheck(camp, hatari=exe)
        self.check("romcheck passes the build of Hatari that is recorded, "
                   "and names the file that answered",
                   f"  ok        {exe}: Hatari 2.6.1\n", out, got.returncode)
        self.check("romcheck names each ROM from its own header",
                   "  ok        re/roms/etos.img: EmuTOS, which reports TOS "
                   "1.04 of 1989-04-06, UK\n", out, got.returncode)
        self.check("romcheck says which ROM the captures are made on",
                   "  oracle    re/roms/tos.img", out, got.returncode)

    def test_from_a_folder_below_the_root(self):
        camp = self.machine()
        got, out = self.romcheck(camp, cwd=camp.state / "roms")
        self.check("romcheck reads the same record from a folder below the "
                   "root", "  ok        re/roms/tos.img: TOS 1.04 of "
                   "1989-04-06, UK\n", out, got.returncode)

    def test_no_rom_is_set_for_the_captures(self):
        camp = self.machine(oracle=None)
        got, out = self.romcheck(camp)
        self.check("romcheck says that no ROM is set for the captures",
                   "  oracle    not set", out, got.returncode)

    def test_a_digest_written_in_capitals(self):
        roms = [dict(entry("re/roms/tos.img", image()))]
        roms[0]["sha256"] = roms[0]["sha256"].upper()
        got, out = self.romcheck(self.machine(roms=roms))
        self.check("romcheck reads a digest written in capitals",
                   "  ok        re/roms/tos.img", out, got.returncode)

    def test_hatari_on_the_path(self):
        camp = self.machine()
        env = dict(os.environ, PATH=str(Path(self.hatari()).parent))
        env.pop("HATARI", None)
        got, out = camp.tool("romcheck.py", env=env)
        self.check("romcheck takes hatari on the PATH where $HATARI is not "
                   "set", "  ok        hatari: Hatari 2.6.1\n", out,
                   got.returncode)


class TestAnotherMachine(Machine):

    def test_a_rom_that_is_missing(self):
        camp = self.machine(disk={"re/roms/tos.img": None})
        self.problem("romcheck names a ROM that is missing, and the folder "
                     "it was looked for from",
                     "  MISSING   re/roms/tos.img: No such file or "
                     f"directory, from {os.path.realpath(str(camp.root))}\n",
                     camp)

    def test_a_rom_whose_name_no_file_can_have(self):
        roms = [dict(entry("re/roms/tos.img", image()), file="re/\0.img")]
        self.problem("romcheck names a ROM whose name no file can have",
                     "  MISSING   re/\0.img: embedded null",
                     self.machine(roms=roms, oracle=None))

    def test_a_rom_of_another_content(self):
        # The same size, so that the size cannot be what speaks.
        camp = self.machine(disk={"re/roms/tos.img": image(emutos=b"ETOS")})
        self.problem("romcheck names a ROM of another content",
                     "  CONTENT   re/roms/tos.img", camp)
        self.problem("...and says which ROM is there, from its header",
                     "It is EmuTOS, which reports TOS 1.04", camp)

    def test_a_rom_of_another_size(self):
        camp = self.machine(disk={"re/roms/tos.img": image(size=128)})
        self.problem("romcheck names a ROM of another size",
                     "  SIZE      re/roms/tos.img: 64 bytes recorded, 128 "
                     "found", camp)

    def test_a_file_too_short_to_be_a_rom(self):
        camp = self.machine(disk={"re/roms/tos.img": b"short"})
        self.problem("romcheck says that a file is too short for a header",
                     "It is 5 bytes, too short for the header of a TOS",
                     camp)

    def test_a_set_rom_that_is_not_listed(self):
        camp = self.machine(oracle="re/roms/other.img")
        self.problem("romcheck names a set ROM that is not listed",
                     "  ORACLE    're/roms/other.img' is none of the ROMs "
                     "listed", camp)

    def test_a_newer_build_of_hatari(self):
        self.problem("romcheck tells a newer build of Hatari",
                     "2.10.0 is installed, newer than 2.6.1",
                     self.machine(), hatari=self.hatari("2.10.0"))

    def test_an_older_build_of_hatari(self):
        exe = self.hatari("2.4.1")
        self.problem("romcheck tells an older build of Hatari, and names "
                     "the file that answered",
                     f"  HATARI    {exe}: 2.4.1 is installed, older than "
                     "2.6.1", self.machine(), hatari=exe)

    def test_a_build_that_is_no_release(self):
        self.problem("romcheck does not take a build named after a release "
                     "for that release",
                     "2.6.1-devel is installed, another build than 2.6.1",
                     self.machine(), hatari=self.hatari("2.6.1-devel"))
        self.problem("...nor for a newer one",
                     "2.7.0-devel is installed, another build than 2.6.1",
                     self.machine(), hatari=self.hatari("2.7.0-devel"))

    def test_a_release_written_with_fewer_numbers(self):
        self.problem("romcheck calls neither newer nor older a release "
                     "written with fewer numbers",
                     "2.6.1.0 is installed, another build than 2.6.1",
                     self.machine(), hatari=self.hatari("2.6.1.0"))

    def test_a_hatari_that_gives_no_version(self):
        self.problem("romcheck names a Hatari that gives no version",
                     "--version gives no version to read", self.machine(),
                     hatari=self.hatari(says="nothing"))

    def test_a_hatari_that_answers_in_no_text(self):
        exe = self.tmp() / "hatari"
        exe.write_text("#!/bin/sh\nprintf '\\377\\376 none\\n'\n")
        exe.chmod(0o755)
        self.problem("romcheck names a Hatari that answers in no text",
                     "--version gives no version to read", self.machine(),
                     hatari=str(exe))

    def test_a_hatari_that_the_variable_names_and_is_not_there(self):
        exe = str(self.tmp() / "none")
        self.problem("romcheck names a $HATARI that does not start",
                     f"  HATARI    {exe} does not start", self.machine(),
                     hatari=exe)

    def test_a_hatari_on_the_path_that_cannot_start(self):
        # The second is a file that is there, and the system says of it
        # what it says of one that is not.
        for what, text in (("that is no program", "no program"),
                           ("whose interpreter is not there",
                            "#!/no/such/interpreter\n")):
            camp = self.machine()
            folder = self.tmp()
            (folder / "hatari").write_text(text)
            (folder / "hatari").chmod(0o755)
            env = dict(os.environ, PATH=str(folder))
            env.pop("HATARI", None)
            got, out = camp.tool("romcheck.py", env=env)
            self.check(f"romcheck does not call a hatari {what} one that "
                       "is not installed",
                       "  HATARI    hatari does not start", out,
                       0 if got.returncode == 1 else 1)

    def test_a_variable_that_is_empty(self):
        self.problem("romcheck takes an empty $HATARI as it is, and not "
                     "the hatari of the PATH",
                     "  HATARI    the empty $HATARI does not start",
                     self.machine(), hatari="")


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
                   "  ok        re/roms/tos.img", out, got.returncode)


class TestItRefuses(Machine):

    def test_a_campaign_with_no_record(self):
        out = self.refusal("romcheck refuses a campaign that records no "
                           "machine, and names the key to write",
                           "project.json has no 'machine'",
                           self.machine(record=None))
        self.check("...and never says that the machine is right",
                   "has no 'machine'", out, 1 if "  ok " in out else 0)

    def test_a_record_of_another_shape(self):
        tos = entry("re/roms/tos.img", image())
        for what, change, want in (
                ("that lists no ROM", {"roms": []},
                 "'roms' must hold an object for each ROM"),
                ("whose ROM is no object", {"roms": [tos, "re/roms/x"]},
                 "'roms' must hold an object for each ROM"),
                ("with no build of Hatari", {"emulator": None},
                 "'emulator' must be an object"),
                ("whose build of Hatari is empty",
                 {"emulator": {"version": ""}},
                 "the 'version' of 'emulator' is empty"),
                ("whose build of Hatari is a number",
                 {"emulator": {"version": 2.6}}, "'version' must be a string"),
                ("with a size written as text",
                 {"roms": [dict(tos, bytes="64")]},
                 "'bytes' must be a number"),
                ("with a size that is a yes", {"roms": [dict(tos, bytes=True)]},
                 "'bytes' must be a number"),
                ("with a digest that is no text",
                 {"roms": [dict(tos, sha256=5)]}, "'sha256' must be a string"),
                ("with a file that is no text", {"roms": [dict(tos, file=5)]},
                 "'file' must be a string")):
            self.refusal("romcheck refuses a record " + what, want,
                         self.machine(**change))

    def test_a_record_that_is_no_object(self):
        self.refusal("romcheck refuses a record that is no object",
                     "'machine' must be an object", self.machine(record=[]))

    def test_no_campaign(self):
        camp = self.campaign(verified=None)
        self.refusal("romcheck refuses where there is no campaign",
                     "no campaign found from", camp)

    def test_another_call(self):
        got, out = self.romcheck(self.machine(), "--check")
        self.check("romcheck prints how it is called, and checks nothing, "
                   "for a call it does not know",
                   "romcheck --show IMAGE", out,
                   0 if got.returncode == 2 and "  ok " not in out else 1)


class TestShow(Machine):

    def test_it_prints_what_the_image_says(self):
        camp = self.machine()
        got, out = self.romcheck(camp, "--show", "re/roms/etos.img")
        self.check("romcheck --show prints the digest to record",
                   "  sha256     " + hashlib.sha256(
                       image(emutos=b"ETOS")).hexdigest(), out,
                   got.returncode)
        self.check("...and that an image is EmuTOS, whatever version it "
                   "reports", "  os_version 0x0104\n  os_date    "
                   "1989-04-06\n  os_beg     $FC0000\n  os_conf    0x0007\n"
                   "  country    UK\n  emutos     true", out, got.returncode)

    def test_an_emutos_with_its_name_and_no_mark(self):
        camp = self.machine(disk={"re/roms/old.img": image(
            emutos=b"\0\0\0\0 EmuTOS")})
        got, out = self.romcheck(camp, "--show", "re/roms/old.img")
        self.check("romcheck --show takes an image that only names EmuTOS "
                   "for one", "  emutos     true", out, got.returncode)

    def test_a_tos(self):
        got, out = self.romcheck(self.machine(), "--show", "re/roms/tos.img")
        self.check("romcheck --show does not take a TOS for an EmuTOS",
                   "  emutos     false", out, got.returncode)

    def test_an_image_that_is_not_there(self):
        self.refusal("romcheck --show refuses an image that is not there",
                     "cannot read re/roms/none.img", self.machine(),
                     "--show", "re/roms/none.img")

    def test_a_file_too_short_to_be_an_image(self):
        camp = self.machine(disk={"re/roms/short.img": b"short"})
        self.refusal("romcheck --show refuses a file too short for a header",
                     "5 bytes, too short for the header of a TOS", camp,
                     "--show", "re/roms/short.img")


if __name__ == "__main__":
    unittest.main()
