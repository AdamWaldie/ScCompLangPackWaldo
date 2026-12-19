import argparse
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import install_pack  # noqa: E402

STOCK = ROOT / "stock" / "LIVE" / "global.ini"


class InstallPackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sc = Path(self.tmp.name) / "StarCitizen"
        (self.sc / "LIVE").mkdir(parents=True)
        (self.sc / "LIVE" / "Data.p4k").write_bytes(b"")
        env = mock.patch.dict(os.environ, {"APPDATA": str(Path(self.tmp.name) / "appdata")})
        env.start()
        self.addCleanup(env.stop)
        ex = mock.patch.object(install_pack, "extract_stock", lambda p: STOCK.read_bytes())
        ex.start()
        self.addCleanup(ex.stop)

    def args(self, **kw):
        d = dict(sc_path=self.sc, variant="remix", yes=True, uninstall=False)
        d.update(kw)
        return argparse.Namespace(**d)

    def target(self):
        return self.sc / "LIVE" / install_pack.REL_INI

    def test_install_backup_and_uninstall(self):
        self.target().parent.mkdir(parents=True)
        self.target().write_text("Frontend_PU_Version=orig\n")
        (self.sc / "LIVE" / "user.cfg").write_text("r_displayinfo = 1\ng_language = german\n")
        self.assertEqual(install_pack.run(self.args(), False), 0)
        self.assertIn(b"ScCompLangPackWaldo", self.target().read_bytes())
        cfg = (self.sc / "LIVE" / "user.cfg").read_text().splitlines()
        self.assertEqual(cfg, ["r_displayinfo = 1", "g_language = english"])
        # A second run keeps the original backup rather than backing up our own build.
        self.assertEqual(install_pack.run(self.args(variant="classic"), False), 0)
        backup = self.target().with_name(self.target().name + install_pack.BACKUP_SUFFIX)
        self.assertEqual(backup.read_text(), "Frontend_PU_Version=orig\n")
        self.assertEqual(install_pack.run(self.args(uninstall=True), False), 0)
        self.assertEqual(self.target().read_text(), "Frontend_PU_Version=orig\n")

    def test_fresh_install_creates_user_cfg(self):
        self.assertEqual(install_pack.run(self.args(), False), 0)
        self.assertEqual((self.sc / "LIVE" / "user.cfg").read_text(), "g_language = english\n")

    def test_prompt_survives_closed_stdin(self):
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertEqual(install_pack.ask("? ", "dflt"), "dflt")
            self.assertEqual(install_pack.ask_variant("remix"), "remix")

    def test_accepts_live_folder_path(self):
        self.assertEqual(install_pack.run(self.args(sc_path=self.sc / "LIVE"), False), 0)


if __name__ == "__main__":
    unittest.main()
