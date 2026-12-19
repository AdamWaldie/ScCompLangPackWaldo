#!/usr/bin/env python3
"""End-to-end check of the player installer, as a script or as the frozen exe.

Builds a fake Star Citizen install (a real zstd-compressed Data.p4k holding the repo's stock global.ini,
plus build_manifest.id), runs the installer on it exactly as a player would, then checks the installed pack.
The bundled-data checks (a hand-written override and blueprint text) only pass if data/ was packed with it.

Usage:
    python tests/installer_e2e.py -- python scripts/install_pack.py
    python tests/installer_e2e.py -- dist/ScCompLangPackWaldo.exe
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))
from test_p4k_reader import build_p4k  # noqa: E402
from build import IniFile  # noqa: E402

STOCK = ROOT / "stock" / "LIVE" / "global.ini"
REL = Path("data/Localization/english/global.ini")


def fail(msg: str) -> None:
    print(f"E2E FAIL: {msg}")
    sys.exit(1)


def run(cmd: list[str], env: dict) -> str:
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600)
    print(p.stdout, p.stderr, sep="")
    if p.returncode != 0:
        fail(f"{' '.join(cmd)} exited {p.returncode}")
    return p.stdout


def main() -> None:
    if "--" not in sys.argv or sys.argv.index("--") == len(sys.argv) - 1:
        sys.exit(__doc__)
    cmd = sys.argv[sys.argv.index("--") + 1:]
    stock_bytes = STOCK.read_bytes()
    version = json.loads((ROOT / "stock" / "LIVE" / "version.json").read_text())

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        live = tmp / "Games" / "StarCitizen" / "LIVE"
        live.mkdir(parents=True)
        (live / "Data.p4k").write_bytes(build_p4k([
            ("Data\\Libs\\Other.xml", b"<x/>", 0, False),
            ("Data\\Localization\\english\\global.ini", stock_bytes, 100, False),
        ]))
        (live / "build_manifest.id").write_text(json.dumps({"Data": {
            "Version": version["version"], "RequestedP4ChangeNum": version.get("build", ""),
            "Branch": "sc-alpha-test"}}))
        # A player's existing pack and settings that must survive (backup) and be merged (user.cfg).
        target = live / REL
        target.parent.mkdir(parents=True)
        original = "\ufeffFrontend_PU_Version=someone else's pack\n"
        target.write_text(original, encoding="utf-8")
        (live / "user.cfg").write_text("r_displayinfo = 1\ng_language = german\n")

        env = dict(os.environ, APPDATA=str(tmp / "appdata"), XDG_CONFIG_HOME=str(tmp / "appdata"))
        sc = str(live.parent)
        run(cmd + ["--sc-path", sc, "--yes", "--variant", "remix"], env)

        stock = IniFile.load(STOCK)
        built = IniFile.load(target)
        if "ScCompLangPackWaldo" not in (built.get("Frontend_PU_Version") or ""):
            fail("installed global.ini isn't the pack")
        if len(list(built.keys())) < len(list(stock.keys())):
            fail("installed pack lost keys")
        if built.get("QT_Beacon_Delamar_LZ_01") != "Levski Quantum Beacon":
            fail("bundled data/overrides weren't applied (is data/ packed into the exe?)")
        if not any("Blueprints" in (built.get(k) or "") for k in built.keys() if k.endswith(("_Desc", "_desc"))
                   or "_Desc_" in k):
            fail("no blueprint text: bundled data/gamedata wasn't applied")
        if (live / "user.cfg").read_text().splitlines() != ["r_displayinfo = 1", "g_language = english"]:
            fail("user.cfg wasn't merged correctly")
        backup = target.with_name(target.name + ".waldo-backup")
        if not backup.exists() or backup.read_text(encoding="utf-8") != original:
            fail("original global.ini wasn't backed up")

        run(cmd + ["--sc-path", sc, "--uninstall"], env)
        if target.read_text(encoding="utf-8") != original:
            fail("uninstall didn't restore the original global.ini")
    print("E2E OK")


if __name__ == "__main__":
    main()
