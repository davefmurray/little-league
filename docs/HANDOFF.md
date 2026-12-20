# Current 32-team handoff

Start with [32-team-status.md](32-team-status.md),
[backlog.json](backlog.json) and [TODO-NEXT.md](../TODO-NEXT.md).
The old launch investigation is preserved in git history.

The accepted release candidate is `build/hardware32.nes`, SHA-256
`4288cc1cf9d1cb8f93237ace98ff3d333a40ab8faa10725d9c01f8413677b9a6` (CRC32
`da79ba92`, NES 2.0 header `4e45531a101010080000070000000000`), built on top of
pinned Preview 8 `build/homerunart32.nes`
(`a66add03e811bbeb127a7867d82c512984d251693b116c9bd2ffbd65a4c2993b`).
The entire pipeline is reproducible from scratch from the original US ROM via
`tools/build_32team_full.py --from-usa` (which reconstructs
`build/direct20-names.nes` using `tools/build_direct14.py` and the early-stage
builders) and `tools/fetch_pxl.py` (which enforces Node `>= 22.18.0` and pins
`build/vendor/claude-pxl`).

## Continue work

The software backlog is complete. `python3 tools/backlog.py pick` reports
no ready tasks. The final front-end stages are documented in
[draw32.md](draw32.md), [pick32.md](pick32.md), [title32.md](title32.md)
[modeart32.md](modeart32.md), [scoreart32.md](scoreart32.md) and
[stockart32.md](stockart32.md), [analysisart32.md](analysisart32.md) and
[homerunart32.md](homerunart32.md),
with source, CPU, controller and
stock-six/full-31 gate evidence. Root owns romdev sessions; any future
parallel workers must use isolated CPU tests.

Physical hardware/audio validation remains blocked on an external setup.
Do not mark that task complete from emulator or savestate evidence.

## Accepted behavior and evidence

Names, all 32 human selections, completed-game bracket advancement,
password restore, LIST and CONTINUE have committed builders and tests.
See the linked status document for each stage and its limitations.
The final HOME RUN ROM passes stock-six/random-full-31 SPEED gates. Control32 also
passes a full controller-only WATCH tournament. SPEED writes CPU control
flags on field entry; it does not prove human gameplay.

Team-name CPU probes use ending entries `$AC85` and `$ACCD`. Their old
one-byte-early entries executed PPU mirror space; the harness now rejects
execution below PRG ROM. Controller probes must follow team identity
through stock home/away swaps, rather than assume the human is side 0.

## Invariants

- **Hardware32 (`tools/build_hardware32.py`)**:
  - Preserve the NES 2.0 header `4e45531a101010080000070000000000` (mapper 1,
    16 PRG / 16 CHR, horizontal mirroring `flags6=0x10`, NES 2.0 `flags7=0x08`,
    8 KiB volatile PRG-RAM `flags10=0x07`, no battery) so strict emulators and
    flash carts do not misclassify 256K/128K MMC1 as SLROM without PRG-RAM.
  - Fixed bank 15 `$FD00` (`JMP $FF56`) and `$FF56-$FF7F`: initialize MMC1 CHR0
    (`$C11C` with `A=0`) and PRG bank 0 / PRG-RAM enable (`$C14E` with `A=0`,
    bit 4 clear) *before* copying `$FD40-$FD7F` to `$7F00-$7F3F` at Reset, and
    clear cold-boot 32-team control bytes (`$07EF`, `$07F0`, `$07FC`) and
    `$2001`.
  - Fixed bank 15 `$FF20-$FF55`: set `$2C = 1` and `$2D = 1` *before*
    `STA $2000` and the 5-write MMC1 `$E000` switch to bank 10 (`JSR $C14E`),
    eliminating the NMI-vs-MMC1 shift-register race. Keep dead stub bytes at
    fixed bank 15 `$FF80-$FF8F` (`$FF`) and bank 5 `$98BC-$98BE` (`NOP`) clean.
- **Fixed Bank 15 `$F379-$F3FF` reservation (Roster Lab independent team colors)**:
  - Reserve Fixed Bank 15 `$F379-$F3FF` (file `0x3F389-0x3F40F`) exclusively
    for Roster Lab's independent team colors upgrade: `$F380-$F3DF` (file
    `0x3F390-0x3F3EF`, 32 × 3 bytes) is the independent colors table, and
    `$F379-$F37F` / `$F3E0-$F3FF` are pinned `$FF` padding (nearest simulation
    readers end at `$F378`). Future ROM build stages must not allocate or write
    any byte in `$F379-$F3FF`, and must keep `$C6FE-$C712` and `$FFF4-$FFF5`
    compatible with `web/rom.js` (see [editor32.md](editor32.md#team-colors)).
- Random draw state is `$7760/$7761`; only new-series commit and valid
  password restore write it. Seed zero means legacy v1 order. Freeze the
  production v2 wire layout and shuffle together; unreleased experimental
  layouts are incompatible. Ordinary title return preserves the series;
  RESET ends it. There is no second suspended-series snapshot.
- The shared picker uses controller 2 for the second 2P choice, including B.
  Exhibition must enter through `$FC00` with `$04E2=0`.
- Scoreboard art owns CHR `$05` and bank 4 `$B800-$BCFF` as detailed
  in scoreart32.md. Preserve runtime glyph IDs, moved row tables, both
  vblank waits and the measured 41,436-cycle draw interval.
- Original-character art replaces only six data regions already owned by
  modeart32 and scoreart32. Keep source masks, source pins and glyph/palette
  guards. Stock-derived images are generated under build/; commit references
  and digest expectations.
- Power Analysis adds CHR `$06` tiles `$BA-$FF`, bank-3 hooks/pad and
  bank-13 `$A000-$A4FF` plus `$BD20-$BD2F`. Preserve mode tiles `$00-$B9`,
  stock CHR `$18`, sprite-0 timing and the original ratings table. See analysisart32.md.
- HOME RUN art owns CHR `$04/$15`, map `$24`, palette record `$0E` and 115
  unshared metatile ids in set `$15`. Keep the 105 VICTORY/split-screen ids
  intact. Pair and batter must be identical in both frames. Changing the input
  pin requires a new shared-reader audit; the static scans are not complete.
- Title art owns CHR `$17`; selector/bracket art owns CHR `$19`.
  Ballpark mode art owns CHR `$06` and bank 13 `$9000-$9FFF`. Its matching
  bank-switch pads at `$9432` in banks 1 and 13 must remain identical.
  Keep earlier stage pins. Generated PNGs must be preflighted against ROM,
  source, data and explicit output paths before any installation.

- `$06E2-$06F3` is the stock 18-byte lineup, nine rows per side. Each byte
  packs player number and field position. `$06F4` onward holds scores.
- Do not restore any pair-chain patch or the abandoned 32-byte initializer.
  Bank 7 is a stale copy and is not the live fixed bank.
- Bracket seeding happens once per series. `$07C3` is cleared by stock
  match initialization; redraws must retain the heap at `$7700`.
- CPU ownership uses `$074B/$074C/$07F1/$07F2`, set bit means CPU.
  The 32-team mode requires `$07ED != 0` and `$07EF == $32`.
- Preserve the input and output hashes of accepted stages. New repair
  stages build on the final candidate and guard every claimed ROM region.
- Use `tools/build_32team_full.py` and `tools/verify.sh --with-soak` for
  integrated validation. Read each stage document before claiming space.

Known separate limitations include omitted high-team gameplay flags,
stock-preset high-team uniforms, placeholder selector flags, no
eliminated-team marks in the bracket grid, rejection of old passwords,
and no physical hardware/audio validation.
