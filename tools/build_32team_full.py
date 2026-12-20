#!/usr/bin/env python3
"""Build the 32-team ROM pipeline end-to-end.

    .venv/bin/python tools/build_32team_full.py
    .venv/bin/python tools/build_32team_full.py --from-usa

If `build/direct20-names.nes` is absent (or `--from-usa` is passed), the script
reconstructs it from the original US ROM via:

    expand_rom.py (--prg-banks 16) -> build_direct14.py -> build_match_index.py
    -> build_score_winner.py -> build_high_team_launch.py
    -> build_winner_display.py -> build_extra_rosters.py -> build_names32.py

It also ensures `build/vendor/claude-pxl` is present at its pinned commit (and
Node >= 22.18.0) via `tools/fetch_pxl.py` before invoking the art converters.
"""
import argparse
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
USA_ROM = os.path.join(ROOT, "Little League Baseball - Championship Series (USA).nes")
BASE = os.path.join(ROOT, "build/direct20-names.nes")
DIRECT20_NAMES_SHA256 = "f45e6663cbcb01954094703990b7e78536d4ef22760090a95280ff95814a33e9"
ROSTER32 = os.path.join(ROOT, "data/roster32.json")
PXL_DIR = os.path.join(ROOT, "build/vendor/claude-pxl")

OUT = os.path.join(ROOT, "build/direct31.nes")
GAMEPLAY_OUT = os.path.join(ROOT, "build/gameplay32.nes")
CPU_OUT = os.path.join(ROOT, "build/cpu32.nes")
TABLES_OUT = os.path.join(ROOT, "build/teamtables32.nes")
ROLES_OUT = os.path.join(ROOT, "build/roles32.nes")
RESULTS_OUT = os.path.join(ROOT, "build/results32.nes")
CONTROL_OUT = os.path.join(ROOT, "build/control32.nes")
PASSWORD_OUT = os.path.join(ROOT, "build/password32.nes")
NAMES_OUT = os.path.join(ROOT, "build/teamnames32.nes")
VISUAL_OUT = os.path.join(ROOT, "build/visualtables32.nes")
MENU_OUT = os.path.join(ROOT, "build/menuart32.nes")
DRAW_OUT = os.path.join(ROOT, "build/draw32.nes")
PICK_OUT = os.path.join(ROOT, "build/pick32.nes")
TITLE_OUT = os.path.join(ROOT, "build/title32.nes")
MODE_OUT = os.path.join(ROOT, "build/modeart32.nes")
SCORE_OUT = os.path.join(ROOT, "build/scoreart32.nes")
STOCKART_OUT = os.path.join(ROOT, "build/stockart32.nes")
ANALYSIS_OUT = os.path.join(ROOT, "build/analysisart32.nes")
HOMERUN_OUT = os.path.join(ROOT, "build/homerunart32.nes")
HARDWARE_OUT = os.path.join(ROOT, "build/hardware32.nes")


def sha256_file(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def run(script, *args):
    cmd = [sys.executable, os.path.join(ROOT, "tools", script), *args]
    print("+", " ".join(os.path.relpath(c, ROOT) if c.startswith(ROOT) else c for c in cmd))
    subprocess.run(cmd, check=True)


def build_bootstrap(usa_rom, tmp):
    if not os.path.isfile(usa_rom):
        raise SystemExit(f"missing original US ROM: {usa_rom}")
    base16 = os.path.join(tmp, "base16.nes")
    d14 = os.path.join(tmp, "direct14.nes")
    d17 = os.path.join(tmp, "direct17.nes")
    d18 = os.path.join(tmp, "direct18.nes")
    d19 = os.path.join(tmp, "direct19.nes")
    d20 = os.path.join(tmp, "direct20.nes")
    d20_extra = os.path.join(tmp, "direct20-extra.nes")
    d20_names = os.path.join(tmp, "direct20-names.nes")
    run("expand_rom.py", usa_rom, "--prg-banks", "16", "-o", base16)
    run("build_direct14.py", base16, "-o", d14)
    run("build_match_index.py", d14, "-o", d17)
    run("build_score_winner.py", d17, "-o", d18)
    run("build_high_team_launch.py", d18, "-o", d19)
    run("build_winner_display.py", d19, "-o", d20)
    run("build_extra_rosters.py", d20, ROSTER32, "-o", d20_extra)
    run("build_names32.py", d20_extra, "-o", d20_names)
    got = sha256_file(d20_names)
    if got != DIRECT20_NAMES_SHA256:
        raise SystemExit(f"reconstructed direct20-names.nes SHA-256 {got} != {DIRECT20_NAMES_SHA256}")
    return d20_names


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--usa-rom", default=USA_ROM, help="path to original US ROM")
    ap.add_argument("--from-usa", action="store_true",
                    help="always rebuild direct20-names.nes from the original US ROM")
    args = ap.parse_args()

    tmp = os.path.join(ROOT, "build", "_32full")
    os.makedirs(tmp, exist_ok=True)
    if args.from_usa or not os.path.exists(BASE):
        base = build_bootstrap(args.usa_rom, tmp)
    else:
        base = BASE
        got = sha256_file(base)
        if got != DIRECT20_NAMES_SHA256:
            raise SystemExit(f"{base} SHA-256 {got} != {DIRECT20_NAMES_SHA256}")

    s1, s2, s3, s4, s5, s6, s7 = (os.path.join(tmp, f"step{i}.nes") for i in range(1, 8))
    run("build_ratings32.py", base, "-o", s1)
    run("build_lineups32.py", s1, "-o", s2)
    run("build_round_labels.py", s2, "-o", s3)
    run("build_top_row.py", s3, "-o", s4)
    run("build_bracket_codes32.py", s4, "-o", s5)
    run("build_bracket_clear.py", s5, "-o", s6)
    run("build_bracket_layout.py", s6, "-o", s7)
    run("build_roster_cache.py", s7, "-o", OUT)
    run("build_gameplay32.py", OUT, "-o", GAMEPLAY_OUT)
    run("build_cpu32.py", GAMEPLAY_OUT, "-o", CPU_OUT)
    run("build_teamtables32.py", CPU_OUT, "-o", TABLES_OUT)
    run("build_roles32.py", TABLES_OUT, "-o", ROLES_OUT)
    run("build_results32.py", ROLES_OUT, "-o", RESULTS_OUT)
    run("build_control32.py", RESULTS_OUT, "-o", CONTROL_OUT)
    run("build_passwordrom32.py", CONTROL_OUT, "-o", PASSWORD_OUT)
    run("build_teamnames32.py", PASSWORD_OUT, "-o", NAMES_OUT)
    run("build_visualtables32.py", NAMES_OUT, "-o", VISUAL_OUT)
    run("build_menuart32.py", VISUAL_OUT, "-o", MENU_OUT)
    run("build_draw32.py", MENU_OUT, "-o", DRAW_OUT)
    run("build_pick32.py", DRAW_OUT, "-o", PICK_OUT)
    run("build_title32.py", PICK_OUT, "-o", TITLE_OUT)
    run("build_modeart32.py", TITLE_OUT, "-o", MODE_OUT)
    run("build_scoreart32.py", MODE_OUT, "-o", SCORE_OUT)
    run("fetch_pxl.py", "--dest", PXL_DIR)
    run("stockart32_convert.py", "--rom", SCORE_OUT, "--font-rom", MODE_OUT, "--pxl", PXL_DIR)
    run("build_stockart32.py", SCORE_OUT, "-o", STOCKART_OUT)
    run("analysisart32_convert.py", "--rom", STOCKART_OUT, "--pxl", PXL_DIR)
    run("build_analysisart32.py", STOCKART_OUT, "-o", ANALYSIS_OUT)
    run("homerunart32_convert.py", "--rom", ANALYSIS_OUT, "--pxl", PXL_DIR)
    run("build_homerunart32.py", ANALYSIS_OUT, "-o", HOMERUN_OUT)
    run("build_hardware32.py", HOMERUN_OUT, "-o", HARDWARE_OUT)
    print(f"wrote {HARDWARE_OUT}; Preview 8 preserved at {HOMERUN_OUT}; baseline preserved at {OUT}")


if __name__ == "__main__":
    main()
