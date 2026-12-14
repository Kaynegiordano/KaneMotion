"""Standalone integration tests for KaneMotion (Wallpaper Animation Studio)."""

import io
import json
import os
import sys
import tempfile
import unittest
from PIL import Image

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUDIO_DIR = os.path.join(APP_ROOT, "studio")
for p in (STUDIO_DIR, APP_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)


class TestKaneMotionStandalone(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["KANEMOTION_PROJECTS"] = self.tmp.name
        os.environ["WEA_PROJETS"] = self.tmp.name

        import server
        self.server = server
        self.server.PROJECTS_ROOT = self.tmp.name
        self.server.EXPORTS_DIR = os.path.join(self.tmp.name, "_exports")
        os.makedirs(self.server.EXPORTS_DIR, exist_ok=True)
        self.server._ACTIVE_SLUG = None
        self.client = self.server.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def _create_mock_project(self, slug="Demo_Scene"):
        pdir = os.path.join(self.tmp.name, slug)
        os.makedirs(pdir, exist_ok=True)
        Image.new("RGB", (128, 96), (22, 34, 52)).save(os.path.join(pdir, "background.png"))
        Image.new("RGBA", (128, 96), (220, 140, 180, 255)).save(os.path.join(pdir, "character.png"))
        Image.new("L", (128, 96), 128).save(os.path.join(pdir, "depth_bg.png"))
        Image.new("L", (128, 96), 210).save(os.path.join(pdir, "depth_char.png"))
        Image.new("RGBA", (128, 96), (60, 40, 0, 0)).save(os.path.join(pdir, "char_masks.png"))
        Image.new("RGBA", (128, 96), (0, 0, 0, 0)).save(os.path.join(pdir, "bg_masks.png"))
        with open(os.path.join(pdir, "rig.json"), "w", encoding="utf-8") as f:
            json.dump({"width": 128, "height": 96, "eyes": [], "customZones": [], "pins": []}, f)
        return pdir

    def test_empty_first_launch_state(self):
        r = self.client.get("/api/project")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["appName"], "KaneMotion")
        self.assertTrue(data["standalone"])
        self.assertFalse(data["hasProject"])
        self.assertEqual(data["projects"], [])

        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        html = home.get_data(as_text=True)
        self.assertIn("KaneMotion", html)
        self.assertIn("welcomeOverlay", html)

    def test_project_reset_blank_and_restore(self):
        pdir = self._create_mock_project("Test_Reset")
        self.server._ACTIVE_SLUG = "Test_Reset"
        r = self.client.get("/api/project")
        self.assertTrue(r.get_json()["hasProject"])

        r_blank = self.client.post("/api/project/reset", json={"mode": "blank"})
        self.assertEqual(r_blank.status_code, 200)
        self.assertTrue(r_blank.get_json()["hasResetBackup"])

        cm = Image.open(os.path.join(pdir, "char_masks.png")).convert("RGBA")
        self.assertEqual(cm.getpixel((10, 10)), (0, 0, 0, 0))

        r_restore = self.client.post("/api/project/reset", json={"mode": "restore"})
        self.assertEqual(r_restore.status_code, 200)
        cm2 = Image.open(os.path.join(pdir, "char_masks.png")).convert("RGBA")
        self.assertEqual(cm2.getpixel((10, 10))[0], 60)

    def test_psd_export_standalone(self):
        self._create_mock_project("Test_PSD")
        self.server._ACTIVE_SLUG = "Test_PSD"
        r = self.client.post("/api/export-psd", json={"title": "KaneMotion_Test"})
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertTrue(data["ok"])
        self.assertTrue(os.path.isfile(data["psdPath"]))

    def test_steam_we_discovery_runs_cleanly(self):
        import we_scene_exporter
        res = we_scene_exporter._discover_steam_we_dirs()
        self.assertIsInstance(res, list)


if __name__ == "__main__":
    unittest.main()
