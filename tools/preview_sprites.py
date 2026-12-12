"""Render a PNG contact sheet of all pyPet sprites and icons using stdlib only."""
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from sprites import ICONS, PALETTE_RGB, PET_SPRITES  # noqa: E402


def write_png(path, width, height, rgb_bytes):
    """Write an uncompressed-filter RGB8 PNG file to path."""
    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(rgb_bytes[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def blit(canvas, cw, x0, y0, grid, scale, bg):
    """Blit a scaled sprite grid onto an RGB bytearray canvas."""
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            col = bg if ch == "0" else PALETTE_RGB[ch]
            for dy in range(scale):
                yy = y0 + r * scale + dy
                for dx in range(scale):
                    xx = x0 + c * scale + dx
                    idx = (yy * cw + xx) * 3
                    canvas[idx : idx + 3] = bytes(col)


def main():
    """Generate the sprite & icon contact sheet PNG."""
    out_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/pypet_sprites_preview.png"
    cw, ch = 720, 320
    bg = (135, 206, 250)
    canvas = bytearray(bytes(bg) * (cw * ch))

    for i, sp in enumerate(PET_SPRITES):
        frames = PET_SPRITES[sp]
        x = 16 + i * 100
        blit(canvas, cw, x, 16, frames[0], 4, bg)
        blit(canvas, cw, x, 112, frames[1], 4, (18, 24, 58))

    for i, name in enumerate(ICONS):
        x = 16 + i * 52
        blit(canvas, cw, x, 224, ICONS[name], 3, (36, 40, 56))

    write_png(out_path, cw, ch, canvas)
    print("Wrote preview:", out_path)


if __name__ == "__main__":
    main()
