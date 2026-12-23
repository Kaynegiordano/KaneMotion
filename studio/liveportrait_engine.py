"""
LivePortrait 3D Neural Eye-Retargeting Engine for KaneMotion (Wallpaper Animation Studio).
Uses KwaiVGI/LivePortrait (PyTorch CUDA + landmark.onnx) to synthesize
photorealistic/painterly 4-stage neural blink keyframes (25%, 50%, 75%, 100%)
for ANY portrait or illustration, seamlessly color-matched & masked around
each eye socket so nose/lips/hair keep 100% original resolution!
"""

import os
import sys
import math
import numpy as np
import cv2
import torch

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.dirname(BASE_DIR)


def _resolve_lp_src():
    for cand in (
        os.path.join(APP_ROOT, "externes", "LivePortrait"),
        os.path.join(BASE_DIR, "liveportrait_src"),
    ):
        if os.path.isdir(os.path.join(cand, "src")):
            return cand
    return os.path.join(APP_ROOT, "externes", "LivePortrait")


def _resolve_lp_weights():
    for cand in (
        os.path.join(APP_ROOT, "models", "liveportrait", "liveportrait"),
        os.path.join(APP_ROOT, "models", "liveportrait"),
        os.path.join(BASE_DIR, "pretrained_weights", "liveportrait"),
    ):
        if os.path.isfile(os.path.join(cand, "landmark.onnx")):
            return cand
    return os.path.join(APP_ROOT, "models", "liveportrait", "liveportrait")


LP_SRC_DIR = _resolve_lp_src()
WEIGHTS_DIR = _resolve_lp_weights()

if LP_SRC_DIR not in sys.path:
    sys.path.insert(0, LP_SRC_DIR)

_LP_WRAPPER = None
_LMK_RUNNER = None


def release_models():
    """Libère les poids LivePortrait du GPU pour laisser la VRAM au Studio IA."""
    global _LP_WRAPPER, _LMK_RUNNER
    freed = _LP_WRAPPER is not None or _LMK_RUNNER is not None
    _LP_WRAPPER = None
    _LMK_RUNNER = None
    if freed:
        import gc
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def _get_engines():
    """Lazy-load LivePortrait PyTorch models on CUDA and 203-pt ONNX landmark runner."""
    global _LP_WRAPPER, _LMK_RUNNER
    if _LP_WRAPPER is not None and _LMK_RUNNER is not None:
        return _LP_WRAPPER, _LMK_RUNNER

    from src.config.inference_config import InferenceConfig
    from src.live_portrait_wrapper import LivePortraitWrapper
    from src.utils.human_landmark_runner import LandmarkRunner

    device_is_cuda = torch.cuda.is_available()
    cfg = InferenceConfig(
        flag_force_cpu=not device_is_cuda,
        flag_use_half_precision=device_is_cuda,
        flag_do_torch_compile=False,
        models_config=os.path.join(LP_SRC_DIR, "src", "config", "models.yaml"),
        checkpoint_F=os.path.join(WEIGHTS_DIR, "base_models", "appearance_feature_extractor.pth"),
        checkpoint_M=os.path.join(WEIGHTS_DIR, "base_models", "motion_extractor.pth"),
        checkpoint_W=os.path.join(WEIGHTS_DIR, "base_models", "warping_module.pth"),
        checkpoint_G=os.path.join(WEIGHTS_DIR, "base_models", "spade_generator.pth"),
        checkpoint_S=os.path.join(WEIGHTS_DIR, "retargeting_models", "stitching_retargeting_module.pth"),
    )
    print(f"[LivePortrait] Loading neural models on {'CUDA' if device_is_cuda else 'CPU'}...")
    _LP_WRAPPER = LivePortraitWrapper(inference_cfg=cfg)

    lmk_path = os.path.join(WEIGHTS_DIR, "landmark.onnx")
    # CPU provider is ultra-fast (~4ms) for tiny 224x224 landmark ONNX and avoids CUDA EP DLL issues on Windows
    _LMK_RUNNER = LandmarkRunner(ckpt_path=lmk_path, onnx_provider="cpu", dsize=224)
    return _LP_WRAPPER, _LMK_RUNNER


def _detect_203_landmarks(rgb: np.ndarray, face_box, eyes, lmk_runner):
    """Run 2-pass refined 203-point facial landmark detection around the detected face."""
    H, W = rgb.shape[:2]

    if eyes and len(eyes) >= 2:
        ex0, ey0 = float(eyes[0]["cx"]), float(eyes[0]["cy"])
        ex1, ey1 = float(eyes[1]["cx"]), float(eyes[1]["cy"])
        inter = max(20.0, math.hypot(ex1 - ex0, ey1 - ey0))
        fcx = (ex0 + ex1) * 0.5
        fcy = (ey0 + ey1) * 0.5 + inter * 0.28
        half = inter * 1.55
    elif face_box is not None:
        fx1, fy1, fx2, fy2 = face_box
        fcx = (fx1 + fx2) * 0.5
        fcy = (fy1 + fy2) * 0.5
        half = max(fx2 - fx1, fy2 - fy1) * 0.72
    else:
        fcx, fcy, half = W * 0.5, H * 0.35, min(W, H) * 0.25

    # Build a clean square crop around the face (padded with edge replication if near border)
    size = int(round(half * 2.0))
    x0 = int(round(fcx - half))
    y0 = int(round(fcy - half))
    pad_l = max(0, -x0)
    pad_t = max(0, -y0)
    pad_r = max(0, (x0 + size) - W)
    pad_b = max(0, (y0 + size) - H)

    src_x0 = max(0, x0)
    src_y0 = max(0, y0)
    src_x1 = min(W, x0 + size)
    src_y1 = min(H, y0 + size)
    crop = rgb[src_y0:src_y1, src_x0:src_x1]
    if pad_l or pad_t or pad_r or pad_b:
        crop = cv2.copyMakeBorder(crop, pad_t, pad_b, pad_l, pad_r, cv2.BORDER_REPLICATE)

    # Pass 1: coarse 203 landmarks on tight face crop
    lmk_local = lmk_runner.run(crop, lmk=None)
    lmk_full = lmk_local.copy()
    lmk_full[:, 0] += x0
    lmk_full[:, 1] += y0

    # Pass 2: official refined 203 landmarks using crop_image(scale=1.5)
    lmk_refined = lmk_runner.run(rgb, lmk=lmk_full)
    return lmk_refined


def _color_match_eye_region(gen_rgb: np.ndarray, ref_rgb: np.ndarray, ring_mask: np.ndarray) -> np.ndarray:
    """Match mean/std color of generated neural crop to original painting along eye perimeter."""
    out = gen_rgb.astype(np.float32).copy()
    valid = ring_mask > 0.25
    if np.sum(valid) < 20:
        return out
    for c in range(3):
        g_px = out[:, :, c][valid]
        r_px = ref_rgb[:, :, c].astype(np.float32)[valid]
        g_mean, g_std = float(g_px.mean()), max(4.0, float(g_px.std()))
        r_mean, r_std = float(r_px.mean()), max(4.0, float(r_px.std()))
        gain = np.clip(r_std / g_std, 0.85, 1.18)
        out[:, :, c] = (out[:, :, c] - g_mean) * gain + r_mean
    return np.clip(out, 0, 255)


def _prepare_upright_space(rgb_in: np.ndarray, eyes: list, face_box=None):
    """
    If the detected face is significantly tilted or reclining (|eye_angle| > 18 deg),
    rotate a generous square working canvas around the eye midpoint so LivePortrait
    and the 203-pt landmark ONNX detector run on a 100% upright face, then map
    every generated frame seamlessly back to original image coordinates in one warp.
    """
    H, W = rgb_in.shape[:2]
    if eyes and len(eyes) >= 2:
        ex0, ey0 = float(eyes[0]["cx"]), float(eyes[0]["cy"])
        ex1, ey1 = float(eyes[1]["cx"]), float(eyes[1]["cy"])
        inter = max(20.0, math.hypot(ex1 - ex0, ey1 - ey0))
        mid_x, mid_y = (ex0 + ex1) * 0.5, (ey0 + ey1) * 0.5
        eye_angle_deg = math.degrees(math.atan2(ey1 - ey0, ex1 - ex0))
    else:
        inter = min(W, H) * 0.08
        mid_x, mid_y = W * 0.5, H * 0.25
        eye_angle_deg = 0.0

    if abs(eye_angle_deg) <= 18.0:
        M_id = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        return {
            "rotated": False,
            "angle_deg": eye_angle_deg,
            "inter": inter,
            "mid_orig": (mid_x, mid_y),
            "mid_up": (mid_x, mid_y),
            "rgb_up": rgb_in,
            "eyes_up": eyes,
            "face_box_up": face_box,
            "M_orig_to_up": M_id,
            "M_up_to_orig": M_id,
        }

    # Build a generous upright square canvas centered at the eye midpoint
    S = int(round(max(640.0, inter * 8.5)))
    S = S + (S % 2)
    half_s = S * 0.5
    rad = math.radians(eye_angle_deg)
    c, s = math.cos(rad), math.sin(rad)

    # M_orig_to_up maps original (x, y) -> upright (u, v) where eye line is (+1, 0)
    M_o2u = np.array([
        [ c,  s, half_s - (mid_x * c + mid_y * s)],
        [-s,  c, half_s - (-mid_x * s + mid_y * c)],
        [0.0, 0.0, 1.0],
    ], dtype=np.float64)
    # Exact inverse M_up_to_orig maps upright (u, v) -> original (x, y)
    M_u2o = np.array([
        [ c, -s, mid_x - (half_s * c - half_s * s)],
        [ s,  c, mid_y - (half_s * s + half_s * c)],
        [0.0, 0.0, 1.0],
    ], dtype=np.float64)

    rgb_up = cv2.warpAffine(
        rgb_in, M_o2u[:2, :], (S, S),
        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE,
    )

    def _xform_pt(px, py, M):
        return float(M[0, 0] * px + M[0, 1] * py + M[0, 2]), float(M[1, 0] * px + M[1, 1] * py + M[1, 2])

    eyes_up = []
    for e in (eyes or []):
        ux, uy = _xform_pt(float(e["cx"]), float(e["cy"]), M_o2u)
        e_copy = dict(e)
        e_copy["cx"] = ux
        e_copy["cy"] = uy
        e_copy["angle"] = 0.0
        eyes_up.append(e_copy)

    face_box_up = None
    if face_box is not None:
        fx1, fy1, fx2, fy2 = [float(v) for v in face_box]
        corners = [_xform_pt(x, y, M_o2u) for x in (fx1, fx2) for y in (fy1, fy2)]
        us = [pt[0] for pt in corners]
        vs = [pt[1] for pt in corners]
        face_box_up = [min(us), min(vs), max(us), max(vs)]

    print(f"[LivePortrait] Rotating tilted face ({eye_angle_deg:+.1f} deg) to upright {S}x{S} canvas for clean neural synthesis")
    return {
        "rotated": True,
        "angle_deg": eye_angle_deg,
        "inter": inter,
        "mid_orig": (mid_x, mid_y),
        "mid_up": (half_s, half_s),
        "rgb_up": rgb_up,
        "eyes_up": eyes_up,
        "face_box_up": face_box_up,
        "M_orig_to_up": M_o2u,
        "M_up_to_orig": M_u2o,
    }


def _roi_from_upright_box(u0: float, v0: float, u1: float, v1: float, M_u2o: np.ndarray, W: int, H: int):
    """Map an upright ROI rectangle to an integer full-image bounding box [x0, y0, x1, y1]."""
    corners = [
        (M_u2o[0, 0] * u + M_u2o[0, 1] * v + M_u2o[0, 2],
         M_u2o[1, 0] * u + M_u2o[1, 1] * v + M_u2o[1, 2])
        for u in (u0, u1) for v in (v0, v1)
    ]
    xs = [pt[0] for pt in corners]
    ys = [pt[1] for pt in corners]
    x0 = max(0, int(math.floor(min(xs))))
    y0 = max(0, int(math.floor(min(ys))))
    x1 = min(W, int(math.ceil(max(xs))))
    y1 = min(H, int(math.ceil(max(ys))))
    return x0, y0, max(x0 + 2, x1), max(y0 + 2, y1)


def generate_liveportrait_blink_atlas(rgb_in: np.ndarray, eyes: list, face_box=None, num_frames: int = 4):
    """
    Generate a 4-stage neural LivePortrait blink atlas (25%, 52%, 78%, 100% closed)
    plus a full-resolution eyes_closed.png for backwards compatibility.

    Returns:
      - eyes_closed_full (H x W x 3 uint8): full-image closed-eyes frame
      - atlas_rgb (cropH x (cropW * num_frames) x 3 uint8): horizontal strip of neural blink frames
      - atlas_meta (dict): { x, y, w, h, frames } in full image coordinates
    """
    from src.utils.crop import crop_image, _transform_pts
    from src.utils.retargeting_utils import calc_eye_close_ratio

    lp, lmk_runner = _get_engines()
    H, W = rgb_in.shape[:2]

    # 1. Upright alignment for tilted/reclining faces + 203 facial landmarks
    up = _prepare_upright_space(rgb_in, eyes, face_box)
    rgb_up = up["rgb_up"]
    M_u2o = up["M_up_to_orig"]
    inter = up["inter"]
    mu, mv = up["mid_up"]

    lmk_up = _detect_203_landmarks(rgb_up, up["face_box_up"], up["eyes_up"], lmk_runner)
    crop_dct = crop_image(rgb_up, lmk_up, dsize=512, scale=2.3, vy_ratio=-0.125)
    img_crop_512 = crop_dct["img_crop"]
    img_crop_256 = cv2.resize(img_crop_512, (256, 256), interpolation=cv2.INTER_AREA)
    lmk_crop = _transform_pts(lmk_up, M=crop_dct["M_o2c"])
    M_c2o_full = M_u2o @ crop_dct["M_c2o"]

    # 2. Extract 3D appearance feature volume & canonical implicit keypoints ONCE
    I_s = lp.prepare_source(img_crop_256)
    x_s_info = lp.get_kp_info(I_s, flag_refine_info=True)
    f_s = lp.extract_feature_3d(I_s)
    x_s = lp.transform_keypoint(x_s_info)

    # Measure current source eye openness ratio (typical open eye ~0.30..0.52)
    c_s_eyes = calc_eye_close_ratio(lmk_crop[None])  # shape (1, 2)
    src_ratio = float(np.mean(c_s_eyes))
    print(f"[LivePortrait] Detected source eye openness ratio: {src_ratio:.3f} (L={c_s_eyes[0,0]:.3f}, R={c_s_eyes[0,1]:.3f})")

    # Build tight face-patch ROI in full image coords for the WebGL blink atlas
    if eyes and len(eyes) >= 2:
        ax0, ay0, ax1, ay1 = _roi_from_upright_box(
            mu - inter * 1.15, mv - inter * 0.72,
            mu + inter * 1.15, mv + inter * 0.72,
            M_u2o, W, H,
        )
    else:
        ax0, ay0, ax1, ay1 = 0, 0, W, H

    aw, ah = ax1 - ax0, ay1 - ay0
    ref_roi = rgb_in[ay0:ay1, ax0:ax1].astype(np.float32)

    # Build soft per-eye anatomical blend mask in ROI coordinates (strictly around eyes, keeping nose/brows/lips 100% sharp!)
    yy, xx = np.mgrid[0:ah, 0:aw].astype(np.float32)
    eye_blend_mask = np.zeros((ah, aw), dtype=np.float32)
    ring_mask = np.zeros((ah, aw), dtype=np.float32)

    for eye in eyes:
        ecx = float(eye["cx"]) - ax0
        ecy = float(eye["cy"]) - ay0
        rx = max(6.0, float(eye["rx"]))
        ry = max(4.0, float(eye["ry"]))
        ang = math.radians(float(eye.get("angle", 0.0)))
        ca, sa = math.cos(ang), math.sin(ang)
        dx = xx - ecx
        dy = yy - ecy
        lx = dx * ca + dy * sa
        ly = -dx * sa + dy * ca
        # Generous soft ellipse covering upper eyelid crease + eyeball + lower lash shadow
        d = np.hypot(lx / (rx * 1.52), ly / (ry * 1.85))
        m = np.clip(1.0 - np.clip((d - 0.58) / 0.55, 0.0, 1.0), 0.0, 1.0)
        m = m * m * (3.0 - 2.0 * m)
        eye_blend_mask = np.maximum(eye_blend_mask, m)

        # Perimeter ring for exact skin-tone color matching
        rm = ((d >= 0.85) & (d <= 1.35)).astype(np.float32)
        ring_mask = np.maximum(ring_mask, rm)

    # 3. Synthesize 4 progressive neural blink stages via LivePortrait eye_retargeting_module!
    stage_fracs = [0.30, 0.58, 0.82, 1.00]
    atlas_frames = []
    full_closed_img = rgb_in.copy()

    for idx, frac in enumerate(stage_fracs):
        target_ratio = max(0.0, src_ratio * (1.0 - frac))
        combined_ratio = lp.calc_combined_eye_ratio([[target_ratio]], lmk_crop)
        eyes_delta = lp.retarget_eye(x_s, combined_ratio)

        boost = 1.0 + (0.18 if frac >= 0.99 else 0.06 * frac)
        x_d = x_s + eyes_delta * boost
        x_d = lp.stitching(x_s, x_d)

        out_dct = lp.warp_decode(f_s, x_s, x_d)
        gen_512 = lp.parse_output(out_dct["out"])[0]  # 512x512 RGB uint8

        # Warp 512x512 upright neural face straight back to full image coordinates in one pass
        warped_full = cv2.warpAffine(
            gen_512, M_c2o_full[:2, :], (W, H),
            flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE,
        )
        warped_roi = warped_full[ay0:ay1, ax0:ax1]

        # Color-match neural output to original painting skin lighting around eye perimeter
        matched_roi = _color_match_eye_region(warped_roi, ref_roi, ring_mask)

        # Blend cleanly into original high-res ROI strictly inside eye_blend_mask
        comp_roi = ref_roi * (1.0 - eye_blend_mask[..., None]) + matched_roi * eye_blend_mask[..., None]
        comp_roi_u8 = np.clip(comp_roi, 0, 255).astype(np.uint8)
        atlas_frames.append(comp_roi_u8)

        if idx == len(stage_fracs) - 1:
            full_closed_img[ay0:ay1, ax0:ax1] = comp_roi_u8

    # Pack 4 frames horizontally into a crisp, lightweight WebGL sprite strip!
    atlas_rgb = np.hstack(atlas_frames)
    atlas_meta = {
        "x": int(ax0),
        "y": int(ay0),
        "w": int(aw),
        "h": int(ah),
        "frames": int(len(atlas_frames)),
    }
    return full_closed_img, atlas_rgb, atlas_meta


def _apply_smile(delta_new: torch.Tensor, smile: float) -> torch.Tensor:
    d = delta_new.clone()
    d[0, 20, 1] += smile * -0.01
    d[0, 14, 1] += smile * -0.02
    d[0, 17, 1] += smile * 0.0065
    d[0, 17, 2] += smile * 0.003
    d[0, 13, 1] += smile * -0.00275
    d[0, 16, 1] += smile * -0.00275
    d[0, 3, 1] += smile * -0.0035
    d[0, 7, 1] += smile * -0.0035
    return d


def _apply_eyebrow(delta_new: torch.Tensor, eyebrow: float) -> torch.Tensor:
    d = delta_new.clone()
    if eyebrow > 0:
        d[0, 1, 1] += eyebrow * 0.001
        d[0, 2, 1] += eyebrow * -0.001
    else:
        d[0, 1, 0] += eyebrow * -0.001
        d[0, 2, 0] += eyebrow * 0.001
        d[0, 1, 1] += eyebrow * 0.0003
        d[0, 2, 1] += eyebrow * -0.0003
    return d


def generate_liveportrait_face_rig(rgb_in: np.ndarray, eyes: list, face_box=None, alpha: np.ndarray = None):
    """
    Generate the complete LivePortrait 3D Neural Face Rig in one fast CUDA pass (~1-2s on CUDA GPU):
      1. eyes_blink_atlas.png (4 progressive blink frames: 30%, 58%, 82%, 100%)
      2. face_expr_atlas.png  (4 neural expression frames: Smile, MouthOpen/Sigh, BrowUp, BrowIntense)
      3. face_pose_atlas.png  (5x3 3D head-rotation grid: Yaw [-10..+10 deg] x Pitch [-6.5..+6.5 deg])
      4. eyes_closed.png      (full-image closed-eyes fallback)

    Automatically aligns tilted / reclining faces (|eye_angle| > 18 deg) to upright
    coordinates before neural synthesis and warps outputs cleanly back to original image space.
    Returns dict with images + metadata for rig.json.
    """
    from src.utils.crop import crop_image, _transform_pts
    from src.utils.retargeting_utils import calc_eye_close_ratio, calc_lip_close_ratio
    from src.utils.camera import get_rotation_matrix

    lp, lmk_runner = _get_engines()
    H, W = rgb_in.shape[:2]

    # 1. Upright alignment (handles horizontal / reclining / tilted faces cleanly!) + 203 landmarks
    up = _prepare_upright_space(rgb_in, eyes, face_box)
    rgb_up = up["rgb_up"]
    M_o2u = up["M_orig_to_up"]
    M_u2o = up["M_up_to_orig"]
    inter = up["inter"]
    mu, mv = up["mid_up"]

    lmk_up = _detect_203_landmarks(rgb_up, up["face_box_up"], up["eyes_up"], lmk_runner)
    crop_dct = crop_image(rgb_up, lmk_up, dsize=512, scale=2.3, vy_ratio=-0.125)
    img_crop_512 = crop_dct["img_crop"]
    img_crop_256 = cv2.resize(img_crop_512, (256, 256), interpolation=cv2.INTER_AREA)
    lmk_crop = _transform_pts(lmk_up, M=crop_dct["M_o2c"])
    M_c2o_full = M_u2o @ crop_dct["M_c2o"]

    # 2. Extract 3D appearance features & canonical implicit keypoints ONCE
    I_s = lp.prepare_source(img_crop_256)
    x_s_info = lp.get_kp_info(I_s, flag_refine_info=True)
    f_s = lp.extract_feature_3d(I_s)
    x_s = lp.transform_keypoint(x_s_info)

    x_c_s = x_s_info["kp"]
    exp_s = x_s_info["exp"]
    scale_s = x_s_info["scale"]
    t_s = x_s_info["t"]
    pitch_s = x_s_info["pitch"]
    yaw_s = x_s_info["yaw"]
    roll_s = x_s_info["roll"]

    c_s_eyes = calc_eye_close_ratio(lmk_crop[None])
    src_eye_ratio = float(np.mean(c_s_eyes))
    c_s_lip = calc_lip_close_ratio(lmk_crop[None])
    src_lip_ratio = float(c_s_lip[0, 0])
    print(f"[LivePortrait] Source ratios: eye={src_eye_ratio:.3f}, lip={src_lip_ratio:.3f}")

    def warp_to_roi(gen_512, x0, y0, x1, y1):
        warped_full = cv2.warpAffine(
            gen_512, M_c2o_full[:2, :], (W, H),
            flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE,
        )
        return warped_full[y0:y1, x0:x1]

    def roi_upright_coords(x0, y0, rw, rh):
        """Return (lu, lv) upright coordinates for every pixel in original ROI [x0:x0+rw, y0:y0+rh]."""
        yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
        ox = xx + float(x0)
        oy = yy + float(y0)
        lu = M_o2u[0, 0] * ox + M_o2u[0, 1] * oy + M_o2u[0, 2]
        lv = M_o2u[1, 0] * ox + M_o2u[1, 1] * oy + M_o2u[1, 2]
        return lu, lv

    # =========================================================================
    # A) 4-STAGE NEURAL BLINK ATLAS (eyes_blink_atlas.png)
    # =========================================================================
    bx0, by0, bx1, by1 = _roi_from_upright_box(
        mu - inter * 1.15, mv - inter * 0.72,
        mu + inter * 1.15, mv + inter * 0.72,
        M_u2o, W, H,
    )
    bw, bh = bx1 - bx0, by1 - by0
    ref_blink = rgb_in[by0:by1, bx0:bx1].astype(np.float32)

    yy_b, xx_b = np.mgrid[0:bh, 0:bw].astype(np.float32)
    eye_blend_mask = np.zeros((bh, bw), dtype=np.float32)
    eye_ring_mask = np.zeros((bh, bw), dtype=np.float32)
    for eye in eyes:
        ecx, ecy = float(eye["cx"]) - bx0, float(eye["cy"]) - by0
        rx, ry = max(6.0, float(eye["rx"])), max(4.0, float(eye["ry"]))
        ang = math.radians(float(eye.get("angle", 0.0)))
        ca, sa = math.cos(ang), math.sin(ang)
        dx, dy = xx_b - ecx, yy_b - ecy
        lx, ly = dx * ca + dy * sa, -dx * sa + dy * ca
        d = np.hypot(lx / (rx * 1.52), ly / (ry * 1.85))
        m = np.clip(1.0 - np.clip((d - 0.58) / 0.55, 0.0, 1.0), 0.0, 1.0)
        m = m * m * (3.0 - 2.0 * m)
        eye_blend_mask = np.maximum(eye_blend_mask, m)
        eye_ring_mask = np.maximum(eye_ring_mask, ((d >= 0.85) & (d <= 1.35)).astype(np.float32))

    blink_frames = []
    full_closed_img = rgb_in.copy()
    for idx, frac in enumerate([0.30, 0.58, 0.82, 1.00]):
        target_ratio = max(0.0, src_eye_ratio * (1.0 - frac))
        comb = lp.calc_combined_eye_ratio([[target_ratio]], lmk_crop)
        e_delta = lp.retarget_eye(x_s, comb)
        boost = 1.0 + (0.18 if frac >= 0.99 else 0.06 * frac)
        x_d = lp.stitching(x_s, x_s + e_delta * boost)
        gen_512 = lp.parse_output(lp.warp_decode(f_s, x_s, x_d)["out"])[0]
        w_roi = warp_to_roi(gen_512, bx0, by0, bx1, by1)
        m_roi = _color_match_eye_region(w_roi, ref_blink, eye_ring_mask)
        comp = np.clip(ref_blink * (1.0 - eye_blend_mask[..., None]) + m_roi * eye_blend_mask[..., None], 0, 255).astype(np.uint8)
        blink_frames.append(comp)
        if idx == 3:
            full_closed_img[by0:by1, bx0:bx1] = comp

    blink_atlas_rgb = np.hstack(blink_frames)
    blink_meta = {"x": int(bx0), "y": int(by0), "w": int(bw), "h": int(bh), "frames": 4}

    # =========================================================================
    # B) 4-FRAME NEURAL EXPRESSION ATLAS (face_expr_atlas.png)
    #    [0: Smile, 1: MouthOpen/Sigh, 2: BrowUp, 3: BrowIntense]
    # =========================================================================
    ex_x0, ex_y0, ex_x1, ex_y1 = _roi_from_upright_box(
        mu - inter * 1.25, mv - inter * 0.85,
        mu + inter * 1.25, mv + inter * 1.55,
        M_u2o, W, H,
    )
    ew, eh = ex_x1 - ex_x0, ex_y1 - ex_y0
    ref_expr = rgb_in[ex_y0:ex_y1, ex_x0:ex_x1].astype(np.float32)

    lu_e, lv_e = roi_upright_coords(ex_x0, ex_y0, ew, eh)
    d_face = np.hypot((lu_e - mu) / (inter * 1.08), (lv_e - (mv + inter * 0.35)) / (inter * 1.15))
    expr_mask = np.clip(1.0 - np.clip((d_face - 0.58) / 0.42, 0.0, 1.0), 0.0, 1.0)
    expr_mask = expr_mask * expr_mask * (3.0 - 2.0 * expr_mask)
    expr_ring = ((d_face >= 0.78) & (d_face <= 1.08)).astype(np.float32)

    R_s = get_rotation_matrix(pitch_s, yaw_s, roll_s)
    expr_specs = [
        ("smile", _apply_smile(exp_s, 0.50), None),
        ("mouth", exp_s, max(src_lip_ratio + 0.16, 0.22)),
        ("brow_up", _apply_eyebrow(exp_s, 8.5), None),
        ("brow_down", _apply_eyebrow(exp_s, -11.0), None),
    ]
    expr_frames = []
    for name, exp_mod, lip_target in expr_specs:
        x_d = scale_s * (x_c_s @ R_s + exp_mod) + t_s
        if lip_target is not None:
            comb_lip = lp.calc_combined_lip_ratio([[lip_target]], lmk_crop)
            x_d = x_d + lp.retarget_lip(x_s, comb_lip)
        x_d = lp.stitching(x_s, x_d)
        gen_512 = lp.parse_output(lp.warp_decode(f_s, x_s, x_d)["out"])[0]
        w_roi = warp_to_roi(gen_512, ex_x0, ex_y0, ex_x1, ex_y1)
        m_roi = _color_match_eye_region(w_roi, ref_expr, expr_ring)
        comp = np.clip(ref_expr * (1.0 - expr_mask[..., None]) + m_roi * expr_mask[..., None], 0, 255).astype(np.uint8)
        expr_frames.append(comp)

    expr_atlas_rgb = np.hstack(expr_frames)
    expr_meta = {"x": int(ex_x0), "y": int(ex_y0), "w": int(ew), "h": int(eh), "frames": 4}

    # =========================================================================
    # C) 5x3 NEURAL 3D HEAD-POSE GRID ATLAS (face_pose_atlas.png)
    #    Yaw in [-10, -5, 0, +5, +10] deg  x  Pitch in [-6.5, 0, +6.5] deg
    # =========================================================================
    px0, py0, px1, py1 = _roi_from_upright_box(
        mu - inter * 2.05, mv - inter * 1.75,
        mu + inter * 2.05, mv + inter * 1.85,
        M_u2o, W, H,
    )
    pw, ph = px1 - px0, py1 - py0
    ref_pose = rgb_in[py0:py1, px0:px1].astype(np.float32)

    # Smooth feather mask anchored safely inside anatomical head ellipse so neck/hair blends invisibly!
    lu_p, lv_p = roi_upright_coords(px0, py0, pw, ph)
    dp = np.hypot((lu_p - mu) / (inter * 1.80), (lv_p - (mv + inter * 0.15)) / (inter * 1.62))
    pose_mask = np.clip(1.0 - np.clip((dp - 0.56) / 0.42, 0.0, 1.0), 0.0, 1.0)
    pose_mask = pose_mask * pose_mask * (3.0 - 2.0 * pose_mask)
    pose_ring = ((dp >= 0.72) & (dp <= 0.98)).astype(np.float32)

    # Limit individual tile resolution to <= 256px max side so 5x3 atlas stays fast & crisp (~1280x768 max)
    tile_scale = min(1.0, 256.0 / max(pw, ph))
    tile_w = max(64, int(round(pw * tile_scale)))
    tile_h = max(64, int(round(ph * tile_scale)))

    yaws = [-10.0, -5.0, 0.0, 5.0, 10.0]
    pitches = [-6.5, 0.0, 6.5]

    # Measure exact eye & mouth pixel shifts at max yaw & max pitch in original image coords!
    src_eye_mid_512 = np.mean(lmk_crop[[0, 12, 24, 36]], axis=0)
    src_mouth_mid_512 = np.mean(lmk_crop[[48, 66, 90, 102]], axis=0)
    yaw_eye_shift_px = [0.0, 0.0]
    pitch_eye_shift_px = [0.0, 0.0]
    yaw_mouth_shift_px = [0.0, 0.0]
    pitch_mouth_shift_px = [0.0, 0.0]

    grid_rows = []
    for r_idx, d_pitch in enumerate(pitches):
        row_tiles = []
        for c_idx, d_yaw in enumerate(yaws):
            if abs(d_yaw) < 1e-4 and abs(d_pitch) < 1e-4:
                comp = ref_pose.astype(np.uint8)
            else:
                R_d = get_rotation_matrix(pitch_s + d_pitch, yaw_s + d_yaw, roll_s)
                x_d = scale_s * (x_c_s @ R_d + exp_s) + t_s
                x_d = lp.stitching(x_s, x_d)
                gen_512 = lp.parse_output(lp.warp_decode(f_s, x_s, x_d)["out"])[0]

                # Track exact eye & mouth displacement at extremes (+10 yaw, +6.5 pitch) in original coords
                if c_idx == 4 and r_idx == 1:
                    lmk_y = lmk_runner.run(gen_512, lmk=lmk_crop)
                    p_new = _transform_pts(np.mean(lmk_y[[0, 12, 24, 36]], axis=0)[None], M=M_c2o_full)[0]
                    p_old = _transform_pts(src_eye_mid_512[None], M=M_c2o_full)[0]
                    yaw_eye_shift_px = [round(float(p_new[0] - p_old[0]), 2), round(float(p_new[1] - p_old[1]), 2)]
                    m_new = _transform_pts(np.mean(lmk_y[[48, 66, 90, 102]], axis=0)[None], M=M_c2o_full)[0]
                    m_old = _transform_pts(src_mouth_mid_512[None], M=M_c2o_full)[0]
                    yaw_mouth_shift_px = [round(float(m_new[0] - m_old[0]), 2), round(float(m_new[1] - m_old[1]), 2)]
                elif c_idx == 2 and r_idx == 2:
                    lmk_p = lmk_runner.run(gen_512, lmk=lmk_crop)
                    p_new = _transform_pts(np.mean(lmk_p[[0, 12, 24, 36]], axis=0)[None], M=M_c2o_full)[0]
                    p_old = _transform_pts(src_eye_mid_512[None], M=M_c2o_full)[0]
                    pitch_eye_shift_px = [round(float(p_new[0] - p_old[0]), 2), round(float(p_new[1] - p_old[1]), 2)]
                    m_new = _transform_pts(np.mean(lmk_p[[48, 66, 90, 102]], axis=0)[None], M=M_c2o_full)[0]
                    m_old = _transform_pts(src_mouth_mid_512[None], M=M_c2o_full)[0]
                    pitch_mouth_shift_px = [round(float(m_new[0] - m_old[0]), 2), round(float(m_new[1] - m_old[1]), 2)]

                w_roi = warp_to_roi(gen_512, px0, py0, px1, py1)
                m_roi = _color_match_eye_region(w_roi, ref_pose, pose_ring)
                comp = np.clip(ref_pose * (1.0 - pose_mask[..., None]) + m_roi * pose_mask[..., None], 0, 255).astype(np.uint8)

            if tile_w != pw or tile_h != ph:
                comp = cv2.resize(comp, (tile_w, tile_h), interpolation=cv2.INTER_AREA)
            row_tiles.append(comp)
        grid_rows.append(np.hstack(row_tiles))

    pose_atlas_rgb = np.vstack(grid_rows)
    chin_orig = M_u2o @ np.array([mu, mv + inter * 1.45, 1.0], dtype=np.float64)
    pose_meta = {
        "x": int(px0), "y": int(py0), "w": int(pw), "h": int(ph),
        "cols": len(yaws), "rows": len(pitches),
        "tileW": int(tile_w), "tileH": int(tile_h),
        "yawShiftPx": yaw_eye_shift_px,
        "pitchShiftPx": pitch_eye_shift_px,
        "yawMouthShiftPx": yaw_mouth_shift_px,
        "pitchMouthShiftPx": pitch_mouth_shift_px,
        "chinY": round(float(chin_orig[1]), 1),
    }
    print(f"[LivePortrait] 3D Pose Grid ready: {pose_atlas_rgb.shape}, yawShift={yaw_eye_shift_px}, pitchShift={pitch_eye_shift_px}")

    return {
        "eyes_closed": full_closed_img,
        "blink_atlas": blink_atlas_rgb,
        "blink_meta": blink_meta,
        "expr_atlas": expr_atlas_rgb,
        "expr_meta": expr_meta,
        "pose_atlas": pose_atlas_rgb,
        "pose_meta": pose_meta,
    }

