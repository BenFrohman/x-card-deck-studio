#!/usr/bin/env python3
"""Zero-dependency PNG deck verifier for X carousel cards (GBK Playbook 06).

Stdlib only: reads the PNG signature and IHDR chunk with struct.unpack, so it
runs anywhere Python 3 runs, including CI images without Pillow.

Checks, for every card_*.png in a directory (or every file given):
  * PNG magic bytes (89 50 4E 47 0D 0A 1A 0A) and a leading IHDR chunk
  * exact dimensions (default 1600x1050) and therefore the 32:21 aspect ratio
  * file size <= 5 MiB (X image upload limit)
  * card count (default 5) and sequential card_NN_ names

Usage:
  python3 scripts/verify_deck.py cards/
  python3 scripts/verify_deck.py cards/ --json
  python3 scripts/verify_deck.py a.png b.png --expect 2

Exit codes: 0 all checks pass, 1 one or more checks fail, 2 usage error.
"""
import argparse
import json
import os
import re
import struct
import sys

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 5 * 1024 * 1024  # X image upload limit: 5 MiB
CARD_RE = re.compile(r"^card_(\d{2})_[a-z0-9_]+\.png$")


def read_png_header(path):
    """Return (width, height, bit_depth, color_type) from the IHDR chunk.

    Raises ValueError if the file is not a PNG or the IHDR chunk is malformed.
    """
    with open(path, "rb") as fh:
        head = fh.read(33)
    if len(head) < 8 or head[:8] != PNG_SIGNATURE:
        raise ValueError("not a PNG (bad magic bytes)")
    if len(head) < 33:
        raise ValueError("truncated PNG header")
    length, ctype = struct.unpack(">I4s", head[8:16])
    if ctype != b"IHDR" or length != 13:
        raise ValueError("missing or malformed IHDR chunk")
    width, height, depth, color, comp, filt, interlace = struct.unpack(">IIBBBBB", head[16:29])
    if width == 0 or height == 0:
        raise ValueError("IHDR reports zero dimension")
    return width, height, depth, color


def check_file(path, width, height, max_bytes):
    res = {"file": os.path.basename(path), "checks": {}, "errors": []}
    try:
        size = os.path.getsize(path)
    except OSError as e:
        res["errors"].append("unreadable: %s" % e.strerror)
        res["ok"] = False
        return res
    res["bytes"] = size
    try:
        w, h, depth, color = read_png_header(path)
        res["width"], res["height"] = w, h
        res["checks"]["png_magic"] = True
        res["checks"]["ihdr"] = True
        dims_ok = (w, h) == (width, height)
        res["checks"]["dimensions"] = dims_ok
        if not dims_ok:
            res["errors"].append("dimensions %dx%d, expected %dx%d" % (w, h, width, height))
        aspect_ok = w * height == h * width
        res["checks"]["aspect_ratio"] = aspect_ok
        if not aspect_ok and dims_ok is False:
            res["errors"].append("aspect ratio %d:%d differs from %d:%d" % (w, h, width, height))
    except ValueError as e:
        res["checks"]["png_magic"] = "magic" not in str(e)
        res["checks"]["ihdr"] = False
        res["checks"]["dimensions"] = False
        res["checks"]["aspect_ratio"] = False
        res["errors"].append(str(e))
    size_ok = size <= max_bytes
    res["checks"]["size_limit"] = size_ok
    if not size_ok:
        res["errors"].append("file is %.2f MiB, over the %.0f MiB X upload limit" % (size / 1048576.0, max_bytes / 1048576.0))
    res["ok"] = not res["errors"]
    return res


def verify(paths, expect=5, width=1600, height=1050, max_bytes=MAX_BYTES):
    files = []
    deck_errors = []
    directory = None
    if len(paths) == 1 and os.path.isdir(paths[0]):
        directory = paths[0]
        names = sorted(n for n in os.listdir(directory) if n.lower().endswith(".png"))
        cards = [n for n in names if CARD_RE.match(n)]
        for n in names:
            if n.startswith("card_") and not CARD_RE.match(n):
                deck_errors.append("unexpected card file name: %s" % n)
        files = [os.path.join(directory, n) for n in cards]
        nums = [int(CARD_RE.match(n).group(1)) for n in cards]
        if nums != list(range(1, len(nums) + 1)):
            deck_errors.append("card numbering is not sequential from 01: %s" % nums)
    else:
        for p in paths:
            if os.path.isdir(p):
                deck_errors.append("only one directory may be given: %s" % p)
            elif not os.path.exists(p):
                deck_errors.append("missing file: %s" % p)
            else:
                files.append(p)
    results = [check_file(p, width, height, max_bytes) for p in files]
    if expect is not None and len(files) != expect:
        deck_errors.append("found %d card(s), expected %d" % (len(files), expect))
    ok = not deck_errors and all(r["ok"] for r in results)
    return {
        "ok": ok,
        "target": directory or "files",
        "expected_cards": expect,
        "found_cards": len(files),
        "expected_size": [width, height],
        "max_bytes": max_bytes,
        "deck_errors": deck_errors,
        "cards": results,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verify X carousel PNG cards (stdlib only).")
    ap.add_argument("paths", nargs="+", help="a deck directory, or card PNG files")
    ap.add_argument("--expect", type=int, default=5, help="expected card count (default 5; 0 disables)")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=1050)
    ap.add_argument("--max-bytes", type=int, default=MAX_BYTES, help="per-file size limit (default 5 MiB)")
    ap.add_argument("--json", action="store_true", help="print a JSON report")
    a = ap.parse_args(argv)
    for p in a.paths:
        if not os.path.exists(p):
            if len(a.paths) == 1:
                sys.stderr.write("error: path not found: %s\n" % p)
                return 2
    expect = None if a.expect == 0 else a.expect
    rep = verify(a.paths, expect, a.width, a.height, a.max_bytes)
    if a.json:
        print(json.dumps(rep, indent=2))
    else:
        print("X CARD DECK VERIFIER // %s" % " ".join(a.paths))
        for c in rep["cards"]:
            dims = "%sx%s" % (c.get("width", "?"), c.get("height", "?"))
            kib = "%.0f KiB" % (c.get("bytes", 0) / 1024.0)
            line = "  [%s] %-28s %9s  %8s" % ("PASS" if c["ok"] else "FAIL", c["file"], dims, kib)
            if c["errors"]:
                line += "  " + "; ".join(c["errors"])
            print(line)
        for e in rep["deck_errors"]:
            print("  [FAIL] " + e)
        print("cards: %d/%s   status: %s" % (rep["found_cards"], rep["expected_cards"] if expect else "-",
                                             "PASS" if rep["ok"] else "FAIL"))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
