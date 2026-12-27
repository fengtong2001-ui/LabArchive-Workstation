"""Small deterministic PNG samples for the local demo project."""
from __future__ import annotations

import struct
import zlib


def encode_png(width, height, pixels, channels=1):
    if channels not in (1, 3) or len(pixels) != width * height * channels:
        raise ValueError("invalid PNG pixel buffer")
    rows = b"".join(b"\0" + pixels[y * width * channels:(y + 1) * width * channels]
                    for y in range(height))
    color_type = 0 if channels == 1 else 2
    def chunk(name, payload):
        return (struct.pack(">I", len(payload)) + name + payload +
                struct.pack(">I", zlib.crc32(name + payload) & 0xffffffff))
    header = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def scratch_sample(width=96, height=64, gap_width=26):
    pixels = bytearray(width * height)
    gap_left = (width - gap_width) // 2
    for y in range(height):
        for x in range(width):
            boundary = ((x * 17 + y * 31) % 19 == 0)
            pixels[y * width + x] = 235 if gap_left <= x < gap_left + gap_width else (170 if boundary else 35)
    return encode_png(width, height, bytes(pixels), 1)


def transwell_sample(spots, width=96, height=72):
    centers = [(17, 16), (43, 19), (72, 15), (27, 46), (58, 51), (82, 43), (48, 34)]
    pixels = bytearray([18, 26, 34] * (width * height))
    for cx, cy in centers[:spots]:
        radius = 5
        for y in range(max(0, cy - radius), min(height, cy + radius + 1)):
            for x in range(max(0, cx - radius), min(width, cx + radius + 1)):
                if (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2:
                    i = (y * width + x) * 3
                    pixels[i:i + 3] = bytes((230, 60, 110))
    return encode_png(width, height, bytes(pixels), 3)


def wb_sample(angle, kind="normal", seed=5):
    """Synthetic 840 x 480 gray plane and true band centers in pixel-edge coordinates."""
    import numpy as np
    from scipy import ndimage
    if kind == "noise":
        return np.random.default_rng(seed).integers(30,230,(480,840),dtype="u1").tobytes(), []
    y,x=np.mgrid[:480,:840]
    a=np.deg2rad(angle)
    u=(x-420)*np.cos(a)+(y-240)*np.sin(a)
    v=(y-240)*np.cos(a)-(x-420)*np.sin(a)
    offsets=np.array([-280,-174,-54,64,172,280])
    img=np.full(x.shape,225.)
    if kind=="dark":
        img[(abs(u)>357)|(abs(v)>84)]=10
    for i,t in enumerate(offsets):
        amplitude=([123,36,175,88,50,149] if kind!="weak" else [13,18,16,25,19,23])[i]
        img[(abs(u-t)<=26)&(abs(v)<7)]-=amplitude
    if kind=="marker":
        for yy in (-64,-32,33,64):
            img[(abs(u+338)<12)&(abs(v-yy)<4)]-=175
        img[(abs(u+54)<22)&(abs(v+44)<5)]-=155
    img=ndimage.gaussian_filter(img,2)+np.random.default_rng(seed).normal(0,2,img.shape)
    truth=np.column_stack((420.5+offsets*np.cos(a),240.5+offsets*np.sin(a)))
    return np.clip(np.rint(img),0,255).astype('u1').tobytes(), truth.tolist()


__all__ = ["wb_sample", "encode_png", "scratch_sample", "transwell_sample"]
