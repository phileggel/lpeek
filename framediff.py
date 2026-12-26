#!/usr/bin/env python3
"""Compares two frames — game-agnostic.

Each is an `.idx`, or a PNG that hatarigato's `capture` wrote.

Indices compare directly — the colour-cycled slot means the same pixel on
both sides even mid-pulse. Reports the mismatch count, a per-region summary,
and writes a PNG with differing pixels in red over the original.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screen  # noqa: E402

# The .idx layout and the PNG writer are screen.py's. Two readers of one
# format is where the two drift, and a change would have to be made twice
# with nothing to catch a miss.
W, H = screen.W, screen.H

def main(a_path, b_path, out_path, masks=()):
    a, pal = screen.load_frame(a_path)
    b, pal_b = screen.load_frame(b_path)
    # Equal palettes mean that a number is the same colour on both sides. An
    # `.idx` holds the machine's numbers by contract, and its palette may be
    # caught at another moment; a PNG may have been numbered anew.
    if pal != pal_b and (screen.is_png(a_path) or screen.is_png(b_path)):
        print("the palettes differ: the colour numbers compared below are the "
              "machine's only\n  if no program wrote the PNG again since "
              "`capture`")
    boxes = []
    for m in masks:
        x, y, w, h = (int(v) for v in m.split(","))
        boxes.append((x, y, w, h))
    masked = set()
    for x, y, w, h in boxes:
        for yy in range(y, min(y + h, H)):
            for xx in range(x, min(x + w, W)):
                masked.add(yy * W + xx)
    diff = [i for i in range(W * H) if a[i] != b[i] and i not in masked]
    print(f"{len(diff)} differing pixels of {W * H} ({100 * len(diff) / (W * H):.2f}%)")

    cells = {}
    for i in diff:
        key = ((i % W) // 8, (i // W) // 8)
        cells[key] = cells.get(key, 0) + 1
    rows = {}
    for (cx, cy), n in cells.items():
        rows.setdefault(cy, []).append((cx, n))
    for cy in sorted(rows):
        cols = sorted(c for c, _ in rows[cy])
        total = sum(n for _, n in rows[cy])
        print(f"  text row {cy:2}: cols {cols[0]}..{cols[-1]} "
              f"({len(cols)} cells, {total}px)")

    rgb_rows = []
    for y in range(H):
        row = bytearray()
        for x in range(W):
            i = y * W + x
            if a[i] != b[i]:
                row += b"\xff\x00\x00"
            else:
                p = a[i] * 3
                row += bytes(
                    (pal[p] * 255 // 7, pal[p + 1] * 255 // 7, pal[p + 2] * 255 // 7)
                )
        rgb_rows.append(bytes(row))
    screen.write_png(out_path, rgb_rows)
    print("wrote", out_path)


if __name__ == "__main__":
    main(
        sys.argv[1],
        sys.argv[2],
        sys.argv[3] if len(sys.argv) > 3 else "diff.png",
        sys.argv[4:],
    )
