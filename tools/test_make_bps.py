#!/usr/bin/env python3
"""Unit and real-ROM round-trip tests for tools/make_bps.py."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import make_bps as bps  # noqa: E402


def test_vlq():
    for val in (0, 1, 2, 126, 127, 128, 129, 255, 16383, 16384, 262160, 393232, 1_000_000):
        enc = bps.encode_vlq(val)
        dec, end = bps.decode_vlq(enc, 0)
        assert dec == val and end == len(enc), (val, enc, dec, end)


def test_synthetic_actions():
    # Build source with distinct blocks so SourceRead, forward/backward SourceCopy,
    # overlapping RLE TargetCopy, and TargetRead are all exercised.
    block_a = bytes((i * 17 + 3) & 0xFF for i in range(512))
    block_b = bytes((i * 29 + 11) & 0xFF for i in range(512))
    block_c = bytes((i * 43 + 7) & 0xFF for i in range(512))
    src = block_a + block_b + block_c
    tgt = (
        block_a                         # SourceRead
        + bytes((i * 73 + 19) & 0xFF for i in range(20))  # TargetRead (new bytes)
        + block_c                       # SourceCopy (backward/shifted)
        + b"\xFF" * 1024                # TargetCopy (overlapping RLE)
        + block_b                       # SourceCopy (forward)
        + block_a[:100]                 # SourceCopy (backward)
    )
    patch = bps.create_bps(src, tgt, metadata="synthetic-test")
    info, counts, bytes_out = bps.action_stats(patch)
    assert info["metadata"] == "synthetic-test"
    assert bytes_out[bps.SOURCE_READ] >= 256
    assert bytes_out[bps.SOURCE_COPY] >= 1024
    assert bytes_out[bps.TARGET_COPY] >= 512
    assert bytes_out[bps.TARGET_READ] >= 16
    assert bps.apply_bps(src, patch) == tgt

    # Wrong source CRC rejected
    bad_src = bytearray(src)
    bad_src[10] ^= 1
    try:
        bps.apply_bps(bad_src, patch)
        raise AssertionError("expected source CRC32 mismatch")
    except ValueError as exc:
        assert "source CRC32" in str(exc)

    # Corrupted patch byte rejected
    bad_patch = bytearray(patch)
    bad_patch[len(bad_patch) // 2] ^= 0x40
    try:
        bps.apply_bps(src, bad_patch)
        raise AssertionError("expected patch CRC32 mismatch")
    except ValueError as exc:
        assert "patch CRC32" in str(exc)

    # Truncated patch rejected
    try:
        bps.apply_bps(src, patch[:-3])
        raise AssertionError("expected truncated/CRC error")
    except ValueError:
        pass
    print(f"synthetic: OK ({len(tgt):,}B target -> {len(patch):,}B patch)")


def test_real_rom():
    usa = ROOT / "Little League Baseball - Championship Series (USA).nes"
    target = ROOT / "build/hardware32.nes"
    if not usa.is_file() or not target.is_file():
        print("SKIPPED: real-ROM BPS test (USA ROM or build/hardware32.nes absent)")
        return
    src = usa.read_bytes()
    tgt = target.read_bytes()
    patch = bps.create_bps(src, tgt, metadata="Little League Baseball 32-team v1.0")
    info, _, bytes_out = bps.action_stats(patch)
    assert len(patch) < 90 * 1024, f"patch unexpectedly large: {len(patch):,} bytes (SourceCopy missed shifted banks?)"
    assert bytes_out[bps.SOURCE_COPY] > 100_000, bytes_out
    assert bps.apply_bps(src, patch) == tgt

    bad = bytearray(src)
    bad[0x100] ^= 1
    try:
        bps.apply_bps(bad, patch)
        raise AssertionError("expected wrong source ROM to be rejected")
    except ValueError as exc:
        assert "CRC32" in str(exc)
    print(
        f"real-ROM: OK ({len(patch):,}B patch, "
        f"SourceCopy={bytes_out[bps.SOURCE_COPY]:,}B, "
        f"TargetCopy={bytes_out[bps.TARGET_COPY]:,}B, "
        f"TargetRead={bytes_out[bps.TARGET_READ]:,}B)"
    )


def _wrap_patch(src, tgt, actions):
    body = bytearray()
    body += bps.MAGIC
    body += bps.encode_vlq(len(src))
    body += bps.encode_vlq(len(tgt))
    body += bps.encode_vlq(0)
    body += actions
    body += struct.pack("<II", bps.crc32(src), bps.crc32(tgt))
    body += struct.pack("<I", bps.crc32(body))
    return bytes(body)


def test_footer_boundary_rejection():
    src = b"ABCDEFGH"
    tgt = b"ABCDEFGH"
    cases = [
        ("unterminated command VLQ", b"\x01\x01"),
        ("unterminated SourceCopy delta VLQ", bps.encode_vlq((0 << 2) | bps.SOURCE_COPY) + b"\x00"),
        ("TargetRead overrunning actions_end", bps.encode_vlq((15 << 2) | bps.TARGET_READ) + b"\xAA\xBB"),
    ]
    for label, actions in cases:
        bad = _wrap_patch(src, tgt, actions)
        for name, fn in (("apply_bps", lambda p: bps.apply_bps(src, p)), ("action_stats", bps.action_stats)):
            try:
                fn(bad)
                raise AssertionError(f"{name} accepted {label}")
            except ValueError:
                pass
    print("footer bounds: all 3 boundary-crossing cases rejected by apply_bps and action_stats")


def test_cli_hardlink_and_atomic():
    script = str(TOOLS / "make_bps.py")
    src_bytes = bytes((i * 13 + 5) & 0xFF for i in range(256))
    tgt_bytes = src_bytes[:128] + bytes((i * 31 + 9) & 0xFF for i in range(128))
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        src = d / "src.bin"
        tgt = d / "tgt.bin"
        patch = d / "out.bps"
        rebuilt = d / "rebuilt.bin"
        src.write_bytes(src_bytes)
        tgt.write_bytes(tgt_bytes)

        src_link = d / "src_link.bin"
        tgt_link = d / "tgt_link.bin"
        os.link(src, src_link)
        os.link(tgt, tgt_link)

        r1 = subprocess.run([sys.executable, script, "create", str(src), str(tgt), "-o", str(src_link)], capture_output=True, text=True)
        assert r1.returncode != 0 and src.read_bytes() == src_bytes
        r2 = subprocess.run([sys.executable, script, "create", str(src), str(tgt), "-o", str(tgt_link)], capture_output=True, text=True)
        assert r2.returncode != 0 and tgt.read_bytes() == tgt_bytes

        r3 = subprocess.run([sys.executable, script, "create", str(src), str(tgt), "-o", str(patch)], capture_output=True, text=True)
        assert r3.returncode == 0, r3.stderr
        patch_bytes = patch.read_bytes()
        patch_link = d / "patch_link.bps"
        os.link(patch, patch_link)

        r4 = subprocess.run([sys.executable, script, "apply", str(src), str(patch), "-o", str(src_link)], capture_output=True, text=True)
        assert r4.returncode != 0 and src.read_bytes() == src_bytes
        r5 = subprocess.run([sys.executable, script, "apply", str(src), str(patch), "-o", str(patch_link)], capture_output=True, text=True)
        assert r5.returncode != 0 and patch.read_bytes() == patch_bytes

        r6 = subprocess.run([sys.executable, script, "apply", str(src), str(patch), "-o", str(rebuilt)], capture_output=True, text=True)
        assert r6.returncode == 0 and rebuilt.read_bytes() == tgt_bytes, r6.stderr
        r7 = subprocess.run([sys.executable, script, "verify", str(src), str(patch), str(rebuilt)], capture_output=True, text=True)
        assert r7.returncode == 0, r7.stderr
        r8 = subprocess.run([sys.executable, script, "inspect", str(patch)], capture_output=True, text=True)
        assert r8.returncode == 0, r8.stderr
        leftovers = list(d.glob("*.tmp"))
        assert not leftovers, f"leftover temp files: {leftovers}"
    print("CLI hard-link and atomic write: OK")


def main():
    test_vlq()
    test_synthetic_actions()
    test_footer_boundary_rejection()
    test_cli_hardlink_and_atomic()
    test_real_rom()
    print("test_make_bps OK")


if __name__ == "__main__":
    main()
