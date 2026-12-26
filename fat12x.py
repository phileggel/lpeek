#!/usr/bin/env python3
"""Extract all files from a FAT12 floppy image (Atari ST flavor)."""

import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402,F401 — refuses a version the campaign does not pin


def le16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def unreadable_as_fat12(img):
    """Why these bytes are not a FAT12 boot sector, or None if they are.

    Read before anything is extracted, because the guard's whole job is
    that no tree is written for a run that cannot finish. A readable
    non-image — an empty file, a `.zip` named `.st`, a download cut off
    mid-BPB — passes an openability check and raises inside `extract`,
    leaving exactly the half-written tree the guard exists to prevent.

    Conservative: it refuses what cannot be a boot sector, not what looks
    unusual. An ST floppy is not the only shape here, and a check that
    knows one geometry rejects the disks a campaign actually has.
    """
    if len(img) < 512:
        return "%d bytes, too short for a boot sector" % len(img)
    bps = le16(img, 0x0B)
    if bps < 128 or bps & (bps - 1):
        return "bytes per sector is %d, not a power of two above 128" % bps
    spc, reserved, nfats = img[0x0D], le16(img, 0x0E), img[0x10]
    root_entries, spf = le16(img, 0x11), le16(img, 0x16)
    for value, what in ((spc, "sectors per cluster"), (reserved, "reserved sectors"),
                        (nfats, "FAT copies"), (root_entries, "root entries"),
                        (spf, "sectors per FAT")):
        if value == 0:
            return "%s is zero" % what
    end = (reserved + nfats * spf) * bps + root_entries * 32
    if end > len(img):
        return ("the root directory ends at %d, past the %d bytes there are"
                % (end, len(img)))
    return None


def extract(img_path: Path, img: bytes, out_root: Path):
    bps = le16(img, 0x0B)
    spc = img[0x0D]
    reserved = le16(img, 0x0E)
    nfats = img[0x10]
    root_entries = le16(img, 0x11)
    spf = le16(img, 0x16)

    fat_off = reserved * bps
    root_off = (reserved + nfats * spf) * bps
    root_size = root_entries * 32
    data_off = root_off + root_size
    cluster_size = spc * bps

    def fat_entry(n):
        i = n + n // 2
        v = le16(img, fat_off + i)
        return (v >> 4) if n & 1 else (v & 0xFFF)

    def read_chain(cluster, size):
        out = bytearray()
        while cluster < 0xFF0 and cluster >= 2 and len(out) < size:
            start = data_off + (cluster - 2) * cluster_size
            out += img[start : start + cluster_size]
            cluster = fat_entry(cluster)
        return bytes(out[:size])

    def walk(dir_bytes, prefix):
        files = []
        for i in range(0, len(dir_bytes), 32):
            e = dir_bytes[i : i + 32]
            if e[0] in (0x00, 0xE5) or len(e) < 32:
                continue
            attr = e[11]
            if attr & 0x08:
                continue
            name = e[:8].decode("latin1").rstrip()
            ext = e[8:11].decode("latin1").rstrip()
            full = f"{name}.{ext}" if ext else name
            cluster = le16(e, 26)
            size = struct.unpack_from("<I", e, 28)[0]
            if attr & 0x10:
                if name in (".", ".."):
                    continue
                sub = read_chain(cluster, 0x10000)
                files += walk(sub, f"{prefix}{full}/")
            else:
                files.append((f"{prefix}{full}", read_chain(cluster, size), size))
        return files

    files = walk(img[root_off : root_off + root_size], "")
    out_dir = out_root / img_path.stem.replace(" ", "_")
    out_dir.mkdir(parents=True, exist_ok=True)
    for rel, content, size in files:
        dst = out_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(content)
        print(f"{size:8d}  {img_path.stem}/{rel}")
    if not files:
        print(f"{img_path.stem}: no directory entries found (non-FAT or custom layout)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("images", nargs="+", help="the FAT12 image(s) to read")
    ap.add_argument("out_root", help="directory to extract into; each image "
                    "gets a subdirectory named after it")
    args = ap.parse_args()

    # Every image is opened before any is extracted: the out root is created
    # per image, so extracting the readable half of a list and then raising
    # leaves a tree that looks like a complete run. `is_file` is not the
    # test — a file whose mode denies reading passes it and fails later,
    # which is the case this guard exists to prevent.
    # Read once, here, and handed on. An image opened in the guard and
    # re-read in `extract` is a check-then-act: removed or replaced in
    # between, it raises with a tree already half written. The bytes the
    # guard judged are the bytes that get extracted.
    unreadable, images = [], []
    for name in args.images:
        path = Path(name)
        # Before opening, not after. `open()` on a named pipe blocks until
        # a writer appears, so a check that opens first hangs with nothing
        # said rather than refusing.
        if not path.is_file():
            unreadable.append("%s (not a regular file)" % name)
            continue
        try:
            data = path.read_bytes()
        except OSError as e:
            unreadable.append("%s (%s)" % (name, e.strerror))
            continue
        why = unreadable_as_fat12(data)
        if why:
            unreadable.append("%s (%s)" % (name, why))
            continue
        images.append((path, data))
    if unreadable:
        ap.error("cannot read: %s" % ", ".join(unreadable))

    # The out root, for the same reason: a regular file there yields
    # `NotADirectoryError` from inside the first extraction, which names
    # neither the argument nor what is wrong with it.
    out_root = Path(args.out_root)
    if out_root.exists() and not out_root.is_dir():
        ap.error("%s is not a directory" % args.out_root)

    for path, data in images:
        extract(path, data, out_root)


if __name__ == "__main__":
    main()
