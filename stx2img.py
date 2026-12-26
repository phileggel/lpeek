#!/usr/bin/env python3
"""Convert Pasti .stx disk images to raw sector images (.img).

Format reference: Hatari's floppy_stx.c / pasti documentation.
Sectors that cannot be recovered are zero-filled and reported.
"""

import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402,F401 — refuses a version the campaign does not pin

SECTOR_SIZE = 512


def parse_stx(data: bytes):
    if data[:4] != b"RSY\x00":
        raise ValueError("not a Pasti STX file")
    (_ver, _tool, _res1, track_count, _rev, _res2) = struct.unpack_from(
        "<HHHBBI", data, 4)
    tracks = {}
    off = 16
    for _ in range(track_count):
        (record_size, fuzzy_count, sectors_count, flags, _track_size,
         track_number, _record_type) = struct.unpack_from(
            "<IIHHHBB", data, off)
        side = track_number >> 7
        track = track_number & 0x7F
        body = off + 16
        sectors = {}
        if flags & 0x01:
            descs = []
            p = body
            for _ in range(sectors_count):
                (data_offset, _bitpos, _readtime, id_track, id_side,
                 id_sector, id_size, _crc, fdc_flags,
                 _res) = struct.unpack_from("<IHHBBBBHBB", data, p)
                descs.append((data_offset, id_sector, id_size, fdc_flags))
                p += 16
            data_start = p + fuzzy_count
            for data_offset, id_sector, id_size, fdc_flags in descs:
                if fdc_flags & 0x10:
                    continue
                size = 128 << id_size
                at = data_start + data_offset
                payload = data[at:at + size]
                sectors[id_sector] = payload
        else:
            p = body + fuzzy_count
            for s in range(sectors_count):
                sectors[s + 1] = data[p + s * SECTOR_SIZE : p + (s + 1) * SECTOR_SIZE]
        tracks[(track, side)] = sectors
        off += record_size
    return tracks


def bpb(boot):
    """(sectors per track, heads, total sectors) from a boot sector, or None.

    The disk states its own geometry in the BIOS parameter block, and that
    statement is what an operating system reads it by. Every field is
    checked against what an ST floppy can be: a boot sector is 512 bytes
    of anything, and a random 512 bytes parses as a BPB with absurd values
    about as often as not.
    """
    if len(boot) < 28:
        return None
    def le16(off):
        return boot[off] | boot[off + 1] << 8
    spt, heads, total = le16(24), le16(26), le16(19)
    if le16(11) != SECTOR_SIZE or not 1 <= spt <= 30 or heads not in (1, 2):
        return None
    if not 0 < total <= 2 * 85 * 30:
        return None
    return spt, heads, total


def geometry(tracks):
    """(sectors per track, sides, declared total, how it was decided).

    Never the maximum sector ID. An ID is a name, not a count, and a
    protected disk names one sector something far outside the range —
    on a track of `[1,2,3,4,5,6,8,9,10,243]`, 243 replaces 7 and carries
    the protection. Taking the maximum there allocates 243 sectors per
    track, and reports the 233 that never existed as unrecoverable.

    The modal count across tracks is the physical answer and the BPB is
    the declared one. They agree on an ordinary disk; when they do not,
    the caller says so rather than choosing in silence.
    """
    sides = max(s for _, s in tracks) + 1
    counts = {}
    for secs in tracks.values():
        if secs:
            counts[len(secs)] = counts.get(len(secs), 0) + 1
    modal = max(counts, key=lambda n: (counts[n], -n)) if counts else 9
    stated = bpb((tracks.get((0, 0)) or {}).get(1, b""))
    if stated is None:
        return modal, sides, None, f"modal sector count ({modal}/track)"
    spt, heads, total = stated
    if spt == modal:
        return spt, max(sides, heads), total, "the boot sector, and the tracks agree"
    return spt, max(sides, heads), total, (
        f"the boot sector, which says {spt}/track where the tracks hold "
        f"{modal} — one of the two is wrong")


def build_image(tracks):
    """The image, and which sectors it could not fill.

    Every track record is written out, including tracks past the declared
    end of the filesystem: a protected disk carries them, and dropping
    them to make a count look smaller loses bytes nobody can get back.

    Unreadable sectors are split at that declared end instead. One inside
    it is a hole in a file; one past it is outside what the disk says it
    contains, and counting the two together turns an ordinary disk into an
    unusable one.
    """
    max_track = max(t for t, _ in tracks)
    spt, sides, total, how = geometry(tracks)
    img = bytearray()
    inside, outside = [], []
    for track in range(max_track + 1):
        for side in range(sides):
            secs = tracks.get((track, side), {})
            for sector in range(1, spt + 1):
                lba = (track * sides + side) * spt + (sector - 1)
                payload = secs.get(sector)
                if payload is None or len(payload) < SECTOR_SIZE:
                    where = outside if total is not None and lba >= total else inside
                    where.append((track, side, sector))
                    payload = (payload or b"").ljust(SECTOR_SIZE, b"\x00")
                img += payload[:SECTOR_SIZE]
    return bytes(img), sides, spt, inside, outside, how


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", help="the .stx capture")
    ap.add_argument("-o", "--out", help="where to write the .img "
                    "(default: beside the source)")
    args = ap.parse_args()

    src = Path(args.source)
    dst = Path(args.out) if args.out else src.with_suffix(".img")
    tracks = parse_stx(src.read_bytes())
    img, sides, spt, inside, outside, how = build_image(tracks)
    dst.write_bytes(img)
    # The source name on every line: two captures of the same title differ
    # in their counts, and a bare number is copied into notes as a property
    # of whichever release the reader had in mind.
    print(f"{src.name}: {len(tracks)} track records, {sides} side(s), "
          f"{spt} sectors/track from {how}")
    print(f"{src.name}: -> {dst} ({len(img)} bytes), "
          f"{len(inside)} unrecovered sector(s) inside the filesystem")
    if outside:
        print(f"{src.name}: {len(outside)} unreadable sector(s) lie past the "
              "declared end of the filesystem, so they are not losses")
    if inside[:8]:
        print("  missing:", inside[:8], "..." if len(inside) > 8 else "")


if __name__ == "__main__":
    main()
