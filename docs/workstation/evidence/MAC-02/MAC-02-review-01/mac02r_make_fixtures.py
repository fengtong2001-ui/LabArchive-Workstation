#!/usr/bin/env python3
"""MAC-02-review-01 合成夹具生成器（验收员自写）。

只生成可再生的合成 PNG/无效输入，不读取任何用户数据。
用法: python3 mac02r_make_fixtures.py <输出目录>
"""
import os
import struct
import sys
import zlib


def chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def write_png(path: str, width: int, height: int, channels: int, pixel) -> None:
    color_type = 2 if channels == 3 else 6
    rows = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            row.extend(pixel(x, y))
        rows.append(b"\x00" + bytes(row))
    raw = b"".join(rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(data)


def main() -> int:
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)

    # A：64x48 RGB，确定性渐变
    write_png(os.path.join(out, "rev-A.png"), 64, 48, 3,
              lambda x, y: (x * 3 % 256, y * 5 % 256, (x + y) * 2 % 256))
    # B：96x32 RGB，尺寸与内容都不同于 A（用于替换与旧图检测）
    write_png(os.path.join(out, "rev-B.png"), 96, 32, 3,
              lambda x, y: (255 - (x * 2 % 256), (x * y) % 256, (y * 7) % 256))
    # C：33x17 RGB，第三份内容（串板负测用）
    write_png(os.path.join(out, "rev-C.png"), 33, 17, 3,
              lambda x, y: ((x * 11) % 256, (y * 13) % 256, ((x ^ y) * 3) % 256))
    # alpha：16x16 RGBA，alpha 通道变化
    write_png(os.path.join(out, "rev-alpha.png"), 16, 16, 4,
              lambda x, y: ((x * 16) % 256, (y * 16) % 256, ((x + y) * 8) % 256, (x * 16 + y) % 256))

    with open(os.path.join(out, "invalid-empty.bin"), "wb") as fh:
        fh.write(b"")
    with open(os.path.join(out, "invalid-text.bin"), "wb") as fh:
        fh.write("这不是图片，只是普通文本。\n".encode("utf-8"))
    # 伪随机 512 字节（确定性 LCG，不使用随机数发生器）
    state = 12345
    buf = bytearray()
    for _ in range(512):
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        buf.append((state >> 16) & 0xFF)
    with open(os.path.join(out, "invalid-random.bin"), "wb") as fh:
        fh.write(bytes(buf))
    with open(os.path.join(out, "invalid-zip.bin"), "wb") as fh:
        fh.write(b"PK\x03\x04" + bytes(40))

    for name in sorted(os.listdir(out)):
        p = os.path.join(out, name)
        print(f"{name}\t{os.path.getsize(p)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
