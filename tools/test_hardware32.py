#!/usr/bin/env python3
"""Tests for build_hardware32.py: NES 2.0 header, MMC1 PRG-RAM init, and $FF20 NMI guard.

    .venv/bin/python -B tools/test_hardware32.py
    .venv/bin/python -B tools/test_hardware32.py build/homerunart32.nes --candidate build/hardware32.nes

Without ROMs (as in CI), runs unit tests on the header constants, assembled
code sizes, and guard definitions, then prints SKIPPED for the CPU/ROM checks.
With ROMs, uses a strict MMC1 bus model where RAM/WRAM power on with garbage,
MMC1 $E000 bit 4 starts at 1 (PRG-RAM disabled, writes ignored, reads open-bus),
and NMI is injected at every instruction boundary inside $FF20.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

from py65.devices.mpu6502 import MPU

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import build_hardware32 as hw  # noqa: E402
from build_bank11 import assemble  # noqa: E402
from build_draw32 import locate, sha256  # noqa: E402

SENT = 0x0200
RESET_VEC = 0xCBD5
NMI_VEC = 0xCD85
HEADER_SIZE = 16
BANK_SIZE = 0x4000


class StrictMMC1Bus:
    """Strict 6502 + MMC1 bus with power-on WRAM disabled ($E000 bit 4 = 1)."""

    def __init__(self, rom, bank=0, ram_fill=0xA5, wram_fill=0x5A, prg_ram_disabled=True):
        self.rom = rom
        self.bank = bank
        self.mem = bytearray(0x10000)
        # Power-on garbage in internal RAM and WRAM
        for a in range(0x0000, 0x0800):
            self.mem[a] = (ram_fill ^ (a * 37)) & 0xFF
        for a in range(0x6000, 0x8000):
            self.mem[a] = (wram_fill ^ (a * 53)) & 0xFF
        self.mem[0xC000:0x10000] = rom[locate(15, 0xC000):locate(15, 0xC000) + BANK_SIZE]
        self._load_bank(bank)

        self.shift = 0
        self.count = 0
        self.ctrl = 0x0C
        self.chr0 = 0x10  # arbitrary power-on non-zero
        self.chr1 = 0x10
        self.prg_reg = 0x10 if prg_ram_disabled else 0x00  # bit 4 = PRG-RAM disable
        self.prg_ram_writes = []
        self.ignored_wram_writes = []
        self.mmc1_events = []
        self.ppu_writes = []
        self.cf74_bank_switches = []
        self.in_cf74 = False
        self.last_pc = None
        self.last_cycle = -10
        self.cpu = None
        self.ppu_status_reads = 0

    def _load_bank(self, bank):
        bank &= 0x0F
        self.bank = bank
        o = HEADER_SIZE + bank * BANK_SIZE
        self.mem[0x8000:0xC000] = self.rom[o:o + BANK_SIZE]

    @property
    def wram_enabled(self):
        return (self.prg_reg & 0x10) == 0

    def __getitem__(self, addr):
        if addr == 0x2002:
            # Alternate VBlank set so wait-vblank loops exit quickly
            self.ppu_status_reads += 1
            return 0x80 if (self.ppu_status_reads & 1) else 0x00
        if 0x6000 <= addr < 0x8000 and not self.wram_enabled:
            return (addr >> 8) & 0xFF  # open bus
        return self.mem[addr]

    def __setitem__(self, addr, val):
        val &= 0xFF
        if addr >= 0x8000:
            # Emulate MMC1 reset bit
            if val & 0x80:
                self.shift = 0
                self.count = 0
                self.ctrl |= 0x0C
                self.mmc1_events.append(("reset", addr, val))
                return
            self.shift |= (val & 1) << self.count
            self.count += 1
            if self.count == 5:
                reg = self.shift & 0x1F
                if addr < 0xA000:
                    self.ctrl = reg
                    self.mmc1_events.append(("ctrl", reg))
                elif addr < 0xC000:
                    self.chr0 = reg
                    self.mmc1_events.append(("chr0", reg))
                elif addr < 0xE000:
                    self.chr1 = reg
                    self.mmc1_events.append(("chr1", reg))
                else:
                    self.prg_reg = reg
                    self._load_bank(reg & 0x0F)
                    self.mmc1_events.append(("prg", reg))
                    if self.in_cf74:
                        self.cf74_bank_switches.append(reg & 0x0F)
                self.shift = 0
                self.count = 0
            return
        if 0x6000 <= addr < 0x8000:
            if not self.wram_enabled:
                self.ignored_wram_writes.append((addr, val))
                return
            self.prg_ram_writes.append((addr, val))
        if addr in (0x2000, 0x2001):
            self.ppu_writes.append((addr, val))
        self.mem[addr] = val


def test_unit():
    # Header math: NES 2.0, Mapper 1, 16x16K PRG, 16x8K CHR, horiz, battery=0, 8 KiB volatile PRG-RAM
    hdr = hw.NES2_HEADER
    assert hdr[:4] == b"NES\x1a"
    assert hdr[4] == 16 and hdr[5] == 16
    assert hdr[6] == 0x10  # mapper 1 low nibble, horizontal, no battery/trainer
    assert (hdr[7] & 0x0C) == 0x08  # NES 2.0
    assert (hdr[7] & 0xF0) == 0x00  # mapper 1 high nibble
    assert hdr[10] == 0x07  # 64 << 7 = 8192 bytes volatile PRG-RAM, 0 non-volatile
    assert (64 << (hdr[10] & 0x0F)) == 8192
    assert ((hdr[10] >> 4) & 0x0F) == 0

    fd00, _ = assemble(("JMP $FF56",), 0xFD00)
    ff20, _ = assemble(hw.BRIDGE_ASM, 0xFF20)
    ff56, _ = assemble(hw.RESET_INIT_ASM, 0xFF56)
    assert len(fd00) == 3 and len(fd00) <= 0x20
    assert len(ff20) == 40 and len(ff20) <= 0x36, len(ff20)
    assert len(ff56) == 38 and len(ff56) <= 0x2A, len(ff56)
    assert len(hw.owned_offsets()) == 16 + 32 + 54 + 42 + 16 + 3

    # Physical bank 15 must map cleanly into $8000-$BFFF via StrictMMC1Bus.
    dummy_rom = bytearray(HEADER_SIZE + 16 * BANK_SIZE)
    bank15_off = HEADER_SIZE + 15 * BANK_SIZE
    dummy_rom[bank15_off:bank15_off + 2] = b"\xDE\xAD"
    bus = StrictMMC1Bus(bytes(dummy_rom), bank=0, ram_fill=0, wram_fill=0, prg_ram_disabled=False)
    for bit in range(5):
        bus[0xE000] = (0x0F >> bit) & 1
    assert bus.bank == 15, bus.bank
    assert bytes(bus.mem[0x8000:0x8002]) == b"\xDE\xAD"
    print("unit: NES 2.0 header, assembled stubs, and MMC1 bank 15 mapping OK")


def run_reset(rom, stop_pc, ram_fill, wram_fill):
    bus = StrictMMC1Bus(rom, bank=0, ram_fill=ram_fill, wram_fill=wram_fill, prg_ram_disabled=True)
    cpu = MPU(memory=bus)
    bus.cpu = cpu
    cpu.pc = RESET_VEC
    for _ in range(200_000):
        if cpu.pc == stop_pc:
            return bus, cpu
        cpu.step()
    raise AssertionError(f"reset did not reach ${stop_pc:04X} (stuck at ${cpu.pc:04X})")


def test_reset_init(base, cand):
    expected_ptrs = bytes(cand[locate(15, 0xFD40):locate(15, 0xFD80)])

    # Negative control: homerunart32.nes writes $7F00-$7F3F while PRG-RAM is still disabled.
    bus_bad, _ = run_reset(base, 0xCBEB, ram_fill=0xFF, wram_fill=0x32)
    assert len(bus_bad.ignored_wram_writes) == 64, len(bus_bad.ignored_wram_writes)
    assert not bus_bad.prg_ram_writes
    assert bytes(bus_bad.mem[0x7F00:0x7F40]) != expected_ptrs

    # Positive proof across multiple cold-boot garbage patterns (including 0xFF, 0x32, 0xA5).
    for ram_fill, wram_fill in ((0xFF, 0xFF), (0x32, 0x32), (0xA5, 0x5A), (0x00, 0xCC)):
        bus, _ = run_reset(cand, 0xCBEB, ram_fill=ram_fill, wram_fill=wram_fill)
        assert not bus.ignored_wram_writes, f"WRAM write ignored before enable: {bus.ignored_wram_writes[:4]}"
        assert bus.chr0 == 0x00, f"CHR0={bus.chr0:#x}"
        assert bus.prg_reg == 0x00 and bus.wram_enabled, f"prg_reg={bus.prg_reg:#x}"
        assert bus.mmc1_events[0] == ("reset", 0x9FFF, 0xFF)
        assert ("chr0", 0x00) in bus.mmc1_events
        assert ("prg", 0x00) in bus.mmc1_events
        assert bytes(bus.mem[0x7F00:0x7F40]) == expected_ptrs
        assert bus.mem[0x07EF] == 0x00 and bus.mem[0x07F0] == 0x00 and bus.mem[0x07FC] == 0x00
        assert bus.mem[0x2001] == 0x00

        # Continue through stock $CD20 RAM clear to $CBFF (NMI enable).
        bus2, _ = run_reset(cand, 0xCBFF, ram_fill=ram_fill, wram_fill=wram_fill)
        assert not bus2.ignored_wram_writes
        assert bytes(bus2.mem[0x7F00:0x7F40]) == expected_ptrs
        assert bus2.mem[0x07EF] == 0x00 and bus2.mem[0x07F0] == 0x00 and bus2.mem[0x07FC] == 0x00
        assert bus2.mem[0x07ED] == 0x00 and bus2.mem[0x04E2] == 0x00
        assert bus2.mem[0x2001] == 0x00
    print("reset: negative control reproduced; hardware32 enables MMC1 PRG-RAM before $7F00 writes across 4 cold-boot patterns")


def step_bridge_with_nmi(rom, start_bank, inject_after_steps):
    """Run Bank 15 $FF20..$8000, injecting NMI ($CD85) at a chosen instruction index."""
    bus = StrictMMC1Bus(rom, bank=start_bank, ram_fill=0x00, wram_fill=0x00, prg_ram_disabled=False)
    cpu = MPU(memory=bus)
    bus.cpu = cpu
    # Minimal valid state before calling $FF20 from bank 5 or bank 2
    bus.mem[0x20] = 0x90
    bus.mem[0x27] = start_bank
    bus.mem[0x2C] = 0x00
    bus.mem[0x2D] = 0x00
    bus.mem[0x0401] = 0xFF
    bus.mem[0x0478] = 0x00
    bus.mem[0x0479] = 0x00
    bus.mem[0x0470:0x0478] = b"\xff" * 8
    bus.mem[0x01B5] = 0x00
    bus.mem[0x0190] = 0x00
    bus.mem[0x047A] = 0x00
    cpu.sp = 0xFD
    # Push fake caller return address $98BB (as if JSR $FF20 from $98B9)
    bus.mem[0x01FE] = 0xBB
    bus.mem[0x01FF] = 0x98
    saved_sp = cpu.sp
    saved_ret = (bus.mem[0x01FE], bus.mem[0x01FF])

    cpu.pc = 0xFF20
    nmi_injected = False
    nmi_depth = 0
    steps = 0
    while steps < 5000:
        if nmi_depth == 0 and cpu.pc == 0x8000:
            break
        if nmi_depth == 0 and not nmi_injected and steps == inject_after_steps:
            nmi_injected = True
            nmi_depth = 1
            cpu.stPushWord(cpu.pc)
            cpu.stPush(cpu.p & ~0x10)
            cpu.p |= 0x04
            cpu.pc = NMI_VEC
        # Track entry/exit of $CF74 (sound tick bank switcher)
        if cpu.pc == 0xCF74:
            bus.in_cf74 = True
        elif cpu.pc == 0xCF74 + 0x42 or (bus.in_cf74 and cpu.pc == 0xCDE4):
            bus.in_cf74 = False
        if nmi_depth > 0 and cpu.pc == 0xCDE4:
            bus.in_cf74 = False
        op = bus.mem[cpu.pc]
        cpu.step()
        if nmi_depth > 0 and op == 0x40:  # RTI
            nmi_depth -= 1
            bus.in_cf74 = False
        steps += 1
    else:
        raise AssertionError(f"bridge did not reach $8000 (inject={inject_after_steps}, pc=${cpu.pc:04X})")
    return bus, cpu, saved_sp, saved_ret, steps, nmi_injected


def test_bridge_nmi_race(base, cand):
    # Negative control on homerunart32.nes: right after STA $2000 (step 8, PC=$FF35), $2D is still 0 so NMI enters $CF74 & switches bank.
    bus_bad, _, _, _, _, bad_injected = step_bridge_with_nmi(base, start_bank=5, inject_after_steps=8)
    assert bad_injected, "expected negative-control NMI injection to fire"
    assert bus_bad.cf74_bank_switches, "expected homerunart32.nes to hit $CF74 bank switch during $FF20 NMI race"

    # Measure total instructions dynamically in hardware32.nes $FF20 bridge.
    bus_clean, _, _, _, n_steps, injected = step_bridge_with_nmi(cand, start_bank=5, inject_after_steps=-1)
    assert not injected and n_steps >= 25, (injected, n_steps)
    assert bus_clean.bank == 10 and bus_clean.mem[0x27] == 10

    # Inject NMI at EVERY instruction boundary from both bank 5 and bank 2.
    for start_bank in (5, 2):
        for idx in range(n_steps):
            bus, cpu, saved_sp, saved_ret, _, nmi_injected = step_bridge_with_nmi(cand, start_bank=start_bank, inject_after_steps=idx)
            assert nmi_injected, f"NMI was not injected for bank {start_bank} step {idx}"
            assert bus.bank == 10, (start_bank, idx, bus.bank)
            assert bus.mem[0x27] == 10, (start_bank, idx, bus.mem[0x27])
            assert bus.mem[0x07F7] == saved_sp
            assert (bus.mem[0x07F8], bus.mem[0x07F9]) == saved_ret
            assert bus.count == 0, f"MMC1 shift register left dirty at step {idx}: count={bus.count}"
            assert cpu.sp == saved_sp
            # Once $FF20 sets $2C=$2D=1 (step 8 is STA $2D, so idx >= 9 is after it executes), $CF74 must never switch banks
            if idx >= 9:
                assert not bus.cf74_bank_switches, f"bank switch in $CF74 at step {idx}"
                assert bus.mem[0x2C] >= 1 and bus.mem[0x2D] >= 1
    total = 2 * n_steps
    print(f"bridge: negative control reproduced; hardware32 $FF20 passed {total}/{total} instruction-boundary NMI injections")


def test_diff_and_guards(base_path, cand_path, base, cand):
    assert len(cand) == len(base) == 393232
    assert cand[:16] == hw.NES2_HEADER
    owned = hw.owned_offsets()
    changed = [i for i, (a, b) in enumerate(zip(base, cand)) if a != b]
    assert set(changed) <= owned, [hex(i) for i in changed if i not in owned][:8]
    # Roster Lab independent-colors spare space & routine untouched
    assert all(b == 0xFF for b in cand[locate(15, 0xF379):locate(15, 0xF400)])
    assert cand[locate(15, 0xC6FE):locate(15, 0xC713)] == base[locate(15, 0xC6FE):locate(15, 0xC713)]
    assert cand[locate(15, 0xFFF4):locate(15, 0xFFF6)] == base[locate(15, 0xFFF4):locate(15, 0xFFF6)]

    # Re-build deterministically in temp dir and confirm output guards refuse overwriting input
    with tempfile.TemporaryDirectory() as tmp:
        rebuilt = Path(tmp) / "rebuilt.nes"
        subprocess.run([sys.executable, str(TOOLS / "build_hardware32.py"), str(base_path), "-o", str(rebuilt)],
                       check=True, capture_output=True)
        assert sha256(rebuilt.read_bytes()) == sha256(cand)
        bad = subprocess.run([sys.executable, str(TOOLS / "build_hardware32.py"), str(base_path), "-o", str(base_path)],
                             capture_output=True, text=True)
        assert bad.returncode != 0, "build_hardware32.py must refuse overwriting its input"
    print(f"diff/guards: {len(changed)} bytes changed in owned regions; $F379-$F3FF intact; SHA {sha256(cand)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rom", nargs="?", type=Path, help="build/homerunart32.nes")
    ap.add_argument("--candidate", type=Path, help="build/hardware32.nes")
    args = ap.parse_args()

    test_unit()
    if not args.rom or not args.candidate:
        print("SKIPPED: pass build/homerunart32.nes --candidate build/hardware32.nes for strict MMC1/NMI CPU checks")
        return
    base = args.rom.read_bytes()
    cand = args.candidate.read_bytes()
    assert sha256(base) == hw.BASE_SHA256, f"{args.rom} is not pinned homerunart32"
    test_diff_and_guards(args.rom, args.candidate, base, cand)
    test_reset_init(base, cand)
    test_bridge_nmi_race(base, cand)
    print("test_hardware32 OK")


if __name__ == "__main__":
    main()
