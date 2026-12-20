#!/usr/bin/env python3
"""Reconstruct build/direct14.nes directly from expand_rom.py's 16-bank base.

    .venv/bin/python -B tools/build_direct14.py build/base16.nes -o build/direct14.nes

Eliminates the historical bootstrap gap between `expand_rom.py --prg-banks 16`
(base16.nes, SHA-256 7756a273...) and `build/direct14.nes` (bbb38abb...),
which feeds `build_match_index.py -> build_score_winner.py ->
build_high_team_launch.py -> build_winner_display.py -> build_extra_rosters.py
-> build_names32.py -> build/direct20-names.nes`.

Contains only the 15 original homebrew patch blocks (1,005 changed bytes across
PRG banks 5, 11, and 15) plus guarded `before` assertions (`0xFF` padding for
expanded banks and exact overwritten instruction bytes for the 4 hook sites).
"""
import argparse
import hashlib
from pathlib import Path

from build_scoreart32 import write_atomic

HEADER = 16
PRG_BANK = 0x4000
ROM_SIZE = 393232
FIXED_BANK = 15
BASE_SHA256 = "7756a2739f0e29469aa895a7f0a837642079bf1641ee62ccec04439f5c23642b"
OUTPUT_SHA256 = "bbb38abbded4299e99a60a92f6c4b9ec679ff04449ee6e764e947f37a9bc8c76"

# (name, bank, cpu_addr, expected_before_hex_or_None_for_all_FF, after_hex)
PATCHES = (
    # PRG bank 5: hook scene $12 into selector/bracket trampoline and read real team ids
    ("bank5-scene12-hook", 5, 0x98B9, "a533853420d5", "2020ff4c80ff"),
    ("bank5-match-team-a", 5, 0x9C0B, "b95006", "adfa07"),
    ("bank5-match-team-b", 5, 0x9C11, "b95106", "adfb07"),
    # PRG bank 11: initial 32-team bracket screen, input, pairing, launch, tables, display list
    (
        "bank11-bracket-entry", 11, 0x8000, None,
        "a90f8dc307a9008d00208d0120a91e2002c1a900201cc1a9008d0020200082a9012034c1"
        "a93f8d0620a9008d0620a200bd00b18d0720e8e020d0f5a200bd00b29d0003e8e0f5d0f5"
        "a9008d40c0a200a0008404b900770a0aa8b900b09d3703b901b09d3803b902b09d3903a4"
        "04c88a186906aac020d0daa9f58532203ac5a9008d05208d0520a91e8d01204c0081",
    ),
    (
        "bank11-bracket-input", 11, 0x8100, None,
        "a9008dc7078dc8074c2781a9018d1640a9008d1640a208a9008dc607ad16404a2ec607ca"
        "d0f660200b81adc6078dc907adc80749ff2dc9078dc907adc9072908f008adc707f003ce"
        "c707adc9072904f00aadc707c91fb003eec707adc9072980f026adc7078def0449018df0"
        "04a9b08dff07a53385344c60830020aef7079aadf90748adf8074860adc6078dc8072094"
        "814c2781adc70729070a0a0a0a1869288d0002a9418d0102a9008d0202adc70729180a0a"
        "0a1869088d0302a9008d0320a9028d144060",
    ),
    (
        "bank11-bracket-seed", 11, 0x8200, None,
        "adc3078d0077a2018a38e901cd007790031869019d0077e8e020d0ec60",
    ),
    (
        "bank11-bracket-launch", 11, 0x8300, None,
        "a9138d7b04a9008d7d048d460785bea9078d7c04a9018ded074c90ff0020a2ff8eff9fa9"
        "058d00e04a8d00e04a8d00e04a8d00e04a8d00e04c90ff27a9808d0020a2ff9a4c90",
    ),
    (
        "bank11-pair-copy", 11, 0x8360, None,
        "ad00778dfa07ad01778dfb074c0083",
    ),
    (
        "bank11-team-codes", 11, 0xB000, None,
        "4a504e204152492050454e20545045204b4f52204e59202043414c205445582048415720"
        "45535020505552204d45582043414e2049544120494c4c20464c41205431372054313820"
        "543139205432302054323120543232205432332054323420543235205432362054323720"
        "5432382054323920543330205433312054333220",
    ),
    (
        "bank11-bracket-palette", 11, 0xB100, None,
        "0f3016120000000000000000000000000f301612000000000000000000000000",
    ),
    (
        "bank11-bracket-display-list", 11, 0xB200, None,
        "20485233322020205231362020205146202020205346202020204620202020202020fe20"
        "683332205445414d20425241434b4554fe20a14a504efe20a9415249fe20b150454efe20"
        "b9545045fe20e14b4f52fe20e94e5920fe20f143414cfe20f9544558fe2121484157fe21"
        "29455350fe2131505552fe21394d4558fe216143414efe2169495441fe2171494c4cfe21"
        "79464c41fe21a1543137fe21a9543138fe21b1543139fe21b9543230fe21e1543231fe21"
        "e9543232fe21f1543233fe21f9543234fe2221543235fe2229543236fe2231543237fe22"
        "39543238fe2261543239fe2269543330fe2271543331fe2279543332fe",
    ),
    # PRG bank 15: scene $0B handler pointer and trampolines
    ("bank15-scene0b-ptr", 15, 0xCC68, "3db6", "c0ff"),
    (
        "bank15-trampoline-ff20", 15, 0xFF20, None,
        "ba8ef707bd01018df807bd02018df907a9008d0020a2ff8eff9fa90b8d00e04a8d00e04a"
        "8d00e04a8d00e04a8d00e0a90b85274c0080",
    ),
    (
        "bank15-exit-ff80", 15, 0xFF80, None,
        "a2ff8eff9fa9058d00e04a8d00e04a8da2ff8eff9fa9058d00e04a8d00e04a8d00e04a8d"
        "00e04a8d00e0a9058527a9808d00204c09cc",
    ),
    (
        "bank15-scene0b-return", 15, 0xFFC0, None,
        "ad00778d2077a2ff8eff9fa90b8d00e04a8d00e04a8d00e04a8d00e04a8d00e0a90b8527"
        "4c0080",
    ),
)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def offset(bank, cpu):
    base = 0xC000 if bank == FIXED_BANK else 0x8000
    return HEADER + bank * PRG_BANK + (cpu - base)


def build_rom(base):
    if len(base) != ROM_SIZE or base[:4] != b"NES\x1a" or base[4] != 16 or base[5] != 16:
        raise ValueError("expected 16-PRG / 16-CHR base16.nes image (393,232 bytes)")
    got = sha256(base)
    if got != BASE_SHA256:
        raise ValueError(f"input SHA-256 {got} does not match pinned base16.nes ({BASE_SHA256})")

    rom = bytearray(base)
    for name, bank, cpu, before_hex, after_hex in PATCHES:
        after = bytes.fromhex(after_hex)
        before = b"\xff" * len(after) if before_hex is None else bytes.fromhex(before_hex)
        if len(before) != len(after):
            raise ValueError(f"{name}: before/after length mismatch")
        pos = offset(bank, cpu)
        if bytes(rom[pos:pos + len(before)]) != before:
            raise ValueError(
                f"{name}: unexpected bytes at bank {bank} ${cpu:04X}: "
                f"{rom[pos:pos + len(before)].hex()}"
            )
        rom[pos:pos + len(after)] = after

    out = bytes(rom)
    out_sha = sha256(out)
    if out_sha != OUTPUT_SHA256:
        raise ValueError(f"output SHA-256 {out_sha} != expected direct14.nes ({OUTPUT_SHA256})")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rom", type=Path, help="base16.nes (from tools/expand_rom.py --prg-banks 16)")
    ap.add_argument("-o", "--out", type=Path, required=True)
    args = ap.parse_args()
    if args.out.resolve() == args.rom.resolve():
        ap.error("output must not overwrite input ROM")
    try:
        base = args.rom.read_bytes()
        out = build_rom(base)
        write_atomic(args.out, out)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    changed = sum(a != b for a, b in zip(base, out))
    print(f"wrote {args.out}: {sha256(out)} ({changed} bytes changed)")


if __name__ == "__main__":
    main()
