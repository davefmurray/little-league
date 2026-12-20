> **Correction:** see `docs/datacrystal-rom-map.md` for the ROM-verified map.
> Team bases are uniformly `$8420 + $120 × team` (file `0x10430 + 0x120 × team`),
> as `tools/llbcs_map.py` `TEAM_BASES` lists; that map's Puerto Rico row
> miscomputed the base as `0x10F50`, and `0x10F70` is the uniform base. Team
> colours are **16 three-byte records** at `$FAC0` (cap and trim, jersey, hair),
> as llbcs.py had them; an earlier version of this note called them two 16-byte
> tables. In bank 4, `$975A–$9769` (file `0x1176A`) is the 16-byte team flag
> offset table indexing 10 unique 24-byte flag records at `$976A–$9859` (file
> `0x1177A`); lineups occupy `$96CA–$9759`.
>
> This page describes the original 16-team ROM. The 32-team Preview 8 layout
> (15 players for teams 0–15, 20 stored and 15 loaded for teams 16–31, ratings
> at bank 3 `$BC80`) is in [editor32.md](editor32.md).

# Roster and team data format

All tables are plain data in the PRG ROM. Bank 4 is switched in before the game
touches the roster, so these file offsets are stable for this revision.

| Table | CPU | Bank | File offset | Size |
|---|---|---|---|---|
| Team long names | `$9180` | 1 | `0x5190` | 16 × 16 |
| Short-name pointers (teams 0–7) | `$9280` | 1 | `0x5290` | 8 × 2 |
| Short-name pointers (teams 8–15) | `$9290` | 1 | `0x52A0` | 8 × 2 |
| Team ratings | `$B224` | 3 | `0xF234` | 16 × 4 |
| Player records | `$8420` | 4 | `0x10430` | 16 × 15 × 16 |
| Lineups | `$96CA` | 4 | `0x116DA` | 16 × 9 |
| Team flags (offset table) | `$975A` | 4 | `0x1176A` | 16 |
| Team flag records (10 unique) | `$976A` | 4 | `0x1177A` | 10 × 24 |
| Team colors (cap, jersey, hair) | `$FAC0` | 7 | `0x1FAD0` | 16 × 3 |

Team order everywhere: **JAPAN, ARIZONA, PENNSYLVANIA, CHINESE TAIPEI, KOREA,
NEW YORK, CALIFORNIA, TEXAS, HAWAII, SPAIN, PUERTORICO, MEXICO, CANADA, ITALY,
ILLINOIS, FLORIDA**.

## Team names

16 entries, 16 bytes each: 14 ASCII bytes, space padded, then `FF FF`.
Used on team select and the power-analysis screen. Max 14 characters.

```
$9180: 4A 41 50 41 4E 20 ... 20 FF FF   "JAPAN         "
$91A0: 50 45 4E 4E 53 59 4C 56 41 4E 49 41 20 20 FF FF   "PENNSYLVANIA  "
```

## Short names

Two 8-entry pointer tables (`$9280` for teams 0–7, `$9290` for 8–15). Each target
is `[attr byte][text][FF]`, space padded, e.g. `04 "JAPAN     " FF`. Used on the
scoreboard. A replacement must not exceed the stored width.

## Team ratings (POWER ANALYSIS)

16 teams × 4 bytes, values **1–4**, drawn as bars. Display order is
**BATTING, RUNNING, PITCHING, DEFENSE** (inferred from the comparison loop at
`$AFCC` and the label order at `$B1FD`).

```
JAPAN      [1,3,2,3]     NEW YORK   [3,4,4,4]
ITALY      [1,1,1,1]     MEXICO     [4,4,1,1]
```

## Player records

15 players per team, 16 bytes each. Team base = `$8420 + team * $120`;
player record = base + `slot * 16`.

| Offset | Field | Status |
|---|---|---|
| 0–5 | Name, ASCII, space padded, max 6 chars | **confirmed** (`$CB3B` copies 6 bytes to `$06B5`) |
| 6 | Player type: bit 7 = left-handed; low 2 bits = body (0 tall, 1 heavy, 2 short) | community-documented; values observed match |
| 7 | Always `FF` | constant |
| 8 | Unknown; copied to `$071A` | unknown, possibly CPU substitution logic |
| 9 | Batting / pitching ratings **or** hitting power | see below |
| 10 | Speed / secondary rating | see below |
| 11 | **SKILL** 0–4, displayed 1–5 | **confirmed** (`"12345555"` table at `$AEBE`, `SKILL` string at `$AE3C`) |
| 12 | Pitcher slot: `00` none, `08` P1, `10` P2, `18` P3 | **confirmed** |
| 13 | Always `00` | constant |
| 14 | `00`, `02`, `03`, `04`; only two players use 3/4 | effect unknown |
| 15 | Always `00` | constant |

### Byte 12 and the pitcher records

`$B0A2` computes `team_base + $100 + byte12 + 1` and reads the result. That is the
**stamina byte of the pitcher record** selected by byte 12:

| byte 12 | record | address from team base |
|---|---|---|
| `08` | pitcher 1 | `+$109` |
| `10` | pitcher 2 | `+$111` |
| `18` | pitcher 3 | `+$119` |

So byte 12 does not point at the 15 player records — it selects one of three
8-byte pitcher records stored in the 48-byte trailer after slot 14.

### The trailer (48 bytes at team base + `$F0`)

```
+$00  FF × 16                       reserved
+$10  00 × 8                        unused
+$18  pitcher 1, 8 bytes
+$20  pitcher 2, 8 bytes
+$28  pitcher 3, 8 bytes
```

Pitcher record layout (community-documented, values verified against the ROM):

| Byte | Meaning | Observed range |
|---|---|---|
| 1 | Arm: `00`/`01`/`02` right, `80`/`81`/`82` left; low bits normal/hard/sidearm | 6 values |
| 2 | Stamina | `$31`–`$FF` |
| 3 | Unknown | `$18`–`$FD` |
| 4 | Unknown | `$00`–`$0F` |
| 5 | Always `00` | — |
| 6 | Always `00` | — |
| 7 | Printed SKILL on the mound | 0–4 |
| 8 | `00` or `02` | 2 values |

Pennsylvania is a data quirk: it has four players flagged as pitchers, two of
them with `18`, so the fourth shares pitcher 3's record.

### Bytes 9 and 10: the open question

Two readings are in circulation and they disagree:

- **Community (TecmoBowl thread, 2017):** byte 9 is hitting power (`00`–`DF`),
  byte 10 is baserunning speed (`00`–`FF`), both as whole bytes.
- **Code:** the card loader at `$ADDE` splits byte 9 into nibbles into `$0531` /
  `$0532` and `$0516` / `$0517`. `$0516` indexes the hit-range table at `$AA2D`
  (`$AA0D`), and `$0517` is used in the pitch-accuracy path (`$EF97`, `$F166`).
  Byte 10's low nibble is copied to `$0689` (`$AD8C`) and bits 6–7 feed a bar
  graphic (`$AD7F`).

The most consistent reading is that byte 9 packs **two 4-bit ratings**
(batting high nibble, pitching low nibble) and that byte-level edits in the
community made both move at once. This editor exposes them separately as
BATTING and PITCHING. Byte 10's low nibble is exposed as SPEED; the high nibble
is preserved but unmapped.

### Skill and stats at a glance

- SKILL is the only rating printed on the player card (1–5).
- Team ratings are a separate 1–4 table, not an average of player records.
- There is no stat tracking in-game (no averages, home runs, ERA).

## Lineups

16 teams × 9 bytes at `$96CA`. Each byte packs **roster player number in the high
nibble (0–15)** and **fielding position in the low nibble (1–9)**:

```
JAPAN  08 16 29 31 42 57 65 73 84
       players 0..8, positions 8,6,9,1,2,7,5,3,4
```

The record index is the batting row. Stock starting player numbers happen
to match those rows; substitutions can change them. The live RAM copy is
nine interleaved rows for two sides at `$06E2` through `$06F3`.

Positions use scorekeeping numbering: 1 pitcher, 2 catcher, 3 first, 4 second,
5 third, 6 shortstop, 7 left, 8 center, 9 right.

## Team flags

16 bytes at `$975A–$9769` (bank 4, file `0x1176A`), one byte offset per team,
indexing 10 unique 24-byte flag records (12 `(tile, attr)` pairs each, using
CHR bank `$1B`) at `$976A–$9859` (file `0x1177A`). `$48` is the byte offset of
the USA flag record shared by all seven US teams; the draw routine (`$CB63`)
loads `LDY $975A,X` and reads `$976A,Y`.

```
00 48 48 18 30 48 48 48 48 d8 78 90 a8 c0 48 48
```

## Team colors

Sixteen records of 3 bytes at `$FAC0` (fixed bank 7, file `0x1FAD0`-`0x1FAFF`),
one per team in team order. The palette routine at `$C6FE` leaves a pointer to
`$FAC0 + 3 × team` in `$04/$05`. Each byte is an NES color code, `$00`-`$3F`.

| Byte | Roster Lab label | What it paints |
|---|---|---|
| 0 | Cap & trim | cap, helmet, socks and belt trim |
| 1 | Jersey | the jersey |
| 2 | Hair | the batter's hair while this team bats, and hair in ending scenes; while this team bats, the other team's pitcher shows a little of it too |

```
$FAC0: 05 20 0F  26 20 38  02 22 38  1B 2B 0F  12 20 0F  15 11 38  11 15 38  00 10 38
$FAD8: 14 12 0F  15 15 0F  15 25 0F  05 26 0F  18 28 38  11 31 0F  09 27 38  0A 2B 38
```

These are the game's presets, not claims about national colors. The two
playing teams sit at `$04EF` (side 0) and `$04F0` (side 1). `$04ED` is the
batting side and `$04EE` the fielding side; the game swaps them each
half-inning. Eight live calls read the records, stage the colors in the RAM
palette buffer at `$0195`, and ask the NMI upload at `$CE5E` to copy it to PPU
`$3F00-$3F1F`:

| Call | Team | Byte 0 | Byte 1 | Byte 2 |
|---|---|---|---|---|
| Pre-game card, bank 1 `$AF16` / `$AF24` | side 0 / side 1 | `$3F01` / `$3F02` | `$3F05` / `$3F09` | unused |
| Ending stage 0, bank 5 `$AD6B` | side 0 | unused | `$3F07` | `$3F0B` |
| Ending stage 1, bank 5 `$AD8A` | side 1 | unused | `$3F0B` | `$3F0F` |
| Ending stage 2, bank 5 `$ADA2` | side 0 | unused | `$3F02` and `$3F06` | `$3F0E` |
| Ending stage 3, bank 5 `$ADBD` | side 0 | `$3F13` | `$3F12` | unused |
| Field setup, fixed `$D06D` | batting side | `$3F13` | `$3F12` | `$3F1B` |
| Field setup, fixed `$D084` | fielding side | `$3F17` | `$3F16` | unused |

The fielding team's byte 2 is unused on the field. Menus, the team picker,
bracket, scoreboard, Power Analysis and HOME RUN art use their own palettes.
The palette-set loader `$C1A4` can also address these bytes with set ids
`$2E-$30` and `$94-$96`, but no caller passes those ids.

`tools/roster.py` reads and writes the records as each team's
`"uniform": {"cap": n, "jersey": n, "hair": n}`. Older versions exported a
two-color `"colors"` object from a two-table reading of the same bytes, so
team 0's `secondary` was really team 5's jersey. `apply` ignores such an
object while it still matches the ROM and refuses edited values.

Preview 8 keeps the same 16 records, and its routine reads team `t & 15`, so
teams 17-32 wear the colors of teams 1-16. Roster Lab can give each team its
own record; see [the editor contract](editor32.md#team-colors).

## Editing constraints

- 16 teams fixed; the pointer tables have no spare entries.
- 15 usable player slots. Slot 15 is `FF`; the rest of the trailer is pitcher
  data.
- Names: 6 chars player, 14 chars team, stored width for scoreboard names.
- Uppercase ASCII is safe; lowercase glyphs may not exist in the font.
- Three pitcher records per team; byte 12 on a player decides which one they use.

## Tooling

```sh
python3 tools/roster.py show ROM
python3 tools/roster.py extract ROM -o data/roster.json
python3 tools/roster.py apply ROM data/roster.json -o build/hack.nes
python3 tools/roster.py patch ROM --team 2 --slot 14 --name DAVE --skill 5 -o build/demo.nes
```

The extract → apply round trip is byte-identical on the unmodified ROM.

## Known gaps

1. Bytes 8, 13, 15 and the high nibble of 10 are unmapped.
2. The exact gameplay meaning of byte 9's nibbles vs. the community's whole-byte
   reading is unresolved without controlled emulator tests.
3. Pitcher record bytes 3 and 4 are unknown; byte 2 is stamina but the formula
   is not linear.
4. Team colours need palette-level verification.
