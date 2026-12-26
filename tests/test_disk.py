"""stx2img, and the package contract both campaigns' drivers depend on.

A protected disk names one sector far outside the range — a track that
carries IDs [1,2,3,4,5,6,8,9,10,243], where 243 replaces 7 and holds the
protection. **An ID is a name, not a count**: taking the maximum allocates
243 sectors per track and reports the 233 that never existed as
unrecoverable, which reads as "this disk has no filesystem".
"""

import shutil
import struct
import unittest

from support import KIT, Suite, python, run

SEC = 512


def bpb(spt, total, heads=1):
    b = bytearray(SEC)
    b[0x00:0x03] = b"\xeb\x38\x90"
    struct.pack_into("<H", b, 0x0B, SEC)      # bytes per sector
    b[0x0D] = 2                               # sectors per cluster
    struct.pack_into("<H", b, 0x0E, 1)        # reserved
    b[0x10] = 2                               # FATs
    struct.pack_into("<H", b, 0x11, 16)       # root entries
    struct.pack_into("<H", b, 0x13, total)    # total sectors
    struct.pack_into("<H", b, 0x16, 2)        # sectors per FAT
    struct.pack_into("<H", b, 0x18, spt)      # sectors per track
    struct.pack_into("<H", b, 0x1A, heads)    # heads
    return bytes(b)


def track(number, ids, payloads):
    descs, blob = b"", b""
    for sid in ids:
        descs += struct.pack("<IHHBBBBHBB", len(blob), 0, 0, number & 0x7F,
                             number >> 7, sid, 2, 0, 0, 0)
        blob += payloads[sid]
    body = descs + blob
    head = struct.pack("<IIHHHBB", 16 + len(body), 0, len(ids), 0x01,
                       0, number, 0)
    return head + body


def stx(path, tracks):
    data = b"RSY\x00" + struct.pack("<HHHBBI", 3, 0, 0, len(tracks), 2, 0)
    for t in tracks:
        data += t
    path.write_bytes(data)


class TestStx2Img(Suite):

    def disks(self):
        """Three disks over one protected shape.

        Track 0 is the protected one: sector 7 is absent and 243 stands in
        its place, and sector 1 states the geometry. Two ordinary tracks
        follow so the modal count has something to be modal over, and
        track 2 lies past the declared 20 sectors and is half unreadable —
        those holes are outside what the disk says it contains, and
        counting them with the real ones is what turns an ordinary disk
        into an unusable one.
        """
        out = self.tmp()
        ids0 = [1, 2, 3, 4, 5, 6, 8, 9, 10, 243]
        pay0 = {i: bytes([i]) * SEC for i in ids0}
        pay0[1] = bpb(spt=10, total=20)
        ids = list(range(1, 11))
        plain = {i: bytes([i]) * SEC for i in ids}
        short = list(range(1, 6))
        stx(out / "protected.stx",
            [track(0, ids0, pay0), track(1, ids, plain),
             track(2, short, plain)])
        # The same disk with an unreadable boot sector, so only the modal
        # count is available.
        nb = {**pay0, 1: b"\xff" * SEC}
        stx(out / "nobpb.stx",
            [track(0, ids0, nb), track(1, ids, plain), track(2, short, plain)])
        # A boot sector plausible in one field and absurd in another: a
        # valid total, but 200 sectors per track. Any 512 bytes parse as a
        # BPB, so every field has to be checked against what an ST floppy
        # can be — one check passing is not the block being real.
        bad = {**pay0, 1: bpb(spt=200, total=20)}
        stx(out / "badbpb.stx",
            [track(0, ids0, bad), track(1, ids, plain),
             track(2, short, plain)])
        return out

    def convert(self, out, name):
        got = python(KIT / "stx2img.py", out / f"{name}.stx",
                     "-o", out / f"{name}.img")
        return got, got.stdout + got.stderr

    def test_an_out_of_range_id_does_not_set_the_geometry(self):
        out = self.disks()
        got, said = self.convert(out, "protected")
        self.check("an out-of-range sector ID does not set the geometry",
                   "10 sectors/track", said, got.returncode)
        self.check("...taken from the boot sector, with the tracks agreeing",
                   "the boot sector, and the tracks agree", said,
                   got.returncode)
        # 3 tracks x 10 x 512. The maximum-ID reading gives 3 x 243 x 512.
        size = (out / "protected.img").stat().st_size
        self.check("...so the image is the size of the disk", "15360",
                   str(size))
        # Only sector 8 of track 0 is inside the filesystem and absent.
        self.check("...and one sector is unrecovered inside the filesystem",
                   "1 unrecovered sector(s) inside", said, got.returncode)
        # Track 2 lies past the declared 20 sectors: kept, not counted lost.
        self.check("...with unreadable sectors past its end named separately",
                   "5 unreadable sector(s) lie past the declared end", said,
                   got.returncode)
        # Two captures of one title differ in these counts, and a bare
        # number gets copied into notes against the wrong one.
        self.check("...and every line names the source", "protected.stx:",
                   said, got.returncode)

    def test_an_unreadable_boot_sector_falls_back_to_the_modal_count(self):
        out = self.disks()
        got, said = self.convert(out, "nobpb")
        self.check("an unreadable boot sector falls back to the modal count",
                   "modal sector count (10/track)", said, got.returncode)
        # Read as another source instead, a second positional converts the
        # first and writes beside it; refusing is what keeps derived data
        # out of a tracked directory.
        self.check("...and -o writes where it is told", "nobpb.img", said,
                   got.returncode)

    def test_a_boot_sector_absurd_in_one_field_is_rejected(self):
        out = self.disks()
        got, said = self.convert(out, "badbpb")
        self.check("a boot sector absurd in one field is rejected",
                   "modal sector count (10/track)", said, got.returncode)
        size = (out / "badbpb.img").stat().st_size
        self.check("...so the image is not sized from it", "15360", str(size))

    def test_it_refuses_a_second_positional(self):
        out = self.disks()
        got = python(KIT / "stx2img.py", out / "nobpb.stx",
                     out / "extra.stx")
        self.check("stx2img refuses a second positional", "refused",
                   self.refused(got))


class TestPackageContract(Suite):
    """Both campaigns' drivers do `from toolkit import memory, hatari,
    screen`, importing this repository as a package from outside it —
    while every tool in here imports its siblings flat, as scripts. Both
    are true at once and only the second was ever covered.

    It works with no `__init__.py` because an implicit namespace package
    has needed none since 3.3, which is below the floor. That is a fact
    about Python rather than about this tree, so it deserves a case: an
    `__init__.py` added or removed must not change it.
    """

    def test_a_driver_imports_the_toolkit_as_a_package(self):
        pkg = self.tmp() / "camp"
        kit = pkg / "toolkit"
        kit.mkdir(parents=True)
        for f in KIT.glob("*.py"):
            shutil.copy(str(f), str(kit))
        shutil.copytree(str(KIT / "pylib"), str(kit / "pylib"))
        verify = pkg / "re" / "verify"
        verify.mkdir(parents=True)
        (verify / "driver.py").write_text(
            "import pathlib\n"
            "import sys\n"
            "sys.path.insert(0, str(pathlib.Path(__file__)"
            ".resolve().parents[2]))\n"
            "from toolkit import hatari, memory, screen, statediff"
            "   # noqa: E402,F401\n"
            "print('driver imported the toolkit as a package')\n")
        got = python(verify / "driver.py")
        self.check("a campaign driver imports the toolkit as a package",
                   "imported the toolkit as a package",
                   got.stdout + got.stderr, got.returncode)
        # ...and the tools still import each other flat, the other half.
        got = run("python3", "-c",
                  "import invented, citecheck\n"
                  "assert invented.markers is citecheck.markers\n"
                  "print('flat sibling import ok')", cwd=kit)
        self.check("...while the tools import each other flat",
                   "flat sibling import ok", got.stdout + got.stderr,
                   got.returncode)


if __name__ == "__main__":
    unittest.main()
