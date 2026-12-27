#!/usr/bin/env python3
"""Whether the machine is the one that the campaign recorded.

    romcheck                 the ROMs and the build of Hatari, against the record
    romcheck --show IMAGE    what an image says of itself, to write its entry

A capture proves what was on the screen of one machine. A ROM swapped for
another under the same file name changes what the original does, and no
other check sees it: this one compares each ROM that `machine` lists, in
`re/project.json`, with the file on disk, by its size and its SHA-256,
and says from the file's own header which ROM is there when it is another.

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
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402

README = "  See lpeek's README, `The campaign's project.json`."

# The country of a TOS, which is `os_conf` without its lowest bit.
COUNTRY = ("USA", "Germany", "France", "UK", "Spain", "Italy", "Sweden",
           "Switzerland (French)", "Switzerland (German)", "Turkey",
           "Finland", "Norway", "Denmark", "Saudi Arabia", "Netherlands")


def header(data):
    """What the system header of a TOS image says, as `{field: text}`.

    EmuTOS carries the same header, with its own mark after it, and its
    name further on.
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
        "emutos": ("true" if data[0x2C:0x30] == b"ETOS" or b"EmuTOS" in data
                   else "false"),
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
    """The numbers of a release, or None for a build named in another way."""
    if not re.fullmatch(r"\d+(\.\d+)*", version):
        return None
    return [int(n) for n in version.split(".")]


def hatari(recorded):
    """The line for the build of Hatari, and whether it is a problem."""
    ran = os.environ.get("HATARI", "hatari")
    # Not installed: nothing names it, and no folder of the PATH holds it.
    # A file that is there and does not start is another answer.
    if "HATARI" not in os.environ and not any(
            os.path.lexists(os.path.join(folder, ran))
            for folder in os.get_exec_path()):
        return ("  unchecked hatari is not installed here: the build was "
                f"not compared with {recorded}"), 0
    try:
        done = subprocess.run([ran, "--version"], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True,
                              errors="replace")
    except (OSError, ValueError) as why:
        return (f"  HATARI    {ran or 'the empty $HATARI'} does not start: "
                f"{why}"), 1
    found = re.search(r"\bHatari v(\S+)", done.stdout)
    if not found:
        return f"  HATARI    {ran} --version gives no version to read", 1
    build = found.group(1)
    if build == recorded:
        return f"  ok        {ran}: Hatari {build}", 0
    have, want = numbers(build), numbers(recorded)
    if have and want:
        size = max(len(have), len(want))
        have, want = (n + [0] * (size - len(n)) for n in (have, want))
    said = ("newer than" if have and want and have > want else
            "older than" if have and want and have < want else
            "another build than")
    return (f"  HATARI    {ran}: {build} is installed, {said} {recorded}, "
            "which is recorded."), 1


def rom(entry, where):
    """The line for one ROM, and whether it is a problem."""
    name = key(entry, "file", str, where)
    digest = key(entry, "sha256", str, where)
    size = key(entry, "bytes", int, where)
    try:
        data = (state.root() / name).read_bytes()
    except (OSError, ValueError) as why:
        return (f"  MISSING   {name}: {getattr(why, 'strerror', None) or why}"
                f", from {state.root()}"), 1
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
    manifest = state.config("machine", dict)
    where = f"'machine' in {state.path('project.json')}"
    roms = key(manifest, "roms", list, where)
    if not roms or not all(isinstance(entry, dict) for entry in roms):
        raise SystemExit(f"{where}: 'roms' must hold an object for each "
                         "ROM, and holds none or something else.\n" + README)
    recorded = key(key(manifest, "emulator", dict, where),
                   "version", str, where)
    if not recorded:
        raise SystemExit(f"{where}: the 'version' of 'emulator' is empty.\n"
                         + README)

    results = [hatari(recorded)]
    results += [rom(entry, where) for entry in roms]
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
