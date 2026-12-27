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

    def test_legacy_routes_return_501_and_vram_free_and_status(self):
        r1 = self.client.post("/api/decoupe-calques", json={})
        self.assertEqual(r1.status_code, 501)
        self.assertFalse(r1.get_json()["ok"])

        r2 = self.client.post("/api/export-puppet-scene", json={"title": "Test"})
        self.assertEqual(r2.status_code, 501)
        self.assertFalse(r2.get_json()["ok"])

        rs = self.client.get("/api/status")
        self.assertEqual(rs.status_code, 200)
        self.assertIn("running", rs.get_json())

        prev = self.server.job_state.get("running", False)
        try:
            self.server.job_state["running"] = False
            rf = self.client.post("/api/vram/free")
            self.assertEqual(rf.status_code, 200)
            self.assertTrue(rf.get_json()["ok"])

            self.server.job_state["running"] = True
            rf_busy = self.client.post("/api/vram/free")
            self.assertEqual(rf_busy.status_code, 409)
            self.assertTrue(rf_busy.get_json()["busy"])
        finally:
            self.server.job_state["running"] = prev

    def test_forge_refine_standalone_http_client(self):
        import base64
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import numpy as np
        import pipeline

        # Without WEA_FORGE_URL, returns (bg_rgb, False) cleanly
        old_url = os.environ.pop("WEA_FORGE_URL", None)
        rgb = np.full((256, 256, 3), 40, dtype=np.uint8)
        bg = np.full((256, 256, 3), 80, dtype=np.uint8)
        alpha = np.zeros((256, 256), dtype=np.float32)
        alpha[80:180, 80:180] = 1.0
        try:
            res, ok = pipeline.refine_background_with_forge(rgb, bg, alpha, force=0.30)
            self.assertFalse(ok)
            self.assertEqual(res.shape, bg.shape)
        finally:
            if old_url is not None:
                os.environ["WEA_FORGE_URL"] = old_url

        # With mock Forge HTTP server, calls img2img and unload-checkpoint
        calls = []
        buf = io.BytesIO()
        Image.new("RGB", (256, 256), (120, 140, 160)).save(buf, format="PNG")
        tile_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        class MockForge(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def _send(self, obj):
                raw = json.dumps(obj).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            def do_GET(self):
                calls.append(("GET", self.path))
                if self.path == "/sdapi/v1/options":
                    self._send({"sd_model_checkpoint": "base.safetensors", "forge_additional_modules": []})
                elif self.path == "/sdapi/v1/sd-models":
                    self._send([{"title": "ANIMATION_INPAINT.safetensors [abc]", "model_name": "ANIMATION_INPAINT"}])
                else:
                    self._send({})
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                if length:
                    self.rfile.read(length)
                calls.append(("POST", self.path))
                if self.path == "/sdapi/v1/img2img":
                    self._send({"images": [tile_b64]})
                else:
                    self._send({"ok": True})

        httpd = HTTPServer(("127.0.0.1", 0), MockForge)
        port = httpd.server_address[1]
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            os.environ["WEA_FORGE_URL"] = f"http://127.0.0.1:{port}"
            res, ok = pipeline.refine_background_with_forge(rgb, bg, alpha, force=0.30)
            self.assertTrue(ok)
            self.assertEqual(res.shape, bg.shape)
            # Outside character alpha, original rgb is preserved
            self.assertEqual(tuple(res[10, 10]), (40, 40, 40))
            # Inside character alpha, refined Forge output was blended in
            self.assertGreater(int(res[130, 130, 0]), 80)
            self.assertIn(("POST", "/sdapi/v1/img2img"), calls)
            self.assertIn(("POST", "/sdapi/v1/unload-checkpoint"), calls)
        finally:
            httpd.shutdown()
            httpd.server_close()
            if old_url is not None:
                os.environ["WEA_FORGE_URL"] = old_url
            else:
                os.environ.pop("WEA_FORGE_URL", None)

    def test_sam_character_candidate_scoring_reclining_bed_and_chiaroscuro(self):
        import numpy as np
        import pipeline

        H, W = 200, 320
        # Case A: Reclining character on a bed where the front mattress edge (y=135..200) is CLOSER
        # in depth (0.95) than the reclining character (y=50..150, depth=0.60), headboard behind (0.15).
        depth = np.full((H, W), 0.15, dtype=np.float32)
        depth[50:150, 40:300] = 0.60
        depth[135:200, 0:320] = 0.95
        box_f = [35.0, 45.0, 305.0, 165.0]
        face_box = [55.0, 58.0, 100.0, 102.0]
        otsu_thr = 0.55
        fg_box = np.zeros((H, W), dtype=bool)
        fg_box[45:165, 35:305] = depth[45:165, 35:305] >= otsu_thr

        person_mask = np.zeros((H, W), dtype=bool)
        person_mask[50:150, 40:300] = True
        mattress_mask = np.zeros((H, W), dtype=bool)
        mattress_mask[135:200, 0:320] = True

        s_person = pipeline._score_sam_character_candidate(
            person_mask, 0.97, depth, otsu_thr, fg_box, box_f, face_box=face_box, tag="box"
        )
        s_mattress = pipeline._score_sam_character_candidate(
            mattress_mask, 0.85, depth, otsu_thr, fg_box, box_f, face_box=face_box, tag="pts"
        )
        self.assertGreater(s_person, s_mattress)
        # Even without face_box, upper-body + box precision + high box IoU must beat the mattress
        s_person_nof = pipeline._score_sam_character_candidate(
            person_mask, 0.97, depth, otsu_thr, fg_box, box_f, face_box=None, tag="box"
        )
        s_mattress_nof = pipeline._score_sam_character_candidate(
            mattress_mask, 0.85, depth, otsu_thr, fg_box, box_f, face_box=None, tag="pts"
        )
        self.assertGreater(s_person_nof, s_mattress_nof)

        # Case B: Dark chiaroscuro portrait where box-only inverted onto the far background
        depth_b = np.full((H, W), 0.12, dtype=np.float32)
        depth_b[30:190, 90:230] = 0.85
        box_b = [85.0, 25.0, 235.0, 195.0]
        face_b = [130.0, 40.0, 190.0, 95.0]
        fg_b = np.zeros((H, W), dtype=bool)
        fg_b[25:195, 85:235] = depth_b[25:195, 85:235] >= 0.45

        fg_mask = np.zeros((H, W), dtype=bool)
        fg_mask[30:190, 90:230] = True
        inv_bg_mask = ~fg_mask

        s_fg = pipeline._score_sam_character_candidate(
            fg_mask, 0.88, depth_b, 0.45, fg_b, box_b, face_box=face_b, tag="pts"
        )
        s_inv = pipeline._score_sam_character_candidate(
            inv_bg_mask, 0.86, depth_b, 0.45, fg_b, box_b, face_box=face_b, tag="box"
        )
        self.assertGreater(s_fg, s_inv)

    def test_pro_optical_hierarchy_and_multitrack_bones_export(self):
        pdir = self._create_mock_project("Test_Pro_Engine")
        Image.new("RGB", (128, 96), (24, 30, 48)).save(os.path.join(pdir, "source.jpg"))
        os.makedirs(os.path.join(pdir, "layers"), exist_ok=True)
        Image.new("RGBA", (128, 96), (240, 200, 120, 255)).save(os.path.join(pdir, "layers", "layer_arm.png"))
        Image.new("L", (128, 96), 255).save(os.path.join(pdir, "layers", "layer_arm_mask.png"))
        Image.new("RGBA", (128, 96), (120, 240, 200, 255)).save(os.path.join(pdir, "layers", "layer_gem.png"))
        Image.new("L", (128, 96), 255).save(os.path.join(pdir, "layers", "layer_gem_mask.png"))

        rig_data = {
            "width": 128,
            "height": 96,
            "headPivot": {"cx": 64.0, "cy": 28.0, "radius": 24.0},
            "chestPivot": {"cx": 64.0, "cy": 52.0, "radius": 22.0},
            "eyes": [],
            "customZones": [],
            "pins": [],
            "boneChains": [
                {
                    "id": "chain_hair_1",
                    "name": "Meche Avant",
                    "target": "char",
                    "style": "silk",
                    "joints": [[64.0, 24.0], [58.0, 46.0], [52.0, 72.0]],
                    "radius": 28,
                    "taper": 0.72,
                    "amp": 0.75,
                    "speed": 0.95,
                    "stiffness": 0.30,
                    "breathTrack": 0.55,
                    "microTrack": 0.45,
                    "phase": 0.4,
                    "enabled": True,
                }
            ],
            "extraLayers": [
                {
                    "id": "layer_arm",
                    "name": "Bras Avant",
                    "file": "layers/layer_arm.png",
                    "maskFile": "layers/layer_arm_mask.png",
                    "placement": "front",
                    "mode": "swing",
                    "amplitude": 0.85,
                    "speed": 0.9,
                    "followParent": 0.8,
                    "parentId": "char_chest",
                    "zDepth": 0.04,
                    "pivotX": 58.0,
                    "pivotY": 50.0,
                    "bbox": [40, 36, 44, 42],
                    "visible": True,
                },
                {
                    "id": "layer_gem",
                    "name": "Bijou Pointe",
                    "file": "layers/layer_gem.png",
                    "maskFile": "layers/layer_gem_mask.png",
                    "placement": "front",
                    "mode": "float",
                    "amplitude": 0.4,
                    "speed": 1.1,
                    "followParent": 0.95,
                    "parentId": "bone:chain_hair_1",
                    "zDepth": 0.08,
                    "pivotX": 52.0,
                    "pivotY": 72.0,
                    "bbox": [46, 66, 14, 14],
                    "visible": True,
                },
            ],
        }
        with open(os.path.join(pdir, "rig.json"), "w", encoding="utf-8") as f:
            json.dump(rig_data, f)

        self.server._ACTIVE_SLUG = "Test_Pro_Engine"

        # 1. Verify PATCH /api/layers/<id> persists parentId hierarchy updates
        rp = self.client.patch("/api/layers/layer_gem", json={"parentId": "layer:layer_arm", "followParent": 0.9})
        self.assertEqual(rp.status_code, 200)
        patched_rig = rp.get_json()["rig"]
        gem_entry = next(x for x in patched_rig["extraLayers"] if x["id"] == "layer_gem")
        self.assertEqual(gem_entry["parentId"], "layer:layer_arm")
        self.assertAlmostEqual(gem_entry["followParent"], 0.9, places=2)

        # Switch back to bone attachment and also add a 3rd layer parented to layer_arm so both paths compile in HLSL
        self.client.patch("/api/layers/layer_gem", json={"parentId": "bone:chain_hair_1"})

        # 2. Export native WE scene with Shine, Bokeh DoF, Multi-Track Bones, and Hierarchical Detached Layers
        r_exp = self.client.post(
            "/api/export-scene",
            json={
                "title": "Pro_Optical_Puppet",
                "settings": {"shine": 0.62, "shineSpeed": 0.95, "bgBokeh": 0.48, "bgBlur": 0.20},
                "installToWe": False,
                "texQuality": "optimized",
            },
        )
        self.assertEqual(r_exp.status_code, 200, r_exp.get_data(as_text=True))
        exp_dir = r_exp.get_json()["exportDir"]

        def _read_txt(rel):
            with open(os.path.join(exp_dir, *rel), encoding="utf-8") as fh:
                return fh.read()

        bg_frag = _read_txt(("shaders", "effects", "live2d_bg.frag"))
        ch_frag = _read_txt(("shaders", "effects", "live2d_char.frag"))
        l1_frag = _read_txt(("shaders", "effects", "live2d_layer_1.frag"))
        l2_frag = _read_txt(("shaders", "effects", "live2d_layer_2.frag"))

        self.assertIn("g_BgBokeh", bg_frag)
        self.assertIn("g_Shine", bg_frag)
        self.assertIn("g_Shine", ch_frag)
        self.assertIn("cTMicro", ch_frag)
        self.assertIn("Parent: char_chest", l1_frag)
        self.assertIn("Parent Bone: chain_hair_1", l2_frag)
        self.assertIn("g_Shine", l2_frag)

        # Brace balance sanity check across all generated HLSL shaders
        for sh_name, src in (("bg", bg_frag), ("char", ch_frag), ("l1", l1_frag), ("l2", l2_frag)):
            self.assertEqual(src.count("{"), src.count("}"), f"Unbalanced braces in {sh_name} shader")

    def test_v110_autosave_settings_root_tuck_mirror_bones_and_audit(self):
        import numpy as np
        import bg_flow
        import layer_detach
        import normal_audit
        import pipeline

        pdir = self._create_mock_project("Test_V110_Pro")
        W, H = 200, 140
        src_rgb = np.full((H, W, 3), (30, 36, 48), dtype=np.uint8)
        # Solid character torso in center (x=65..135, y=30..130) + symmetric left/right wings protruding outward
        src_rgb[30:130, 65:135] = (210, 175, 160)
        src_rgb[40:100, 20:68] = (120, 220, 250)
        src_rgb[40:100, 132:180] = (120, 220, 250)
        Image.fromarray(src_rgb, "RGB").save(os.path.join(pdir, "source.jpg"))
        Image.new("RGB", (W, H), (30, 36, 48)).save(os.path.join(pdir, "background.png"))
        char_rgba = np.zeros((H, W, 4), dtype=np.uint8)
        char_rgba[:, :, :3] = src_rgb
        char_rgba[30:130, 65:135, 3] = 255
        char_rgba[40:100, 20:68, 3] = 255
        char_rgba[40:100, 132:180, 3] = 255
        Image.fromarray(char_rgba, "RGBA").save(os.path.join(pdir, "character.png"))
        Image.fromarray(char_rgba, "RGBA").save(os.path.join(pdir, "character_orig.png"))
        Image.new("L", (W, H), 120).save(os.path.join(pdir, "depth_bg.png"))
        Image.new("L", (W, H), 210).save(os.path.join(pdir, "depth_char.png"))
        Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(os.path.join(pdir, "char_masks.png"))
        Image.new("RGBA", (W, H), (0, 0, 0, 255)).save(os.path.join(pdir, "bg_masks.png"))

        # 1. Verify back-layer hidden Root-Tuck extends inward under opaque torso while staying 0 outside body
        wing_l_mask = np.zeros((H, W), dtype=np.float32)
        wing_l_mask[40:100, 20:66] = 1.0
        vis_back = layer_detach._build_visual_layer_rgba(
            src_rgb, wing_l_mask, placement="back", char_orig_rgba=char_rgba, is_bg_source=False
        )
        # Inside opaque torso adjacent to wing root (x=76, y=70), root-tuck alpha must be > 100
        self.assertGreater(int(vis_back[70, 76, 3]), 100)
        # Outside character in background (x=10, y=20), alpha must stay 0
        self.assertEqual(int(vis_back[20, 10, 3]), 0)

        # Save symmetric left & right back wing layers and test safe generate_auto_bone_chains mirror pairing
        os.makedirs(os.path.join(pdir, "layers"), exist_ok=True)
        wing_r_mask = np.zeros((H, W), dtype=np.float32)
        wing_r_mask[40:100, 134:180] = 1.0
        vis_back_r = layer_detach._build_visual_layer_rgba(
            src_rgb, wing_r_mask, placement="back", char_orig_rgba=char_rgba, is_bg_source=False
        )
        Image.fromarray(vis_back, "RGBA").save(os.path.join(pdir, "layers", "wing_l.png"))
        Image.fromarray((wing_l_mask * 255).astype(np.uint8), "L").save(os.path.join(pdir, "layers", "wing_l_mask.png"))
        Image.fromarray(vis_back_r, "RGBA").save(os.path.join(pdir, "layers", "wing_r.png"))
        Image.fromarray((wing_r_mask * 255).astype(np.uint8), "L").save(os.path.join(pdir, "layers", "wing_r_mask.png"))

        rig_v110 = {
            "width": W,
            "height": H,
            "eyes": [
                {"id": "left", "cx": 90.0, "cy": 52.0, "rx": 6.0, "ry": 3.5, "angle": 0.0},
                {"id": "right", "cx": 110.0, "cy": 52.0, "rx": 6.0, "ry": 3.5, "angle": 0.0},
            ],
            "faceBox": [80.0, 38.0, 120.0, 72.0],
            "headPivot": {"cx": 100.0, "cy": 54.0, "radius": 26.0},
            "chestPivot": {"cx": 100.0, "cy": 86.0, "radius": 24.0},
            "extraLayers": [
                {
                    "id": "wing_l",
                    "name": "Aile Gauche",
                    "file": "layers/wing_l.png",
                    "maskFile": "layers/wing_l_mask.png",
                    "placement": "back",
                    "mode": "breathe_part",
                    "amplitude": 0.5,
                    "speed": 0.9,
                    "pivotX": 66.0,
                    "pivotY": 68.0,
                    "bbox": [20, 40, 48, 60],
                    "visible": True,
                },
                {
                    "id": "wing_r",
                    "name": "Aile Droite",
                    "file": "layers/wing_r.png",
                    "maskFile": "layers/wing_r_mask.png",
                    "placement": "back",
                    "mode": "breathe_part",
                    "amplitude": 0.5,
                    "speed": 0.9,
                    "pivotX": 134.0,
                    "pivotY": 68.0,
                    "bbox": [132, 40, 48, 60],
                    "visible": True,
                },
            ],
        }
        with open(os.path.join(pdir, "rig.json"), "w", encoding="utf-8") as f:
            json.dump(rig_v110, f)

        layer_detach.rebuild_character_layer(pdir, rig_v110)
        auto_bones = bg_flow.generate_auto_bone_chains(pdir)
        self.assertEqual(auto_bones["count"], 2)
        # Never auto-generates rubbery limb chains on target == 'char'
        self.assertTrue(all(c["target"] != "char" for c in auto_bones["boneChains"]))
        # Exactly one of the symmetric wing chains is marked mirror=True with matching phase
        self.assertEqual(sum(1 for c in auto_bones["boneChains"] if c.get("mirror")), 1)
        self.assertEqual(auto_bones["boneChains"][0]["phase"], auto_bones["boneChains"][1]["phase"])

        # 2. Verify /api/project/settings auto-save persists standalone=False & strips transient UI flags
        self.server._ACTIVE_SLUG = "Test_V110_Pro"
        r_set = self.client.post(
            "/api/project/settings",
            json={
                "settings": {
                    "shine": 0.44,
                    "bgBokeh": 0.36,
                    "sparkle": 0.0,
                    "handGesture": 0.0,
                    "motionHeatmap": True,
                    "uiVisible": False,
                }
            },
        )
        self.assertEqual(r_set.status_code, 200)
        with open(os.path.join(pdir, "export_settings.json"), encoding="utf-8") as f:
            saved_exp = json.load(f)
        self.assertFalse(saved_exp["standalone"])
        self.assertAlmostEqual(saved_exp["settings"]["shine"], 0.44, places=2)
        self.assertNotIn("motionHeatmap", saved_exp["settings"])
        self.assertNotIn("uiVisible", saved_exp["settings"])

        # 3. Verify initial studio settings helper enforces sparkle=0.0 & handGesture=0.0
        init_st = pipeline.build_initial_studio_settings(
            src_rgb,
            src_rgb,
            (char_rgba[:, :, 3] > 0).astype(np.float32),
            np.zeros((H, W, 4), dtype=np.uint8),
            np.zeros((H, W, 4), dtype=np.uint8),
            np.zeros((H, W, 4), dtype=np.uint8),
            {"cx": 30.0, "cy": 100.0, "radius": 0.0, "detected": False},
        )
        self.assertEqual(init_st["sparkle"], 0.0)
        self.assertEqual(init_st["handGesture"], 0.0)

        # 4. Verify Native WE Scene export compiles mirror bone chains with balanced HLSL braces & audit reports mirror bones
        r_we = self.client.post(
            "/api/export-scene",
            json={"title": "Mirror_Wings_V110", "settings": saved_exp["settings"], "installToWe": False},
        )
        self.assertEqual(r_we.status_code, 200, r_we.get_data(as_text=True))
        exp_dir = r_we.get_json()["exportDir"]
        with open(os.path.join(exp_dir, "shaders", "effects", "live2d_layer_2.frag"), encoding="utf-8") as fh:
            l2_hlsl = fh.read()
        self.assertIn("mirror", l2_hlsl)
        self.assertIn("sAng * -1.0", l2_hlsl)
        self.assertEqual(l2_hlsl.count("{"), l2_hlsl.count("}"))

        audit_res = normal_audit.audit_project_layers(pdir)
        rig_chk = next(c for c in audit_res["checks"] if "Anatomie" in c["name"])
        self.assertEqual(rig_chk["status"], "ok")
        self.assertIn("1 miroir", rig_chk["detail"])


if __name__ == "__main__":
    unittest.main()
