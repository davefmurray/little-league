# TODO — STEP 2 (archived / superseded)

> **Archived / Superseded:** This checklist predates `gameplay32` through
> `hardware32`. See [docs/32-team-status.md](docs/32-team-status.md),
> [docs/HANDOFF.md](docs/HANDOFF.md), [docs/backlog.json](docs/backlog.json),
> and [docs/hardware-sound.md](docs/hardware-sound.md) for current state.
>
> Resolution of the items below:
> - Items 1–2: The 32-byte `$06E2` group-table premise was incorrect and
>   retracted (`docs/gameplay32.md`); the stock 18-byte lineup is preserved and
>   LIST OF TEAMS displays all 32 teams from the heap.
> - Items 3–5, 8, 10–11: Completed across `gameplay32`–`hardware32`, Roster
>   Lab, `tools/verify.sh`, and GitHub Actions CI.
> - Item 7: Battery-backed SRAM is intentionally **not** declared in the ROM
>   header (8 KiB volatile PRG-RAM); v1/v2 passwords are the supported
>   persistence path.
> - Items 6 & 9: Physical hardware, independent emulator (Mesen2/FCEUX), and
>   audio validation remain open as `hardware-audio` in `docs/backlog.json`.

---

## Original Step 2 list (historical)

## P0 — gameplay completion

1. `$06E2` group/team mapping (pitch item 10): make the field team index
   map to the right group/team slot; the pair4 `$B2=09 -> $BC=9 ->
   $06E2[9]=0x43 -> team 4` mismatch.
2. `$071A` 32-byte flags + `$06E2` 32-byte groups (list item 4): full
   32-team scan, names, no JAPAN fallback.
3. Bank5 32-team password decode/encode (item 7): 16-char `$06B5` ->
   `$074D` -> `seed_order`/`advance` -> `$7700`/`$7720`; encode back.

## P1 — field / match

4. High-team field/match: the launch bridge/`$FF60` pair + the 32-team
   bracket in the main build.
5. 26-match soak: field/pitch for all rounds; the match-8 stall.
6. Audio regression: title/menu/field SFX vs stock.
7. SRAM battery save/CONTINUE after power cycle.

## P2 — polish / release

8. 2-player field.
9. Hardware run: Mesen2/FCEUX/EverDrive/real NES checklist.
10. Docs/assets: screenshots, README, manifest.
11. Regression/CI: check_build + 6-match soak + bracket/roster tests.
