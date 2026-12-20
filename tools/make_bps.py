#!/usr/bin/env python3
"""Zero-dependency Beat Patch System (BPS v1) creator, applier, and verifier.

    python3 tools/make_bps.py create SOURCE TARGET -o PATCH.bps [--metadata TEXT]
    python3 tools/make_bps.py apply SOURCE PATCH.bps -o TARGET
    python3 tools/make_bps.py verify SOURCE PATCH.bps TARGET
    python3 tools/make_bps.py inspect PATCH.bps

BPS encodes relocated unchanged blocks (such as shifted CHR banks and PRG7->PRG15
after expanding PRG from 8 to 16 banks) using SourceCopy references rather than
embedding verbatim source bytes, and enforces source, target, and patch CRC32s.
"""
import argparse
from collections import defaultdict
import os
from pathlib import Path
import struct
import tempfile
import zlib

MAGIC = b"BPS1"
SOURCE_READ = 0
TARGET_READ = 1
SOURCE_COPY = 2
TARGET_COPY = 3
ANCHOR = 8
MAX_CANDIDATES = 4


def crc32(data):
    return zlib.crc32(data) & 0xFFFFFFFF


def encode_vlq(value):
    if value < 0:
        raise ValueError(f"VLQ value must be non-negative: {value}")
    out = bytearray()
    while True:
        x = value & 0x7F
        value >>= 7
        if value == 0:
            out.append(0x80 | x)
            return bytes(out)
        out.append(x)
        value -= 1


def decode_vlq(buf, pos, end=None):
    data = 0
    shift = 1
    if end is None:
        end = len(buf)
    while True:
        if pos >= end:
            raise ValueError("truncated BPS VLQ integer")
        x = buf[pos]
        pos += 1
        data += (x & 0x7F) * shift
        if x & 0x80:
            return data, pos
        shift <<= 7
        data += shift


def _encode_signed_delta(delta):
    if delta < 0:
        return encode_vlq(((-delta) << 1) | 1)
    return encode_vlq(delta << 1)


def _match_len(a, a_pos, b, b_pos):
    a_end, b_end = len(a), len(b)
    limit = min(a_end - a_pos, b_end - b_pos)
    if limit <= 0:
        return 0
    # Fast chunk scan before byte refinement
    step = 64
    n = 0
    while n + step <= limit and a[a_pos + n:a_pos + n + step] == b[b_pos + n:b_pos + n + step]:
        n += step
    while n < limit and a[a_pos + n] == b[b_pos + n]:
        n += 1
    return n


def _match_len_target(target, ref_pos, out_pos):
    """Match length allowing overlapping TargetCopy (RLE-style)."""
    end = len(target)
    n = 0
    while out_pos + n < end and target[ref_pos + n] == target[out_pos + n]:
        n += 1
    return n


def create_bps(source, target, metadata=""):
    src = bytes(source)
    tgt = bytes(target)
    meta = metadata.encode("utf-8")

    # Build anchor index on source (skip extremely common keys beyond MAX_CANDIDATES)
    src_index = defaultdict(list)
    for i in range(0, max(0, len(src) - ANCHOR + 1)):
        key = src[i:i + ANCHOR]
        bucket = src_index[key]
        if len(bucket) < MAX_CANDIDATES:
            bucket.append(i)

    # Incremental anchor index on target for TargetCopy
    tgt_index = defaultdict(list)
    indexed_up_to = 0

    out = bytearray()
    out += MAGIC
    out += encode_vlq(len(src))
    out += encode_vlq(len(tgt))
    out += encode_vlq(len(meta))
    out += meta

    src_rel = 0
    tgt_rel = 0
    pos = 0
    lit = bytearray()

    def flush_lit():
        nonlocal lit
        if lit:
            out.extend(encode_vlq(((len(lit) - 1) << 2) | TARGET_READ))
            out.extend(lit)
            lit = bytearray()

    def index_target(limit):
        nonlocal indexed_up_to
        stop = min(limit, len(tgt) - ANCHOR + 1)
        while indexed_up_to < stop:
            key = tgt[indexed_up_to:indexed_up_to + ANCHOR]
            bucket = tgt_index[key]
            if len(bucket) < MAX_CANDIDATES:
                bucket.append(indexed_up_to)
            indexed_up_to += 1

    while pos < len(tgt):
        index_target(pos)

        # 1. SourceRead at matching offset
        sr_len = _match_len(src, pos, tgt, pos) if pos < len(src) else 0

        # 2. SourceCopy via anchor index (only worthwhile if >= ANCHOR and longer than SourceRead)
        sc_len, sc_off = 0, 0
        # 3. TargetCopy via anchor index or 1-byte RLE run
        tc_len, tc_off = 0, 0
        if pos + ANCHOR <= len(tgt):
            key = tgt[pos:pos + ANCHOR]
            for cand in src_index.get(key, ()):
                if cand == pos and sr_len >= ANCHOR:
                    continue
                ml = _match_len(src, cand, tgt, pos)
                if ml > sc_len:
                    sc_len, sc_off = ml, cand
            # Check immediate RLE (distance 1..4) first for long fills like 0xFF/0x00
            for dist in (1, 2, 4):
                if pos >= dist and tgt[pos] == tgt[pos - dist]:
                    ml = _match_len_target(tgt, pos - dist, pos)
                    if ml > tc_len:
                        tc_len, tc_off = ml, pos - dist
            for cand in tgt_index.get(key, ()):
                if cand >= pos:
                    continue
                ml = _match_len_target(tgt, cand, pos)
                if ml > tc_len:
                    tc_len, tc_off = ml, cand

        # Choose the highest-leverage action; keep short literals merged into TargetRead.
        if sr_len >= 4 and sr_len >= sc_len and sr_len >= tc_len:
            flush_lit()
            out += encode_vlq(((sr_len - 1) << 2) | SOURCE_READ)
            pos += sr_len
        elif sc_len >= ANCHOR and sc_len >= tc_len:
            flush_lit()
            out += encode_vlq(((sc_len - 1) << 2) | SOURCE_COPY)
            out += _encode_signed_delta(sc_off - src_rel)
            src_rel = sc_off + sc_len
            pos += sc_len
        elif tc_len >= ANCHOR:
            flush_lit()
            out += encode_vlq(((tc_len - 1) << 2) | TARGET_COPY)
            out += _encode_signed_delta(tc_off - tgt_rel)
            tgt_rel = tc_off + tc_len
            pos += tc_len
        elif sr_len >= 1 and not lit:
            out += encode_vlq(((sr_len - 1) << 2) | SOURCE_READ)
            pos += sr_len
        else:
            lit.append(tgt[pos])
            pos += 1

    flush_lit()
    out += struct.pack("<II", crc32(src), crc32(tgt))
    out += struct.pack("<I", crc32(out))
    return bytes(out)


def parse_header_and_footer(patch):
    data = bytes(patch)
    if len(data) < 16 or data[:4] != MAGIC:
        raise ValueError("not a BPS1 patch")
    want_patch_crc = struct.unpack_from("<I", data, len(data) - 4)[0]
    got_patch_crc = crc32(data[:-4])
    if got_patch_crc != want_patch_crc:
        raise ValueError(f"patch CRC32 mismatch: got {got_patch_crc:08x}, expected {want_patch_crc:08x}")
    src_crc, tgt_crc = struct.unpack_from("<II", data, len(data) - 12)
    body_end = len(data) - 12
    pos = 4
    src_size, pos = decode_vlq(data, pos, body_end)
    tgt_size, pos = decode_vlq(data, pos, body_end)
    meta_len, pos = decode_vlq(data, pos, body_end)
    if pos + meta_len > body_end:
        raise ValueError("truncated BPS metadata")
    metadata = data[pos:pos + meta_len].decode("utf-8", errors="replace")
    pos += meta_len
    return {
        "source_size": src_size,
        "target_size": tgt_size,
        "metadata": metadata,
        "actions_start": pos,
        "actions_end": body_end,
        "source_crc": src_crc,
        "target_crc": tgt_crc,
        "patch_crc": want_patch_crc,
    }


def iter_actions(data, start, end):
    pos = start
    while pos < end:
        cmd, pos = decode_vlq(data, pos, end)
        action = cmd & 3
        length = (cmd >> 2) + 1
        if action == SOURCE_READ:
            yield action, length, None
        elif action == TARGET_READ:
            if pos + length > end:
                raise ValueError("BPS TargetRead reads past patch body")
            yield action, length, data[pos:pos + length]
            pos += length
        else:  # SOURCE_COPY, TARGET_COPY
            raw, pos = decode_vlq(data, pos, end)
            delta = -(raw >> 1) if (raw & 1) else (raw >> 1)
            yield action, length, delta
    if pos != end:
        raise ValueError("BPS action stream overran patch body")


def apply_bps(source, patch):
    src = bytes(source)
    data = bytes(patch)
    info = parse_header_and_footer(data)
    if len(src) != info["source_size"]:
        raise ValueError(f"source size mismatch: got {len(src)}, expected {info['source_size']}")
    got_src_crc = crc32(src)
    if got_src_crc != info["source_crc"]:
        raise ValueError(f"source CRC32 mismatch: got {got_src_crc:08x}, expected {info['source_crc']:08x}")

    tgt = bytearray(info["target_size"])
    out_pos = 0
    src_rel = 0
    tgt_rel = 0

    for action, length, payload in iter_actions(data, info["actions_start"], info["actions_end"]):
        if out_pos + length > len(tgt):
            raise ValueError("BPS action writes past target size")
        if action == SOURCE_READ:
            if out_pos + length > len(src):
                raise ValueError("BPS SourceRead reads past source size")
            tgt[out_pos:out_pos + length] = src[out_pos:out_pos + length]
            out_pos += length
        elif action == TARGET_READ:
            tgt[out_pos:out_pos + length] = payload
            out_pos += length
        elif action == SOURCE_COPY:
            src_rel += payload
            if src_rel < 0 or src_rel + length > len(src):
                raise ValueError("BPS SourceCopy offset out of bounds")
            tgt[out_pos:out_pos + length] = src[src_rel:src_rel + length]
            src_rel += length
            out_pos += length
        else:  # TARGET_COPY
            tgt_rel += payload
            if tgt_rel < 0 or tgt_rel >= out_pos:
                raise ValueError("BPS TargetCopy offset out of bounds")
            for _ in range(length):
                tgt[out_pos] = tgt[tgt_rel]
                out_pos += 1
                tgt_rel += 1

    if out_pos != len(tgt):
        raise ValueError(f"BPS target incomplete: wrote {out_pos}, expected {len(tgt)}")
    got_tgt_crc = crc32(tgt)
    if got_tgt_crc != info["target_crc"]:
        raise ValueError(f"target CRC32 mismatch: got {got_tgt_crc:08x}, expected {info['target_crc']:08x}")
    return bytes(tgt)


def action_stats(patch):
    data = bytes(patch)
    info = parse_header_and_footer(data)
    counts = {SOURCE_READ: 0, TARGET_READ: 0, SOURCE_COPY: 0, TARGET_COPY: 0}
    bytes_out = {SOURCE_READ: 0, TARGET_READ: 0, SOURCE_COPY: 0, TARGET_COPY: 0}
    for action, length, _ in iter_actions(data, info["actions_start"], info["actions_end"]):
        counts[action] += 1
        bytes_out[action] += length
    return info, counts, bytes_out


def _same_file(a, b):
    if a.resolve() == b.resolve():
        return True
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def _write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_create = sub.add_parser("create", help="create a BPS v1 patch")
    p_create.add_argument("source", type=Path)
    p_create.add_argument("target", type=Path)
    p_create.add_argument("-o", "--out", type=Path, required=True)
    p_create.add_argument("--metadata", default="")

    p_apply = sub.add_parser("apply", help="apply a BPS v1 patch")
    p_apply.add_argument("source", type=Path)
    p_apply.add_argument("patch", type=Path)
    p_apply.add_argument("-o", "--out", type=Path, required=True)

    p_verify = sub.add_parser("verify", help="verify SOURCE + PATCH reproduces TARGET exactly")
    p_verify.add_argument("source", type=Path)
    p_verify.add_argument("patch", type=Path)
    p_verify.add_argument("target", type=Path)

    p_inspect = sub.add_parser("inspect", help="inspect BPS header, CRCs, and action statistics")
    p_inspect.add_argument("patch", type=Path)

    args = ap.parse_args()
    try:
        if args.cmd == "create":
            if _same_file(args.out, args.source) or _same_file(args.out, args.target):
                raise ValueError("patch output must not overwrite source or target")
            patch = create_bps(args.source.read_bytes(), args.target.read_bytes(), args.metadata)
            _write_atomic(args.out, patch)
            info, counts, bytes_out = action_stats(patch)
            print(
                f"wrote {args.out}: {len(patch):,} bytes "
                f"(src {info['source_crc']:08x} -> tgt {info['target_crc']:08x}, "
                f"patch {info['patch_crc']:08x}; "
                f"SourceRead={bytes_out[SOURCE_READ]:,}B, "
                f"SourceCopy={bytes_out[SOURCE_COPY]:,}B, "
                f"TargetCopy={bytes_out[TARGET_COPY]:,}B, "
                f"TargetRead={bytes_out[TARGET_READ]:,}B)"
            )
        elif args.cmd == "apply":
            if _same_file(args.out, args.source) or _same_file(args.out, args.patch):
                raise ValueError("target output must not overwrite source or patch")
            out = apply_bps(args.source.read_bytes(), args.patch.read_bytes())
            _write_atomic(args.out, out)
            print(f"wrote {args.out}: {len(out):,} bytes (CRC32 {crc32(out):08x})")
        elif args.cmd == "verify":
            got = apply_bps(args.source.read_bytes(), args.patch.read_bytes())
            want = args.target.read_bytes()
            if got != want:
                raise ValueError("applied target bytes differ from expected target")
            print(f"BPS verify OK: {len(got):,} bytes (CRC32 {crc32(got):08x})")
        elif args.cmd == "inspect":
            data = args.patch.read_bytes()
            info, counts, bytes_out = action_stats(data)
            print(f"patch: {args.patch} ({len(data):,} bytes, CRC32 {info['patch_crc']:08x})")
            print(f"source: {info['source_size']:,} bytes (CRC32 {info['source_crc']:08x})")
            print(f"target: {info['target_size']:,} bytes (CRC32 {info['target_crc']:08x})")
            if info["metadata"]:
                print(f"metadata: {info['metadata']}")
            print(
                f"actions: SourceRead {counts[SOURCE_READ]} ({bytes_out[SOURCE_READ]:,}B), "
                f"SourceCopy {counts[SOURCE_COPY]} ({bytes_out[SOURCE_COPY]:,}B), "
                f"TargetCopy {counts[TARGET_COPY]} ({bytes_out[TARGET_COPY]:,}B), "
                f"TargetRead {counts[TARGET_READ]} ({bytes_out[TARGET_READ]:,}B)"
            )
    except (OSError, ValueError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
