#!/usr/bin/env python3
"""Apply real-hardware MMC1 / cold-boot / NMI fixes and NES 2.0 header to homerunart32.nes.

    .venv/bin/python -B tools/build_hardware32.py build/homerunart32.nes -o build/hardware32.nes
    .venv/bin/python -B tools/build_hardware32.py build/homerunart32.nes -o build/hardware32.nes --manifest

Fixes on top of pinned `build/homerunart32.nes` (leaving all earlier stages and
Roster Lab's `$F379-$F3FF` independent-colors space intact):

  1. Header (0x0000..0x000F): upgrade iNES 1.0 -> NES 2.0 declaring 8 KiB
     volatile PRG-RAM (byte 7 = 0x08, byte 10 = 0x07, battery = 0), so strict
     emulators and flash carts do not classify 256K/128K MMC1 as SLROM.
  2. Bank 15 $FD00 / $FF56: initialize MMC1 CHR0 ($A000 = 0) and PRG-RAM enable
     ($E000 = 0, bit 4 clear) BEFORE writing the $7F00-$7F3F roster pointers at
     Reset, and clear cold-boot 32-team control bytes ($07EF, $07F0, $07FC).
  3. Bank 15 $FF20: set $2C = 1, $2D = 1 before `STA $2000` and the 5-write
     MMC1 `$E000` sequence to bank 10, eliminating the NMI-vs-MMC1 shift race.
  4. Bank 15 $FF80-$FF8F and Bank 5 $98BC-$98BE: clean up dead clobbered stub
     bytes and unreachable `JMP $FF80` after non-returning `JSR $FF20`.
"""
import argparse
import json
from pathlib import Path

from build_bank11 import assemble
from build_draw32 import (
    ROOT, Region, apply_changes, check_guards, claim, locate, refuse_aliases, sha256,
)
import build_homerunart32 as prior
from build_scoreart32 import refuse_inside, write_atomic
from build_teamnames32 import HEADER as INES1_HEADER, ROM_SIZE

BASE_SHA256 = "a66add03e811bbeb127a7867d82c512984d251693b116c9bd2ffbd65a4c2993b"
PROTECTED_SHA256 = prior.PROTECTED_SHA256 | {BASE_SHA256}
NES2_HEADER = bytes.fromhex("4e45531a101010080000070000000000")
FIXED = 15

# Keep every region disjoint and leave $F379-$F3FF, $C6FE-$C712, and $FFF4-$FFF5 untouched.
REGIONS = (
    Region("reset-hook-jump", FIXED, 0xFD00, 0xFD20),
    Region("selector-bridge", FIXED, 0xFF20, 0xFF56),
    Region("reset-wram-init", FIXED, 0xFF56, 0xFF80),
    Region("dead-ff80-stub", FIXED, 0xFF80, 0xFF90),
    Region("bank5-dead-jmp", 5, 0x98BC, 0x98BF),
)

DEPENDENCIES = (
    ("RESET $CBD5..$CBEF", FIXED, 0xCBD5, "a9008d002078a2ff9a8eff9fa91e2002c12000fdeaeaa202ad0220"),
    (
        "MMC1 writers $C100..$C167", FIXED, 0xC100,
        "a5228522e62d8dff9f4a8dff9f4a8dff9f4a8dff9f4a8dff9fc62d60"
        "e62d8dffbf4a8dffbf4a8dffbf4a8dffbf4a8dffbfc62d60"
        "e62d8dffdf4a8dffdf4a8dffdf4a8dffdf4a8dffdfc62d60"
        "a5278527e62d8dffff4a8dffff4a8dffff4a8dffff4a8dffffc62d60",
    ),
    (
        "initial roster pointers $FD40..$FD7F", FIXED, 0xFD40,
        "2084408560868087a088c089e08a008c208d408e608f8090a091c092e0930095"
        + "807b" * 16,
    ),
    ("palette routine $C6FE..$C712", FIXED, 0xC6FE, "b9ef04290f85050a650569c08504a000a9fa850560"),
    ("palette pointer $FFF4..$FFF5", FIXED, 0xFFF4, "c0fa"),
    ("Roster Lab spare table $F379..$F3FF", FIXED, 0xF379, "ff" * (0xF400 - 0xF379)),
    ("bank5 selector call $98B9..$98BE", 5, 0x98B9, "2020ff4c80ff"),
    ("bank2 selector call $B969..$B96B", 2, 0xB969, "2020ff"),
    ("bank10 picker entry $8000..$8002", 10, 0x8000, "4c00b4"),
    ("bank10 menu_begin $A000..$A005", 10, 0xA000, "a901852c852d"),
)

BEFORE_FD00 = bytes.fromhex("a200bd40fd9d007fe8e040d0f5a9008d012060") + b"\xff" * 13
BEFORE_FF20 = bytes.fromhex(
    "ba8ef707bd01018df807bd02018df907a9008d0020a2ff8eff9f"
    "a90a8d00e04a8d00e04a8d00e04a8d00e04a8d00e0a90a85274c0080"
)
BEFORE_FF56 = b"\xff" * 0x2A
BEFORE_FF80 = bytes.fromhex("a2ff8eff9fa9058d00e04a8d00e04a8d")
BEFORE_B5_DEAD = bytes.fromhex("4c80ff")

# $FF20: save caller SP/ret, guard NMI ($2C=$2D=1) BEFORE disabling NMI and switching to bank 10.
BRIDGE_ASM = (
    "TSX",
    "STX $07F7",
    "LDA $0101,X",
    "STA $07F8",
    "LDA $0102,X",
    "STA $07F9",
    "LDA #$01",
    "STA $2C",
    "STA $2D",
    "LDA #$00",
    "STA $2000",
    "LDX #$FF",
    "STX $9FFF",
    "LDA #$0A",
    "JSR $C14E",
    "JMP $8000",
)

# $FF56: enable MMC1 CHR0=0 and PRG=0 (bit 4 clear => PRG-RAM enabled) BEFORE writing $7F00-$7F3F,
# zero cold-boot 32-team control bytes ($07EF, $07F0, $07FC), keep $2001=0, copy 64 ptr bytes.
RESET_INIT_ASM = (
    "LDA #$00",
    "JSR $C11C",
    "LDA #$00",
    "JSR $C14E",
    "LDA #$00",
    "STA $07EF",
    "STA $07F0",
    "STA $07FC",
    "STA $2001",
    "LDX #$00",
    "copy_ptrs:",
    "LDA $FD40,X",
    "STA $7F00,X",
    "INX",
    "CPX #$40",
    "BNE copy_ptrs",
    "RTS",
)


def _pad(data, region):
    size = region.end - region.start
    if len(data) > size:
        raise ValueError(f"{region.name}: {len(data)} bytes exceeds {size}-byte reservation")
    return data + b"\xff" * (size - len(data))


def change_manifest(base):
    check_guards(base, DEPENDENCIES, ())
    region = {r.name: r for r in REGIONS}
    fd00_code, _ = assemble(("JMP $FF56",), 0xFD00)
    ff20_code, _ = assemble(BRIDGE_ASM, 0xFF20)
    ff56_code, _ = assemble(RESET_INIT_ASM, 0xFF56)
    return (
        claim(base, region["reset-hook-jump"], _pad(fd00_code, region["reset-hook-jump"]), BEFORE_FD00),
        claim(base, region["selector-bridge"], _pad(ff20_code, region["selector-bridge"]), BEFORE_FF20),
        claim(base, region["reset-wram-init"], _pad(ff56_code, region["reset-wram-init"]), BEFORE_FF56),
        claim(base, region["dead-ff80-stub"], b"\xff" * 0x10, BEFORE_FF80),
        claim(base, region["bank5-dead-jmp"], b"\xea\xea\xea", BEFORE_B5_DEAD),
    )


def owned_offsets():
    owned = set(range(len(NES2_HEADER)))
    for r in REGIONS:
        owned |= set(range(locate(r.bank, r.start), locate(r.bank, r.end - 1) + 1))
    return owned


def build_rom(base):
    if len(base) != ROM_SIZE or base[:len(INES1_HEADER)] != INES1_HEADER:
        raise ValueError("expected homerunart32 ROM size and iNES 1.0 header")
    if sha256(base) != BASE_SHA256:
        raise ValueError("input SHA-256 does not match pinned homerunart32")
    patched = bytearray(apply_changes(base, change_manifest(base), REGIONS))
    patched[:len(NES2_HEADER)] = NES2_HEADER
    rom = bytes(patched)
    owned = owned_offsets()
    if len(rom) != len(base):
        raise ValueError("output ROM size changed")
    if any(a != b and i not in owned for i, (a, b) in enumerate(zip(base, rom))):
        raise ValueError("a byte changed outside hardware32 owned regions")
    return rom


def diff_manifest(base, rom):
    owned = owned_offsets()
    changed = [i for i, (a, b) in enumerate(zip(base, rom)) if a != b]
    if not set(changed) <= owned:
        raise ValueError("ROM changed outside hardware32 owned regions")
    ranges = [{
        "name": "nes2-header",
        "bank": "header",
        "start": "0x0000",
        "end": "0x000F",
        "file_offset": 0,
        "size": 16,
        "before": base[:16].hex(),
        "after": rom[:16].hex(),
        "changed_file_offsets": [i for i in range(16) if base[i] != rom[i]],
    }]
    for r in REGIONS:
        start, size = locate(r.bank, r.start), r.end - r.start
        before, after = base[start:start + size], rom[start:start + size]
        ranges.append({
            "name": r.name,
            "bank": r.bank,
            "start": f"${r.start:04X}",
            "end": f"${r.end - 1:04X}",
            "file_offset": start,
            "size": size,
            "before": before.hex(),
            "after": after.hex(),
            "changed_file_offsets": [start + i for i in range(size) if before[i] != after[i]],
        })
    return {
        "input_sha256": sha256(base),
        "output_sha256": sha256(rom),
        "size": len(rom),
        "header": rom[:16].hex(),
        "changed_bytes": len(changed),
        "regions": ranges,
    }


def protect_output(source, output):
    source, output = Path(source), prior.output_path(output)
    prior.protect_output(source, output)
    refuse_aliases(output, [
        ROOT / "build/homerunart32.nes",
        source.resolve().parent / "homerunart32.nes",
        source.resolve(),
    ], PROTECTED_SHA256)
    refuse_inside(output, ROOT / "build/vendor")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rom", type=Path, help="pinned homerunart32 input")
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--manifest", action="store_true", help="print exact byte manifest as JSON")
    args = ap.parse_args()
    try:
        args.out = prior.output_path(args.out)
        protect_output(args.rom, args.out)
        base = args.rom.read_bytes()
        rom = build_rom(base)
        write_atomic(args.out, rom)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    if args.manifest:
        print(json.dumps(diff_manifest(base, rom), indent=2))
    else:
        diff = sum(a != b for a, b in zip(base, rom))
        print(f"wrote {args.out}: {sha256(rom)} ({diff} bytes changed; NES 2.0 header)")


if __name__ == "__main__":
    main()
