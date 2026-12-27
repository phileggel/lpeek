"""fat12x's arguments, and what it refuses before writing anything.

A readable image rather than a committed blob: the BPB is the test. One
root entry, and a body spanning three non-adjacent clusters (2 -> 3 -> 5)
so the chain is walked and what FAT12's odd-numbered entry decodes to —
the packed half — decides where the third cluster is read from.
"""

import os
import struct
import unittest

from support import TOOLS, Suite, python

BPS, SPC, RESERVED, NFATS, ROOTENT, SPF = 512, 1, 1, 1, 16, 1


def image():
    """One FAT12 floppy and the bytes its single file should hold."""
    img = bytearray(BPS * 8)
    struct.pack_into("<H", img, 0x0B, BPS)
    img[0x0D] = SPC
    struct.pack_into("<H", img, 0x0E, RESERVED)
    img[0x10] = NFATS
    struct.pack_into("<H", img, 0x11, ROOTENT)
    struct.pack_into("<H", img, 0x16, SPF)
    fat_off = RESERVED * BPS
    root_off = (RESERVED + NFATS * SPF) * BPS
    data_off = root_off + ROOTENT * 32
    # Entries 0 and 1 are the reserved pair; cluster 2 is the file.
    # 2 -> 3 (even entry), 3 -> 5 (odd entry), 5 -> EOF (odd entry).
    img[fat_off:fat_off + 9] = bytes(
        [0xF0, 0xFF, 0xFF, 0x03, 0x50, 0x00, 0x00, 0xF0, 0xFF])
    body = bytes(range(256)) * 4 + b"tail\n"
    e = bytearray(32)
    e[0:11] = b"HELLO   TXT"
    e[11] = 0x20
    struct.pack_into("<H", e, 26, 2)
    struct.pack_into("<I", e, 28, len(body))
    img[root_off:root_off + 32] = e
    # Laid out per cluster, not contiguously: reading the third one back
    # requires decoding entry 3, which is the odd-packed half.
    for nth, cluster in enumerate((2, 3, 5)):
        at = data_off + (cluster - 2) * BPS
        chunk = body[nth * BPS:(nth + 1) * BPS]
        img[at:at + len(chunk)] = chunk
    return bytes(img), body


class Fat12(Suite):

    def disks(self):
        d = self.tmp()
        blob, body = image()
        for name in ("one.img", "two.img"):
            (d / name).write_bytes(blob)
        (d / "expected.bin").write_bytes(body)
        return d

    def extract(self, d, *args):
        got = python(TOOLS / "fat12x.py", *args, cwd=d)
        return got, got.stdout + got.stderr


class TestArguments(Fat12):

    def test_an_option_where_the_out_root_goes_is_refused(self):
        """`fat12x.py disk.img --list` extracting into a directory called
        `--list` is a typo answered with a tree."""
        d = self.disks()
        got, out = self.extract(d, "one.img", "--list")
        if (d / "--list").is_dir():
            v = "MADE-A-DIRECTORY-FROM-AN-OPTION"
        elif "required: out_root" in out:
            v = "REFUSED"
        else:
            v = f"ACCEPTED-IT: {out}"
        self.check("fat12x refuses an option where the out root goes",
                   "REFUSED", v)

    def test_it_extracts_every_image_it_is_given(self):
        """The out root is one argument and the images are the rest, so a
        reader of the positional form gets the same result from the same
        command line."""
        d = self.disks()
        self.extract(d, "one.img", "two.img", "out")
        want = (d / "expected.bin").read_bytes()
        got = []
        for name in ("one", "two"):
            p = d / "out" / name / "HELLO.TXT"
            got.append(p.is_file() and p.read_bytes() == want)
        self.check("fat12x extracts every image it is given",
                   "EXTRACTED-BOTH",
                   "EXTRACTED-BOTH" if all(got)
                   else "MISSED-ONE: " + " ".join(
                       str(p) for p in (d / "out").rglob("*") if p.is_file()))


class TestRefusals(Fat12):
    """Each of these opens, so a guard that only opens passes it and the
    failure happens inside the extraction — with a tree already half
    written, which is the one thing the guard exists to prevent."""

    def test_a_readable_non_image(self):
        d = self.disks()
        (d / "empty.img").write_bytes(b"")
        (d / "cut.img").write_bytes(bytes(200))
        for bad in ("empty.img", "cut.img"):
            got, out = self.extract(d, bad, "badout")
            if got.returncode == 0:
                v = "ACCEPTED-A-NON-IMAGE"
            elif (d / "badout").exists():
                v = "WROTE-A-TREE-ANYWAY"
            elif "too short" in out or "past the" in out:
                v = "REFUSED-BEFORE-WRITING"
            else:
                v = f"REFUSED-SAYING-SOMETHING-ELSE: {out}"
            self.check(f"fat12x refuses a readable non-image ({bad})",
                       "REFUSED-BEFORE-WRITING", v)

    def test_one_bad_image_in_a_list_writes_nothing(self):
        """So the readable half is not extracted under a command that
        failed."""
        d = self.disks()
        (d / "empty.img").write_bytes(b"")
        self.extract(d, "one.img", "empty.img", "mixout")
        self.check("...and one bad image in a list writes nothing at all",
                   "NOTHING-WRITTEN",
                   "EXTRACTED-THE-READABLE-HALF" if (d / "mixout").exists()
                   else "NOTHING-WRITTEN")

    def test_a_named_pipe(self):
        """`open()` on one blocks until a writer appears, so a guard that
        opens before it stats hangs with nothing said — a refusal nobody
        ever sees, which is worse than the wrong answer it was guarding."""
        d = self.disks()
        try:
            os.mkfifo(str(d / "pipe.img"))
        except (OSError, AttributeError) as why:
            self.skipped("fat12x refuses a named pipe rather than waiting "
                         "on it", f"mkfifo unavailable: {why}")
            return
        import subprocess
        try:
            got = subprocess.run(
                ["python3", str(TOOLS / "fat12x.py"), "pipe.img", "pipeout"],
                cwd=str(d), capture_output=True, text=True, timeout=10)
            out = got.stdout + got.stderr
            if got.returncode == 0:
                v = "ACCEPTED-A-PIPE"
            elif "not a regular file" in out:
                v = "REFUSED-THE-PIPE"
            else:
                v = f"REFUSED-DIFFERENTLY: {out}"
        except subprocess.TimeoutExpired:
            v = "HUNG-ON-THE-PIPE"
        self.check("fat12x refuses a named pipe rather than waiting on it",
                   "REFUSED-THE-PIPE", v)

    def test_an_out_root_that_is_not_a_directory(self):
        """Named, not raised from inside the first extraction as a
        NotADirectoryError."""
        d = self.disks()
        (d / "notadir").write_bytes(b"")
        _, out = self.extract(d, "one.img", "notadir")
        if "is not a directory" in out:
            v = "NAMED-THE-OUT-ROOT"
        elif "NotADirectoryError" in out:
            v = "RAISED-FROM-INSIDE"
        else:
            v = f"SAID-SOMETHING-ELSE: {out}"
        self.check("fat12x refuses an out root that is not a directory",
                   "NAMED-THE-OUT-ROOT", v)

    def test_a_missing_image_is_named_before_any_write(self):
        """Extracting the readable half and then raising leaves a tree
        that looks like a complete run."""
        d = self.disks()
        _, out = self.extract(d, "one.img", "gone.img", "part")
        if (d / "part").exists():
            v = "WROTE-A-PARTIAL-TREE"
        elif "cannot read: gone.img" in out:
            v = "NAMED-AND-REFUSED"
        else:
            v = f"DID-NOT-NAME-IT: {out}"
        self.check("...and refuses a missing image before writing",
                   "NAMED-AND-REFUSED", v)

    def test_an_unreadable_image(self):
        """A mode-000 image passes an `is_file` test and fails on the
        open, after the images before it have already landed."""
        if os.getuid() == 0:
            self.skipped("...and refuses an unreadable image",
                         "running as root")
            return
        d = self.disks()
        bad = d / "noperm.img"
        bad.write_bytes(b"x")
        bad.chmod(0o000)
        self.addCleanup(bad.chmod, 0o644)
        _, out = self.extract(d, "one.img", "noperm.img", "denied")
        if (d / "denied").exists():
            v = "WROTE-A-PARTIAL-TREE"
        elif "cannot read: noperm.img" in out:
            v = "NAMED-AND-REFUSED"
        else:
            v = f"DID-NOT-NAME-IT: {out}"
        self.check("...and refuses an unreadable image", "NAMED-AND-REFUSED",
                   v)


if __name__ == "__main__":
    unittest.main()
