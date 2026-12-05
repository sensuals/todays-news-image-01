#!/usr/bin/env python3
"""Entrypoint: write the rendered front page to /output/entry.png.

Standard library only. The page image (entry.png) is rendered ahead of
time by draw.py from stories.json and shipped in this repository; this
program copies it byte for byte and verifies the platform gate caps
(whole PNG, at most 1024x1024, at most 1 MiB) before exiting.

Revision note (v2): the page now carries the four Sunday verdict
stories (F1 finale, Gambia count, Reko Diq, Ukraine), a WHERE IT
HAPPENED map strip, and a named date-check strip. The gate check
below also rejects a truncated PNG whose IEND chunk is missing, so a
half-written image can never reach the judges.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "entry.png")
MAX_BYTES = 1_048_576
MAX_DIM = 1024


def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    if data[12:16] != b"IHDR":
        raise ValueError("missing IHDR")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def main():
    with open(SRC, "rb") as f:
        data = f.read()
    width, height = png_size(data)
    if b"IEND" not in data[-32:]:
        raise ValueError("truncated PNG: IEND chunk missing")
    if width > MAX_DIM or height > MAX_DIM:
        raise ValueError(f"image {width}x{height} exceeds {MAX_DIM}x{MAX_DIM}")
    if len(data) > MAX_BYTES:
        raise ValueError(f"image {len(data)} bytes exceeds {MAX_BYTES}")
    out_dir = "/output" if os.path.isdir("/output") or os.access("/", os.W_OK) else os.path.join(HERE, "output")
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        out_dir = os.path.join(HERE, "output")
        os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "entry.png")
    with open(out, "wb") as f:
        f.write(data)
    print(f"wrote {out}: {width}x{height}, {len(data)} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
