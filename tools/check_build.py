#!/usr/bin/env python3
"""Verify a 32-team build's header, iNES/NES 2.0 layout, and SHA-256 against docs/build-manifest.json.

    python3 tools/check_build.py build/hardware32.nes
    python3 tools/check_build.py build/homerunart32.nes
    python3 tools/check_build.py build/direct31.nes
    python3 tools/check_build.py build/hardware32.nes --write

The manifest pins reproducible build hashes; a mismatch means the data/tools
changed and the manifest must be refreshed on purpose.
"""
import argparse
import hashlib
import json
import os


def inspect_rom(path):
    rom = open(path, "rb").read()
    if len(rom) < 16 or rom[:4] != b"NES\x1a":
        raise SystemExit("not an iNES/NES 2.0 file")
    if rom[6] & 0x04:
        raise SystemExit("ROMs with a trainer are not supported")
    fmt_bits = rom[7] & 0x0C
    if fmt_bits not in (0x00, 0x08):
        raise SystemExit(f"unsupported header format bits: 0x{fmt_bits:02x}")
    if rom[8] != 0 or rom[9] != 0 or rom[11:16] != b"\x00" * 5:
        raise SystemExit(f"unsupported extended header bytes: {rom[8:16].hex()}")
    want_byte10 = 0x07 if fmt_bits == 0x08 else 0x00
    if rom[10] != want_byte10:
        raise SystemExit(f"expected header byte 10 = 0x{want_byte10:02x}, got 0x{rom[10]:02x}")
    prg, chr_ = rom[4], rom[5]
    if prg != 16 or chr_ != 16:
        raise SystemExit(f"expected 16 PRG / 16 CHR banks, got {prg}/{chr_}")
    mapper = (rom[7] & 0xF0) | (rom[6] >> 4)
    if mapper != 1:
        raise SystemExit(f"expected mapper 1 (MMC1), got {mapper}")
    size = 16 + prg * 0x4000 + chr_ * 0x2000
    if len(rom) != size:
        raise SystemExit(f"size {len(rom)} != header size {size}")
    return {
        "file": os.path.basename(path),
        "bytes": len(rom),
        "prg_banks": prg,
        "chr_banks": chr_,
        "mapper": mapper,
        "header": rom[:16].hex(),
        "sha256": hashlib.sha256(rom).hexdigest(),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rom", nargs="?", default="build/hardware32.nes")
    ap.add_argument("--manifest", default="docs/build-manifest.json")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    info = inspect_rom(args.rom)

    if args.write:
        manifest = {}
        if os.path.exists(args.manifest):
            loaded = json.load(open(args.manifest))
            if isinstance(loaded.get("roms"), dict):
                manifest = loaded
        roms = manifest.setdefault("roms", {})
        roms[info["file"]] = info
        manifest.update(info)
        os.makedirs(os.path.dirname(args.manifest) or ".", exist_ok=True)
        open(args.manifest, "w").write(json.dumps(manifest, indent=1) + "\n")
        print(f"wrote {args.manifest}: {info['file']} -> {info['sha256']}")
        return

    if not os.path.exists(args.manifest):
        raise SystemExit(f"{args.manifest} missing; run with --write first")
    manifest = json.load(open(args.manifest))
    roms = manifest.get("roms")
    if isinstance(roms, dict) and info["file"] in roms:
        want = roms[info["file"]]
    elif info["file"] == manifest.get("file") or not isinstance(roms, dict):
        want = manifest
    else:
        raise SystemExit(f"{info['file']} is not in {args.manifest} (known: {', '.join(sorted(roms))})")

    for key in ("bytes", "prg_banks", "chr_banks", "mapper"):
        if info[key] != want.get(key):
            raise SystemExit(f"{key}: {info[key]} != manifest {want.get(key)}")
    if "header" in want and info["header"] != want["header"]:
        raise SystemExit(f"header: {info['header']} != manifest {want['header']}")
    if info["sha256"] != want.get("sha256"):
        raise SystemExit(f"sha256: {info['sha256']} != manifest {want.get('sha256')}")
    fmt = "NES 2.0" if (bytes.fromhex(info["header"])[7] & 0x0C) == 0x08 else "iNES 1.0"
    print(f"check_build OK: {info['file']} {info['sha256']} ({info['bytes']} bytes, mapper 1, {fmt})")


if __name__ == "__main__":
    main()
