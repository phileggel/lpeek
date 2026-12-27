#!/usr/bin/env python3
"""Whether the machine is the one that the campaign recorded.

    romcheck                 the ROMs and the build of Hatari, against re/machine.json
    romcheck --show IMAGE    what an image says of itself, to write its entry

A capture proves what was on the screen of one machine. A ROM swapped for
another under the same file name changes what the original does, and no
other check sees it: this one compares each ROM that `re/machine.json`
lists with the file on disk, by its size and its SHA-256, and says from
the file's own header which ROM is there when it is another.

The build of Hatari is part of the machine. It is the file that `$HATARI`
names, or `hatari` on the `PATH`, as for hatarigato. A build other than
the one recorded is a problem to settle, newer or older: the record is
what makes an old finding readable. Where Hatari is not installed, the
report says that the build was not checked, and the ROMs still are.

`--show` reads the header, never the file name: EmuTOS reports the
version of TOS that it emulates, so an image of it carries the number of a
TOS that it is not.

It starts no emulator.
"""

import hashlib
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402

README = "  See lpeek's README, `re/machine.json`."

# The country of a TOS, which is `os_conf` without its lowest bit.
COUNTRY = ("USA", "Germany", "France", "UK", "Spain", "Italy", "Sweden",
           "Switzerland (French)", "Switzerland (German)", "Turkey",
           "Finland", "Norway", "Denmark", "Saudi Arabia", "Netherlands")


def header(data):
    """What the system header of a TOS image says, as `{field: text}`.

    EmuTOS carries the same header, and its own mark after it.
    """
    if len(data) < 0x30:
        return None
    version, = struct.unpack_from(">H", data, 0x02)
    begins, = struct.unpack_from(">I", data, 0x08)
    date, = struct.unpack_from(">I", data, 0x18)
    conf, = struct.unpack_from(">H", data, 0x1C)
    country = conf >> 1
    return {
        "os_version": f"0x{version:04X}",
        "os_date": f"{date & 0xFFFF:04X}-{date >> 24:02X}-"
                   f"{date >> 16 & 0xFF:02X}",
        "os_beg": f"${begins:06X}",
        "os_conf": f"0x{conf:04X}",
        "country": (COUNTRY[country] if country < len(COUNTRY)
                    else f"unknown ({country})"),
        "emutos": "true" if data[0x2C:0x30] == b"ETOS" else "false",
    }


def named(data):
    """One line for the ROM that `data` is, from its header."""
    said = header(data)
    if said is None:
        return f"{len(data)} bytes, too short for the header of a TOS"
    version = int(said["os_version"], 16)
    system = ("EmuTOS, which reports TOS" if said["emutos"] == "true"
              else "TOS")
    return (f"{system} {version >> 8:X}.{version & 0xFF:02X} of "
            f"{said['os_date']}, {said['country']}")


def show(image):
    try:
        data = Path(image).read_bytes()
    except OSError as why:
        raise SystemExit(f"cannot read {image}:\n  {why}")
    said = header(data)
    if said is None:
        raise SystemExit(f"{image}: {named(data)}.")
    print(image)
    print(f"  sha256     {hashlib.sha256(data).hexdigest()}")
    print(f"  bytes      {len(data)}")
    for field, value in said.items():
        print(f"  {field:<10} {value}")
    return 0


def key(holder, name, shape, where):
    """`holder[name]`, of the shape that the format gives it, or a refusal."""
    words = {list: "a list", dict: "an object", str: "a string",
             int: "a number"}
    value = holder.get(name)
    # `True` is an `int` to Python, and no size.
    if not isinstance(value, shape) or isinstance(value, bool):
        raise SystemExit(f"{where}: {name!r} must be {words[shape]}.\n"
                         + README)
    return value


def numbers(version):
    return [int(n) for n in version.split(".")]


def hatari(recorded):
    """The line for the build of Hatari, and whether it is a problem."""
    exe = os.environ.get("HATARI")
    try:
        done = subprocess.run([exe or "hatari", "--version"],
                              stdin=subprocess.DEVNULL, capture_output=True,
                              text=True)
    except OSError as why:
        if exe:
            return f"  HATARI    {exe}, which $HATARI names, does not start: {why}", 1
        return ("  unchecked hatari is not installed here: the build was "
                f"not compared with {recorded}"), 0
    found = re.search(r"\bHatari v(\d+(?:\.\d+)+)", done.stdout)
    if not found:
        return (f"  HATARI    {exe or 'hatari'} --version gives no version "
                "to read"), 1
    build = found.group(1)
    if numbers(build) == numbers(recorded):
        return f"  ok        hatari {build}", 0
    if numbers(build) > numbers(recorded):
        return (f"  HATARI    {build} is installed, newer than {recorded}, "
                "which is recorded.\n            Check again what the "
                "campaign holds of the emulator, then record this build."), 1
    return (f"  HATARI    {build} is installed, older than {recorded}, "
            "which is recorded.\n            The findings were made on the "
            "newer one: see which build `hatari` is here."), 1


def rom(entry, folder, where):
    """The line for one ROM, and whether it is a problem."""
    name = key(entry, "file", str, where)
    digest = key(entry, "sha256", str, where)
    size = key(entry, "bytes", int, where)
    try:
        data = (folder / name).read_bytes()
    except OSError as why:
        return f"  MISSING   {name}: {why.strerror}, {folder / name}", 1
    if len(data) != size:
        return (f"  SIZE      {name}: {size} bytes recorded, {len(data)} "
                f"found.\n            It is {named(data)}."), 1
    if hashlib.sha256(data).hexdigest() != digest.lower():
        return (f"  CONTENT   {name}: recorded sha256 {digest}\n"
                f"            found    sha256 "
                f"{hashlib.sha256(data).hexdigest()}\n"
                f"            It is {named(data)}."), 1
    return f"  ok        {name}: {named(data)}", 0


def check():
    if not state.FOUND:
        raise SystemExit(state.nowhere())
    where = state.path("machine.json")
    try:
        manifest = json.loads(where.read_text())
    except FileNotFoundError:
        raise SystemExit(
            f"no {where}: nothing says which machine the findings are made "
            "on, and nothing was checked.\n"
            "  It holds `roms`, an entry for each ROM with its `file`, "
            "`sha256` and `bytes`;\n  `oracle`, the `file` of the ROM that "
            "the captures are made on; and `emulator`,\n  with the "
            "`version` of Hatari. `romcheck --show IMAGE` prints what an "
            "image gives.\n" + README)
    except (OSError, ValueError) as why:
        raise SystemExit(f"cannot read {where}:\n  {why}")
    if not isinstance(manifest, dict):
        raise SystemExit(f"{where} must be an object.\n" + README)
    roms = key(manifest, "roms", list, where)
    if not roms or not all(isinstance(entry, dict) for entry in roms):
        raise SystemExit(f"{where}: 'roms' must hold an object for each "
                         "ROM, and holds none or something else.\n" + README)
    recorded = key(key(manifest, "emulator", dict, where),
                   "version", str, where)
    if not re.fullmatch(r"\d+(\.\d+)+", recorded):
        raise SystemExit(f"{where}: the 'version' of 'emulator' is "
                         f"{recorded!r}, and no version of Hatari.\n" + README)

    results = [hatari(recorded)]
    results += [rom(entry, where.parent, where) for entry in roms]
    oracle = manifest.get("oracle")
    if oracle is None:
        results.append(("  oracle    not set: nothing says which ROM the "
                        "captures are made on", 0))
    elif oracle not in [entry["file"] for entry in roms]:
        results.append((f"  ORACLE    {oracle!r} is none of the ROMs "
                        "listed", 1))
    else:
        results.append((f"  oracle    {oracle}", 0))

    bad = sum(problem for _, problem in results)
    print("\n".join(line for line, _ in results))
    if bad:
        print(f"\n{bad} problem(s): the machine is not the one that "
              f"{where} records.")
    return 1 if bad else 0


def main(argv):
    if len(argv) == 3 and argv[1] == "--show":
        return show(argv[2])
    if len(argv) != 1:
        print(__doc__)
        return 2
    return check()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
