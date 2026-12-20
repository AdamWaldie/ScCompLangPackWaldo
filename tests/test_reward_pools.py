import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build  # noqa: E402
import fetch_gamedata  # noqa: E402


class PoolLabelTests(unittest.TestCase):
    def test_armor_set_is_grouped(self):
        names = ["Morozov-SH Arms Snowdrift", "Morozov-SH Core Snowdrift",
                 "Morozov-SH Helmet Snowdrift", "Morozov-SH Legs Snowdrift"]
        self.assertEqual(build.pool_label(names), "Morozov-SH Snowdrift Armor (full set)")

    def test_partial_armor_lists_pieces(self):
        names = ["TrueDef-Pro Legs Red/Silver", "TrueDef-Pro Core Red/Silver"]
        self.assertEqual(build.pool_label(names), "TrueDef-Pro Red/Silver Armor (Core, Legs)")

    def test_numbered_variants_become_a_range(self):
        names = ["Stoic Suppressor1", "Stoic Suppressor2", "Stoic Suppressor3"]
        self.assertEqual(build.pool_label(names), "Stoic Suppressor (1-3)")

    def test_few_entries_keep_their_detail(self):
        names = ["PT1 (1x Holographic)", "EE16 (16x Telescopic)"]
        self.assertEqual(build.pool_label(names), "EE16 (16x Telescopic) / PT1 (1x Holographic)")

    def test_long_pools_are_capped_with_a_count(self):
        names = [f"Some Long Weapon Name {c} Rifle" for c in "ABCDEFGHIJ"]
        label = build.pool_label(names)
        self.assertLessEqual(len(label), build.POOL_MAX_LEN + 12)
        self.assertRegex(label, r" \+\d+ more$")


class ApplyTests(unittest.TestCase):
    def ini(self, **kv):
        text = "\ufeff" + "".join(f"{k}={v}\r\n" for k, v in kv.items())
        import tempfile
        path = Path(tempfile.mkdtemp()) / "global.ini"
        path.write_bytes(text.encode("utf-8"))
        return build.IniFile.load(path)

    def test_only_vague_names_are_replaced(self):
        ini = self.ini(BP_MISSIONREWARD_X_01="Weapon Attachment",
                       BP_MISSIONREWARD_X_02="Hellion Pistol Variant or Ammo",
                       BP_MISSIONREWARD_X_03="Weapon Scope")
        gd = {"reward_pools": {"BP_MISSIONREWARD_X_01": ["Veil Flash Hider1", "Veil Flash Hider2"],
                               "BP_MISSIONREWARD_X_02": ["Hellion Pistol", "Hellion Ammo"]}}
        tagged: dict = {}
        self.assertEqual(build.apply_reward_pool_names(ini, gd, tagged), 1)
        self.assertEqual(ini.get("BP_MISSIONREWARD_X_01"), "Veil Flash Hider (1-2)")
        self.assertEqual(ini.get("BP_MISSIONREWARD_X_02"), "Hellion Pistol Variant or Ammo")
        self.assertEqual(ini.get("BP_MISSIONREWARD_X_03"), "Weapon Scope")  # no pool data: untouched
        self.assertIn("BP_MISSIONREWARD_X_01", tagged)


class FetchTests(unittest.TestCase):
    def test_scmdb_summary_records_multi_item_reward_pools(self):
        data = {"blueprintPools": {
            "a": {"name": "BP_MISSIONREWARD_NYX_Missionboard_10", "blueprints": [{"name": "Sion Compensator1"},
                                                                              {"name": "Lux Flashlight"}]},
            "b": {"name": "BP_MISSIONREWARD_NYX_Missionboard_01", "blueprints": [{"name": "Salvo Magazine"}]},
            "c": {"name": "SomeOtherPool", "blueprints": [{"name": "X"}, {"name": "Y"}]}}}
        pools = fetch_gamedata.summarise_scmdb(data).reward_pools
        self.assertEqual(pools, {"BP_MISSIONREWARD_NYX_Missionboard_10": ["Lux Flashlight", "Sion Compensator1"]})


if __name__ == "__main__":
    unittest.main()
