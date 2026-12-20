#!/usr/bin/env python3
"""Ensure build/vendor/claude-pxl matches the pinned commit and Node >= 22.18.

    .venv/bin/python -B tools/fetch_pxl.py
    .venv/bin/python -B tools/fetch_pxl.py --check
    .venv/bin/python -B tools/fetch_pxl.py --dest build/vendor/claude-pxl
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
PIN_FILE = ROOT / "art/homerunart32/PXL.json"
DEFAULT_DEST = ROOT / "build/vendor/claude-pxl"


def load_pin():
    data = json.loads(PIN_FILE.read_text())
    return data["repo"], data["commit"], tuple(data["node_min"])


def check_node(node_min):
    try:
        out = subprocess.check_output(["node", "--version"], text=True).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"node >= {'.'.join(map(str, node_min))} is required: {exc}") from exc
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", out)
    if not m:
        raise RuntimeError(f"could not parse node version {out!r}")
    ver = tuple(int(g) for g in m.groups())
    if ver < node_min:
        raise RuntimeError(f"node {out} is older than required {'.'.join(map(str, node_min))}")
    return out


def git_head(dest):
    if not (dest / ".git").exists():
        return None
    try:
        return subprocess.check_output(["git", "-C", str(dest), "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def ensure_pxl(dest, check_only=False):
    repo, commit, node_min = load_pin()
    node_ver = check_node(node_min)
    head = git_head(dest)
    if head == commit:
        print(f"claude-pxl OK: {dest} @ {commit[:12]} (node {node_ver})")
        return
    if check_only:
        raise RuntimeError(
            f"claude-pxl mismatch at {dest}: expected {commit}, found {head or 'missing'}; "
            "run tools/fetch_pxl.py"
        )
    if dest.exists() and any(dest.iterdir()):
        if not (dest / ".git").exists():
            raise RuntimeError(f"{dest} exists and is not a git repository")
        subprocess.run(["git", "-C", str(dest), "fetch", "--depth", "1", "origin", commit], check=True)
        subprocess.run(["git", "-C", str(dest), "checkout", "--detach", commit], check=True)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--no-checkout", repo, str(dest)], check=True)
        subprocess.run(["git", "-C", str(dest), "checkout", "--detach", commit], check=True)
    head = git_head(dest)
    if head != commit:
        raise RuntimeError(f"failed to pin {dest} to {commit} (got {head})")
    print(f"fetched claude-pxl: {dest} @ {commit[:12]} (node {node_ver})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    ap.add_argument("--check", action="store_true", help="verify without cloning or fetching")
    args = ap.parse_args()
    try:
        ensure_pxl(args.dest, check_only=args.check)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
