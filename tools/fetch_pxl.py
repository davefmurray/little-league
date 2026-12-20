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


def git_status_porcelain(dest):
    try:
        return subprocess.check_output(["git", "-C", str(dest), "status", "--porcelain"], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def verify_checkout(dest, commit):
    if not (dest / ".git").exists():
        return False, "missing git checkout"
    head = git_head(dest)
    if head != commit:
        return False, f"expected {commit}, found {head or 'unknown'}"
    porcelain = git_status_porcelain(dest)
    if porcelain is None:
        return False, "could not inspect git status"
    if porcelain:
        return False, "working tree is dirty"
    if not (dest / "bin/pxl.js").is_file():
        return False, "missing bin/pxl.js"
    return True, "ok"


def _has_origin_remote(dest):
    res = subprocess.run(
        ["git", "-C", str(dest), "remote", "get-url", "origin"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return res.returncode == 0


def ensure_pxl(dest, check_only=False):
    repo, commit, node_min = load_pin()
    node_ver = check_node(node_min)
    ok, reason = verify_checkout(dest, commit)
    if ok:
        print(f"claude-pxl OK: {dest} @ {commit[:12]} (node {node_ver})")
        return
    if check_only:
        raise RuntimeError(
            f"claude-pxl verification failed at {dest}: {reason}; "
            "run tools/fetch_pxl.py"
        )
    if dest.exists() and any(dest.iterdir()):
        if not (dest / ".git").exists():
            raise RuntimeError(f"{dest} exists and is not a git repository")
        porcelain = git_status_porcelain(dest)
        if porcelain is None or porcelain:
            raise RuntimeError(f"{dest} has uncommitted changes; clean or remove it first")
        remote = "origin" if _has_origin_remote(dest) else repo
        subprocess.run(["git", "-C", str(dest), "fetch", "--depth", "1", remote, commit], check=True)
        subprocess.run(["git", "-C", str(dest), "checkout", "--detach", commit], check=True)
    else:
        dest.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "-C", str(dest), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(dest), "remote", "add", "origin", repo], check=True)
        subprocess.run(["git", "-C", str(dest), "fetch", "--depth", "1", "origin", commit], check=True)
        subprocess.run(["git", "-C", str(dest), "checkout", "--detach", commit], check=True)
    ok, reason = verify_checkout(dest, commit)
    if not ok:
        raise RuntimeError(f"failed to pin {dest} to {commit}: {reason}")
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
