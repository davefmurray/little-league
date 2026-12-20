# Hardware validation checklist

The hack is emulator-verified only so far. This is the exact bench checklist
for a flash cart or MMC1 donor.

## Cartridge requirements

- MMC1 (mapper 1), **16 PRG banks = 256 KiB**, **16 CHR banks = 128 KiB**,
  **8 KiB volatile PRG-RAM**.
- NES 2.0 header from `build/hardware32.nes`
  (`4e45531a101010080000070000000000`): mapper 1, 16 x 16 KiB PRG, 16 x 8 KiB
  CHR, **horizontal** mirroring (`flags6=0x10`; MMC1 controls mirroring at
  runtime), 8 KiB volatile PRG-RAM (`flags7=0x08`, `flags10=0x07`), no battery
  (the header is the source of truth; check it with `tools/rominfo.py` or
  `tools/check_build.py build/hardware32.nes`).
- Battery only if you want in-cart saves; the soft save/password path does
  not require it.

## Bench checklist

1. Cold power-on/title; verify MMC1 PRG-RAM init, title artwork, attract mode,
   and menu music.
2. Team selector grid (all 32 teams, including 16-31 `AUS`..`CZE`); verify
   flags, full names, regions, and menu music.
3. Enter the bracket; verify all 32 codes, `R32/R16/QF/SF`, `ROUND 1`,
   cursor, and the `WIN` row.
4. Play match 0 (low teams) to the box score; verify the score, winner slot,
   and the next bracket.
5. Play a team 16/17 (high-team) match through the order screen, field
   gameplay, and box score; verify names, uniforms, pitchers, and bracket
   advancement on real hardware (emulator-verified; see
   `docs/32-team-status.md`).
6. Password screen: verify both v1 and `draw32` v2 random-draw passwords
   display cleanly and round-trip across rounds.
7. Reset/power-cycle; verify cold-boot recovery and password restore.
8. NTSC and PAL (if available); record any timing/audio differences.

## Record

Keep a table: cart/PCB, mapper, PRG/CHR, region, firmware, result, and
screenshot/photo. Do not report "works" without the specific test number.

Status: **not run** in this environment.
