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

    def test_we_scene_export_compressed_tex(self):
        import struct
        import numpy as np
        import we_scene_exporter

        pdir = self._create_mock_project("Test_WE_Scene")
        # Create source.jpg and a character with transparent margins containing noisy RGB
        Image.new("RGB", (128, 96), (22, 34, 52)).save(os.path.join(pdir, "source.jpg"))
        rng = np.random.default_rng(42)
        char_arr = rng.integers(0, 255, (96, 128, 4), dtype=np.uint8)
        char_arr[:, :, 3] = 0
        char_arr[30:66, 44:84, 3] = 255
        Image.fromarray(char_arr, "RGBA").save(os.path.join(pdir, "character.png"))

        self.server._ACTIVE_SLUG = "Test_WE_Scene"

        for quality, expected_bg_fmt in (("optimized", 2), ("lossless", 13)):
            r = self.client.post(
                "/api/export-scene",
                json={"title": f"Compact_{quality}", "settings": {}, "installToWe": False, "texQuality": quality},
            )
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            data = r.get_json()
            self.assertTrue(data["ok"])
            self.assertEqual(data["texQuality"], quality)
            self.assertIn("sizeMb", data)

            bg_tex = os.path.join(data["exportDir"], "materials", "background.tex")
            ch_tex = os.path.join(data["exportDir"], "materials", "character.tex")
            for tex_p, exp_fmt in ((bg_tex, expected_bg_fmt), (ch_tex, 13)):
                with open(tex_p, "rb") as f:
                    raw = f.read()
                self.assertEqual(raw[0:9], b"TEXV0005\x00")
                self.assertEqual(raw[9:18], b"TEXI0001\x00")
                fmt, flags, tw, th, iw, ih, _ = struct.unpack_from("<7I", raw, 18)
                self.assertEqual(fmt, 0)
                self.assertEqual((iw, ih), (128, 96))
                self.assertEqual((tw, th), (128, 128))
                self.assertEqual(raw[46:55], b"TEXB0003\x00")
                img_cnt, free_fmt = struct.unpack_from("<Ii", raw, 55)
                mip_cnt, mw, mh, is_lz4, dec_sz, cmp_sz = struct.unpack_from("<6I", raw, 63)
                self.assertEqual((img_cnt, free_fmt, mip_cnt, mw, mh, is_lz4, dec_sz), (1, exp_fmt, 1, 128, 96, 0, 0))
                payload = raw[87 : 87 + cmp_sz]
                self.assertEqual(len(payload), cmp_sz)
                decoded = Image.open(io.BytesIO(payload))
                self.assertEqual(decoded.size, (128, 96))
                if tex_p == ch_tex:
                    # Far-transparent corner pixel RGB must be zeroed cleanly
                    self.assertEqual(decoded.convert("RGBA").getpixel((0, 0)), (0, 0, 0, 0))
                    # Visible center pixel stays intact
                    self.assertEqual(decoded.convert("RGBA").getpixel((64, 48))[3], 255)

    def test_rotated_face_upright_space(self):
        import numpy as np
        import liveportrait_engine as lp

        rgb = np.zeros((1000, 1600, 3), dtype=np.uint8)
        eyes = [
            {"id": "left", "cx": 1200.0, "cy": 420.0, "rx": 18.0, "ry": 10.0, "angle": 81.0},
            {"id": "right", "cx": 1225.0, "cy": 580.0, "rx": 18.0, "ry": 10.0, "angle": 81.0},
        ]
        up = lp._prepare_upright_space(rgb, eyes, [1080.0, 340.0, 1340.0, 660.0])
        self.assertTrue(up["rotated"])
        self.assertAlmostEqual(up["eyes_up"][0]["cy"], up["eyes_up"][1]["cy"], places=3)
        self.assertLess(up["eyes_up"][0]["cx"], up["eyes_up"][1]["cx"])
        self.assertEqual(up["eyes_up"][0]["angle"], 0.0)

        # Round-trip matrix check
        prod = up["M_up_to_orig"] @ up["M_orig_to_up"]
        self.assertTrue(np.allclose(prod, np.eye(3), atol=1e-6))

        # Upright face ROI maps back into a valid vertical-spanning box covering both eyes
        mu, mv = up["mid_up"]
        inter = up["inter"]
        x0, y0, x1, y1 = lp._roi_from_upright_box(
            mu - inter * 1.15, mv - inter * 0.72,
            mu + inter * 1.15, mv + inter * 0.72,
            up["M_up_to_orig"], 1600, 1000,
        )
        self.assertLess(x0, 1200)
        self.assertGreater(x1, 1225)
        self.assertLess(y0, 420)
        self.assertGreater(y1, 580)


if __name__ == "__main__":
    unittest.main()
