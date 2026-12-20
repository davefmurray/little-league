# ROM distribution policy

The original game's ROM is **not** in this repository.
`build/` is gitignored, including `build/direct31.nes`, `build/homerunart32.nes`,
`build/hardware32.nes`, and every intermediate artifact.

## Policy

- **Do not commit or bake a ROM into the repository or the Docker image.**
- **Distribute BPS patches, not full ROMs.** For v1.0 and future releases,
  publish a verified Beat Patch System (`.bps`) patch plus `SHA256SUMS.txt` on
  GitHub Releases, generated from the original US ROM (`Little League Baseball -
  Championship Series (USA).nes`, SHA-256
  `58e038f10748b5531779a0b1fab07d1f5e3b8d7b0ca8b5f2a05cee42dfb8481e`, CRC32
  `e82f44cf`) via `tools/make_bps.py`:

  ```sh
  python3 tools/make_bps.py create \
    "Little League Baseball - Championship Series (USA).nes" \
    build/hardware32.nes -o build/little-league-32-team.bps
  python3 tools/make_bps.py verify \
    "Little League Baseball - Championship Series (USA).nes" \
    build/little-league-32-team.bps build/hardware32.nes
  ```

- **Why BPS instead of IPS:** Expanding PRG from 8 to 16 banks inserts 128 KiB
  before CHR, relocating PRG bank 7 to bank 15 and shifting all 16 CHR banks by
  `+0x20000`. IPS has no `SourceCopy` instruction (so it would embed ~126 KiB
  of verbatim unchanged original CHR/PRG bytes) and performs no CRC32 check.
  BPS encodes relocated unchanged blocks with `SourceCopy` and verifies source,
  target, and patch CRC32 checksums before writing a patched ROM.
- Historical `32-team-preview-N` pre-releases remain noted until retired as part
  of the v1.0 launch transition; do not publish full `.nes` binaries through any
  new release or channel.
- The hosted editor never serves, proxies or stores a ROM. A user supplies their
  own ROM in the browser; it stays local and is not uploaded. The server's
  `/rom` route is for loopback development only and is disabled when hosted.
- CI artifacts must not include the ROM; the tests use synthetic fixtures or
  a locally supplied base.
- Documentation may show screenshots and checksums, not the ROM bytes.
- The editor bundles credited game screenshots and one decoded batter picture
  for its uniform preview. These display assets contain no executable code,
  ROM image or CHR-bank dump. Their sources and rebuild command are recorded
  in [roster-8bitcn.md](roster-8bitcn.md).
