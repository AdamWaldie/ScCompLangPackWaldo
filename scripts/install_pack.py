#!/usr/bin/env python3
"""
ScCompLangPackWaldo installer: builds the language pack from YOUR Star Citizen install and installs it.

Double-click the .exe (or run this script). It:
  1. finds your Star Citizen folder (asks only if it can't)
  2. reads the stock global.ini out of LIVE/Data.p4k, so the pack always matches your exact patch
  3. builds the pack (Remix format by default)
  4. backs up any existing global.ini, installs the pack, and sets g_language = english in user.cfg

Usage:
    ScCompLangPackWaldo.exe                 # interactive, one optional question
    ScCompLangPackWaldo.exe --yes           # no questions at all
    ScCompLangPackWaldo.exe --variant classic
    ScCompLangPackWaldo.exe --sc-path "D:/Games/StarCitizen"
    ScCompLangPackWaldo.exe --uninstall     # restore the backed-up global.ini and remove the pack

Requires (when run as a script): pip install zstandard
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import VARIANTS, IniFile, build  # noqa: E402

CHANNEL = "LIVE"
INI_PATHS = ["Data/Localization/english/global.ini", "Data/Libs/Localization/English/global.ini"]
REL_INI = Path("data") / "Localization" / "english" / "global.ini"
BACKUP_SUFFIX = ".waldo-backup"
MARKER = "ScCompLangPackWaldo"  # Frontend_PU_Version ends with this in a built pack


def ask(prompt: str, default: str = "") -> str:
    """input() that gives the default when there is no console to read from (closed or piped stdin)."""
    try:
        return input(prompt).strip()
    except (EOFError, OSError):
        return default


def config_path() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "ScCompLangPackWaldo" / "settings.json"


def load_settings() -> dict:
    try:
        return json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(settings: dict) -> None:
    try:
        config_path().parent.mkdir(parents=True, exist_ok=True)
        config_path().write_text(json.dumps(settings, indent=2), encoding="utf-8")
    except OSError:
        pass  # remembering the choice is a convenience only


def candidate_bases() -> list[Path]:
    if platform.system() == "Windows":
        tails = ("Program Files/Roberts Space Industries/StarCitizen",
                 "Roberts Space Industries/StarCitizen",
                 "Games/Roberts Space Industries/StarCitizen",
                 "StarCitizen")
        return [Path(f"{d}:/{t}") for d in "CDEFGH" for t in tails]
    home = Path.home()
    return [home / "Games/star-citizen/drive_c/Program Files/Roberts Space Industries/StarCitizen",
            home / ".wine/drive_c/Program Files/Roberts Space Industries/StarCitizen"]


def is_install(base: Path) -> bool:
    return (base / CHANNEL / "Data.p4k").is_file()


def normalise_base(path: Path) -> Path:
    """Accept either the StarCitizen folder or the LIVE folder inside it."""
    if path.name.upper() == CHANNEL and (path / "Data.p4k").is_file():
        return path.parent
    return path


def find_install(cli: Path | None, saved: str | None, interactive: bool) -> Path:
    for p in ([cli] if cli else []) + ([Path(saved)] if saved else []) + candidate_bases():
        p = normalise_base(p)
        if is_install(p):
            return p
    if cli:
        sys.exit(f"ERROR: no {CHANNEL}/Data.p4k under {cli}")
    if not interactive:
        sys.exit("ERROR: Star Citizen install not found. Re-run with --sc-path \"<folder that contains LIVE>\".")
    while True:
        answer = ask("Couldn't find Star Citizen. Paste the folder that contains LIVE "
                     "(e.g. D:\\Games\\StarCitizen), or press Enter to quit: ").strip('"')
        if not answer:
            sys.exit("Cancelled.")
        p = normalise_base(Path(answer))
        if is_install(p):
            return p
        print(f"  No {CHANNEL}\\Data.p4k in that folder, try again.")


def read_manifest(channel_dir: Path) -> dict:
    try:
        data = json.loads((channel_dir / "build_manifest.id").read_text(encoding="utf-8-sig")).get("Data", {})
    except (OSError, ValueError, AttributeError):
        return {}
    text = " ".join(str(data.get(k, "")) for k in ("Version", "Branch", "Tag"))
    m = re.search(r"(\d+\.\d+(?:\.\d+)?)", text)
    return {"version": m.group(1) if m else "",
            "build": str(data.get("RequestedP4ChangeNum") or data.get("BuildId") or ""),
            "branch": str(data.get("Branch", ""))}


def extract_stock(p4k_path: Path) -> bytes:
    try:
        from p4k_reader import P4KFile
    except ImportError:
        sys.exit("ERROR: missing dependency. Run: pip install zstandard")
    print("Reading the game's text (a few seconds)...")
    p4k = P4KFile(p4k_path)
    for target in INI_PATHS:
        entry = p4k.find(target)
        if entry:
            return p4k.read(entry)
    sys.exit("ERROR: global.ini not found inside Data.p4k")


def ask_variant(default: str) -> str:
    print("\nWhich component name format?\n"
          "  1) Remix   - M2A XL-1        (default)\n"
          "  2) Classic - XL-1 Military A")
    answer = ask(f"Press Enter for {default.title()}, or type 1 / 2: ")
    return {"1": "remix", "2": "classic"}.get(answer, default)


def merge_user_cfg(path: Path) -> None:
    """Set g_language = english, keeping every other line the player has."""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    out, done = [], False
    for line in lines:
        if re.match(r"\s*g_language\s*=", line):
            if not done:
                out.append("g_language = english")
                done = True
            continue
        out.append(line)
    if not done:
        out.append("g_language = english")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def is_ours(ini_path: Path) -> bool:
    try:
        return MARKER.encode() in ini_path.read_bytes()
    except OSError:
        return False


def install(channel_dir: Path, built: Path) -> None:
    target = channel_dir / REL_INI
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = target.with_name(target.name + BACKUP_SUFFIX)
    # Keep the player's own file (another pack, say) once; never replace a backup with our own build.
    if target.exists() and not is_ours(target) and not backup.exists():
        shutil.copy2(target, backup)
        print(f"Backed up your existing global.ini -> {backup.name}")
    shutil.copy2(built, target)
    merge_user_cfg(channel_dir / "user.cfg")


def uninstall(channel_dir: Path) -> None:
    target = channel_dir / REL_INI
    backup = target.with_name(target.name + BACKUP_SUFFIX)
    if backup.exists():
        shutil.move(str(backup), target)
        print("Restored your original global.ini.")
    elif target.exists() and is_ours(target):
        target.unlink()
        print("Removed the pack's global.ini.")
    else:
        print("The pack isn't installed; nothing to do.")
    print("user.cfg was left as it is (g_language = english is harmless).")


def run(args: argparse.Namespace, interactive: bool) -> int:
    settings = load_settings()
    base = find_install(args.sc_path, settings.get("sc_base"), interactive)
    channel_dir = base / CHANNEL
    settings["sc_base"] = str(base)
    print(f"Star Citizen: {channel_dir}")

    if args.uninstall:
        uninstall(channel_dir)
        save_settings(settings)
        return 0

    variant = args.variant or settings.get("variant")
    if not variant:
        variant = ask_variant("remix") if interactive else "remix"
    settings["variant"] = variant

    manifest = read_manifest(channel_dir)
    data = extract_stock(channel_dir / "Data.p4k")
    if b"Frontend_PU_Version" not in data[:20_000_000]:
        sys.exit("ERROR: the extracted file doesn't look like a Star Citizen global.ini.")

    with tempfile.TemporaryDirectory() as tmp:
        stock_dir = Path(tmp) / CHANNEL  # build.py finds game data by this folder name
        stock_dir.mkdir()
        stock = stock_dir / "global.ini"
        stock.write_bytes(data)
        (stock_dir / "version.json").write_text(json.dumps(manifest), encoding="utf-8")
        print(f"Building the {variant.title()} pack for {manifest.get('version') or 'your version'}...")
        ini, stats = build(stock, variant)
        built = Path(tmp) / "out" / "global.ini"
        ini.save(built)
        if len(list(IniFile.load(built).keys())) < len(list(IniFile.load(stock).keys())):
            sys.exit("ERROR: the built pack lost lines; nothing was installed.")
        if stats["unresolved"]:
            print(f"Note: {len(stats['unresolved'])} new components couldn't be tagged and keep their stock names.")
        install(channel_dir, built)

    save_settings(settings)
    c = stats["counts"]
    print(f"\nDone. {c['component']} components and {c['missile']} missiles tagged. "
          f"Launch the game; the main menu version text ends with {MARKER}.")
    print("After each game patch, run this again.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sc-path", type=Path, help="Folder that contains LIVE/ (found automatically if omitted)")
    parser.add_argument("--variant", choices=VARIANTS, help="Name format (remembered; default remix)")
    parser.add_argument("--yes", action="store_true", help="Never ask a question")
    parser.add_argument("--uninstall", action="store_true", help="Restore the original global.ini")
    args = parser.parse_args()
    interactive = not args.yes and sys.stdin is not None and sys.stdin.isatty()
    try:
        code = run(args, interactive)
    except SystemExit as e:
        if e.code in (None, 0):
            code = 0
        else:
            print(e.code if isinstance(e.code, str) else f"Exited with code {e.code}")
            code = 1
    if interactive and getattr(sys, "frozen", False):
        ask("\nPress Enter to close.")  # keep the double-click console window readable
    return code


if __name__ == "__main__":
    sys.exit(main())
