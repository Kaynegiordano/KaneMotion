"""
1-Click Surgical Multi-Layer Detachment (SAM 2.1 + Non-Destructive Rebuild)
Allows detaching specific foreground/background elements (arms, weapons, ribbons,
capes, hair locks, floating props) directly from the ORIGINAL illustration pixels
(100% style coherence, zero generative drift!) with automatic local inpainting
behind the detached strip and 100% reversible undo/delete!
"""

import base64
import io
import json
import os
import shutil
import time
import cv2
import numpy as np
import torch
from PIL import Image

import pipeline


def _load_rig(project_dir: str) -> dict:
    rig_path = os.path.join(project_dir, "rig.json")
    if os.path.isfile(rig_path):
        with open(rig_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _save_rig(project_dir: str, rig: dict):
    rig_path = os.path.join(project_dir, "rig.json")
    with open(rig_path, "w", encoding="utf-8") as f:
        json.dump(rig, f, indent=2, ensure_ascii=False)


def _clean_rgba_for_png(rgba: np.ndarray) -> np.ndarray:
    """Zero invisible RGB outside an edge-bleed margin around alpha > 0 for compact lossless PNG storage."""
    if rgba.ndim != 3 or rgba.shape[2] < 4:
        return rgba
    alpha = rgba[:, :, 3]
    if int(alpha.min()) > 0:
        return rgba
    if int(alpha.max()) == 0:
        return np.zeros_like(rgba)
    h, w = alpha.shape[:2]
    r = max(5, int(round(6.0 * max(h, w) / 1080.0)))
    keep = cv2.dilate((alpha > 0).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (r * 2 + 1, r * 2 + 1))) > 0
    out = rgba.copy()
    out[~keep, :3] = 0
    return out


def _ensure_orig_backup(project_dir: str):
    """Backup character.png -> character_orig.png once before any layer is detached."""
    char_path = os.path.join(project_dir, "character.png")
    orig_path = os.path.join(project_dir, "character_orig.png")
    if os.path.isfile(char_path) and not os.path.isfile(orig_path):
        shutil.copy2(char_path, orig_path)


def _get_base_character_rgba(project_dir: str) -> np.ndarray:
    orig_path = os.path.join(project_dir, "character_orig.png")
    char_path = os.path.join(project_dir, "character.png")
    p = orig_path if os.path.isfile(orig_path) else char_path
    return np.array(Image.open(p).convert("RGBA"))


def segment_points_sam2(
    pil_img: Image.Image,
    pos_points: list[list[float]],
    neg_points: list[list[float]] | None = None,
    granularity: str = "part",
    restrict_alpha: np.ndarray | None = None,
) -> np.ndarray:
    """
    Run SAM 2.1 Large with 1+ positive points and optional negative points.
    granularity:
      - 'part': smallest/focused surgical mask (arm, hand, sword, ribbon)
      - 'medium': balanced medium mask (whole limb / cape / weapon+hand)
      - 'full': largest semantic mask (full dress / big background element)
    Returns float32 soft alpha mask [H, W] in 0..1.
    """
    if not pos_points:
        raise ValueError("Au moins un point de sélection est requis.")

    neg_points = neg_points or []
    pts = [[float(x), float(y)] for x, y in pos_points] + [[float(x), float(y)] for x, y in neg_points]
    lbls = [1] * len(pos_points) + [0] * len(neg_points)

    W, H = pil_img.size
    proc, model = pipeline._get_sam2()

    inputs = proc(
        images=pil_img,
        input_points=[[pts]],
        input_labels=[[lbls]],
        return_tensors="pt",
    ).to(pipeline.DEVICE)

    with torch.no_grad():
        outputs = model(**inputs, multimask_output=True)

    masks = proc.post_process_masks(
        outputs.pred_masks.cpu(),
        inputs["original_sizes"],
        binarize=False,
    )[0]  # shape: [1, num_masks, H, W]

    scores = outputs.iou_scores.cpu().numpy().reshape(-1)
    cand_logits = masks[0].float().numpy()  # [num_masks, H, W]
    num_m = cand_logits.shape[0]

    # Sort candidate masks by area (smallest -> largest) so granularity is intuitive!
    cands = []
    for i in range(num_m):
        prob = 1.0 / (1.0 + np.exp(-np.clip(cand_logits[i], -12.0, 12.0)))
        area = float((prob > 0.5).sum())
        cands.append((area, float(scores[i]), prob))
    cands.sort(key=lambda item: item[0])

    if granularity == "part":
        # Pick smallest valid mask (> 250px) so surgical part clicks stay focused!
        chosen = cands[0][2]
        for area, sc, prob in cands:
            if area >= 250.0:
                chosen = prob
                break
    elif granularity == "full":
        chosen = cands[-1][2]
    else:
        # 'medium': middle candidate (or highest IoU among non-tiny masks)
        chosen = cands[min(1, len(cands) - 1)][2]

    mask = chosen.astype(np.float32)

    # Gently restrict to character alpha if the click landed inside the character
    if restrict_alpha is not None:
        cx0, cy0 = int(round(pos_points[0][0])), int(round(pos_points[0][1]))
        cx0 = max(0, min(W - 1, cx0))
        cy0 = max(0, min(H - 1, cy0))
        if restrict_alpha[cy0, cx0] > 0.35:
            mask = np.minimum(mask, np.clip(restrict_alpha * 1.15, 0.0, 1.0))

    # Clean tiny disconnected speckles while keeping the clicked component(s)
    bin_m = (mask > 0.45).astype(np.uint8)
    n_cc, labels, stats, _ = cv2.connectedComponentsWithStats(bin_m)
    if n_cc > 2:
        keep = np.zeros_like(bin_m)
        for px, py in pos_points:
            ix, iy = max(0, min(W - 1, int(round(px)))), max(0, min(H - 1, int(round(py))))
            lbl = int(labels[iy, ix])
            if lbl > 0:
                keep[labels == lbl] = 1
        # If no positive point hit a bin>0.45 pixel, keep largest component
        if keep.sum() == 0:
            largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            keep[labels == largest] = 1
        # Softly allow components within 4px of kept mask
        keep_dil = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
        mask = mask * keep_dil.astype(np.float32)

    # Anti-aliased soft painterly border (~1.5px feather)
    mask = np.clip((mask - 0.12) / 0.76, 0.0, 1.0)
    mask = cv2.GaussianBlur(mask, (0, 0), 1.2)
    return mask.astype(np.float32)


VALID_LAYER_MODES = ("swing", "ribbon", "cape", "float", "serpent", "breathe_part")
VALID_PLACEMENTS = ("bg_mid", "back", "front")


def _ensure_bg_backup(project_dir: str):
    """Backup background.png -> background_orig.png once before any background object is detached."""
    bg_path = os.path.join(project_dir, "background.png")
    orig_path = os.path.join(project_dir, "background_orig.png")
    if os.path.isfile(bg_path) and not os.path.isfile(orig_path):
        shutil.copy2(bg_path, orig_path)


def _smart_extract_alpha_rgba(rgba: np.ndarray, chroma_hint: str = "auto") -> tuple[np.ndarray, str]:
    """
    Studio-grade background keyer for Nano Banana 3 / Gemini App / Photoshop PNGs:
      1. Native transparent RGBA PNG -> kept cleanly as-is.
      2. Pure Green (#00FF00) or Magenta (#FF00FF) Chroma Screen -> continuous HSV matte + color despill (ZERO green/pink halo on hair!).
      3. Fake painted gray/white checkerboard -> border-connected flood-fill removal (never eats interior white highlights!).
      4. Solid White / Black / Neutral backdrop -> border-connected flood-fill + anti-aliased soft edge.
    Returns (cleaned_rgba_uint8, method_tag).
    """
    H, W = rgba.shape[:2]
    a_orig = rgba[:, :, 3].astype(np.float32) / 255.0
    # 1. Already has real alpha transparency
    if float(a_orig.min()) < 0.08 and float((a_orig < 0.15).mean()) > 0.03:
        return rgba, "native_rgba"

    rgb = rgba[:, :, :3].astype(np.float32)
    # Sample a 6px border ring around all 4 edges to classify the background reliably
    border_px = np.concatenate([
        rgb[:6, :, :].reshape(-1, 3),
        rgb[-6:, :, :].reshape(-1, 3),
        rgb[:, :6, :].reshape(-1, 3),
        rgb[:, -6:, :].reshape(-1, 3),
    ], axis=0)
    b_med = np.median(border_px, axis=0)
    b_r, b_g, b_b = float(b_med[0]), float(b_med[1]), float(b_med[2])

    # 2a. Green screen detection (#00FF00 or vivid lime/green backdrop)
    is_green = (chroma_hint == "green") or (
        chroma_hint == "auto" and b_g > 150.0 and (b_g - max(b_r, b_b)) > 65.0
    )
    if is_green:
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        max_rb = np.maximum(r, b)
        green_excess = g - max_rb  # ~255 on pure #00FF00, <=0 on non-green pixels
        # Border-connected screen mask so green clothing/eyes deep inside the character stay protected if not touching green screen
        raw_key = (green_excess > 38.0).astype(np.uint8)
        n_cc, labels = cv2.connectedComponents(raw_key)
        border_lbls = set(np.unique(np.concatenate([
            labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]
        ]))) - {0}
        bg_zone = np.isin(labels, list(border_lbls)).astype(np.uint8)
        # Allow soft semi-transparent edge band (10px around border-connected green screen)
        soft_zone = cv2.dilate(bg_zone, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21))).astype(np.float32)
        # Continuous soft matte inside soft_zone
        alpha_key = np.clip(1.0 - (green_excess - 16.0) / 72.0, 0.0, 1.0)
        alpha = np.where(soft_zone > 0.5, alpha_key, 1.0)
        alpha = np.where(bg_zone > 0, np.minimum(alpha, np.clip(1.0 - (green_excess - 28.0) / 48.0, 0.0, 1.0)), alpha)
        alpha = cv2.GaussianBlur(alpha.astype(np.float32), (0, 0), 0.75)

        # Despill: neutralize green cast on semi-transparent hair/cloth fringes!
        despill_w = np.clip((1.0 - alpha) * 1.45 + (soft_zone * np.clip(green_excess / 60.0, 0.0, 1.0)), 0.0, 1.0)
        g_clean = np.minimum(g, max_rb + 4.0)
        out_rgb = rgb.copy()
        out_rgb[:, :, 1] = g * (1.0 - despill_w) + g_clean * despill_w
        out = np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), np.clip(alpha * 255.0, 0, 255).astype(np.uint8)])
        return out, "chroma_green"

    # 2b. Magenta screen detection (#FF00FF)
    is_magenta = (chroma_hint == "magenta") or (
        chroma_hint == "auto" and b_r > 150.0 and b_b > 150.0 and (min(b_r, b_b) - b_g) > 65.0
    )
    if is_magenta:
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        min_rb = np.minimum(r, b)
        mag_excess = min_rb - g
        raw_key = (mag_excess > 38.0).astype(np.uint8)
        n_cc, labels = cv2.connectedComponents(raw_key)
        border_lbls = set(np.unique(np.concatenate([
            labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]
        ]))) - {0}
        bg_zone = np.isin(labels, list(border_lbls)).astype(np.uint8)
        soft_zone = cv2.dilate(bg_zone, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21))).astype(np.float32)
        alpha_key = np.clip(1.0 - (mag_excess - 16.0) / 72.0, 0.0, 1.0)
        alpha = np.where(soft_zone > 0.5, alpha_key, 1.0)
        alpha = np.where(bg_zone > 0, np.minimum(alpha, np.clip(1.0 - (mag_excess - 28.0) / 48.0, 0.0, 1.0)), alpha)
        alpha = cv2.GaussianBlur(alpha.astype(np.float32), (0, 0), 0.75)

        despill_w = np.clip((1.0 - alpha) * 1.45 + (soft_zone * np.clip(mag_excess / 60.0, 0.0, 1.0)), 0.0, 1.0)
        out_rgb = rgb.copy()
        out_rgb[:, :, 0] = r * (1.0 - despill_w) + np.minimum(r, g + 12.0) * despill_w
        out_rgb[:, :, 2] = b * (1.0 - despill_w) + np.minimum(b, g + 12.0) * despill_w
        out = np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), np.clip(alpha * 255.0, 0, 255).astype(np.uint8)])
        return out, "chroma_magenta"

    # 3. Fake gray/white checkerboard OR solid backdrop -> border-connected flood fill!
    border_sat = (border_px.max(axis=1) - border_px.min(axis=1))
    border_lum = border_px.mean(axis=1)
    is_checker = (float(np.mean(border_sat < 14.0)) > 0.78) and (float(np.std(border_lum)) > 14.0) and (float(np.mean(border_lum > 165.0)) > 0.72)

    if is_checker:
        sat = rgb.max(axis=2) - rgb.min(axis=2)
        lum = rgb.mean(axis=2)
        cand_bg = ((sat < 16.0) & (lum > 160.0)).astype(np.uint8)
        n_cc, labels = cv2.connectedComponents(cand_bg)
        border_lbls = set(np.unique(np.concatenate([
            labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]
        ]))) - {0}
        bg_mask = np.isin(labels, list(border_lbls)).astype(np.float32)
        alpha = np.clip(1.0 - cv2.GaussianBlur(bg_mask, (0, 0), 1.0), 0.0, 1.0)
        out = np.dstack([rgba[:, :, :3], np.clip(alpha * 255.0, 0, 255).astype(np.uint8)])
        return out, "checkerboard_flood"

    # 4. Solid background (white, black, gray, or uniform tint) via border-connected flood fill
    if float(np.std(border_px, axis=0).max()) < 26.0:
        dist = np.linalg.norm(rgb - b_med[None, None, :], axis=-1)
        cand_bg = (dist < 28.0).astype(np.uint8)
        n_cc, labels = cv2.connectedComponents(cand_bg)
        border_lbls = set(np.unique(np.concatenate([
            labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]
        ]))) - {0}
        bg_mask = np.isin(labels, list(border_lbls)).astype(np.uint8)
        soft_band = cv2.dilate(bg_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        alpha = np.where(bg_mask > 0, 0.0, 1.0).astype(np.float32)
        alpha = np.where((soft_band > 0) & (bg_mask == 0), np.clip((dist - 14.0) / 26.0, 0.0, 1.0), alpha)
        alpha = cv2.GaussianBlur(alpha, (0, 0), 0.8)
        out = np.dstack([rgba[:, :, :3], np.clip(alpha * 255.0, 0, 255).astype(np.uint8)])
        return out, "solid_flood"

    return rgba, "opaque_passthrough"


def _auto_align_to_source(rgba: np.ndarray, src_rgb: np.ndarray) -> tuple[np.ndarray, tuple[float, float]]:
    """
    Sub-pixel registration of an external Nano Banana 3 layer against source.jpg using
    masked high-pass phase correlation. Corrects small 1..40px framing shifts automatically!
    """
    H, W = rgba.shape[:2]
    alpha = rgba[:, :, 3].astype(np.float32) / 255.0
    cov = float((alpha > 0.35).mean())
    if cov < 0.015 or cov > 0.92:
        return rgba, (0.0, 0.0)

    # Work at <=768px for instant (<15ms) stable phase correlation
    scale = min(1.0, 768.0 / float(max(W, H)))
    sw, sh = max(64, int(round(W * scale))), max(64, int(round(H * scale)))

    src_g = cv2.cvtColor(cv2.resize(src_rgb, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY).astype(np.float32)
    lyr_g = cv2.cvtColor(cv2.resize(rgba[:, :, :3], (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY).astype(np.float32)
    m_sm = cv2.resize(alpha, (sw, sh), interpolation=cv2.INTER_AREA)

    # Compute Sobel gradient magnitude weighted strictly inside the layer interior (avoiding alpha boundary halo)
    m_inner = cv2.erode((m_sm > 0.5).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))).astype(np.float32)
    if float(m_inner.sum()) < 80.0:
        return rgba, (0.0, 0.0)

    def _grad_mag(img):
        gx = cv2.Sobel(img, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(img, cv2.CV_32F, 0, 1, ksize=3)
        return np.hypot(gx, gy)

    g_src = _grad_mag(src_g) * cv2.dilate(m_inner, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)))
    g_lyr = _grad_mag(lyr_g) * m_inner

    (dx_s, dy_s), resp = cv2.phaseCorrelate(g_lyr, g_src)
    dx = float(dx_s / scale)
    dy = float(dy_s / scale)
    max_shift = max(W, H) * 0.045
    if resp < 0.14 or abs(dx) > max_shift or abs(dy) > max_shift or (abs(dx) < 0.6 and abs(dy) < 0.6):
        return rgba, (0.0, 0.0)

    M = np.float32([[1.0, 0.0, dx], [0.0, 1.0, dy]])
    aligned = cv2.warpAffine(rgba, M, (W, H), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    return aligned, (round(dx, 1), round(dy, 1))


def rebuild_background_layer(project_dir: str, rig: dict):
    """
    Non-destructively rebuild background.png from background_orig.png by inpainting
    behind any background-detached extraLayers (e.g. dragon, vine, branch, lantern)!
    """
    orig_path = os.path.join(project_dir, "background_orig.png")
    bg_path = os.path.join(project_dir, "background.png")
    if not os.path.isfile(orig_path):
        return

    extra_layers = rig.get("extraLayers") or []
    bg_layers = [lyr for lyr in extra_layers if lyr.get("sourceLayer") == "bg" and not lyr.get("external")]
    if not bg_layers:
        shutil.copy2(orig_path, bg_path)
        return

    orig_rgb = np.array(Image.open(orig_path).convert("RGB"))
    H, W = orig_rgb.shape[:2]
    union_m = np.zeros((H, W), dtype=np.float32)
    for lyr in bg_layers:
        mpath = os.path.join(project_dir, lyr.get("maskFile", ""))
        if os.path.isfile(mpath):
            m = np.array(Image.open(mpath).convert("L")).astype(np.float32) / 255.0
            if m.shape[:2] == (H, W):
                union_m = np.maximum(union_m, m)

    if float(union_m.max()) < 0.05:
        shutil.copy2(orig_path, bg_path)
        return

    try:
        import pipeline as _pipe
        final_rgb = _pipe.inpaint_background(orig_rgb, union_m)
    except Exception:
        hole = cv2.dilate((union_m > 0.25).astype(np.uint8) * 255, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
        bgr = cv2.cvtColor(orig_rgb, cv2.COLOR_RGB2BGR)
        scale = 0.5 if max(W, H) > 1200 else 1.0
        if scale < 1.0:
            sw, sh = max(32, int(W * scale)), max(32, int(H * scale))
            sm_bgr = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA)
            sm_hole = cv2.resize(hole, (sw, sh), interpolation=cv2.INTER_NEAREST)
            sm_fill = cv2.inpaint(sm_bgr, sm_hole, 11, cv2.INPAINT_TELEA)
            filled_bgr = cv2.resize(sm_fill, (W, H), interpolation=cv2.INTER_CUBIC)
        else:
            filled_bgr = cv2.inpaint(bgr, hole, 10, cv2.INPAINT_TELEA)
        filled_rgb = cv2.cvtColor(filled_bgr, cv2.COLOR_BGR2RGB)
        blend_w = cv2.GaussianBlur((hole > 127).astype(np.float32), (0, 0), 3.0)[:, :, None]
        final_rgb = np.clip(orig_rgb.astype(np.float32) * (1.0 - blend_w) + filled_rgb.astype(np.float32) * blend_w, 0, 255).astype(np.uint8)
    Image.fromarray(final_rgb, "RGB").save(bg_path)


def _suggest_pivot_and_bbox(mask: np.ndarray, mode: str = "swing"):
    H, W = mask.shape[:2]
    ys, xs = np.where(mask > 0.35)
    if len(xs) < 10:
        return [0, 0, W, H], (W * 0.5, H * 0.5)
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    cx, cy = float(xs.mean()), float(ys.mean())
    if mode in ("cape", "ribbon"):
        # Anchor near top-center of cloth/ribbon
        px, py = cx, float(y0 + bh * 0.14)
    elif mode == "swing":
        # Anchor near closer edge to image center (usually shoulder/wrist/hilt)
        px = float(x0 + bw * 0.20) if abs(x0 - W * 0.5) < abs(x1 - W * 0.5) else float(x1 - bw * 0.20)
        py = float(y0 + bh * 0.55)
    else:
        px, py = cx, cy
    return [x0, y0, bw, bh], (round(px, 1), round(py, 1))


def preview_detach(project_dir: str, pos_points: list, neg_points: list | None = None, granularity: str = "part") -> dict:
    """Fast SAM 2.1 click preview (works on BOTH Character AND Background objects!) -> returns cyan overlay PNG."""
    src_path = os.path.join(project_dir, "source.jpg")
    pil_src = Image.open(src_path).convert("RGB")
    W, H = pil_src.size

    char_rgba = _get_base_character_rgba(project_dir)
    char_alpha = char_rgba[:, :, 3].astype(np.float32) / 255.0
    cx0 = max(0, min(W - 1, int(round(pos_points[0][0]))))
    cy0 = max(0, min(H - 1, int(round(pos_points[0][1]))))
    is_bg_source = float(char_alpha[cy0, cx0]) < 0.25

    mask = segment_points_sam2(
        pil_src, pos_points, neg_points, granularity=granularity,
        restrict_alpha=None if is_bg_source else char_alpha,
    )
    if is_bg_source:
        mask = np.clip(mask * (1.0 - np.clip((char_alpha - 0.35) / 0.45, 0.0, 1.0)), 0.0, 1.0)
    bbox, pivot = _suggest_pivot_and_bbox(mask, mode="swing")
    area_pct = round(float((mask > 0.4).sum()) / float(W * H) * 100.0, 2)

    # Render crisp glowing cyan (character) or emerald-gold (background) preview overlay
    bin_m = (mask > 0.45).astype(np.uint8)
    edge = cv2.morphologyEx(bin_m, cv2.MORPH_GRADIENT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    ov = np.zeros((H, W, 4), dtype=np.uint8)
    if is_bg_source:
        ov[:, :, 0] = np.clip(60 + edge * 195, 0, 255).astype(np.uint8)
        ov[:, :, 1] = np.clip(245, 0, 255).astype(np.uint8)
        ov[:, :, 2] = np.clip(150 + edge * 60, 0, 255).astype(np.uint8)
    else:
        ov[:, :, 0] = np.clip(45 + edge * 210, 0, 255).astype(np.uint8)
        ov[:, :, 1] = np.clip(225 + edge * 30, 0, 255).astype(np.uint8)
        ov[:, :, 2] = 255
    ov[:, :, 3] = np.clip(mask * 110.0 + edge * 145.0, 0, 255).astype(np.uint8)

    # Downscale preview slightly if huge so HTTP response is instant (<40KB)
    max_w = 1024
    pil_ov = Image.fromarray(ov, "RGBA")
    if W > max_w:
        pil_ov = pil_ov.resize((max_w, max(1, int(round(H * max_w / W)))), Image.BILINEAR)
    buf = io.BytesIO()
    pil_ov.save(buf, format="PNG", optimize=True)
    b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    return {
        "previewUrl": b64,
        "bbox": bbox,
        "pivotX": pivot[0],
        "pivotY": pivot[1],
        "areaPct": area_pct,
        "sourceLayer": "bg" if is_bg_source else "char",
    }


def rebuild_character_layer(project_dir: str, rig: dict):
    """
    Non-destructively rebuild character.png from character_orig.png minus all active extraLayers!
    Inpaint ONLY the small hidden strip behind detached objects inside the character silhouette
    using exact surrounding clothing/skin colors, and cleanly clear alpha where a detached
    prop/sword/cape extends outside the body!
    """
    orig_path = os.path.join(project_dir, "character_orig.png")
    char_path = os.path.join(project_dir, "character.png")
    if not os.path.isfile(orig_path):
        return

    extra_layers = rig.get("extraLayers") or []
    if not extra_layers:
        shutil.copy2(orig_path, char_path)
        return

    orig_rgba = np.array(Image.open(orig_path).convert("RGBA"))
    H, W = orig_rgba.shape[:2]
    orig_rgb = orig_rgba[:, :, :3].copy()
    orig_a = orig_rgba[:, :, 3].astype(np.float32) / 255.0

    # Union of all character-detached layer masks (skip background-source & non-subtracting external PNG layers!)
    union_detach = np.zeros((H, W), dtype=np.float32)
    for lyr in extra_layers:
        if lyr.get("sourceLayer") == "bg":
            continue
        if lyr.get("external") and not lyr.get("subtractFromChar"):
            continue
        mpath = os.path.join(project_dir, lyr.get("maskFile", ""))
        if os.path.isfile(mpath):
            m = np.array(Image.open(mpath).convert("L")).astype(np.float32) / 255.0
            if m.shape[:2] == (H, W):
                union_detach = np.maximum(union_detach, m)

    if float(union_detach.max()) < 0.05:
        shutil.copy2(orig_path, char_path)
        return

    # Remaining character pixels strictly outside the detached objects
    rem_bin = ((orig_a > 0.35) & (union_detach < 0.25)).astype(np.uint8)

    # 1. Decide WHERE character.png should stay opaque behind the detached object:
    #    - Inside/adjacent to remaining body (e.g. hand on chest, ribbon across torso) -> keep alpha & inpaint!
    #    - Protruding far into open air (e.g. sword blade or cape sticking into sky/room) -> fade alpha to 0!
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (55, 55))
    body_hull = cv2.morphologyEx(rem_bin, cv2.MORPH_CLOSE, k_close)
    near_rem = cv2.dilate(rem_bin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (33, 33)))
    keep_under = np.maximum(body_hull, near_rem).astype(np.float32)
    keep_under = cv2.GaussianBlur(keep_under, (0, 0), 4.0)

    # New alpha of underlying character: unchanged outside detach; inside detach kept only where body continues behind!
    new_a = np.where(union_detach > 0.02, orig_a * (1.0 - union_detach * (1.0 - keep_under)), orig_a)
    # Slightly choke seam by 1px where protruding parts leave the body so no halo lingers
    new_a = np.clip(new_a, 0.0, 1.0)

    # 2. Inpaint ONLY the hidden area inside the character using exact surrounding character pixels!
    #    First fill empty transparent background around rem_bin with nearest-neighbor remaining character colors
    #    so cv2.inpaint NEVER bleeds black transparent background into skin/clothing!
    valid_src = (orig_a > 0.50) & (union_detach < 0.20)
    inpaint_hole = ((union_detach > 0.20) & (new_a > 0.05)).astype(np.uint8) * 255

    if int(inpaint_hole.sum()) > 0 and int(valid_src.sum()) > 100:
        # Dilate hole by 3px so edge fringe of the detached object doesn't leak into the fill
        hole_dil = cv2.dilate(inpaint_hole, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        # Fill everything outside valid_src with true nearest valid character pixel color before inpainting
        # so cv2.inpaint NEVER bleeds black transparent background OR flat median blotches into textured clothing/skin!
        bgr = cv2.cvtColor(orig_rgb, cv2.COLOR_RGB2BGR)
        invalid_mask = ~valid_src
        if invalid_mask.any():
            _, nearest_lbl = cv2.distanceTransformWithLabels(
                invalid_mask.astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL
            )
            valid_yx = np.argwhere(valid_src)
            safe_idx = np.clip(nearest_lbl - 1, 0, len(valid_yx) - 1)
            bgr_clean = bgr.copy()
            ny = valid_yx[safe_idx[invalid_mask], 0]
            nx = valid_yx[safe_idx[invalid_mask], 1]
            bgr_clean[invalid_mask] = bgr[ny, nx]
        else:
            bgr_clean = bgr

        # Multi-scale Telea + NS inpaint strictly on hole_dil
        scale = 0.5 if max(W, H) > 1000 else 1.0
        if scale < 1.0:
            sw, sh = max(32, int(W * scale)), max(32, int(H * scale))
            sm_bgr = cv2.resize(bgr_clean, (sw, sh), interpolation=cv2.INTER_AREA)
            sm_hole = cv2.resize(hole_dil, (sw, sh), interpolation=cv2.INTER_NEAREST)
            sm_fill = cv2.inpaint(sm_bgr, sm_hole, 9, cv2.INPAINT_TELEA)
            filled_bgr = cv2.resize(sm_fill, (W, H), interpolation=cv2.INTER_CUBIC)
            # Refine seam with fine NS pass
            seam = cv2.morphologyEx(hole_dil, cv2.MORPH_GRADIENT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
            comp = bgr_clean.copy()
            comp[hole_dil > 127] = filled_bgr[hole_dil > 127]
            filled_bgr = cv2.inpaint(comp, seam, 5, cv2.INPAINT_NS)
        else:
            filled_bgr = cv2.inpaint(bgr_clean, hole_dil, 8, cv2.INPAINT_TELEA)

        filled_rgb = cv2.cvtColor(filled_bgr, cv2.COLOR_BGR2RGB)
        blend_w = cv2.GaussianBlur((hole_dil > 127).astype(np.float32), (0, 0), 2.5)[:, :, None]
        final_rgb = np.clip(orig_rgb.astype(np.float32) * (1.0 - blend_w) + filled_rgb.astype(np.float32) * blend_w, 0, 255).astype(np.uint8)
    else:
        final_rgb = orig_rgb

    out_rgba = _clean_rgba_for_png(np.dstack([final_rgb, np.clip(new_a * 255.0, 0, 255).astype(np.uint8)]))
    Image.fromarray(out_rgba, "RGBA").save(char_path)


def _build_visual_layer_rgba(
    src_rgb: np.ndarray,
    mask_f32: np.ndarray,
    placement: str = "front",
    char_orig_rgba: np.ndarray | None = None,
    is_bg_source: bool = False,
) -> np.ndarray:
    """
    Build the visual RGBA PNG for a detached layer from 100% original pixels.
    When placement == 'back' on a character-detached element (wings, back hair tails, capes, ribbons),
    automatically generates a hidden inward Root-Tuck extension (~36px scaled by resolution) strictly
    under the opaque remaining character body using nearest detached-edge color propagation, so flapping
    or waving the back layer NEVER opens a transparent gap at the shoulder/back seam!
    """
    H, W = mask_f32.shape[:2]
    vis_mask = np.clip(mask_f32, 0.0, 1.0)
    vis_rgb = src_rgb.copy()

    if placement == "back" and (not is_bg_source) and char_orig_rgba is not None:
        orig_a = char_orig_rgba[:, :, 3].astype(np.float32) / 255.0
        rem_solid = (orig_a > 0.94) & (vis_mask < 0.35)
        det_core = vis_mask > 0.55
        if int(det_core.sum()) >= 40 and int(rem_solid.sum()) >= 100:
            scale = max(1.0, max(H, W) / 1920.0)
            tuck_px = max(20.0, round(38.0 * scale))
            # Distance inward from detached layer into opaque character body
            dist_from_det, lbl_det = cv2.distanceTransformWithLabels(
                (~det_core).astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL
            )
            # Keep tuck strictly >= 6px inside opaque body silhouette so it never peeks outside character.png!
            inward_guard = cv2.erode(
                (orig_a > 0.95).astype(np.uint8),
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(7, int(round(11 * scale)) | 1),) * 2),
            ) > 0
            tuck_zone = inward_guard & (~det_core) & (dist_from_det <= tuck_px)
            if tuck_zone.any():
                tuck_alpha = np.clip(1.0 - dist_from_det / tuck_px, 0.0, 1.0) ** 0.85
                tuck_alpha = cv2.GaussianBlur(tuck_alpha * inward_guard.astype(np.float32), (0, 0), 2.5)
                det_yx = np.argwhere(det_core)
                safe_idx = np.clip(lbl_det - 1, 0, len(det_yx) - 1)
                prop_rgb = vis_rgb.copy()
                ty = det_yx[safe_idx[tuck_zone], 0]
                tx = det_yx[safe_idx[tuck_zone], 1]
                prop_rgb[tuck_zone] = src_rgb[ty, tx]
                prop_rgb = cv2.GaussianBlur(prop_rgb, (0, 0), 2.2)
                w_rgb = np.clip((tuck_alpha - vis_mask) / np.maximum(1e-4, 1.0 - vis_mask), 0.0, 1.0)[..., None]
                vis_rgb = np.where(
                    (tuck_zone & (vis_mask < 0.85))[..., None],
                    np.clip(vis_rgb.astype(np.float32) * (1.0 - w_rgb) + prop_rgb.astype(np.float32) * w_rgb, 0, 255).astype(np.uint8),
                    vis_rgb,
                )
                vis_mask = np.maximum(vis_mask, tuck_alpha * 0.96)

    return _clean_rgba_for_png(np.dstack([vis_rgb, np.clip(np.round(vis_mask * 255.0), 0, 255).astype(np.uint8)]))


def commit_detach_layer(
    project_dir: str,
    name: str,
    pos_points: list,
    neg_points: list | None = None,
    granularity: str = "part",
    mode: str = "swing",
    placement: str = "front",
    amplitude: float = 1.0,
    speed: float = 1.0,
    follow_parent: float | None = None,
    z_depth: float = 0.0,
    parent_id: str = "auto",
) -> tuple[dict, dict]:
    """Detach the clicked character OR background element into projects/current/layers/<id>.png."""
    _ensure_orig_backup(project_dir)
    _ensure_bg_backup(project_dir)
    layers_dir = os.path.join(project_dir, "layers")
    os.makedirs(layers_dir, exist_ok=True)

    src_path = os.path.join(project_dir, "source.jpg")
    pil_src = Image.open(src_path).convert("RGB")
    W, H = pil_src.size
    src_rgb = np.array(pil_src)
    char_rgba = _get_base_character_rgba(project_dir)
    char_alpha = char_rgba[:, :, 3].astype(np.float32) / 255.0

    # Auto-detect whether click landed on the Character or on a Background object (dragon, vine, branch, prop!)
    cx0 = max(0, min(W - 1, int(round(pos_points[0][0]))))
    cy0 = max(0, min(H - 1, int(round(pos_points[0][1]))))
    is_bg_source = float(char_alpha[cy0, cx0]) < 0.25

    mask = segment_points_sam2(
        pil_src,
        pos_points,
        neg_points,
        granularity=granularity,
        restrict_alpha=None if is_bg_source else char_alpha,
    )
    if is_bg_source:
        # Exclude character pixels cleanly so background-detached elements sit cleanly behind the character!
        mask = np.clip(mask * (1.0 - np.clip((char_alpha - 0.35) / 0.45, 0.0, 1.0)), 0.0, 1.0)
        if placement == "front":
            placement = "bg_mid"

    bbox, pivot = _suggest_pivot_and_bbox(mask, mode=mode)

    rig = _load_rig(project_dir)
    extra = rig.get("extraLayers") or []
    layer_id = f"layer_{int(time.time() * 1000) % 1000000}"

    safe_place = placement if placement in VALID_PLACEMENTS else "front"
    safe_mode = mode if mode in VALID_LAYER_MODES else "swing"

    # Extract 100% ORIGINAL pixels (plus automatic hidden inward Root-Tuck when placement == 'back'!)
    layer_rgba = _build_visual_layer_rgba(
        src_rgb, mask, placement=safe_place, char_orig_rgba=char_rgba, is_bg_source=is_bg_source
    )
    file_rel = f"layers/{layer_id}.png"
    mask_rel = f"layers/{layer_id}_mask.png"
    Image.fromarray(layer_rgba, "RGBA").save(os.path.join(project_dir, file_rel))
    Image.fromarray(np.clip(mask * 255.0, 0, 255).astype(np.uint8), "L").save(os.path.join(project_dir, mask_rel))

    if follow_parent is None:
        follow_parent = 0.0 if (is_bg_source or safe_place == "bg_mid") else 0.72
    eff_parent = str(parent_id or "auto").strip()
    if eff_parent == "auto" and (is_bg_source or safe_place == "bg_mid"):
        eff_parent = "none"

    entry = {
        "id": layer_id,
        "name": (name or "").strip() or f"Calque {len(extra) + 1}",
        "file": file_rel,
        "maskFile": mask_rel,
        "sourceLayer": "bg" if is_bg_source else "char",
        "placement": safe_place,
        "mode": safe_mode,
        "amplitude": round(float(amplitude), 2),
        "speed": round(float(speed), 2),
        "followParent": round(float(follow_parent), 2),
        "parentId": eff_parent,
        "zDepth": round(float(z_depth), 3),
        "pivotX": float(pivot[0]),
        "pivotY": float(pivot[1]),
        "bbox": bbox,
        "visible": True,
    }
    extra.append(entry)
    rig["extraLayers"] = extra
    _save_rig(project_dir, rig)
    if is_bg_source:
        rebuild_background_layer(project_dir, rig)
    else:
        rebuild_character_layer(project_dir, rig)
    return entry, rig


def update_detach_layer(project_dir: str, layer_id: str, patch: dict) -> dict | None:
    rig = _load_rig(project_dir)
    extra = rig.get("extraLayers") or []
    found = None
    old_place = None
    for lyr in extra:
        if lyr.get("id") == layer_id:
            old_place = lyr.get("placement", "front")
            for k in ("name", "mode", "placement", "visible", "parentId", "headLocked"):
                if k in patch:
                    lyr[k] = patch[k]
            for k in ("amplitude", "speed", "pivotX", "pivotY", "followParent", "zDepth"):
                if k in patch:
                    lyr[k] = round(float(patch[k]), 3)
            found = lyr
            break
    if found is None:
        return None
    # Refresh hidden root-tuck automatically if a surgical character layer switched to/from 'back' placement
    new_place = found.get("placement", "front")
    if (
        new_place != old_place
        and not found.get("external")
        and found.get("sourceLayer") != "bg"
    ):
        src_p = os.path.join(project_dir, "source.jpg")
        msk_p = os.path.join(project_dir, found.get("maskFile", ""))
        out_p = os.path.join(project_dir, found.get("file", ""))
        if os.path.isfile(src_p) and os.path.isfile(msk_p) and found.get("file"):
            src_rgb = np.array(Image.open(src_p).convert("RGB"))
            msk_f = np.array(Image.open(msk_p).convert("L")).astype(np.float32) / 255.0
            char_rgba = _get_base_character_rgba(project_dir)
            vis_rgba = _build_visual_layer_rgba(src_rgb, msk_f, placement=new_place, char_orig_rgba=char_rgba, is_bg_source=False)
            Image.fromarray(vis_rgba, "RGBA").save(out_p)
    rig["extraLayers"] = extra
    _save_rig(project_dir, rig)
    return rig


def refine_layer_mask(project_dir: str, layer_id: str, mask_png_bytes: bytes) -> tuple[dict, dict] | tuple[None, None]:
    """
    Update an existing detached layer's mask from user eraser/restore brush strokes,
    re-extract crisp 100% original pixels from source.jpg, update bbox, and
    non-destructively rebuild character.png (restoring erased pixels back onto the character!).
    """
    rig = _load_rig(project_dir)
    extra = rig.get("extraLayers") or []
    target = None
    for lyr in extra:
        if lyr.get("id") == layer_id:
            target = lyr
            break
    if target is None:
        return None, None

    _ensure_orig_backup(project_dir)
    src_path = os.path.join(project_dir, "source.jpg")
    pil_src = Image.open(src_path).convert("RGB")
    W, H = pil_src.size
    src_rgb = np.array(pil_src)

    # Decode user-edited grayscale/alpha mask PNG
    pil_m = Image.open(io.BytesIO(mask_png_bytes))
    if pil_m.mode in ("RGBA", "LA"):
        # Support either grayscale RGB intensity or alpha mask
        arr = np.array(pil_m.convert("RGBA"))
        # If alpha varies, prefer alpha; otherwise use R channel
        if int(arr[:, :, 3].min()) < 250:
            m_raw = arr[:, :, 3].astype(np.float32) / 255.0
        else:
            m_raw = arr[:, :, 0].astype(np.float32) / 255.0
    else:
        m_raw = np.array(pil_m.convert("L")).astype(np.float32) / 255.0

    if m_raw.shape[:2] != (H, W):
        m_raw = cv2.resize(m_raw, (W, H), interpolation=cv2.INTER_LINEAR)

    # Tiny painterly anti-alias pass so brushed edges integrate cleanly
    mask = np.clip(cv2.GaussianBlur(m_raw, (0, 0), 0.75), 0.0, 1.0)
    mask_u8 = np.clip(np.round(mask * 255.0), 0, 255).astype(np.uint8)

    char_rgba = _get_base_character_rgba(project_dir)
    is_bg_src = target.get("sourceLayer") == "bg"
    layer_rgba = _build_visual_layer_rgba(
        src_rgb,
        mask,
        placement=str(target.get("placement", "front")),
        char_orig_rgba=char_rgba,
        is_bg_source=is_bg_src,
    )
    file_rel = target.get("file") or f"layers/{layer_id}.png"
    mask_rel = target.get("maskFile") or f"layers/{layer_id}_mask.png"
    Image.fromarray(layer_rgba, "RGBA").save(os.path.join(project_dir, file_rel))
    Image.fromarray(mask_u8, "L").save(os.path.join(project_dir, mask_rel))

    bbox, _ = _suggest_pivot_and_bbox(mask, mode=str(target.get("mode", "swing")))
    target["bbox"] = bbox
    rig["extraLayers"] = extra
    _save_rig(project_dir, rig)
    if target.get("sourceLayer") == "bg":
        rebuild_background_layer(project_dir, rig)
    else:
        rebuild_character_layer(project_dir, rig)
    return target, rig


def import_png_layer(
    project_dir: str,
    png_bytes: bytes,
    name: str = "",
    mode: str = "swing",
    placement: str = "front",
    amplitude: float = 1.0,
    speed: float = 1.0,
    subtract_from_char: bool = False,
    chroma_hint: str = "auto",
    auto_align: bool = True,
    follow_parent: float | None = None,
    z_depth: float = 0.0,
    parent_id: str = "auto",
) -> tuple[dict, dict]:
    """
    Import an external transparent OR chroma-keyed PNG/JPG layer (from Nano Banana 3, Gemini App, Photoshop)
    directly into projects/current/layers/<id>.png & rig.json extraLayers[].
    Automatically despills Green/Magenta Chroma Key, strips fake checkerboards, aligns sub-pixel to source.jpg!
    """
    _ensure_orig_backup(project_dir)
    layers_dir = os.path.join(project_dir, "layers")
    os.makedirs(layers_dir, exist_ok=True)

    src_path = os.path.join(project_dir, "source.jpg")
    pil_src = Image.open(src_path).convert("RGB")
    W, H = pil_src.size
    src_rgb = np.array(pil_src)

    pil_in = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    if pil_in.size != (W, H):
        pil_in = pil_in.resize((W, H), Image.LANCZOS)
    rgba = np.array(pil_in)

    rgba, key_method = _smart_extract_alpha_rgba(rgba, chroma_hint=chroma_hint)
    shift = (0.0, 0.0)
    if auto_align:
        rgba, shift = _auto_align_to_source(rgba, src_rgb)

    alpha_f = rgba[:, :, 3].astype(np.float32) / 255.0
    mask_u8 = rgba[:, :, 3]
    bbox, pivot = _suggest_pivot_and_bbox(alpha_f, mode=mode)

    rig = _load_rig(project_dir)
    extra = rig.get("extraLayers") or []
    layer_id = f"layer_{int(time.time() * 1000) % 1000000}_{len(extra) + 1}"

    file_rel = f"layers/{layer_id}.png"
    mask_rel = f"layers/{layer_id}_mask.png"
    rgba = _clean_rgba_for_png(rgba)
    Image.fromarray(rgba, "RGBA").save(os.path.join(project_dir, file_rel))
    Image.fromarray(mask_u8, "L").save(os.path.join(project_dir, mask_rel))

    safe_place = placement if placement in VALID_PLACEMENTS else "front"
    safe_mode = mode if mode in VALID_LAYER_MODES else "swing"
    if follow_parent is None:
        follow_parent = 0.0 if safe_place == "bg_mid" else 0.72
    eff_parent = str(parent_id or "auto").strip()
    if eff_parent == "auto" and safe_place == "bg_mid":
        eff_parent = "none"

    entry = {
        "id": layer_id,
        "name": (name or "").strip() or f"Calque PNG {len(extra) + 1}",
        "file": file_rel,
        "maskFile": mask_rel,
        "placement": safe_place,
        "mode": safe_mode,
        "amplitude": round(float(amplitude), 2),
        "speed": round(float(speed), 2),
        "followParent": round(float(follow_parent), 2),
        "parentId": eff_parent,
        "zDepth": round(float(z_depth), 3),
        "pivotX": float(pivot[0]),
        "pivotY": float(pivot[1]),
        "bbox": bbox,
        "visible": True,
        "external": True,
        "subtractFromChar": bool(subtract_from_char),
        "keyMethod": key_method,
        "alignShift": list(shift),
    }
    extra.append(entry)
    rig["extraLayers"] = extra
    _save_rig(project_dir, rig)
    if subtract_from_char:
        rebuild_character_layer(project_dir, rig)
    return entry, rig


def replace_core_layer(project_dir: str, target: str, png_bytes: bytes, chroma_hint: str = "auto", auto_align: bool = True) -> dict:
    """
    Replace background.png or character.png with an external Nano Banana 3 / Photoshop PNG,
    automatically despilling Chroma Key for character, aligning to source, and recomputing 3D depth!
    """
    src_path = os.path.join(project_dir, "source.jpg")
    pil_src = Image.open(src_path).convert("RGB")
    W, H = pil_src.size
    src_rgb = np.array(pil_src)
    k_bg = max(15, int(round(15 * (max(W, H) / 1920.0)))) | 1
    k_ch = max(11, int(round(11 * (max(W, H) / 1920.0)))) | 1

    if target == "background":
        pil_bg = Image.open(io.BytesIO(png_bytes)).convert("RGB")
        if pil_bg.size != (W, H):
            pil_bg = pil_bg.resize((W, H), Image.LANCZOS)
        pil_bg.save(os.path.join(project_dir, "background_orig.png"))
        pil_bg.save(os.path.join(project_dir, "background.png"))
        try:
            depth_bg = pipeline.estimate_depth(pil_bg)
            depth_bg_u8 = np.clip(cv2.GaussianBlur(depth_bg, (k_bg, k_bg), 0) * 255, 0, 255).astype(np.uint8)
            Image.fromarray(depth_bg_u8, "L").save(os.path.join(project_dir, "depth_bg.png"))
        except Exception as exc:
            print(f"[LayerImport] BG depth update skipped: {exc}", flush=True)
        return {"target": "background", "width": W, "height": H}

    if target == "character":
        pil_ch = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
        if pil_ch.size != (W, H):
            pil_ch = pil_ch.resize((W, H), Image.LANCZOS)
        ch_rgba = np.array(pil_ch)
        ch_rgba, key_method = _smart_extract_alpha_rgba(ch_rgba, chroma_hint=chroma_hint)
        shift = (0.0, 0.0)
        if auto_align:
            ch_rgba, shift = _auto_align_to_source(ch_rgba, src_rgb)
        pil_clean = Image.fromarray(ch_rgba, "RGBA")
        pil_clean.save(os.path.join(project_dir, "character_orig.png"))
        pil_clean.save(os.path.join(project_dir, "character.png"))
        rig = _load_rig(project_dir)
        # Re-apply any subtracting detached layers cleanly
        if any(not lyr.get("external") or lyr.get("subtractFromChar") for lyr in (rig.get("extraLayers") or [])):
            rebuild_character_layer(project_dir, rig)
        try:
            depth_ch = pipeline.estimate_depth(pil_clean.convert("RGB"))
            depth_ch_u8 = np.clip(cv2.GaussianBlur(depth_ch, (k_ch, k_ch), 0) * 255, 0, 255).astype(np.uint8)
            Image.fromarray(depth_ch_u8, "L").save(os.path.join(project_dir, "depth_char.png"))
        except Exception as exc:
            print(f"[LayerImport] Char depth update skipped: {exc}", flush=True)
        return {"target": "character", "width": W, "height": H, "keyMethod": key_method, "alignShift": list(shift)}

    raise ValueError("Target invalide (attendu 'background' ou 'character').")


def import_nb3_pack(
    project_dir: str,
    file_items: list[tuple[str, bytes]],
    exports_dir: str | None = None,
    auto_psd: bool = True,
) -> dict:
    """
    Smart Full-Pack Auto-Assembler for Nano Banana 3 (2 to 12 PNG/JPG layers dropped at once!):
      1. Runs Smart Chroma-Key Despill (#00FF00 / #FF00FF / Checkerboard / Native RGBA) on every file.
      2. Smartly classifies Background, Main Character, Mid-Ground Z-Layers, Back Hair, Front Wisps,
         Cloth/Cape, and Articulated Limbs/Props using filename cues + alpha coverage.
      3. Aligns every layer sub-pixel to source.jpg and sets smart animation modes + parent coupling.
      4. Automatically generates a ready-to-use multi-layer .PSD in exports/!
    """
    if not file_items:
        raise ValueError("Aucun fichier PNG reçu.")

    src_path = os.path.join(project_dir, "source.jpg")
    pil_src = Image.open(src_path).convert("RGB")
    W, H = pil_src.size

    analyzed = []
    for idx, (fname, raw) in enumerate(file_items):
        pil_im = Image.open(io.BytesIO(raw)).convert("RGBA")
        if pil_im.size != (W, H):
            pil_im = pil_im.resize((W, H), Image.LANCZOS)
        arr = np.array(pil_im)
        keyed_arr, key_method = _smart_extract_alpha_rgba(arr, chroma_hint="auto")
        if key_method in ("native_rgba", "chroma_green", "chroma_magenta", "checkerboard_flood"):
            cov = float((keyed_arr[:, :, 3] > 20).mean())
        else:
            cov = float((arr[:, :, 3] > 20).mean())
        analyzed.append({"idx": idx, "name": fname, "low": fname.lower(), "bytes": raw, "cov": cov, "keyMethod": key_method})

    # 1. Pick Background (explicit name match OR opaque >= 82% coverage)
    bg_item = None
    for item in analyzed:
        if any(k in item["low"] for k in ("bg", "background", "decor", "décor", "fond", "01_")) and item["cov"] >= 0.55:
            bg_item = item
            break
    if bg_item is None:
        for item in analyzed:
            if item["cov"] >= 0.82:
                bg_item = item
                break

    transparent_items = [it for it in analyzed if it is not bg_item]

    # 2. Pick Main Character (explicit name match OR largest transparent layer when >=2 transparent layers or bg present)
    char_item = None
    for item in transparent_items:
        if any(k in item["low"] for k in ("character", "perso", "body", "corps", "04_char", "03_char")) and "hair" not in item["low"]:
            char_item = item
            break
    if char_item is None and transparent_items and (bg_item is not None or len(transparent_items) >= 2):
        largest = max(transparent_items, key=lambda x: x["cov"])
        if largest["cov"] >= 0.06 and not any(k in largest["low"] for k in ("back_hair", "front_hair", "midground", "dragon")):
            char_item = largest

    extra_items = [it for it in transparent_items if it is not char_item]
    # Sort unnamed extras largest -> smallest so back hair comes before smaller front wisps
    extra_items.sort(key=lambda x: x["cov"], reverse=True)

    summary = {"backgroundReplaced": False, "characterReplaced": False, "layersAdded": [], "psdPath": None, "psdFilename": None}

    # Clear previous external auto-pack layers when importing a full pack
    if bg_item is not None or char_item is not None or len(extra_items) >= 2:
        rig = _load_rig(project_dir)
        kept = []
        for lyr in (rig.get("extraLayers") or []):
            if lyr.get("external"):
                for k in ("file", "maskFile"):
                    p = os.path.join(project_dir, lyr.get(k, ""))
                    if os.path.isfile(p):
                        try:
                            os.remove(p)
                        except OSError:
                            pass
            else:
                kept.append(lyr)
        rig["extraLayers"] = kept
        _save_rig(project_dir, rig)

    if bg_item is not None:
        replace_core_layer(project_dir, "background", bg_item["bytes"])
        summary["backgroundReplaced"] = True

    if char_item is not None:
        replace_core_layer(project_dir, "character", char_item["bytes"], chroma_hint="auto", auto_align=True)
        summary["characterReplaced"] = True

    rig = _load_rig(project_dir)
    hp = rig.get("headPivot") or {"cx": W * 0.5, "cy": H * 0.35}

    for idx, item in enumerate(extra_items):
        low = item["low"]
        # Infer placement & smart animation mode + nice label
        if any(k in low for k in ("mid", "dragon", "liane", "vine", "tree", "arbre", "02_")):
            placement, mode, amp, spd, fp = "bg_mid", "serpent", 0.45, 0.70, 0.0
            nice_name = "Plan Z Milieu (NB3)"
        elif any(k in low for k in ("back", "arriere", "arrière", "behind", "03_back", "02_back")) or (
            idx == 0 and len(extra_items) >= 2 and not any(k in low for k in ("front", "prop", "limb", "cloth", "cape", "sword", "arm", "earring"))
        ):
            placement, mode, amp, spd, fp = "back", "ribbon", 0.38, 0.68, 0.85
            nice_name = "Cheveux Arrière (NB3)"
        elif any(k in low for k in ("front_hair", "wisp", "meche", "mèche", "frange", "bang", "05_front", "04_front")):
            placement, mode, amp, spd, fp = "front", "ribbon", 0.32, 0.78, 0.90
            nice_name = "Mèches Avant (NB3)"
        elif any(k in low for k in ("cloth", "cape", "robe", "dress", "skirt", "jupe", "voile", "06_cloth", "05_cloth")):
            placement, mode, amp, spd, fp = "front", "cape", 0.42, 0.74, 0.85
            nice_name = "Vêtement / Cape (NB3)"
        elif any(k in low for k in ("limb", "arm", "bras", "hand", "main", "weapon", "arme", "sword", "epee", "épée", "scythe", "faux", "earring", "boucle", "jewel", "prop", "07_")):
            placement, mode, amp, spd, fp = "front", "swing", 0.55, 0.82, 0.92
            nice_name = "Bras / Accessoire (NB3)"
        else:
            placement = "front"
            mode, amp, spd, fp = "ribbon", 0.35, 0.76, 0.85
            base_clean = os.path.splitext(os.path.basename(item["name"]))[0]
            nice_name = f"{base_clean} (NB3)" if base_clean else f"Calque NB3 {idx + 1}"

        entry, rig = import_png_layer(
            project_dir,
            item["bytes"],
            name=nice_name,
            mode=mode,
            placement=placement,
            amplitude=amp,
            speed=spd,
            subtract_from_char=False,
            chroma_hint="auto",
            auto_align=True,
            follow_parent=fp,
            z_depth=0.0,
        )
        if hp and ("cheveux" in nice_name.lower() or "mèches" in nice_name.lower()):
            entry["pivotX"] = round(float(hp["cx"]), 1)
            entry["pivotY"] = round(float(hp["cy"]), 1)
            _save_rig(project_dir, rig)
        summary["layersAdded"].append(entry["name"])

    # 4. Automatically build a clean multi-layer .PSD from the assembled Nano Banana 3 pack!
    if auto_psd:
        try:
            import psd_exporter
            target_exports = exports_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports")
            psd_res = psd_exporter.export_project_psd(project_dir, target_exports, title="NB3_Pack_Complet")
            summary["psdPath"] = psd_res["psdPath"]
            summary["psdFilename"] = psd_res["filename"]
            summary["psdSizeMb"] = psd_res["sizeMb"]
            summary["psdLayerCount"] = psd_res["layerCount"]
        except Exception as psd_exc:
            print(f"[NB3 Pack] Auto-PSD warning: {psd_exc}", flush=True)

    summary["rig"] = _load_rig(project_dir)
    return summary


def delete_detach_layer(project_dir: str, layer_id: str) -> dict:
    rig = _load_rig(project_dir)
    extra = rig.get("extraLayers") or []
    kept = []
    for lyr in extra:
        if lyr.get("id") == layer_id:
            for key in ("file", "maskFile"):
                p = os.path.join(project_dir, lyr.get(key, ""))
                if os.path.isfile(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
        else:
            kept.append(lyr)
    rig["extraLayers"] = kept
    _save_rig(project_dir, rig)
    rebuild_character_layer(project_dir, rig)
    rebuild_background_layer(project_dir, rig)
    return rig
