#!/usr/bin/env python3
"""ST low-res screen conversion — game-agnostic.

The `.idx` frame format: 64000 palette indices (320x200) followed by 16 RGB
triplets with 3-bit channels, the contract between the emulator capture and
a port's composed frames.
"""

import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state  # noqa: E402,F401 — refuses a version the campaign does not pin

W, H = 320, 200


def planar_to_indexed(frame, palette_regs):
    """Four interleaved bitplanes to indices, plus the palette words."""
    palette = [((palette_regs[i * 2] << 8) | palette_regs[i * 2 + 1]) & 0x777
               for i in range(16)]
    pixels = bytearray(W * H)
    for row in range(H):
        for group in range(20):
            o = row * 160 + group * 8
            words = [(frame[o + p * 2] << 8) | frame[o + p * 2 + 1]
                     for p in range(4)]
            for bit in range(16):
                v = 0
                for p in range(4):
                    v |= ((words[p] >> (15 - bit)) & 1) << p
                pixels[row * W + group * 16 + bit] = v
    return bytes(pixels), palette


def write_idx(path, pixels, palette):
    Path(path).write_bytes(bytes(pixels) + bytes(
        b for p in palette for b in ((p >> 8) & 7, (p >> 4) & 7, p & 7)))


def load_idx(path):
    data = Path(path).read_bytes()
    return data[: W * H], data[W * H : W * H + 48]


PNG = b"\x89PNG\r\n\x1a\n"
# The eight levels of a channel, as a PNG of `capture` holds them.
LEVELS = {level * 255 // 7: level for level in range(8)}


def load_png(path):
    """What `load_idx` gives, from a PNG that hatarigato's `capture` wrote.

    That form and no other: 320x200, a colour number of four bits a pixel,
    sixteen colours of the ST, lines with no filter, four chunks. A program
    that writes a PNG again is free to number its colours anew. Most leave
    a mark refused here, and one that leaves none has changed the palette,
    which the caller has to compare.
    """
    def refused(why):
        return SystemExit(f"{path}: {why}. A PNG is read only as "
                          "hatarigato's `capture` writes it.")

    data = Path(path).read_bytes()
    if not data.startswith(PNG):
        raise refused("it is no PNG")
    chunks, at = [], len(PNG)
    while at < len(data):
        size, tag = int.from_bytes(data[at:at + 4], "big"), data[at + 4:at + 8]
        held, end = data[at + 8:at + 8 + size], at + 12 + size
        if end > len(data) or zlib.crc32(tag + held) != int.from_bytes(
                data[end - 4:end], "big"):
            raise refused("it is cut short or damaged")
        chunks.append((tag, held))
        at = end
    if not chunks or chunks[-1][0] != b"IEND":
        raise refused("it is cut short or damaged")
    if chunks[0][1] != struct.pack(">IIBBBBB", W, H, 4, 3, 0, 0, 0):
        raise refused(f"it is not {W}x{H} with a colour number of four bits "
                      "a pixel")
    if [tag for tag, _ in chunks] != [b"IHDR", b"PLTE", b"IDAT", b"IEND"]:
        raise refused("it holds other chunks: another program wrote it")
    colours, packed = chunks[1][1], chunks[2][1]
    if len(colours) != 48 or not set(colours) <= set(LEVELS):
        raise refused("its palette is not sixteen colours of the ST")
    try:
        lines = zlib.decompress(packed)
    except zlib.error as why:
        raise refused(f"its pixels cannot be read: {why}")
    line = 1 + W // 2
    if len(lines) != line * H:
        raise refused("it does not hold all its lines")
    if any(lines[::line]):
        raise refused("its lines are filtered")
    pixels = bytes(number for y in range(H)
                   for pair in lines[y * line + 1:(y + 1) * line]
                   for number in (pair >> 4, pair & 15))
    return pixels, bytes(LEVELS[level] for level in colours)


def is_png(path):
    """Whether it is to be read as a PNG: by its first bytes or its name."""
    with open(path, "rb") as held:
        return (held.read(len(PNG)) == PNG
                or Path(path).suffix.lower() == ".png")


def load_frame(path):
    """A frame's colour numbers and palette, from an `.idx` or a PNG."""
    if is_png(path):
        return load_png(path)
    pixels, palette = load_idx(path)
    if len(pixels) < W * H:
        raise SystemExit(f"{path}: it is no frame: {len(pixels)} pixels of "
                         f"{W * H}")
    return pixels, palette


def write_png(path, rgb_rows):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data))

    raw = b"".join(b"\x00" + row for row in rgb_rows)
    Path(path).write_bytes(
        PNG
        + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def idx_to_png(idx_path, png_path):
    pixels, pal = load_idx(idx_path)
    rows = []
    for y in range(H):
        row = bytearray()
        for x in range(W):
            p = pixels[y * W + x] * 3
            row += bytes((pal[p] * 255 // 7, pal[p + 1] * 255 // 7,
                          pal[p + 2] * 255 // 7))
        rows.append(bytes(row))
    write_png(png_path, rows)
