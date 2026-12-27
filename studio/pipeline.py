"""
KaneMotion (Wallpaper Animation Studio) — Local GPU/CPU AI Extraction Pipeline
Uses locally cached HuggingFace & open-source models on GPU (or CPU fallback):
  1. Grounding-DINO (IDEA-Research/grounding-dino-base): detects character, face, eyes, hair, curtains
  2. SAM 2.1 Large (facebook/sam2.1-hiera-large): precise character segmentation mask
  3. ViTMatte (hustvl/vitmatte-base-composition-1k): hair-strand alpha matting -> character.png (RGBA)
  4. Big-LaMa Inpainting -> background.png (clean reconstructed scene behind character)
  5. Depth-Anything-V2-Large (depth-anything/Depth-Anything-V2-Large-hf): true 3D depth maps
  6. Motion/FX Masks + LivePortrait 3D Neural Face Rig -> rig.json
"""

import gc
import json
import math
import os
import sys
import time
import cv2
import numpy as np
import torch
from PIL import Image

LIVE2D_DIR = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.dirname(LIVE2D_DIR)
OUTILS_DIR = APP_ROOT
ANIM_ROOT = APP_ROOT
for _p in (LIVE2D_DIR, APP_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
DTYPE = torch.float16 if DEVICE == "cuda" else torch.float32

_MODELS = {}


def release_all_models():
    """Libère tous les modèles IA du cache mémoire/VRAM (hygiène VRAM GPU)."""
    _release_model(*list(_MODELS.keys()))
    try:
        import liveportrait_engine
        liveportrait_engine.release_models()
    except Exception:
        pass
    try:
        import wetools
        if isinstance(getattr(wetools, "_cache", None), dict):
            wetools._cache.clear()
    except Exception:
        pass
    gc.collect()
    if DEVICE == "cuda":
        torch.cuda.empty_cache()


def _log(msg):
    print(f"[Pipeline] {msg}", flush=True)


def _release_model(*keys):
    """Free GPU VRAM after one-shot heavy stages so 4K runs stay fast without spilling into RAM."""
    freed = False
    for k in keys:
        if k in _MODELS:
            del _MODELS[k]
            freed = True
    if freed:
        gc.collect()
        if DEVICE == "cuda":
            torch.cuda.empty_cache()


def _load_pretrained(loader_cls, model_id: str, **kwargs):
    """Charge d'abord depuis le cache local HF (rapide, hors-ligne), puis télécharge si absent."""
    try:
        return loader_cls.from_pretrained(model_id, local_files_only=True, **kwargs)
    except OSError:
        _log(f"Cache local absent pour {model_id}, téléchargement depuis HuggingFace...")
        return loader_cls.from_pretrained(model_id, **kwargs)


def _get_grounding_dino():
    if "gdino" not in _MODELS:
        from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
        model_id = "IDEA-Research/grounding-dino-base"
        _log(f"Loading {model_id} on {DEVICE}...")
        proc = _load_pretrained(AutoProcessor, model_id)
        model = _load_pretrained(
            AutoModelForZeroShotObjectDetection, model_id
        ).to(DEVICE).eval()
        _MODELS["gdino"] = (proc, model)
    return _MODELS["gdino"]


def _get_sam2():
    if "sam2" not in _MODELS:
        from transformers import Sam2Model, Sam2Processor
        model_id = "facebook/sam2.1-hiera-large"
        _log(f"Loading {model_id} on {DEVICE}...")
        proc = _load_pretrained(Sam2Processor, model_id)
        model = _load_pretrained(Sam2Model, model_id).to(DEVICE).eval()
        _MODELS["sam2"] = (proc, model)
    return _MODELS["sam2"]


def _get_vitmatte():
    if "vitmatte" not in _MODELS:
        from transformers import VitMatteImageProcessor, VitMatteForImageMatting
        model_id = "hustvl/vitmatte-base-composition-1k"
        _log(f"Loading {model_id} on {DEVICE}...")
        proc = _load_pretrained(VitMatteImageProcessor, model_id)
        model = _load_pretrained(
            VitMatteForImageMatting, model_id
        ).to(DEVICE).eval()
        _MODELS["vitmatte"] = (proc, model)
    return _MODELS["vitmatte"]


def _get_sam3():
    if "sam3" not in _MODELS:
        from transformers import Sam3Processor, Sam3Model
        model_id = "facebook/sam3"
        _log(f"Loading {model_id} on {DEVICE}...")
        proc = _load_pretrained(Sam3Processor, model_id)
        model = _load_pretrained(Sam3Model, model_id).to(DEVICE).eval()
        _MODELS["sam3"] = (proc, model)
    return _MODELS["sam3"]


class _LocalTorchScriptLama:
    """Wrapper Big-LaMa natif sur models/big-lama.pt (zero dépendance simple_lama_inpainting)."""

    def __init__(self, pt_path: str, device: str):
        self.device = torch.device(device)
        self.model = torch.jit.load(pt_path, map_location=self.device)
        self.model.eval()

    def __call__(self, pil_img: Image.Image, pil_mask: Image.Image) -> Image.Image:
        img = np.asarray(pil_img.convert("RGB"), dtype=np.float32) / 255.0
        msk = (np.asarray(pil_mask.convert("L"), dtype=np.float32) > 127.0).astype(np.float32)
        h, w = img.shape[:2]
        ph = (8 - h % 8) % 8
        pw = (8 - w % 8) % 8
        if ph or pw:
            img = np.pad(img, ((0, ph), (0, pw), (0, 0)), mode="reflect")
            msk = np.pad(msk, ((0, ph), (0, pw)), mode="reflect")
        t_img = torch.from_numpy(img).permute(2, 0, 1).unsqueeze(0).to(self.device)
        t_msk = torch.from_numpy(msk).unsqueeze(0).unsqueeze(0).to(self.device)
        with torch.no_grad():
            out = self.model(t_img, t_msk)[0].permute(1, 2, 0).detach().cpu().numpy()
        out = np.clip(out[:h, :w], 0.0, 255.0)
        if out.max() <= 1.5:
            out = np.clip(out * 255.0, 0.0, 255.0)
        return Image.fromarray(out.astype(np.uint8), "RGB")


def _get_lama():
    if "lama" not in _MODELS:
        candidates = [
            os.path.join(APP_ROOT, "models", "big-lama.pt"),
            os.path.join(LIVE2D_DIR, "models", "big-lama.pt"),
            os.path.expanduser("~/.cache/torch/hub/checkpoints/big-lama.pt"),
        ]
        local_pt = next((p for p in candidates if os.path.isfile(p)), None)
        if not local_pt:
            # Auto-download Big-LaMa TorchScript checkpoint if missing
            import urllib.request
            target_pt = os.path.join(APP_ROOT, "models", "big-lama.pt")
            os.makedirs(os.path.dirname(target_pt), exist_ok=True)
            _log("Downloading Big-LaMa model (~196 MB)...")
            tmp_pt = target_pt + ".part"
            urllib.request.urlretrieve(
                "https://github.com/Sanster/models/releases/download/add_big_lama/big-lama.pt",
                tmp_pt,
            )
            os.replace(tmp_pt, target_pt)
            local_pt = target_pt
        _log(f"Loading local Big-LaMa ({local_pt}) on {DEVICE}...")
        _MODELS["lama"] = _LocalTorchScriptLama(local_pt, DEVICE)
    return _MODELS["lama"]


def _run_anime_inventory(rgb: np.ndarray) -> dict:
    """Inventaire anime WD14 + ADetailer YOLO (issue d'Animation 4.3) pour zéro faux positif."""
    inv = {"tags": [], "faces": [], "eyes": [], "hands": [], "available": False}
    try:
        import inventaire
        tags = inventaire.etiquettes(rgb, seuil=0.35)
        dets = inventaire.detections(rgb)
        inv["available"] = bool(tags or dets)
        inv["tags"] = [t for t, _ in tags[:32]]
        for d in dets:
            grp = d.get("groupe")
            box = d.get("boite")
            if not box:
                continue
            if grp == "tete":
                inv["faces"].append([float(v) for v in box])
            elif grp == "yeux":
                inv["eyes"].append([float(v) for v in box])
            elif grp == "geste":
                inv["hands"].append([float(v) for v in box])
        _log(f"Inventaire anime: {len(inv['tags'])} tags, {len(inv['faces'])} visage(s), {len(inv['eyes'])} oeil/yeux, {len(inv['hands'])} main(s).")
    except Exception as exc:
        _log(f"Inventaire anime ignoré ({exc})")
    return inv


def _forge_json(url: str, data=None, timeout: float = 10.0):
    import urllib.request
    body = None if data is None else json.dumps(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _forge_ready(forge_url: str) -> bool:
    try:
        _forge_json(forge_url + "/sdapi/v1/options", timeout=3.0)
        return True
    except Exception:
        return False


def _ensure_forge_running(forge_url: str, wait_timeout: float = 90.0) -> bool:
    """Vérifie que Forge répond ; sinon demande son démarrage via WEA_LANCEUR_URL si présent."""
    if _forge_ready(forge_url):
        return True
    launcher_url = (os.environ.get("WEA_LANCEUR_URL") or "").strip().rstrip("/")
    if not launcher_url:
        return False
    try:
        health = _forge_json(launcher_url + "/api/health", timeout=2.0)
        if health.get("application") not in ("Kane OS", "Forge Mine"):
            return False
        st = _forge_json(launcher_url + "/api/status", timeout=3.0)
        if st.get("webui", {}).get("status") not in ("starting", "running"):
            profiles = _forge_json(launcher_url + "/api/webui/profiles", timeout=5.0)
            prof = next((p for p in profiles if "--api" in str(p.get("args", ""))), None)
            if not prof:
                return False
            _log(f"Démarrage de Forge via relais local ({prof.get('name', prof.get('id'))})...")
            _forge_json(launcher_url + "/api/webui/start", {"profile_id": prof["id"]}, timeout=30.0)
    except Exception as exc:
        _log(f"Relais Forge indisponible ({exc})")
        return False
    t0 = time.time()
    while time.time() - t0 < wait_timeout:
        if _forge_ready(forge_url):
            return True
        time.sleep(2.5)
    return False


def refine_background_with_forge(rgb: np.ndarray, bg_rgb: np.ndarray, alpha: np.ndarray, force: float = 0.30) -> tuple[np.ndarray, bool]:
    """Passe optionnelle de rebouchage par diffusion locale Forge/Anima via HTTP autonome (urllib.request)."""
    import base64
    import io
    import re
    import urllib.error

    forge_url = (os.environ.get("WEA_FORGE_URL") or "").strip().rstrip("/")
    if not forge_url:
        _log("Rebouchage Forge ignoré (WEA_FORGE_URL non configuré).")
        return bg_rgb, False

    release_all_models()
    if not _ensure_forge_running(forge_url, wait_timeout=90.0):
        _log("Rebouchage Forge ignoré (serveur Forge indisponible).")
        return bg_rgb, False

    def _ckpt_stem(title: str) -> str:
        base = re.split(r"\s*\[", str(title or ""))[0].replace("\\", "/").rsplit("/", 1)[-1]
        return re.sub(r"\.(safetensors|ckpt|gguf)$", "", base, flags=re.I).lower()

    preferred = ("ANIMATION_INPAINT", "INPAINT_Kane")
    all_in_one = {"animation_inpaint"}
    ckpt = None
    try:
        models = _forge_json(forge_url + "/sdapi/v1/sd-models", timeout=10.0)
        for want in preferred:
            wl = want.lower()
            for m in models:
                if wl in (str(m.get("model_name", "")).lower(), _ckpt_stem(m.get("title", ""))):
                    ckpt = m.get("title")
                    break
            if ckpt:
                break
    except Exception:
        ckpt = None

    prev_ckpt, prev_modules = None, None
    try:
        opts = _forge_json(forge_url + "/sdapi/v1/options", timeout=10.0)
        prev_ckpt = opts.get("sd_model_checkpoint")
        prev_modules = opts.get("forge_additional_modules")
    except Exception:
        pass

    force = float(np.clip(force, 0.10, 0.60))
    trou = alpha > 0.05
    H, W = trou.shape
    tile = max(256, (min(1088, H, W) // 64) * 64)
    step = 768
    prompt = "masterpiece, best quality, highres, detailed, consistent lighting, seamless"
    neg = (
        "nude, nsfw, navel, bare skin, legs, arm, hand, fingers, extra limbs, person, face, "
        "worst quality, low quality, blurry, text, watermark, signature"
    )

    def _to_b64(arr: np.ndarray) -> str:
        buf = io.BytesIO()
        Image.fromarray(arr).save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")

    grp = cv2.dilate(trou.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (61, 61)))
    n_cc, labels, stats, _ = cv2.connectedComponentsWithStats(grp)
    tiles = []
    for i in range(1, n_cc):
        x, y, w, h, _ = stats[i]
        zt = trou & (labels == i)
        if zt.sum() < 400:
            continue
        for ty in range(y, max(y + 1, y + h - tile + step), step):
            for tx in range(x, max(x + 1, x + w - tile + step), step):
                cx, cy = min(tx + tile // 2, x + w), min(ty + tile // 2, y + h)
                x0 = int(np.clip(cx - tile // 2, 0, W - tile))
                y0 = int(np.clip(cy - tile // 2, 0, H - tile))
                if zt[y0 : y0 + tile, x0 : x0 + tile].sum() >= 400:
                    tiles.append((i, x0, y0))

    if not tiles:
        return bg_rgb, True

    out = bg_rgb.copy()
    ramp = (np.arange(min(96, tile)) + 1) / float(min(96, tile))
    feath = len(ramp)
    ok_any = False

    try:
        for k, (cc_id, x0, y0) in enumerate(tiles):
            _log(f"Rebouchage Forge : tuile {k + 1}/{len(tiles)}")
            x1, y1 = x0 + tile, y0 + tile
            mask_u8 = cv2.dilate(
                (trou & (labels == cc_id))[y0:y1, x0:x1].astype(np.uint8) * 255,
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)),
            )
            payload = {
                "init_images": [_to_b64(out[y0:y1, x0:x1])],
                "mask": _to_b64(mask_u8),
                "prompt": prompt,
                "negative_prompt": neg,
                "sampler_name": "SEEDS 3",
                "scheduler": "beta57",
                "steps": 25,
                "cfg_scale": 3.5,
                "denoising_strength": force,
                "width": tile,
                "height": tile,
                "seed": 1234 + k,
                "mask_blur": 6,
                "inpainting_fill": 1,
                "inpaint_full_res": False,
                "resize_mode": 0,
                "send_images": True,
                "save_images": False,
            }
            if ckpt:
                override = {"sd_model_checkpoint": ckpt}
                if _ckpt_stem(ckpt) in all_in_one:
                    override["forge_additional_modules"] = []
                payload["override_settings"] = override
                payload["override_settings_restore_afterwards"] = False
            resp = _forge_json(forge_url + "/sdapi/v1/img2img", payload, timeout=600.0)
            imgs = resp.get("images") or []
            if not imgs:
                continue
            res = np.array(Image.open(io.BytesIO(base64.b64decode(imgs[0]))).convert("RGB"))
            if res.shape != (tile, tile, 3):
                res = cv2.resize(res, (tile, tile), interpolation=cv2.INTER_LANCZOS4)
            a = cv2.GaussianBlur(mask_u8.astype(np.float32) / 255.0, (0, 0), 3)
            r = np.ones((tile, tile), np.float32)
            if y0 > 0:
                r[:feath] = np.minimum(r[:feath], ramp[:, None])
            if y1 < H:
                r[-feath:] = np.minimum(r[-feath:], ramp[::-1, None])
            if x0 > 0:
                r[:, :feath] = np.minimum(r[:, :feath], ramp[None, :])
            if x1 < W:
                r[:, -feath:] = np.minimum(r[:, -feath:], ramp[None, ::-1])
            blend = (a * r)[..., None]
            out[y0:y1, x0:x1] = (res * blend + out[y0:y1, x0:x1] * (1.0 - blend)).astype(np.uint8)
            ok_any = True
    except (urllib.error.URLError, urllib.error.HTTPError, Exception) as exc:
        _log(f"Rebouchage Forge ignoré ({exc})")
        return bg_rgb, False
    finally:
        if ckpt and prev_ckpt:
            restore = {}
            if prev_ckpt != ckpt:
                restore["sd_model_checkpoint"] = prev_ckpt
            if _ckpt_stem(ckpt) in all_in_one and prev_modules is not None:
                restore["forge_additional_modules"] = prev_modules
            if restore:
                try:
                    _forge_json(forge_url + "/sdapi/v1/options", restore, timeout=120.0)
                except Exception:
                    pass
        try:
            _forge_json(forge_url + "/sdapi/v1/unload-checkpoint", {}, timeout=60.0)
        except Exception:
            pass

    if not ok_any:
        return bg_rgb, False
    _log(f"Rebouchage local Forge appliqué ({len(tiles)} tuile(s), force {force:.2f}).")
    return np.where(trou[..., None], out, rgb).astype(np.uint8), True


def _clean_character_mask(mask_f32: np.ndarray) -> np.ndarray:
    """Remove tiny stray specks and fill tiny internal pinholes (anklets, lace, chains)."""
    m = (mask_f32 > 0.5).astype(np.uint8)
    n_lbl, lbls, stats, _ = cv2.connectedComponentsWithStats(m)
    if n_lbl > 1:
        areas = stats[1:, cv2.CC_STAT_AREA]
        max_a = int(areas.max())
        clean = np.zeros_like(m)
        min_keep = max(64, int(max_a * 0.0025))
        for idx in range(1, n_lbl):
            if stats[idx, cv2.CC_STAT_AREA] >= min_keep:
                clean[lbls == idx] = 1
        m = clean

    fg_area = int(m.sum())
    if fg_area > 500:
        inv = (1 - m).astype(np.uint8)
        n_h, h_lbls, h_stats, _ = cv2.connectedComponentsWithStats(inv)
        border_labels = (
            set(h_lbls[0, :].tolist())
            | set(h_lbls[-1, :].tolist())
            | set(h_lbls[:, 0].tolist())
            | set(h_lbls[:, -1].tolist())
        )
        max_hole = max(120, int(fg_area * 0.006))
        for idx in range(1, n_h):
            if idx not in border_labels and h_stats[idx, cv2.CC_STAT_AREA] <= max_hole:
                m[h_lbls == idx] = 1
    return m.astype(np.float32)


def _sample_depth_guided_points(W: int, H: int, box, depth_map: np.ndarray):
    """Sample reliable foreground (+) and background (-) SAM2 prompt points from Depth-Anything-V2."""
    x1, y1, x2, y2 = [int(round(v)) for v in box]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(W - 1, max(x1 + 16, x2)), min(H - 1, max(y1 + 16, y2))

    # Positive points: highest-depth regions strictly inside the detected character box
    sub = depth_map[y1:y2, x1:x2]
    fg_thr = max(0.42, float(np.percentile(sub, 72)))
    fg_mask = (sub >= fg_thr)
    pos_pts = []
    # Stratified 3x4 grid inside box so head, torso, arms and lower body all get positive anchors
    for gy in range(4):
        for gx in range(3):
            cy0 = int(sub.shape[0] * (gy / 4.0))
            cy1 = int(sub.shape[0] * ((gy + 1) / 4.0))
            cx0 = int(sub.shape[1] * (gx / 3.0))
            cx1 = int(sub.shape[1] * ((gx + 1) / 3.0))
            cell = sub[cy0:cy1, cx0:cx1]
            if cell.size == 0:
                continue
            cell_fg = fg_mask[cy0:cy1, cx0:cx1]
            if int(cell_fg.sum()) >= 25:
                ys, xs = np.where(cell_fg)
                best_k = int(np.argmax(cell[ys, xs]))
                pos_pts.append([float(x1 + cx0 + xs[best_k]), float(y1 + cy0 + ys[best_k])])

    # Negative points: lowest-depth far-background regions across the full image
    bg_thr = min(0.32, float(np.percentile(depth_map, 22)))
    neg_pts = []
    for gy in range(3):
        for gx in range(4):
            cy0 = int(H * (gy / 3.0))
            cy1 = int(H * ((gy + 1) / 3.0))
            cx0 = int(W * (gx / 4.0))
            cx1 = int(W * ((gx + 1) / 4.0))
            cell = depth_map[cy0:cy1, cx0:cx1]
            if cell.size == 0:
                continue
            min_v = float(cell.min())
            if min_v <= bg_thr:
                my, mx = np.unravel_index(int(np.argmin(cell)), cell.shape)
                px, py = float(cx0 + mx), float(cy0 + my)
                # Keep negative points safely away from high-depth foreground
                if depth_map[int(py), int(px)] <= bg_thr:
                    neg_pts.append([px, py])
    return pos_pts[:10], neg_pts[:10]


def _score_sam_character_candidate(
    m_bool: np.ndarray,
    iou: float,
    depth_map: np.ndarray,
    otsu_thr: float,
    fg_box: np.ndarray,
    box_f,
    face_box=None,
    tag: str = "box",
) -> float:
    """
    Score a SAM 2.1 character candidate jointly by mask IoU, box precision, face/upper-body coverage,
    and depth contrast. Prevents foreground furniture (e.g., a sunlit mattress/table closer to the
    camera than a reclining character) from hijacking the character mask, while still rejecting
    inverted chiaroscuro backgrounds.
    """
    H, W = m_bool.shape
    cov = float(m_bool.mean())
    if cov < 0.015 or cov > 0.92:
        return -1e9

    bw = max(16.0, float(box_f[2] - box_f[0]))
    bh = max(16.0, float(box_f[3] - box_f[1]))
    ex1 = max(0, int(round(box_f[0] - bw * 0.05)))
    ey1 = max(0, int(round(box_f[1] - bh * 0.05)))
    ex2 = min(W, int(round(box_f[2] + bw * 0.05)))
    ey2 = min(H, int(round(box_f[3] + bh * 0.04)))

    m_area = max(1.0, float(m_bool.sum()))
    in_box = float(m_bool[ey1:ey2, ex1:ex2].sum())
    box_precision = in_box / m_area

    # Upper half of the detected person box (where head/torso live, unlike a foreground bed/table)
    uh_y2 = min(H, max(ey1 + 4, int(round(ey1 + (ey2 - ey1) * 0.55))))
    upper_area = max(1.0, float((uh_y2 - ey1) * max(1, ex2 - ex1)))
    upper_cov = float(m_bool[ey1:uh_y2, ex1:ex2].sum()) / upper_area

    d_in = float(depth_map[m_bool].mean())
    d_out = float(depth_map[~m_bool].mean())
    d_contrast = d_in - d_out
    fg_area = max(1.0, float(fg_box.sum()))
    d_recall = float((m_bool & fg_box).sum()) / fg_area
    bg_leak = float((m_bool & (depth_map < otsu_thr * 0.65)).sum()) / m_area

    # Cap depth contrast reward so a closer foreground object (bed/table) cannot overpower a
    # high-IoU person silhouette inside the detected person box.
    d_term = float(np.clip(d_contrast, -0.5, 0.35)) * 1.4
    rank = (
        float(iou) * 1.35
        + d_term
        + d_recall * 0.55
        + box_precision * 1.10
        - bg_leak * 1.35
    )

    if tag == "box" and float(iou) >= 0.85 and box_precision >= 0.85 and upper_cov >= 0.08:
        rank += 0.85

    if face_box is not None:
        fx1 = max(0, int(round(face_box[0])))
        fy1 = max(0, int(round(face_box[1])))
        fx2 = min(W, int(round(face_box[2])))
        fy2 = min(H, int(round(face_box[3])))
        if fx2 > fx1 + 4 and fy2 > fy1 + 4:
            face_cov = float(m_bool[fy1:fy2, fx1:fx2].mean())
            rank += face_cov * 1.6
            if face_cov < 0.35:
                rank -= 4.5

    if d_contrast < 0.02 and (bg_leak > 0.35 or (box_precision < 0.65 and cov > 0.45)):
        rank -= 3.0  # penalize inverted background masks heavily
    elif upper_cov < 0.03 and box_precision < 0.80:
        rank -= 2.2  # penalize bottom-foreground furniture/floor masks

    return float(rank)


def segment_character_sam3(pil_img: Image.Image, fallback_box=None, depth_map: np.ndarray = None, face_box=None):
    """
    Primary whole-character segmentation using Meta SAM 3 (text-prompted concept segmentation).
    Captures 100% of skin + hair + dresses/capes/jewelry cleanly without dropping clothing!
    Gracefully falls back to depth-guided SAM 2.1 + Grounding-DINO so dark/chiaroscuro backgrounds
    are NEVER inverted into the character mask.
    """
    W, H = pil_img.size
    try:
        proc, model = _get_sam3()
        for prompt in ("person", "anime character"):
            inputs = proc(images=pil_img, text=prompt, return_tensors="pt").to(DEVICE)
            with torch.no_grad():
                outputs = model(**inputs)
            res = proc.post_process_instance_segmentation(
                outputs, threshold=0.35, mask_threshold=0.5, target_sizes=[(H, W)]
            )[0]
            masks = res.get("masks", [])
            scores = res.get("scores", [])
            if len(masks) > 0:
                best_score = float(scores[0])
                combined = np.zeros((H, W), dtype=np.float32)
                for m_t, sc in zip(masks, scores):
                    sc_f = float(sc)
                    # Keep main character + any strong secondary character (>=0.55)
                    if sc_f >= max(0.55, best_score * 0.65) or combined.max() < 0.5:
                        combined = np.maximum(combined, m_t.detach().cpu().numpy().astype(np.float32))
                clean = _clean_character_mask(combined)
                if clean.mean() >= 0.015:
                    _log(f"SAM 3 ('{prompt}') captured {clean.mean()*100:.1f}% coverage (score={best_score:.3f})")
                    return clean
    except Exception as e:
        _log(f"SAM 3 fallback to SAM 2.1 ({e})")

    # Improved depth-guided SAM 2.1 fallback:
    # 1. Detect person box with Grounding-DINO when caller didn't pass one (never blindly use full image!)
    box = fallback_box
    if box is None:
        try:
            dets = detect_objects(
                pil_img, "woman. girl. man. person. anime character.",
                box_threshold=0.22, text_threshold=0.20,
            )
            if dets:
                best_det = max(
                    dets[:4],
                    key=lambda d: (d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1]) * d["score"],
                )
                box = best_det["box"]
                _log(f"Grounding-DINO character box: {[round(v) for v in box]} (score={best_det['score']:.2f})")
        except Exception as gd_err:
            _log(f"Grounding-DINO character box fallback ({gd_err})")
    if box is None and depth_map is not None:
        # Derive tight foreground box directly from Depth-Anything-V2!
        fg_d = depth_map >= max(0.45, float(np.percentile(depth_map, 68)))
        ys_d, xs_d = np.where(fg_d)
        if len(xs_d) > 200:
            pad_x, pad_y = W * 0.04, H * 0.04
            box = [
                max(0.0, float(xs_d.min()) - pad_x),
                max(0.0, float(ys_d.min()) - pad_y),
                min(float(W), float(xs_d.max()) + pad_x),
                min(float(H), float(ys_d.max()) + pad_y),
            ]
    if box is None:
        box = [W * 0.1, H * 0.1, W * 0.9, H * 0.95]

    if face_box is None:
        try:
            f_dets = detect_objects(pil_img, "face. head.", box_threshold=0.28, text_threshold=0.22)
            if f_dets:
                face_box = f_dets[0]["box"]
                _log(f"Grounding-DINO guard face box: {[round(v) for v in face_box]} (score={f_dets[0]['score']:.2f})")
        except Exception:
            pass

    proc, model = _get_sam2()
    box_f = [float(v) for v in box]
    candidates = []

    # Pass A: clean Grounding-DINO box-only SAM 2.1 (sharpest whole-character silhouette without stray point interference)
    inp_box = proc(images=pil_img, input_boxes=[[box_f]], return_tensors="pt").to(DEVICE)
    with torch.no_grad():
        out_box = model(**inp_box)
    masks_box = proc.post_process_masks(out_box.pred_masks.cpu(), inp_box["original_sizes"].cpu())[0]
    ious_box = out_box.iou_scores[0, 0].detach().cpu().numpy()
    candidates.append(("box", masks_box, ious_box))

    # Pass B: depth-guided box + foreground/background points (rescues dark chiaroscuro scenes where box-only inverts)
    sam_pts_kwargs = None
    if depth_map is not None:
        pos_pts, neg_pts = _sample_depth_guided_points(W, H, box, depth_map)
        if pos_pts and neg_pts:
            sam_pts_kwargs = {
                "input_points": [[pos_pts + neg_pts]],
                "input_labels": [[[1] * len(pos_pts) + [0] * len(neg_pts)]],
            }
            inp_pts = proc(
                images=pil_img,
                input_boxes=[[box_f]],
                **sam_pts_kwargs,
                return_tensors="pt",
            ).to(DEVICE)
            with torch.no_grad():
                out_pts = model(**inp_pts)
            masks_pts = proc.post_process_masks(out_pts.pred_masks.cpu(), inp_pts["original_sizes"].cpu())[0]
            ious_pts = out_pts.iou_scores[0, 0].detach().cpu().numpy()
            candidates.append(("pts", masks_pts, ious_pts))
            _log(f"SAM 2.1 dual-pass prompt: box-only + depth-guided ({len(pos_pts)} fg, {len(neg_pts)} bg pts)")

    # Score all candidates jointly by IoU + Depth Foreground Contrast + Depth Recall (strictly reject inverted or truncated masks!)
    if depth_map is not None:
        d_u8 = np.clip(depth_map * 255.0, 0, 255).astype(np.uint8)
        otsu_val, _ = cv2.threshold(d_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        otsu_thr = float(otsu_val) / 255.0
        d_hi = float(depth_map[depth_map >= otsu_thr].mean()) if (depth_map >= otsu_thr).any() else 1.0
        d_lo = float(depth_map[depth_map < otsu_thr].mean()) if (depth_map < otsu_thr).any() else 0.0
        depth_gap = d_hi - d_lo
        mid_band = float(((depth_map >= otsu_thr - 0.08) & (depth_map <= otsu_thr + 0.08)).mean())

        bw, bh = max(16.0, box_f[2] - box_f[0]), max(16.0, box_f[3] - box_f[1])
        ex1 = max(0, int(round(box_f[0] - bw * 0.05)))
        ey1 = max(0, int(round(box_f[1] - bh * 0.05)))
        ex2 = min(W, int(round(box_f[2] + bw * 0.05)))
        ey2 = min(H, int(round(box_f[3] + bh * 0.04)))
        fg_box = np.zeros((H, W), dtype=bool)
        fg_box[ey1:ey2, ex1:ex2] = (depth_map[ey1:ey2, ex1:ex2] >= otsu_thr)
        fg_area = max(1.0, float(fg_box.sum()))

        best_rank = -1e9
        best_tag, best_pick, best_iou = "box", 0, 0.0
        m_chosen = (masks_box[0, int(np.argmax(ious_box))].numpy() > 0.0)
        for tag, ms, ious in candidates:
            for i in range(ms.shape[1]):
                m_bool = ms[0, i].numpy() > 0.0
                rank = _score_sam_character_candidate(
                    m_bool,
                    float(ious[i]),
                    depth_map,
                    otsu_thr,
                    fg_box,
                    box_f,
                    face_box=face_box,
                    tag=tag,
                )
                if rank > best_rank:
                    best_rank = rank
                    best_tag, best_pick, best_iou = tag, i, float(ious[i])
                    m_chosen = m_bool

        d_in = float(depth_map[m_chosen].mean()) if m_chosen.any() else 0.0
        d_out = float(depth_map[~m_chosen].mean()) if (~m_chosen).any() else 0.0
        face_ok = True
        if face_box is not None:
            fx1, fy1 = max(0, int(round(face_box[0]))), max(0, int(round(face_box[1])))
            fx2, fy2 = min(W, int(round(face_box[2]))), min(H, int(round(face_box[3])))
            if fx2 > fx1 + 4 and fy2 > fy1 + 4:
                face_ok = float(m_chosen[fy1:fy2, fx1:fx2].mean()) >= 0.35
        _log(f"SAM 2.1 picked {best_tag}#{best_pick}: cov={m_chosen.mean()*100:.1f}%, iou={best_iou:.3f}, depth_in={d_in:.2f} vs bg={d_out:.2f}, face_ok={face_ok}")

        # Final safety net: if SAM 2.1 STILL somehow inverted against depth (d_in < d_out) AND didn't
        # produce a high-IoU face-verified person mask, retry point-only without box!
        if d_in < d_out and sam_pts_kwargs is not None and (not face_ok or best_iou < 0.82):
            _log("SAM 2.1 mask appeared inverted vs depth; retrying point-guided pass without box...")
            pt_inputs = proc(images=pil_img, **sam_pts_kwargs, return_tensors="pt").to(DEVICE)
            with torch.no_grad():
                pt_out = model(**pt_inputs)
            pt_masks = proc.post_process_masks(pt_out.pred_masks.cpu(), pt_inputs["original_sizes"].cpu())[0]
            pt_ious = pt_out.iou_scores[0, 0].detach().cpu().numpy()
            best_pt_rank = -1e9
            for i in range(pt_masks.shape[1]):
                mb = pt_masks[0, i].numpy() > 0.0
                if not mb.any() or mb.mean() > 0.92:
                    continue
                dc = float(depth_map[mb].mean()) - float(depth_map[~mb].mean())
                rk = float(pt_ious[i]) + dc * 2.5
                if rk > best_pt_rank:
                    best_pt_rank = rk
                    m_chosen = mb

        # Bimodal Depth-Rescue: when Depth-Anything-V2 shows a clean foreground/background cliff
        # (gap >= 0.35), rescue any dark-on-dark missed hair/shoulder/corset pieces attached to the character!
        if depth_gap >= 0.35 and mid_band < 0.14 and m_chosen.any():
            d_rescue_thr = min(0.55, otsu_thr + 0.02)
            d_fg = np.zeros((H, W), dtype=np.uint8)
            d_fg[ey1:ey2, ex1:ex2] = (depth_map[ey1:ey2, ex1:ex2] >= d_rescue_thr).astype(np.uint8)
            k_bridge = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))
            sam_near = cv2.dilate(m_chosen.astype(np.uint8), k_bridge, iterations=1) > 0
            n_cc, lbls, stats, _ = cv2.connectedComponentsWithStats(d_fg, connectivity=8)
            rescued = m_chosen.copy()
            for ci in range(1, n_cc):
                if int(stats[ci, cv2.CC_STAT_AREA]) >= 400:
                    comp = (lbls == ci)
                    if (comp & sam_near).any():
                        rescued |= comp
            m_chosen = rescued

        return _clean_character_mask(m_chosen.astype(np.float32))

    best_pick = int(np.argmax(ious_box))
    areas = [float((masks_box[0, i].numpy() > 0.0).sum()) for i in range(masks_box.shape[1])]
    whole_idx = int(np.argmax(areas))
    pick_idx = whole_idx if ious_box[whole_idx] >= ious_box[best_pick] - 0.08 else best_pick
    mask = (masks_box[0, pick_idx].numpy() > 0.0).astype(np.float32)
    return _clean_character_mask(mask)


def _get_depth_anything():
    if "depth" not in _MODELS:
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation
        model_id = "depth-anything/Depth-Anything-V2-Large-hf"
        _log(f"Loading {model_id} on {DEVICE}...")
        proc = _load_pretrained(AutoImageProcessor, model_id)
        model = _load_pretrained(
            AutoModelForDepthEstimation, model_id
        ).to(DEVICE).eval()
        _MODELS["depth"] = (proc, model)
    return _MODELS["depth"]


def detect_objects(pil_img: Image.Image, text_prompt: str, box_threshold=0.25, text_threshold=0.22):
    """Run Grounding-DINO zero-shot detection. Returns list of dicts: {label, score, box [x1,y1,x2,y2]}."""
    proc, model = _get_grounding_dino()
    inputs = proc(images=pil_img, text=text_prompt, return_tensors="pt").to(DEVICE)
    with torch.no_grad():
        outputs = model(**inputs)
    # transformers 5.x signature supports threshold & text_threshold
    try:
        results = proc.post_process_grounded_object_detection(
            outputs,
            inputs.input_ids,
            threshold=box_threshold,
            text_threshold=text_threshold,
            target_sizes=[pil_img.size[::-1]],
        )[0]
    except TypeError:
        results = proc.post_process_grounded_object_detection(
            outputs,
            inputs.input_ids,
            box_threshold=box_threshold,
            text_threshold=text_threshold,
            target_sizes=[pil_img.size[::-1]],
        )[0]

    dets = []
    labels = results.get("text_labels", results.get("labels", []))
    for box, score, label in zip(results["boxes"], results["scores"], labels):
        x1, y1, x2, y2 = [float(v) for v in box.tolist()]
        dets.append({
            "label": str(label).strip().lower(),
            "score": float(score),
            "box": [x1, y1, x2, y2],
        })
    dets.sort(key=lambda d: d["score"], reverse=True)
    return dets


def segment_with_sam2(pil_img: Image.Image, box_xyxy):
    """Run SAM 2.1 Large with a bounding box prompt -> float32 mask [H, W] in 0..1."""
    proc, model = _get_sam2()
    # SAM2Processor expects input_boxes as nested list: [[[x1, y1, x2, y2]]]
    inputs = proc(
        images=pil_img,
        input_boxes=[[[float(v) for v in box_xyxy]]],
        return_tensors="pt",
    ).to(DEVICE)
    with torch.no_grad():
        outputs = model(**inputs)

    masks = proc.post_process_masks(
        outputs.pred_masks.cpu(),
        inputs["original_sizes"].cpu(),
    )[0]  # shape: [num_boxes, num_masks, H, W]

    # Pick highest IoU mask
    iou_scores = outputs.iou_scores[0, 0].detach().cpu().numpy()
    best_idx = int(np.argmax(iou_scores))
    mask = masks[0, best_idx].numpy().astype(np.float32)
    mask = (mask > 0.0).astype(np.float32)
    return mask


def refine_alpha_vitmatte(pil_img: Image.Image, binary_mask: np.ndarray):
    """Refine binary mask into hair-strand-level alpha matte using ViTMatte."""
    proc, model = _get_vitmatte()
    H, W = binary_mask.shape

    # Build trimap: 0=sure bg, 128=unknown boundary, 255=sure fg
    m_u8 = (binary_mask > 0.5).astype(np.uint8) * 255
    k_erode = max(5, int(min(H, W) * 0.014)) | 1
    k_dilate = max(9, int(min(H, W) * 0.026)) | 1
    kernel_e = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_erode, k_erode))
    kernel_d = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_dilate, k_dilate))

    sure_fg = cv2.erode(m_u8, kernel_e, iterations=1)
    dilated = cv2.dilate(m_u8, kernel_d, iterations=1)

    trimap = np.zeros((H, W), dtype=np.uint8)
    trimap[dilated > 127] = 128
    trimap[sure_fg > 127] = 255

    # ViTMatte works best around <=1024px; resize if huge to keep VRAM low
    max_side = 1024
    scale = min(1.0, max_side / max(H, W))
    if scale < 1.0:
        rw, rh = int(W * scale), int(H * scale)
        img_in = pil_img.resize((rw, rh), Image.LANCZOS)
        tri_in = Image.fromarray(trimap).resize((rw, rh), Image.NEAREST)
    else:
        img_in = pil_img
        tri_in = Image.fromarray(trimap)

    inputs = proc(images=img_in, trimaps=tri_in, return_tensors="pt").to(DEVICE)
    with torch.no_grad():
        alphas = model(**inputs).alphas[0, 0].detach().cpu().numpy()

    # Crop padded ViTMatte output back to input dimensions
    alphas = alphas[:img_in.height, :img_in.width]
    if scale < 1.0:
        alphas = cv2.resize(alphas, (W, H), interpolation=cv2.INTER_LINEAR)

    # Clean tiny stray noise in sure bg/fg
    alpha = np.clip(alphas, 0.0, 1.0).astype(np.float32)
    alpha[alpha < 0.03] = 0.0
    alpha[alpha > 0.985] = 1.0
    return alpha


def estimate_depth(pil_img: Image.Image):
    """Run Depth-Anything-V2-Large -> normalized float32 depth [H, W] where 1=near, 0=far."""
    proc, model = _get_depth_anything()
    W, H = pil_img.size
    inputs = proc(images=pil_img, return_tensors="pt").to(DEVICE)
    with torch.no_grad():
        outputs = model(**inputs)
        pred = outputs.predicted_depth

    pred = torch.nn.functional.interpolate(
        pred.unsqueeze(1), size=(H, W), mode="bicubic", align_corners=False
    ).squeeze().detach().cpu().numpy()

    p_min, p_max = float(np.percentile(pred, 1)), float(np.percentile(pred, 99))
    norm = np.clip((pred - p_min) / max(1e-5, p_max - p_min), 0.0, 1.0).astype(np.float32)
    return norm


def inpaint_background(rgb: np.ndarray, alpha: np.ndarray):
    """
    Reconstruct clean, textured background behind the character using Big-LaMa neural inpainting
    on GPU (zero blurry Telea smears when parallax moves!), preserving 100% untouched native 4K
    pixels outside the dilated character boundary. Falls back cleanly to multi-scale Telea/NS.
    """
    H, W = rgb.shape[:2]
    # 1. Primary path: Big-LaMa Fourier Convolution Neural Inpainting on GPU
    try:
        lama = _get_lama()
        scale = min(1.0, 1536.0 / max(H, W))
        ww = max(64, (int(round(W * scale)) // 8) * 8)
        wh = max(64, (int(round(H * scale)) // 8) * 8)

        pil_src = Image.fromarray(rgb, "RGB")
        img_s = pil_src.resize((ww, wh), Image.LANCZOS) if (ww != W or wh != H) else pil_src
        alpha_s = cv2.resize(alpha, (ww, wh), interpolation=cv2.INTER_AREA) if (ww != W or wh != H) else alpha

        # Dilate cleanly (~14px at 1536px) so zero foreground skin/hair halo leaks into LaMa's boundary
        mask_bin = (alpha_s > 0.05).astype(np.uint8) * 255
        k_px = max(13, int(round(25 * (max(ww, wh) / 1536.0)))) | 1
        k_dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_px, k_px))
        mask_dil = cv2.dilate(mask_bin, k_dil, iterations=1)

        inpainted_s = np.array(lama(img_s, Image.fromarray(mask_dil, "L")))
        if inpainted_s.shape[:2] != (H, W):
            inpainted_full = cv2.resize(inpainted_s, (W, H), interpolation=cv2.INTER_CUBIC)
        else:
            inpainted_full = inpainted_s

        # Soft feathered seam strictly outside the character boundary so untouched 4K BG stays 100% lossless
        blend_m = cv2.resize(mask_dil.astype(np.float32) / 255.0, (W, H), interpolation=cv2.INTER_LINEAR)
        k_f = max(11, int(round(19 * (max(H, W) / 1920.0)))) | 1
        blend_m = cv2.GaussianBlur(blend_m, (k_f, k_f), 0)[..., None]
        out_rgb = np.clip(
            rgb.astype(np.float32) * (1.0 - blend_m) + inpainted_full.astype(np.float32) * blend_m,
            0, 255,
        ).astype(np.uint8)
        _log("Big-LaMa neural background inpainting succeeded.")
        return out_rgb
    except Exception as lama_err:
        _log(f"LaMa fallback to OpenCV multi-scale inpaint ({lama_err})")

    # 2. Fallback: Multi-scale Telea + Navier-Stokes
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    work_scale = min(1.0, 1920.0 / max(H, W))
    if work_scale < 0.999:
        wh, ww = max(64, int(round(H * work_scale))), max(64, int(round(W * work_scale)))
        bgr_work = cv2.resize(bgr, (ww, wh), interpolation=cv2.INTER_AREA)
        alpha_work = cv2.resize(alpha, (ww, wh), interpolation=cv2.INTER_AREA)
    else:
        wh, ww = H, W
        bgr_work = bgr
        alpha_work = alpha

    mask = (alpha_work > 0.08).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))
    mask_dil = cv2.dilate(mask, k, iterations=1)

    h2, w2 = max(64, wh // 2), max(64, ww // 2)
    bgr_small = cv2.resize(bgr_work, (w2, h2), interpolation=cv2.INTER_AREA)
    mask_small = cv2.resize(mask_dil, (w2, h2), interpolation=cv2.INTER_NEAREST)
    inpainted_small = cv2.inpaint(bgr_small, mask_small, 12, cv2.INPAINT_TELEA)
    inpainted_coarse = cv2.resize(inpainted_small, (ww, wh), interpolation=cv2.INTER_CUBIC)

    k_ring = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (39, 39))
    inner = cv2.erode(mask_dil, k_ring, iterations=1)
    ring_mask = cv2.subtract(mask_dil, inner)

    comp = bgr_work.copy()
    comp[inner > 127] = inpainted_coarse[inner > 127]
    final_bgr = cv2.inpaint(comp, ring_mask, 7, cv2.INPAINT_NS)

    soft_fill = cv2.GaussianBlur(final_bgr, (9, 9), 0)
    blend_w = cv2.GaussianBlur((mask_dil > 127).astype(np.float32), (11, 11), 0)
    inner_w = cv2.GaussianBlur((inner > 127).astype(np.float32), (21, 21), 0)[..., None]
    filled_work = (final_bgr * (1.0 - inner_w * 0.55) + soft_fill * (inner_w * 0.55)).astype(np.uint8)

    if work_scale < 0.999:
        filled_full = cv2.resize(filled_work, (W, H), interpolation=cv2.INTER_CUBIC).astype(np.float32)
        blend_full = cv2.resize(blend_w, (W, H), interpolation=cv2.INTER_LINEAR)[..., None]
    else:
        filled_full = filled_work.astype(np.float32)
        blend_full = blend_w[..., None]

    out_bgr = (bgr.astype(np.float32) * (1.0 - blend_full) + filled_full * blend_full).astype(np.uint8)
    return cv2.cvtColor(out_bgr, cv2.COLOR_BGR2RGB)


def decontaminate_foreground(rgb: np.ndarray, alpha: np.ndarray):
    """
    Resolution-aware foreground color decontamination + RGB edge dilation (bleed) into alpha==0.
    Eliminates 100% of background color halos and dark/white WebGL bilinear-filtering outlines!
    """
    H, W = rgb.shape[:2]
    scale = max(1.0, max(H, W) / 1080.0)
    out = rgb.astype(np.float32).copy()
    sure = (alpha > 0.88).astype(np.float32)
    edge = (alpha > 0.01) & (alpha <= 0.88)

    if np.any(sure > 0.5):
        # Resolution-aware Gaussian foreground color propagation (works equally well at 1080p, 2K & 4K)
        k_fg = max(11, int(round(13 * scale))) | 1
        fg_only = out * sure[..., None]
        num = cv2.GaussianBlur(fg_only, (k_fg, k_fg), 0)
        den = cv2.GaussianBlur(sure, (k_fg, k_fg), 0)[..., None] + 1e-4
        pure_fg = np.clip(num / den, 0.0, 255.0)

        # Stage 1: Clean background spill along semi-transparent hair/clothing fringe
        if np.any(edge):
            w = np.clip((0.88 - alpha) / 0.88, 0.0, 0.82)[..., None]
            out = np.where(edge[..., None], out * (1.0 - w) + pure_fg * w, out)

        # Stage 2: RGB edge bleed into nearby transparent pixels (alpha <= 0.01) so WebGL gl.LINEAR
        # NEVER blends black or old background pixels into the character silhouette!
        vis_mask = (alpha > 0.04).astype(np.uint8)
        bleed_r = max(5, int(round(7 * scale))) | 1
        near_border = (cv2.dilate(vis_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (bleed_r * 2 + 1, bleed_r * 2 + 1))) > 0) & (alpha <= 0.01)
        if np.any(near_border):
            k_bleed = max(15, int(round(17 * scale))) | 1
            fg_bleed = out * vis_mask[..., None].astype(np.float32)
            num_b = cv2.GaussianBlur(fg_bleed, (k_bleed, k_bleed), 0)
            den_b = cv2.GaussianBlur(vis_mask.astype(np.float32), (k_bleed, k_bleed), 0)[..., None] + 1e-4
            bleed_rgb = np.clip(num_b / den_b, 0.0, 255.0)
            out = np.where(near_border[..., None], bleed_rgb, out)

        # Zero far-transparent RGB outside bleed_r so PNG & .tex compress cleanly (zero invisible noise!)
        far_empty = (alpha <= 0.01) & (~near_border)
        if np.any(far_empty):
            out = np.where(far_empty[..., None], 0.0, out)

    rgba = np.dstack([np.clip(out, 0, 255).astype(np.uint8), np.clip(alpha * 255, 0, 255).astype(np.uint8)])
    return rgba


def detect_eye_rig(pil_img: Image.Image, rgb: np.ndarray, char_box):
    """
    Detect face & both eyes using Grounding-DINO (on a zoomed face crop for sub-pixel accuracy!)
    and sample exact painted eyelid skin color, lash color, and tilt angle.
    """
    H, W = rgb.shape[:2]

    # 1. Detect face inside image
    face_dets = detect_objects(pil_img, "face. head.", box_threshold=0.22, text_threshold=0.20)
    face_box = None
    for d in face_dets:
        if "face" in d["label"]:
            face_box = d["box"]
            break
    if face_box is None and face_dets:
        face_box = face_dets[0]["box"]

    # Crop around face (with padding) and upscale 3x so Grounding-DINO nails the eyes!
    eyes = []
    if face_box is not None:
        fx1, fy1, fx2, fy2 = face_box
        fw, fh = fx2 - fx1, fy2 - fy1
        cx0 = max(0, int(fx1 - fw * 0.25))
        cy0 = max(0, int(fy1 - fh * 0.25))
        cx1 = min(W, int(fx2 + fw * 0.25))
        cy1 = min(H, int(fy2 + fh * 0.25))
        face_crop = pil_img.crop((cx0, cy0, cx1, cy1))
        up_scale = max(1.0, min(3.0, 960.0 / max(1, max(face_crop.size))))
        face_up = face_crop.resize(
            (int(face_crop.width * up_scale), int(face_crop.height * up_scale)),
            Image.LANCZOS,
        )
        eye_dets = detect_objects(face_up, "eye.", box_threshold=0.20, text_threshold=0.18)

        # Deduplicate overlapping boxes (NMS) and map back to full image coordinates
        mapped = []
        for d in eye_dets:
            bx1, by1, bx2, by2 = d["box"]
            ox1 = cx0 + bx1 / up_scale
            oy1 = cy0 + by1 / up_scale
            ox2 = cx0 + bx2 / up_scale
            oy2 = cy0 + by2 / up_scale
            ew, eh = ox2 - ox1, oy2 - oy1
            # Reject huge boxes that cover the whole face
            if ew > fw * 0.55 or eh > fh * 0.45 or ew < 4 or eh < 3:
                continue
            ecx, ecy = (ox1 + ox2) * 0.5, (oy1 + oy2) * 0.5
            # Check distance from already accepted eyes
            if all(math.hypot(ecx - m["cx"], ecy - m["cy"]) > max(ew, eh) * 0.65 for m in mapped):
                mapped.append({
                    "cx": ecx, "cy": ecy,
                    "rx": ew * 0.52, "ry": eh * 0.46,
                    "score": d["score"],
                })
        eyes = sorted(mapped[:2], key=lambda e: e["cx"])

    # Fallback if fewer than 2 eyes detected
    if len(eyes) < 2:
        if face_box is not None:
            fx1, fy1, fx2, fy2 = face_box
            fw, fh = fx2 - fx1, fy2 - fy1
            eyes = [
                {"cx": fx1 + fw * 0.34, "cy": fy1 + fh * 0.45, "rx": fw * 0.13, "ry": fh * 0.065},
                {"cx": fx1 + fw * 0.66, "cy": fy1 + fh * 0.45, "rx": fw * 0.13, "ry": fh * 0.065},
            ]
        else:
            eyes = [
                {"cx": W * 0.44, "cy": H * 0.35, "rx": W * 0.015, "ry": H * 0.012},
                {"cx": W * 0.52, "cy": H * 0.35, "rx": W * 0.015, "ry": H * 0.012},
            ]

    # Compute exact inter-ocular tilt angle
    dx = eyes[1]["cx"] - eyes[0]["cx"]
    dy = eyes[1]["cy"] - eyes[0]["cy"]
    inter_dist = max(12.0, math.hypot(dx, dy))
    angle_deg = math.degrees(math.atan2(dy, dx))
    angle_rad = math.radians(angle_deg)

    # Normalize rx/ry cleanly relative to inter-ocular distance for realistic proportions
    cos_a, sin_a = math.cos(angle_rad), math.sin(angle_rad)
    # eY points downward perpendicular to eye line (upper lid -> cheek)
    ey_x, ey_y = -sin_a, cos_a

    def sample_eye_colors(cx, cy, rx, ry):
        # Sample clean eyelid / temple / nose-bridge skin near the eye, taking upper-bright skin percentile
        # so dark eyebrows or hair strands never darken the eyelid tone!
        samples = []
        for dx_off, dy_off in [
            (-ey_x * (ry * 1.15), -ey_y * (ry * 1.15)),   # directly above lid
            (ey_x * (ry * 1.35),  ey_y * (ry * 1.35)),    # directly below eye (clean warm skin)
            (cos_a * (rx * 1.15), sin_a * (rx * 1.15)),   # near nose bridge / corner
        ]:
            sx = int(np.clip(round(cx + dx_off), 2, W - 3))
            sy = int(np.clip(round(cy + dy_off), 2, H - 3))
            patch = rgb[sy - 2:sy + 3, sx - 2:sx + 3].reshape(-1, 3).astype(np.float32)
            samples.append(patch)
        all_px = np.vstack(samples)
        lum = all_px.mean(axis=-1)
        # Upper-mid percentile (65%..88%) gives clean, warm painterly eyelid skin (not dark crease, not specular glare)
        lo, hi = np.percentile(lum, 62), np.percentile(lum, 90)
        sel = all_px[(lum >= lo) & (lum <= hi)]
        skin_rgb = np.median(sel, axis=0) if len(sel) > 0 else np.array([195, 152, 132])

        # Sample dark eyelash color along upper rim (~0.75*ry above center)
        lx = int(np.clip(round(cx - ey_x * (ry * 0.75)), 2, W - 3))
        ly = int(np.clip(round(cy - ey_y * (ry * 0.75)), 2, H - 3))
        lash_patch = rgb[ly - 2:ly + 3, lx - 2:lx + 3].reshape(-1, 3).astype(np.float32)
        lum_l = lash_patch.mean(axis=-1)
        dark = lash_patch[lum_l <= np.percentile(lum_l, 25)]
        lash_rgb = np.median(dark, axis=0) if len(dark) > 0 else np.array([28, 20, 18])

        return (
            [round(float(c) / 255.0, 4) for c in skin_rgb],
            [round(float(c) / 255.0, 4) for c in lash_rgb],
        )

    final_eyes = []
    for idx, e in enumerate(eyes):
        # Clamp rx/ry to sensible anatomical ratios vs inter-eye distance
        rx = float(np.clip(e["rx"], inter_dist * 0.22, inter_dist * 0.34))
        ry = float(np.clip(e["ry"], rx * 0.38, rx * 0.56))
        skin_col, lash_col = sample_eye_colors(e["cx"], e["cy"], rx, ry)
        final_eyes.append({
            "id": "left" if idx == 0 else "right",
            "cx": round(float(e["cx"]), 2),
            "cy": round(float(e["cy"]), 2),
            "rx": round(rx, 2),
            "ry": round(ry, 2),
            "angle": round(angle_deg, 2),
            "arch": 0.48,
            "skinColor": skin_col,
            "lashColor": lash_col,
        })

    # Always derive tight, reliable face box from the detected eyes!
    mid_x = (final_eyes[0]["cx"] + final_eyes[1]["cx"]) * 0.5
    mid_y = (final_eyes[0]["cy"] + final_eyes[1]["cy"]) * 0.5
    face_cx = mid_x + ey_x * inter_dist * 0.22
    face_cy = mid_y + ey_y * inter_dist * 0.22
    face_r = inter_dist * 1.15
    tight_face_box = [
        face_cx - face_r, face_cy - face_r,
        face_cx + face_r, face_cy + face_r,
    ]

    head_pivot = {
        "cx": round(face_cx, 1),
        "cy": round(face_cy, 1),
        "radius": round(inter_dist * 2.4, 1),
    }

    return final_eyes, head_pivot, tight_face_box


def build_auto_masks(pil_img: Image.Image, rgb: np.ndarray, alpha: np.ndarray, bg_rgb: np.ndarray,
                     face_box, char_box, eyes):
    """
    Build clean, SEPARATED masks for Background vs Character:
      - bg_masks.png (RGBA):
          R = Background wind/flow (curtains, sky, foliage, drapes detected via Grounding-DINO + bright upper areas)
          G = Background emissive / window light
          B = Background shimmer
          A = 255
      - char_masks.png (RGBA):
          R = Character hair & flowing cloth sway (dark hair + sheer cloth, face cleanly excluded!)
          G = Character breathing zone (chest / torso centered below face inside character alpha)
          B = Character metallic gold / highlight shimmer
          A = Character emissive glow (glowing jewelry, magic eyes/accents)
    """
    H, W = rgb.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    lum = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0

    bg_bgr = cv2.cvtColor(bg_rgb, cv2.COLOR_RGB2BGR)
    bg_lum = cv2.cvtColor(bg_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0

    char_bin = (alpha > 0.25).astype(np.float32)

    # ---------------- BACKGROUND MASKS ----------------
    # Detect curtains / drapes / foliage / clouds / water in background
    # (Higher threshold + never force wind onto solid stone/marble columns!)
    bg_wind = np.zeros((H, W), dtype=np.float32)
    bg_dets = detect_objects(
        pil_img, "curtain. drape. foliage. leaves. clouds. water. tree.",
        box_threshold=0.28, text_threshold=0.24,
    )
    # Also detect rigid architectural columns/pillars/doors/props so we never bend stone, wood, or mushrooms like fabric
    arch_dets = detect_objects(
        pil_img, "marble column. stone pillar. wooden door. wall. mushroom. tree trunk. rock. chair. table. furniture. building.",
        box_threshold=0.25, text_threshold=0.22,
    )
    arch_excl = np.zeros((H, W), dtype=np.float32)
    for ad in arch_dets[:6]:
        try:
            am = segment_with_sam2(pil_img, ad["box"])
            if float(am.mean()) < 0.70:
                arch_excl = np.maximum(arch_excl, am)
                continue
        except Exception:
            pass
        ax1, ay1, ax2, ay2 = [int(round(v)) for v in ad["box"]]
        ax1, ay1 = max(0, ax1), max(0, ay1)
        ax2, ay2 = min(W, ax2), min(H, ay2)
        if ax2 > ax1 and ay2 > ay1:
            arch_excl[ay1:ay2, ax1:ax2] = 1.0
    if arch_excl.max() > 0:
        arch_excl = cv2.GaussianBlur(arch_excl, (25, 25), 0)

    for d in bg_dets[:3]:
        m = segment_with_sam2(pil_img, d["box"])
        bg_wind = np.maximum(bg_wind, m)

    if bg_wind.max() >= 0.1:
        bg_wind = np.clip(bg_wind * (1.0 - arch_excl * 0.92) * np.clip((bg_lum - 0.08) * 3.0, 0.0, 1.0), 0.0, 1.0)
    bg_wind = cv2.GaussianBlur(bg_wind, (19, 19), 0)

    # Background bright light source (for volumetric sunbeams / ambient bloom)
    bg_light = np.clip((bg_lum - 0.62) * 3.0, 0.0, 1.0) * np.clip((0.72 - yy / H) * 2.2, 0.0, 1.0)
    bg_light = cv2.GaussianBlur(bg_light, (25, 25), 0)

    bg_masks = np.stack([
        np.clip(bg_wind * 255, 0, 255),
        np.clip(bg_light * 255, 0, 255),
        np.zeros((H, W), dtype=np.float32),
        np.full((H, W), 255, dtype=np.float32),
    ], axis=-1).astype(np.uint8)

    # ---------------- CHARACTER MASKS & SEMANTIC SUB-LAYERS (char_parts.png) ----------------
    # 1A. Hair ONLY (for agile Physics3 hair pendulum chain!)
    hair_only = np.zeros((H, W), dtype=np.float32)
    char_area = max(1.0, float((char_bin > 0.5).sum()))
    hair_dets = detect_objects(
        pil_img, "hair. braid. bangs. ponytail.",
        box_threshold=0.20, text_threshold=0.18,
    )
    for d in hair_dets[:3]:
        m = segment_with_sam2(pil_img, d["box"])
        # Guard: never accept a SAM2 mask that accidentally grabbed >60% of the entire character body!
        if float(((m > 0.5) & (char_bin > 0.5)).sum()) <= char_area * 0.62:
            hair_only = np.maximum(hair_only, m)

    # 1B. Cape, Long Skirt & Loose Flowing Cloth ONLY (exclude tight corsets/bodices/tops!)
    cloth_only = np.zeros((H, W), dtype=np.float32)
    cloth_dets = detect_objects(
        pil_img, "cape. cloak. long skirt. drapery. ribbon. scarf. veil.",
        box_threshold=0.24, text_threshold=0.22,
    )
    for d in cloth_dets[:3]:
        m = segment_with_sam2(pil_img, d["box"])
        if float(((m > 0.5) & (char_bin > 0.5)).sum()) <= char_area * 0.55:
            cloth_only = np.maximum(cloth_only, m)

    # 1C. STRICT FULL-BODY HUMAN SKELETON & RIGID LIMB PROTECTION!
    # Never let cloth, hair, or chest breathing turn arms, sleeves, hands, knees, shins, feet, or weapons into rubber!
    rigid_excl = np.zeros((H, W), dtype=np.float32)
    arm_dets = detect_objects(
        pil_img, "arm. hand. fingers. elbow. wrist. shoulder. leg. knee. shin. foot. feet. sleeve. boot. weapon. sword.",
        box_threshold=0.22, text_threshold=0.20,
    )
    for d in arm_dets[:8]:
        m = segment_with_sam2(pil_img, d["box"])
        # Guard: reject whole-character masks (>55% of character area) so torso ribcage can still breathe naturally
        if float(((m > 0.5) & (char_bin > 0.5)).sum()) <= char_area * 0.55:
            rigid_excl = np.maximum(rigid_excl, m)

    # Dilate limb/prop exclusion generously (~26px safety buffer) so cloth/breath waves fade to 0 BEFORE reaching limbs!
    rigid_core = rigid_excl.copy()
    if rigid_excl.max() > 0.1:
        k_arm = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (53, 53))
        rigid_excl = cv2.dilate((rigid_excl > 0.25).astype(np.float32), k_arm, iterations=1)
        rigid_excl = cv2.GaussianBlur(rigid_excl, (31, 31), 0)
        rigid_core = cv2.GaussianBlur((rigid_core > 0.25).astype(np.float32), (25, 25), 0)

    # Always exclude face skin & arms/hands cleanly so cloth/hair sway NEVER distorts anatomy!
    face_excl = np.zeros((H, W), dtype=np.float32)
    if face_box is not None:
        fx1, fy1, fx2, fy2 = face_box
        fcx, fcy = (fx1 + fx2) * 0.5, (fy1 + fy2) * 0.5
        frx, fry = max(20.0, (fx2 - fx1) * 0.54), max(20.0, (fy2 - fy1) * 0.58)
        face_excl = np.exp(-0.5 * (((xx - fcx) / frx) ** 2 + ((yy - fcy) / fry) ** 2))
        hair_only = hair_only * (1.0 - np.clip(face_excl * 1.55, 0.0, 1.0))
        cloth_only = cloth_only * (1.0 - np.clip(face_excl * 1.75, 0.0, 1.0))

    # Strictly zero out cloth/hair warp over and around arms, hands, fingers & shoulders!
    safe_cloth = 1.0 - np.clip(rigid_excl * 1.35, 0.0, 1.0)
    cloth_only = np.clip(cloth_only * (1.0 - hair_only * 0.85) * safe_cloth, 0.0, 1.0)
    hair_only = np.clip(hair_only * (1.0 - np.clip(rigid_excl * 0.85, 0.0, 1.0)), 0.0, 1.0)

    hair_only = cv2.GaussianBlur(hair_only * char_bin, (11, 11), 0)
    cloth_only = cv2.GaussianBlur(cloth_only * char_bin, (15, 15), 0)
    if hair_only.max() > 0:
        hair_only = np.clip(hair_only / max(0.35, hair_only.max()), 0.0, 1.0)
    if cloth_only.max() > 0:
        cloth_only = np.clip(cloth_only / max(0.35, cloth_only.max()), 0.0, 1.0)

    # Combined flowing mask in char_masks.R (so Mask Brush edits still work seamlessly!)
    char_hair = np.maximum(hair_only, cloth_only)

    # 2. Breathing zone (G) — smooth ribcage/bust/torso region cleanly BELOW the neck/collarbone!
    cx1, cy1, cx2, cy2 = char_box
    cw, ch = cx2 - cx1, cy2 - cy1
    if face_box is not None:
        fcx, fcy = (face_box[0] + face_box[2]) * 0.5, (face_box[1] + face_box[3]) * 0.5
        fh = max(60.0, face_box[3] - face_box[1])
        bcx = (cx1 + cx2) * 0.5
        # Chest/bust sits ~0.68 face-heights below the chin (not on the neck!)
        chest_x = fcx * 0.58 + bcx * 0.42
        chest_y = float(np.clip(face_box[3] + fh * 0.68, face_box[3] + fh * 0.32, cy1 + ch * 0.72))
    else:
        chest_x = (cx1 + cx2) * 0.5
        chest_y = cy1 + ch * 0.52

    breath_rx = max(55.0, min(cw, ch) * 0.28)
    breath_ry = max(48.0, min(cw, ch) * 0.22)
    char_breath = np.exp(-0.5 * (((xx - chest_x) / breath_rx) ** 2 + ((yy - chest_y) / breath_ry) ** 2))
    # Exclude tight face box AND rigid arms/hands/knees/legs from breathing expansion so limbs never swell like rubber!
    if face_box is not None:
        char_breath = char_breath * (1.0 - np.clip(face_excl * 1.4, 0.0, 1.0))
    if rigid_core.max() > 0.05:
        char_breath = char_breath * (1.0 - np.clip(rigid_core * 1.15, 0.0, 1.0))
    char_breath = cv2.GaussianBlur(char_breath * char_bin, (25, 25), 0)
    if char_breath.max() > 0:
        char_breath = char_breath / char_breath.max()

    # 3. Gold / metallic shimmer (B) inside character (captures both rich gold & pale champagne/antique gold!)
    h_ch, s_ch, v_ch = hsv[:, :, 0].astype(np.float32), hsv[:, :, 1].astype(np.float32), hsv[:, :, 2].astype(np.float32)
    r_f, g_f, b_f = rgb[:, :, 0].astype(np.float32), rgb[:, :, 1].astype(np.float32), rgb[:, :, 2].astype(np.float32)
    is_rich_gold = (h_ch >= 12) & (h_ch <= 38) & (s_ch >= 62) & (v_ch >= 115) & ((r_f - b_f) >= 26)
    # High-contrast metallic specular highlights in warm gold tones (crowns, chains, embroidery)
    lap = np.abs(cv2.Laplacian(lum, cv2.CV_32F, ksize=3))
    is_champagne_gold = (h_ch >= 12) & (h_ch <= 36) & (s_ch >= 38) & (v_ch >= 145) & (lap > 0.06) & ((r_f - b_f) >= 18)
    is_gold = (is_rich_gold | is_champagne_gold).astype(np.float32)
    if face_box is not None:
        # Exclude face skin (keep laurel crown above forehead!)
        skin_excl = np.exp(-0.5 * (((xx - fcx) / (frx * 0.85)) ** 2 + ((yy - (fcy + fry * 0.15)) / (fry * 0.78)) ** 2))
        is_gold = is_gold * (1.0 - np.clip(skin_excl * 1.4, 0.0, 1.0))
    char_gold = cv2.GaussianBlur(is_gold * char_bin, (7, 7), 0)
    if char_gold.max() > 0:
        char_gold = np.clip(char_gold / (char_gold.max() * 0.58), 0.0, 1.0)

    # 4. Emissive / glowing accents on character (A) — vivid high-saturation neon/emerald/cyan/magenta gems & jewelry
    is_vivid_glow = (
        (((h_ch >= 38) & (h_ch <= 95)) | ((h_ch >= 95) & (h_ch <= 155)))
        & (s_ch >= 120)
        & (v_ch >= 100)
    ).astype(np.float32)
    char_emissive = cv2.GaussianBlur(is_vivid_glow * char_bin, (7, 7), 0)
    if char_emissive.max() > 0:
        char_emissive = np.clip(char_emissive / (char_emissive.max() * 0.6), 0.0, 1.0)

    # Auto-detect glowing earrings / neck pendants for pendulum physics (STRICTLY near head/ears/neck — NEVER on eyes, hands, rings, or sleeves!)
    pins = []
    em_u8 = (char_emissive > 0.35).astype(np.uint8) * 255
    num_labels, _, stats, centroids = cv2.connectedComponentsWithStats(em_u8)
    pin_cands = []
    if face_box is not None:
        fx1, fy1, fx2, fy2 = [float(v) for v in face_box]
        fw_p, fh_p = max(24.0, fx2 - fx1), max(24.0, fy2 - fy1)
        fcx_p, fcy_p = (fx1 + fx2) * 0.5, (fy1 + fy2) * 0.5
        jewelry_x0, jewelry_x1 = fcx_p - fw_p * 1.35, fcx_p + fw_p * 1.35
        jewelry_y0, jewelry_y1 = fy1 - fh_p * 0.35, fy2 + fh_p * 1.05
    else:
        jewelry_x0, jewelry_x1 = cx1 + cw * 0.15, cx2 - cw * 0.15
        jewelry_y0, jewelry_y1 = cy1, cy1 + ch * 0.52

    for i in range(1, num_labels):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if 24 <= area <= 1800:
            px, py = float(centroids[i][0]), float(centroids[i][1])
            ix_p, iy_p = int(np.clip(round(px), 0, W - 1)), int(np.clip(round(py), 0, H - 1))
            if not (jewelry_x0 <= px <= jewelry_x1 and jewelry_y0 <= py <= jewelry_y1):
                continue
            if rigid_core[iy_p, ix_p] > 0.25:
                continue
            # Skip glowing eyes inside faceBox so eyeballs never swing like earrings!
            if face_box is not None:
                fx1, fy1, fx2, fy2 = face_box
                if (fx1 + (fx2 - fx1) * 0.12) <= px <= (fx2 - (fx2 - fx1) * 0.12) and (fy1 + (fy2 - fy1) * 0.12) <= py <= (fy2 - (fy2 - fy1) * 0.12):
                    continue
            pin_cands.append((area, px, py))
    pin_cands.sort(key=lambda item: -item[0])
    for area, px, py in pin_cands[:4]:
        pins.append({
            "id": f"pin_{len(pins) + 1}",
            "name": f"Bijou {len(pins) + 1}",
            "type": "pendulum",
            "pivotX": round(px - 2.0, 1),
            "pivotY": round(py - 12.0, 1),
            "x": round(px, 1),
            "y": round(py, 1),
            "radius": round(max(16.0, math.sqrt(area) * 1.35), 1),
            "strength": 1.0,
        })

    # Semantic Sub-Layer Map (char_parts.png):
    #   R = Hair locks (agile Physics3 hair chain)
    #   G = Cape / Skirt / Flowing cloth (heavy Physics3 cloth S-wave chain)
    #   B = Upper Body / Shoulders (Body -> Neck -> Head kinematic follow, limbs excluded!)
    #   A = 255
    body_top = (face_box[3] if face_box else cy1 + ch * 0.22)
    upper_body = np.clip((yy - (body_top - ch * 0.04)) / max(24.0, ch * 0.12), 0.0, 1.0) \
               * np.clip((cy1 + ch * 0.72 - yy) / max(32.0, ch * 0.22), 0.0, 1.0) * char_bin
    if rigid_core.max() > 0.05:
        upper_body = upper_body * (1.0 - np.clip(rigid_core * 0.85, 0.0, 1.0))
    upper_body = cv2.GaussianBlur(upper_body, (21, 21), 0)

    char_parts = np.stack([
        np.clip(hair_only * 255, 0, 255),
        np.clip(cloth_only * 255, 0, 255),
        np.clip(upper_body * 255, 0, 255),
        np.full((H, W), 255, dtype=np.float32),
    ], axis=-1).astype(np.uint8)

    char_masks = np.stack([
        np.clip(char_hair * 255, 0, 255),
        np.clip(char_breath * 255, 0, 255),
        np.clip(char_gold * 255, 0, 255),
        np.clip(char_emissive * 255, 0, 255),
    ], axis=-1).astype(np.uint8)

    chest_pivot = {"cx": round(float(chest_x), 1), "cy": round(float(chest_y), 1)}
    return bg_masks, char_masks, char_parts, chest_pivot, pins


def generate_closed_eyes_texture(rgb_in: np.ndarray, eyes: list) -> np.ndarray:
    """
    Creates an artist-grade, photorealistic/painterly closed-eye texture (eyes_closed.png)
    by pulling the character's REAL upper eyelid skin, smoky eyeshadow, and under-eye
    shading smoothly over the eye opening via bicubic remap — preserving 100% of the
    original brushstrokes, makeup, and lighting — then adding soft feathered lashes along
    the natural anatomical closed seam (zero flat plastic patch, zero cartoon swoosh!).
    """
    H, W = rgb_in.shape[:2]
    out = rgb_in.astype(np.float32).copy()

    for eye in eyes:
        cx, cy = float(eye["cx"]), float(eye["cy"])
        rx, ry = float(eye["rx"]), float(eye["ry"])
        ang = math.radians(float(eye.get("angle", 0.0)))
        cos_a, sin_a = math.cos(ang), math.sin(ang)
        ex_x, ex_y = cos_a, sin_a
        ey_x, ey_y = -sin_a, cos_a

        pad = int(max(rx, ry) * 3.2) + 12
        x0 = max(0, int(round(cx)) - pad)
        y0 = max(0, int(round(cy)) - pad)
        x1 = min(W, int(round(cx)) + pad)
        y1 = min(H, int(round(cy)) + pad)
        pw, ph = x1 - x0, y1 - y0
        if pw < 10 or ph < 10:
            continue

        patch = rgb_in[y0:y1, x0:x1].copy()
        lcx, lcy = cx - x0, cy - y0

        yy, xx = np.mgrid[0:ph, 0:pw].astype(np.float32)
        dx, dy = xx - lcx, yy - lcy
        lx = dx * ex_x + dy * ex_y
        ly = dx * ey_x + dy * ey_y

        u = np.clip(lx / (rx * 1.12), -1.0, 1.0)
        arch = np.maximum(0.0, 1.0 - u * u)

        # Natural anatomical curves (NO exaggerated cartoon upturned wing!)
        y_top = -ry * 0.88 * (arch ** 0.72)
        y_bot =  ry * 0.72 * (arch ** 0.78)
        y_seam = ry * 0.16 * (arch ** 0.80)

        # Vertical source coordinates for true upper-lid & lower-lid texture pull
        y_upper_anchor = y_top - ry * 1.25
        y_lower_anchor = y_bot + ry * 0.95

        src_ly = ly.copy()
        in_x = np.abs(lx) < rx * 1.12

        # 1. Stretch REAL upper eyelid (skin + eyeshadow + crease) smoothly DOWN to y_seam
        upper_zone = in_x & (ly >= y_upper_anchor) & (ly <= y_seam)
        t_up = np.clip((ly - y_upper_anchor) / np.maximum(1.5, y_seam - y_upper_anchor), 0.0, 1.0)
        # Non-linear ease keeps upper brow/crease anchored and stretches lower lid skin smoothly
        src_up = y_upper_anchor + (t_up ** 0.88) * (y_top - ry * 0.10 - y_upper_anchor)
        src_ly = np.where(upper_zone, src_up, src_ly)

        # 2. Gently pull REAL lower eyelid skin UP to meet y_seam
        lower_zone = in_x & (ly > y_seam) & (ly <= y_lower_anchor)
        t_lo = np.clip((ly - y_seam) / np.maximum(1.5, y_lower_anchor - y_seam), 0.0, 1.0)
        src_lo = (y_bot + ry * 0.10) + (t_lo ** 1.10) * (y_lower_anchor - (y_bot + ry * 0.10))
        src_ly = np.where(lower_zone, src_lo, src_ly)

        # Smooth horizontal feathering near the eye corners so corners stay crisp & natural
        corner_w = np.clip(1.0 - np.maximum(0.0, (np.abs(lx) - rx * 0.78) / (rx * 0.34)), 0.0, 1.0)
        corner_w = corner_w * corner_w * (3.0 - 2.0 * corner_w)
        src_ly = ly * (1.0 - corner_w) + src_ly * corner_w

        # Convert back from rotated eye-space (lx, src_ly) to patch pixel coords
        map_x = (lcx + lx * ex_x + src_ly * ey_x).astype(np.float32)
        map_y = (lcy + lx * ex_y + src_ly * ey_y).astype(np.float32)
        warped = cv2.remap(patch, map_x, map_y, interpolation=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)

        # Sample the artist's ACTUAL dark lash/eyeliner color from the upper rim of this eye
        lash_sample_mask = (np.abs(lx) <= rx * 0.75) & (ly >= y_top - ry * 0.25) & (ly <= y_top + ry * 0.35)
        if np.sum(lash_sample_mask) >= 6:
            lpx = patch[lash_sample_mask].astype(np.float32)
            llum = lpx.mean(axis=-1)
            dark_px = lpx[llum <= np.percentile(llum, 22)]
            real_lash_col = np.median(dark_px, axis=0) if len(dark_px) > 0 else np.array([28.0, 18.0, 16.0])
        else:
            real_lash_col = np.array([28.0, 18.0, 16.0])
        # Keep lash color deep & painterly (never harsh pure #000000 black)
        real_lash_col = np.clip(real_lash_col * 0.78, 12.0, 62.0)

        # 4x supersampled soft painterly closed lash line + smoky shadow (NO sharp vector line!)
        S = 4
        hi = cv2.resize(np.clip(warped, 0, 255).astype(np.uint8), (pw * S, ph * S), interpolation=cv2.INTER_CUBIC).astype(np.float32)
        yy4, xx4 = np.mgrid[0:ph * S, 0:pw * S].astype(np.float32)
        dx4 = (xx4 / S) - lcx
        dy4 = (yy4 / S) - lcy
        lx4 = dx4 * ex_x + dy4 * ex_y
        ly4 = dx4 * ey_x + dy4 * ey_y

        u4 = lx4 / (rx * 0.98)
        in_span = np.clip(1.0 - np.maximum(0.0, (np.abs(u4) - 0.82) / 0.20), 0.0, 1.0)
        in_span = in_span * in_span * (3.0 - 2.0 * in_span)
        arch4 = np.maximum(0.0, 1.0 - np.clip(u4, -1.0, 1.0) ** 2)
        y_seam4 = ry * 0.16 * (arch4 ** 0.80)

        outer_sign = -1.0 if eye.get("id") == "left" else 1.0
        dist_seam = ly4 - y_seam4

        # Soft smoky upper lash shadow (blends upper lid seamlessly into the lash line)
        smoky_upper = np.exp(-((dist_seam + ry * 0.12) / (ry * 0.36)) ** 2) * in_span * 0.34
        hi = hi * (1.0 - smoky_upper[..., None]) + (real_lash_col * 1.35) * smoky_upper[..., None]

        # Subtle soft cast shadow just below the closed lashes
        under_shadow = np.exp(-((dist_seam - ry * 0.16) / (ry * 0.28)) ** 2) * (dist_seam > 0) * in_span * 0.24
        hi = hi * (1.0 - under_shadow[..., None]) + (real_lash_col * 1.45) * under_shadow[..., None]

        # Soft, feathered painterly lash core (slightly fuller toward outer corner, zero hard edge)
        lash_sigma = (0.55 + 0.55 * (arch4 ** 0.55)) * (1.0 + 0.30 * np.clip(u4 * outer_sign, 0.0, 1.0)) * max(0.85, ry * 0.11)
        lash_alpha = np.exp(-0.5 * (dist_seam / np.maximum(0.45, lash_sigma)) ** 2) * in_span * 0.78
        hi = hi * (1.0 - lash_alpha[..., None]) + real_lash_col * lash_alpha[..., None]

        final_patch = cv2.resize(np.clip(hi, 0, 255).astype(np.uint8), (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32)

        # Seamless feathered blend back into the original face
        outer_mask = np.clip(1.0 - np.maximum(np.abs(lx) / (rx * 1.45), np.abs(ly) / (ry * 1.75)), 0.0, 1.0)
        outer_mask = cv2.GaussianBlur(outer_mask, (7, 7), 0)
        outer_mask = np.clip(outer_mask * 2.2, 0.0, 1.0)
        out[y0:y1, x0:x1] = out[y0:y1, x0:x1] * (1.0 - outer_mask[..., None]) + final_patch * outer_mask[..., None]

    return np.clip(out, 0, 255).astype(np.uint8)


def detect_gesture_pivots(pil_img: Image.Image, char_box, face_box):
    """Detect confident hand/wrist for subtle idle hand gestures (never invent a fake limb pivot when no hand is visible!)."""
    W, H = pil_img.size
    img_area = max(1.0, float(W * H))
    hand_dets = detect_objects(pil_img, "hand.", box_threshold=0.34, text_threshold=0.26)
    valid_hands = [
        d for d in hand_dets
        if ((d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1])) <= img_area * 0.16
    ]
    if valid_hands:
        bx1, by1, bx2, by2 = valid_hands[0]["box"]
        return {
            "cx": round((bx1 + bx2) * 0.5, 1),
            "cy": round((by1 + by2) * 0.5, 1),
            "radius": round(max(32.0, min(max(W, H) * 0.09, max(bx2 - bx1, by2 - by1) * 0.75)), 1),
            "detected": True,
        }
    cx1, cy1, cx2, cy2 = char_box
    return {
        "cx": round(cx1 + (cx2 - cx1) * 0.15, 1),
        "cy": round(cy1 + (cy2 - cy1) * 0.80, 1),
        "radius": 0.0,
        "detected": False,
    }


def build_initial_studio_settings(
    rgb: np.ndarray,
    bg_rgb: np.ndarray,
    alpha: np.ndarray,
    bg_masks: np.ndarray,
    char_masks: np.ndarray,
    char_parts: np.ndarray,
    hand_pivot: dict,
) -> dict:
    """
    Calibrate clean, anatomically safe, contrast-preserving initial Studio settings for a newly imported illustration:
      - sparkle = 0.0 (no kitschy 4-point star glints by default; relies on targeted directional shine)
      - handGesture = 0.0 by default so human limbs/wrists stay 100% rigid until the user places an articulated hand
      - capeWind enabled gently ONLY if loose flowing cape/skirt was genuinely segmented in char_parts.G
      - sunOriginX & subtle atmosphere matched to the actual scene lighting!
    """
    H, W = bg_rgb.shape[:2]
    upper_bg = bg_rgb[: max(16, int(H * 0.65)), :, :].astype(np.float32)
    bg_luma = (0.299 * upper_bg[:, :, 0] + 0.587 * upper_bg[:, :, 1] + 0.114 * upper_bg[:, :, 2]) / 255.0
    hi_thr = float(np.percentile(bg_luma, 88))
    hi_mask = bg_luma >= max(0.35, hi_thr)
    if int(hi_mask.sum()) >= 50:
        xs_hi = np.where(hi_mask)[1]
        sun_origin_x = round(float(np.clip(np.median(xs_hi) / max(1.0, float(W)), 0.06, 0.94)), 2)
    else:
        sun_origin_x = 0.82

    mean_luma = float(bg_luma.mean())
    warmth = float((upper_bg[:, :, 0].mean() - upper_bg[:, :, 2].mean()) / 255.0)
    char_area = max(1.0, float((alpha > 0.25).sum()))
    cloth_cov = float((char_parts[:, :, 1] > 64).sum()) / char_area
    gold_cov = float((char_masks[:, :, 2] > 64).sum()) / char_area
    emissive_cov = float((char_masks[:, :, 3] > 64).sum()) / char_area
    bg_wind_cov = float((bg_masks[:, :, 0] > 48).mean())

    if warmth > 0.065 and mean_luma > 0.26:
        fx_theme, accent = "temple", "gold"
    elif warmth < -0.045:
        fx_theme, accent = "mystic", "ice"
    else:
        fx_theme, accent = "sakura", ("gold" if gold_cov > emissive_cov else "emerald")

    return {
        "charParallax": 0.42,
        "bgParallax": 0.38,
        "layerSep": 0.15,
        "contactShadow": 0.22,
        "edgeSoftness": 0.75,
        "eyeGlow": 0.24,
        "breath": 0.78,
        "chestSwell": 0.70,
        "chestPhysics": 0.28,
        "breathSpeed": 0.84,
        "handGesture": 0.0,
        "bodySway": 0.18,
        "charHair": 0.82,
        "hairFlowAmp": 0.95,
        "hairFlowSpeed": 0.88,
        "hairTurbulence": 0.58,
        "hairSheen": 0.24,
        "capeWind": 0.45 if cloth_cov >= 0.035 else 0.0,
        "physics3": 0.30,
        "neckShadow": 0.0,
        "rimLight": 0.0,
        "emissive": round(0.45 if emissive_cov >= 0.002 else 0.22, 2),
        "accentColor": accent,
        "gold": round(0.48 if gold_cov >= 0.003 else 0.24, 2),
        "sparkle": 0.0,
        "shine": 0.34,
        "shineSpeed": 0.82,
        "lightPreset": "none",
        "relightAmp": 0.0,
        "specAmp": 0.25,
        "bgWind": round(0.65 if bg_wind_cov >= 0.02 else 0.25, 2),
        "bgFlowAmp": 0.80,
        "bgFlowSpeed": 0.78,
        "bgFlowRipples": 0.65,
        "bgBlur": 0.10,
        "bgBokeh": 0.28,
        "fxTheme": fx_theme,
        "sunbeams": round(0.45 if hi_thr >= 0.55 else 0.24, 2),
        "sunOriginX": sun_origin_x,
        "mist": round(0.65 if mean_luma < 0.25 else 0.38, 2),
        "dust": 0.65,
        "butterflies": 0.0,
        "embers": 0.0,
        "bubbles": 0.0,
        "bgExposure": 1.0,
        "autoBlink": True,
        "aliveGaze": True,
        "mouseTrack": True,
        "idleDrift": True,
        "audioDemo": False,
        "puppetMeshLBS": True,
    }


def process_image(image_path: str, out_dir: str, progress_cb=None, use_forge_inpaint: bool = False):
    """Full RTX AI pipeline: source image -> clean separated BG, Character RGBA, Depth, Masks, Eye Rig."""
    t0 = time.time()
    os.makedirs(out_dir, exist_ok=True)

    def report(step, pct):
        _log(f"[{pct}%] {step}")
        if progress_cb:
            progress_cb(step, pct)

    report("Chargement de l'image...", 5)
    pil_img = Image.open(image_path).convert("RGB")
    # Preserve full native resolution up to 4K UHD (3840px max side) — only downscale >4K images!
    if max(pil_img.size) > 3840:
        ratio = 3840.0 / max(pil_img.size)
        pil_img = pil_img.resize(
            (int(round(pil_img.width * ratio)), int(round(pil_img.height * ratio))),
            Image.LANCZOS,
        )
    W, H = pil_img.size
    rgb = np.array(pil_img)
    pil_img.save(os.path.join(out_dir, "source.jpg"), quality=96)
    scene_png = os.path.join(out_dir, "scene.png")
    if not os.path.isfile(scene_png) or os.path.abspath(image_path) != os.path.abspath(scene_png):
        pil_img.save(scene_png)

    # 0. Anime Scene Inventory (WD14 + ADetailer YOLO) for zero false-positive masks & sharper anime eyes/hands
    report("Inventaire anime (WD14 + détecteurs YOLO)...", 14)
    anime_inv = _run_anime_inventory(rgb)

    # 0b. Pre-compute Depth-Anything-V2-Large BEFORE segmentation so SAM 2.1 NEVER inverts dark chiaroscuro scenes!
    report("Analyse profondeur 3D (Depth-Anything-V2)...", 20)
    depth_full = estimate_depth(pil_img)

    # 1-2. SAM 3 / Depth-Guided SAM 2.1 Whole-Character Segmentation (hair + skin + clothes + jewelry!)
    report("Segmentation complète du personnage (IA guidée par profondeur)...", 32)
    guard_face = anime_inv["faces"][0] if anime_inv.get("faces") else None
    sam_mask = segment_character_sam3(pil_img, depth_map=depth_full, face_box=guard_face)
    ys_m, xs_m = np.where(sam_mask > 0.5)
    if len(xs_m) > 50:
        char_box = [float(xs_m.min()), float(ys_m.min()), float(xs_m.max()), float(ys_m.max())]
    else:
        char_dets = detect_objects(
            pil_img, "woman. girl. man. person. anime character.",
            box_threshold=0.22, text_threshold=0.20,
        )
        if char_dets:
            best = max(char_dets[:3], key=lambda d: (d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1]) * d["score"])
            char_box = best["box"]
        else:
            char_box = [W * 0.1, H * 0.1, W * 0.9, H * 0.95]
        sam_mask = segment_with_sam2(pil_img, char_box)

    # 3. ViTMatte Hair-Strand Alpha Matting
    _release_model("sam3")
    _release_model("sam2")
    report("Détourage fin des cheveux & contours (ViTMatte)...", 48)
    alpha = refine_alpha_vitmatte(pil_img, sam_mask)
    _release_model("vitmatte")

    # Save razor-sharp decontaminated RGBA character with RGB edge bleed (zero WebGL fringe!)
    char_rgba = decontaminate_foreground(rgb, alpha)
    Image.fromarray(char_rgba, "RGBA").save(os.path.join(out_dir, "character.png"))

    # 4. Reconstruct Clean Background Behind Character (Big-LaMa Neural Inpainting + optional Forge/Anima pass)
    report("Reconstitution neurale du décor (Big-LaMa GPU)...", 64)
    bg_rgb = inpaint_background(rgb, alpha)
    _release_model("lama")
    forge_used = False
    if use_forge_inpaint:
        report("Affinage du décor par diffusion locale (Forge/Anima)...", 70)
        bg_rgb, forge_used = refine_background_with_forge(rgb, bg_rgb, alpha)
    bg_pil = Image.fromarray(bg_rgb, "RGB")
    bg_pil.save(os.path.join(out_dir, "background.png"))

    # 5. Depth-Anything-V2-Large on background aligned onto depth_full (UNIFIED DEPTH SCALE!)
    report("Alignement profondeur 3D décor/perso...", 76)
    depth_bg_raw = estimate_depth(bg_pil)
    _release_model("depth")
    # Align depth_bg onto depth_full's exact scale over non-character background pixels so contact seams
    # (feet on floor, body on sofa) share the EXACT same depth and never tear apart during parallax!
    bg_valid = (alpha < 0.05)
    if int(bg_valid.sum()) > 500:
        f_lo, f_hi = np.percentile(depth_full[bg_valid], [10, 90])
        b_lo, b_hi = np.percentile(depth_bg_raw[bg_valid], [10, 90])
        scale_d = (f_hi - f_lo) / max(0.05, b_hi - b_lo)
        depth_bg = np.clip((depth_bg_raw - b_lo) * scale_d + f_lo, 0.0, 1.0).astype(np.float32)
    else:
        depth_bg = depth_bg_raw
    # Smooth slightly so 2.5D parallax stays silky (resolution-aware for 1080p / 2K / 4K)
    k_bg = max(15, int(round(15 * (max(W, H) / 1920.0)))) | 1
    k_ch = max(11, int(round(11 * (max(W, H) / 1920.0)))) | 1
    depth_bg_u8 = np.clip(cv2.GaussianBlur(depth_bg, (k_bg, k_bg), 0) * 255, 0, 255).astype(np.uint8)
    depth_char_u8 = np.clip(cv2.GaussianBlur(depth_full, (k_ch, k_ch), 0) * 255, 0, 255).astype(np.uint8)
    Image.fromarray(depth_bg_u8, "L").save(os.path.join(out_dir, "depth_bg.png"))
    Image.fromarray(depth_char_u8, "L").save(os.path.join(out_dir, "depth_char.png"))

    # 6. Auto-detect Eyes, Full LivePortrait 3D Neural Face Rig (Blink + Expressions + 3D Head Pose) & Masks
    report("Génération neurale LivePortrait 3D (Yeux, Sourire, Tête 3D)...", 84)
    eyes, head_pivot, face_box = detect_eye_rig(pil_img, rgb, char_box)
    # Use YOLO anime eye boxes from inventaire.py if GDINO fell back or missed stylized anime eyes
    if anime_inv.get("eyes") and len(anime_inv["eyes"]) >= 2 and (not eyes or all(e.get("estimated") for e in eyes)):
        y_eyes = sorted(anime_inv["eyes"][:2], key=lambda b: (b[0] + b[2]) * 0.5)
        eyes = [
            {
                "id": "left" if idx == 0 else "right",
                "cx": round((b[0] + b[2]) * 0.5, 1),
                "cy": round((b[1] + b[3]) * 0.5, 1),
                "rx": round(max(12.0, (b[2] - b[0]) * 0.52), 1),
                "ry": round(max(8.0, (b[3] - b[1]) * 0.52), 1),
                "angle": 0.0,
            }
            for idx, b in enumerate(y_eyes)
        ]
    if not face_box and anime_inv.get("faces"):
        face_box = anime_inv["faces"][0]
    blink_atlas_meta = None
    expr_atlas_meta = None
    pose_atlas_meta = None
    try:
        import liveportrait_engine
        lp_res = liveportrait_engine.generate_liveportrait_face_rig(
            rgb, eyes, face_box=face_box, alpha=alpha
        )
        Image.fromarray(lp_res["eyes_closed"], "RGB").save(os.path.join(out_dir, "eyes_closed.png"))
        Image.fromarray(lp_res["blink_atlas"], "RGB").save(os.path.join(out_dir, "eyes_blink_atlas.png"))
        Image.fromarray(lp_res["expr_atlas"], "RGB").save(os.path.join(out_dir, "face_expr_atlas.png"))
        Image.fromarray(lp_res["pose_atlas"], "RGB").save(os.path.join(out_dir, "face_pose_atlas.png"))
        blink_atlas_meta = lp_res["blink_meta"]
        expr_atlas_meta = lp_res["expr_meta"]
        pose_atlas_meta = lp_res["pose_meta"]
    except Exception as lp_err:
        print(f"[Pipeline] LivePortrait fallback ({lp_err}); using texture-pull closed eyes.")
        eyes_closed_rgb = generate_closed_eyes_texture(char_rgba[:, :, :3], eyes)
        Image.fromarray(eyes_closed_rgb, "RGB").save(os.path.join(out_dir, "eyes_closed.png"))

    hand_pivot = detect_gesture_pivots(pil_img, char_box, face_box)
    bg_masks, char_masks, char_parts, chest_pivot, pins = build_auto_masks(
        pil_img, rgb, alpha, bg_rgb, face_box, char_box, eyes
    )
    # Protect YOLO-detected anime hands from hair/cloth wind warping
    for hb in anime_inv.get("hands", []):
        hx1, hy1, hx2, hy2 = [max(0, int(round(v))) for v in hb]
        hx2, hy2 = min(W, hx2), min(H, hy2)
        if hx2 > hx1 and hy2 > hy1:
            char_masks[hy1:hy2, hx1:hx2, 0] = 0
            char_parts[hy1:hy2, hx1:hx2, 0] = 0
    Image.fromarray(bg_masks, "RGBA").save(os.path.join(out_dir, "bg_masks.png"))
    Image.fromarray(char_masks, "RGBA").save(os.path.join(out_dir, "char_masks.png"))
    Image.fromarray(char_parts, "RGBA").save(os.path.join(out_dir, "char_parts.png"))

    rig = {
        "version": 5,
        "width": W,
        "height": H,
        "eyes": eyes,
        "blinkAtlas": blink_atlas_meta,
        "exprAtlas": expr_atlas_meta,
        "poseAtlas": pose_atlas_meta,
        "headPivot": head_pivot,
        "chestPivot": {**chest_pivot, "radius": round(max(88.0 * (min(W, H) / 1080.0), min(char_box[2] - char_box[0], char_box[3] - char_box[1]) * 0.24), 1)},
        "handPivot": hand_pivot,
        "charBox": [round(float(v), 1) for v in char_box],
        "faceBox": [round(float(v), 1) for v in face_box] if face_box else None,
        "pins": pins,
        "customZones": [],
        "boneChains": [],
        "inventory": {
            "tags": anime_inv.get("tags", [])[:24],
            "hands": len(anime_inv.get("hands", [])),
            "faces": len(anime_inv.get("faces", [])),
            "forgeInpaint": forge_used,
        },
    }
    with open(os.path.join(out_dir, "rig.json"), "w", encoding="utf-8") as f:
        json.dump(rig, f, indent=2, ensure_ascii=False)

    # Save calibrated, anatomically safe initial Studio settings (standalone=False so Studio UI stays visible!)
    exp_settings_path = os.path.join(out_dir, "export_settings.json")
    if not os.path.isfile(exp_settings_path):
        init_settings = build_initial_studio_settings(
            rgb, bg_rgb, alpha, bg_masks, char_masks, char_parts, hand_pivot
        )
        with open(exp_settings_path, "w", encoding="utf-8") as f:
            json.dump(
                {"standalone": False, "title": os.path.basename(os.path.normpath(out_dir)), "settings": init_settings},
                f,
                indent=2,
                ensure_ascii=False,
            )

    # Start with a 100% clean neutral background flow map (never smear trees/mountains automatically!)
    # User paints 🌊 Flux strictly on water/waterfall/clouds or clicks Auto Eau / Auto Nuages when desired.
    try:
        import bg_flow
        bg_flow.make_empty_bg_flow_map(out_dir)
    except Exception as bf_err:
        print(f"[Pipeline] bg_flow optional skip: {bf_err}")

    release_all_models()

    elapsed = round(time.time() - t0, 1)
    report(f"Terminé en {elapsed}s sur {DEVICE.upper()} !", 100)
    return rig


if __name__ == "__main__":
    import sys
    kane_root = os.path.dirname(os.path.dirname(ANIM_ROOT))
    default_proj = os.path.join(os.environ.get("WEA_PROJETS", os.path.join(kane_root, "output", "animation")), "current")
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(default_proj, "source.jpg")
    out = sys.argv[2] if len(sys.argv) > 2 else default_proj
    rig = process_image(src, out)
    print(json.dumps(rig, indent=2))
