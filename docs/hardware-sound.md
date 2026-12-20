# Hardware & Sound Execution

Operational notes for running and validating the 32-team ROM on real
hardware, in emulators, and for the audio path.

## Cartridge / mapper

- Mapper: **MMC1** (mapper 1).
- Header: **NES 2.0** (`4e45531a101010080000070000000000`) on `build/hardware32.nes`:
  - PRG: 16 x 16 KiB banks (256 KiB image), fixed bank 15 at `$C000`.
  - CHR: 16 x 8 KiB banks (128 KiB).
  - Mirroring: horizontal declared in header (`flags6=0x10`); MMC1 controls
    mirroring at runtime.
  - PRG-RAM: **8 KiB volatile PRG-RAM** (`flags7=0x08`, `flags10=0x07`),
    **battery not declared** in either the original or release header. Cart RAM
    is used during play; power-cycle persistence is not promised (passwords are
    the supported persistence path).
- Current release candidate binary (pinned in `docs/build-manifest.json`):
  - File: `build/hardware32.nes` (393,232 bytes)
  - SHA-256: `4288cc1cf9d1cb8f93237ace98ff3d333a40ab8faa10725d9c01f8413677b9a6`
  - CRC32: `da79ba92`
  - Verify with `python3 tools/check_build.py build/hardware32.nes` (the manifest
    also pins `build/homerunart32.nes` and the `build/direct31.nes` regression
    baseline).

Relevant bank ownership in the current source pipeline:

| Bank | Use |
| --- | --- |
| 0, 1, 3, 5 | Live gameplay/menu code and repaired batting-bias copies |
| 1 | Stock password entry, name tables, CONTINUE helper |
| 4 | Gameplay, stock rosters, lineup loader, rating bonuses and scoreboard art |
| 5 | Series setup, stock password encoder and CPU pitching |
| 7 | Stale copy of the old fixed bank; not the live bracket |
| 8 | Stored 20-player roster blocks |
| 9 | Unused (100% `$FF`, 16,384 empty bytes) |
| 10 | Shared 8x4 team selector (Championship, Exhibition, Power Analysis) |
| 11 | 32-team bracket, random-draw shuffle, restore and list view |
| 12 | 22-symbol v1 password codec and `draw32` v2 random-draw passwords (`$8200-$8286`) |
| 13 | Ballpark mode menu (`$9000-$9FFF`) and Power Analysis art (`$A000-$A4FF`, `$BD20-$BD2F`) |
| 15 | Fixed dispatch, NMI, MMC1 reset/PRG-RAM init (`$FD00`/`$FF56`), NMI-guarded selector bridge (`$FF20`), cache adapter, bank-switch stubs, and reserved `$F379-$F3FF` independent team colors space |

## Emulator execution (romdev)

- Server: `npm_config_cache="$PWD/.npm-cache" npx -y romdevtools` on
  `127.0.0.1:7331`; client `tools/romdev.py`; session `llbcs`.
- Deterministic frame stepping; `frame {op:'screenshot', path:...}` for
  evidence; memory reads via `system_ram`/`nes_cart_ram`.
- Harness: `tools/soak_bracket.py` supports stock navigation, `--team`
  selection and `--bracket-state` resume. Final checks use 31 matches,
  live-score mapping and the stock game-over flag.
- Core: `fceumm`.

## Hardware test matrix

- [ ] Mesen2 (studio-owned fresh boot; no CONTINUE, END path)
- [ ] FCEUX (deterministic replay)
- [ ] EverDrive / N8 (real cartridge timing, SRAM save)
- [ ] Original NES / AVS (2-player controllers, 60 Hz)
- [ ] Power cycle + SRAM persistence (CONTINUE)

## Sound

- APU only (2 pulse, triangle, noise, DMC); no expansion audio.
- Music/SFX driven by the stock engine; the 32-team data does not add
  new tracks.
- Validation: title music, menu SFX, field ambience, hit/pitch SFX,
  bracket advance.
- Capture: emulator audio recording; compare against the stock ROM at
  the same scene.

## Input

- Player 1: D-pad, A (confirm/pitch), B (cancel/END), START.
- The bracket/order/list reads `$95`/`$C7` edge state; the title/team
  select uses the same.
- 2-player: the stock field supports it; verify P2 pad mapping.

## Current validation limits

The old 32-byte `$06E2` model was incorrect. The live lineup remains
18 bytes; extending it overwrote line scores. Gameplay, ownership and
password evidence now live in `docs/gameplay32.md`, `docs/control32.md`
and `docs/password32.md`.

FCEUmm execution through romdev is not an independent FCEUX application
run, a Mesen2 run, or a hardware test. Emulator savestates used by the
resume probes are not proof of battery-backed SRAM after a power cycle.
The portable, tested resume path is password entry. Real-hardware password
and audio acceptance remain open. Any flash-cart RAM persistence is an
additional platform capability, not a feature declared by this ROM header.

## Release checklist

- [x] Baseline `check_build` against `docs/build-manifest.json`
- [x] Stock six-match regression and completed-game 31-match speed gates
- [x] Controller selection and ownership for all 32 teams
- [x] Password keyboard restore across all round boundaries
- [x] Display-name correction on high-team game screens
- [x] Bound flag/uniform tables and correct matchup round labels
- [ ] Independent emulator applications and real hardware matrix above
- [ ] Password round-trip on hardware
- [ ] Audio regression against stock
- [ ] Confirm power-cycle behavior; use passwords for supported persistence
