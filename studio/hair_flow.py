"""
AI Hair Flow & Multi-Strand Physics Map Generator (hair_flow.py)
Generates a 4-channel RGBA Hair Flow Map (`hair_flow.png`) directly from the
illustration pixels (100% non-destructive, zero cutout seams, zero style drift!):
  - R: Strand tangent X (root -> tip), encoded as (tx * 0.5 + 0.5) * 255
  - G: Strand tangent Y (root -> tip), encoded as (ty * 0.5 + 0.5) * 255
  - B: Root-to-Tip Flexibility (0 = locked scalp/face/horns/hands, 255 = free fluttering tips)
  - A: Independent Strand Cluster Phase encoded in [160..255] (always >= 160 so HTML5
       canvas premultiplication never corrupts RGB channels!).
"""

import json
import math
import os
import cv2
import numpy as np
from PIL import Image

import pipeline


def _load_rig(project_dir: str) -> dict:
    rig_path = os.path.join(project_dir, "rig.json")
    if os.path.isfile(rig_path):
        with open(rig_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _get_character_rgba(project_dir: str) -> np.ndarray:
    orig_path = os.path.join(project_dir, "character_orig.png")
    char_path = os.path.join(project_dir, "character.png")
    p = orig_path if os.path.isfile(orig_path) else char_path
    return np.array(Image.open(p).convert("RGBA"))


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _detect_hair_and_accessories(rgb: np.ndarray, alpha: np.ndarray, rig: dict):
    """
    Use Grounding-DINO + SAM 2.1 on CUDA to accurately isolate hair while detecting
    rigid headwear/accessories (horns, headband, crown, tiara, earrings) to keep solid.
    """
    H, W = alpha.shape
    # Composite character over neutral dark gray so Grounding-DINO & SAM see crisp hair edges
    bg_fill = np.full_like(rgb, 36, dtype=np.float32)
    comp = np.clip(rgb.astype(np.float32) * alpha[..., None] + bg_fill * (1.0 - alpha[..., None]), 0, 255).astype(np.uint8)
    pil_comp = Image.fromarray(comp, "RGB")

    char_bin = (alpha > 0.12).astype(np.float32)
    char_area = max(1.0, float((char_bin > 0.5).sum()))

    # Build anatomical negative points (face center, chest, shoulders, hand) so SAM 2.1
    # NEVER grabs the bare neck, shoulders, torso, corset, or hand when segmenting hair!
    neg_pts = []
    fb = rig.get("faceBox")
    if fb:
        fx1, fy1, fx2, fy2 = [float(v) for v in fb]
        neg_pts.append([(fx1 + fx2) * 0.5, (fy1 + fy2) * 0.55])  # nose/mouth center
        neg_pts.append([(fx1 + fx2) * 0.5, min(float(H - 1), fy2 + (fy2 - fy1) * 0.18)])  # neck
    cp = rig.get("chestPivot")
    if cp:
        cx, cy = float(cp["cx"]), float(cp["cy"])
        neg_pts.append([cx, cy])
        cr = float(cp.get("radius", min(W, H) * 0.14))
        for dx_m in (-0.75, 0.75):
            px = float(np.clip(cx + dx_m * cr, 0, W - 1))
            if alpha[int(round(cy)), int(round(px))] > 0.5:
                neg_pts.append([px, cy])
    hnd = rig.get("handPivot")
    if hnd and float(hnd.get("radius", 0)) > 15:
        neg_pts.append([float(hnd["cx"]), float(hnd["cy"])])

    # 1. Detect hair regions via Grounding-DINO + negative-guided SAM 2.1
    hair_mask = np.zeros((H, W), dtype=np.float32)
    try:
        hair_dets = pipeline.detect_objects(
            pil_comp, "hair. braid. bangs. ponytail.", box_threshold=0.18, text_threshold=0.16
        )
        proc, sam_model = pipeline._get_sam2()
        import torch
        for d in hair_dets[:4]:
            box = [float(v) for v in d["box"]]
            bw, bh = box[2] - box[0], box[3] - box[1]
            if bw < 20 or bh < 20:
                continue
            # Filter negative points to those inside/near this box (keeps SAM focused strictly on hair)
            local_neg = [
                pt for pt in neg_pts
                if (box[0] - bw * 0.15) <= pt[0] <= (box[2] + bw * 0.15)
                and (box[1] - bh * 0.15) <= pt[1] <= (box[3] + bh * 0.15)
            ]
            # Sample 1-2 positive points in the upper hair crown/band inside the box, away from face center
            pos_pts = []
            if d["label"] in ("braid", "ponytail"):
                pos_pts.append([(box[0] + box[2]) * 0.5, (box[1] + box[3]) * 0.5])
            else:
                # Upper band of hair box (scalp/top hair)
                py_top = min(float(H - 1), box[1] + bh * 0.14)
                for frac in (0.35, 0.65):
                    px_top = float(np.clip(box[0] + bw * frac, 0, W - 1))
                    if alpha[int(round(py_top)), int(round(px_top))] > 0.35:
                        pos_pts.append([px_top, py_top])

            sam_kw = {"images": pil_comp, "input_boxes": [[box]], "return_tensors": "pt"}
            if pos_pts or local_neg:
                pts_all = pos_pts + local_neg
                lbl_all = [1] * len(pos_pts) + [0] * len(local_neg)
                sam_kw["input_points"] = [[pts_all]]
                sam_kw["input_labels"] = [[lbl_all]]
            inputs = proc(**sam_kw).to(pipeline.DEVICE)
            with torch.no_grad():
                outputs = sam_model(**inputs)
            ms = proc.post_process_masks(outputs.pred_masks.cpu(), inputs["original_sizes"].cpu())[0]
            ious = outputs.iou_scores[0, 0].detach().cpu().numpy()
            # Pick highest-IoU mask that does NOT swallow the entire character body (>58% of char_area)
            best_m = None
            best_iou = -1.0
            for i in range(ms.shape[1]):
                cand = (ms[0, i].numpy() > 0.0)
                cand_in_char = float((cand & (char_bin > 0.5)).sum())
                if cand_in_char <= char_area * 0.58 and float(ious[i]) > best_iou:
                    best_iou = float(ious[i])
                    best_m = cand.astype(np.float32)
            if best_m is not None:
                hair_mask = np.maximum(hair_mask, best_m)
    except Exception as exc:
        print(f"[HairFlow] SAM hair detection warning: {exc}", flush=True)

    # Restrict strictly to character silhouette
    hair_mask = hair_mask * np.clip(alpha * 1.15, 0.0, 1.0)

    # Extra skin/body leak guard: exclude bright/warm bare skin on shoulders/chest/neck/arms
    # when hair color is significantly darker or clearly distinct from face skin!
    if fb is not None and float((hair_mask > 0.4).sum()) > 200:
        fx1, fy1, fx2, fy2 = [int(np.clip(round(v), 0, W - 1 if i % 2 == 0 else H - 1)) for i, v in enumerate(fb)]
        f_patch = rgb[fy1:max(fy1 + 4, fy2), fx1:max(fx1 + 4, fx2)]
        # Sample mid-bright cheek/forehead skin color (55th..85th luminance percentile)
        f_lum = f_patch.mean(axis=-1)
        lo_s, hi_s = np.percentile(f_lum, 55), np.percentile(f_lum, 88)
        skin_px = f_patch[(f_lum >= lo_s) & (f_lum <= hi_s)]
        if len(skin_px) > 50:
            skin_med = np.median(skin_px, axis=0).astype(np.float32)
            # Sample crown hair color (top 25% of hair_mask)
            hy_idx, hx_idx = np.where(hair_mask > 0.5)
            if len(hy_idx) > 100:
                top_cut = np.percentile(hy_idx, 28)
                top_px = rgb[hy_idx[hy_idx <= top_cut], hx_idx[hy_idx <= top_cut]].astype(np.float32)
                hair_med = np.median(top_px, axis=0)
                skin_hair_dist = float(np.linalg.norm(skin_med - hair_med))
                # If hair color is distinct from skin (e.g. black, brown, silver, red, blue hair),
                # strip any bare-skin pixels below the chin that leaked into hair_mask!
                if skin_hair_dist > 45.0:
                    rgb_f = rgb.astype(np.float32)
                    d_to_skin = np.linalg.norm(rgb_f - skin_med[None, None, :], axis=-1)
                    d_to_hair = np.linalg.norm(rgb_f - hair_med[None, None, :], axis=-1)
                    yy = np.arange(H, dtype=np.float32)[:, None]
                    below_chin = _smoothstep(float(fy2) - (fy2 - fy1) * 0.15, float(fy2) + (fy2 - fy1) * 0.08, yy)
                    is_bare_skin = (d_to_skin < min(62.0, skin_hair_dist * 0.52)) & (d_to_skin < d_to_hair * 0.85)
                    skin_strip = cv2.GaussianBlur((is_bare_skin.astype(np.float32) * below_chin), (11, 11), 0)
                    hair_mask = hair_mask * np.clip(1.0 - skin_strip * 1.4, 0.0, 1.0)

    # Fallback / complement if SAM missed hair completely
    if float((hair_mask > 0.4).sum()) < max(400.0, float(char_bin.sum()) * 0.03):
        parts_path = None
        # Heuristic around head if needed
        hp = rig.get("headPivot") or {"cx": W * 0.5, "cy": H * 0.3, "radius": min(W, H) * 0.25}
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        dist = np.hypot((xx - hp["cx"]) / (hp["radius"] * 1.1), (yy - hp["cy"]) / (hp["radius"] * 1.35))
        hair_mask = np.maximum(hair_mask, _smoothstep(1.3, 0.7, dist) * char_bin)

    # 2. Detect rigid headwear/accessories inside head area (headband, horns, crown, tiara)
    rigid_acc = np.zeros((H, W), dtype=np.float32)
    face_box = rig.get("faceBox")
    hp = rig.get("headPivot")
    if hp is not None:
        hx, hy, hr = float(hp["cx"]), float(hp["cy"]), float(hp.get("radius", min(W, H) * 0.22))
        x0 = max(0, int(hx - hr * 1.1))
        y0 = max(0, int(hy - hr * 1.1))
        x1 = min(W, int(hx + hr * 1.1))
        y1 = min(H, int(hy + hr * 0.6))
        if (x1 - x0) > 40 and (y1 - y0) > 40:
            crop = pil_comp.crop((x0, y0, x1, y1))
            try:
                acc_dets = pipeline.detect_objects(
                    crop, "headband. horn. horns. crown. tiara. hat.",
                    box_threshold=0.22, text_threshold=0.20,
                )
                for d in acc_dets[:4]:
                    bx1, by1, bx2, by2 = d["box"]
                    bw, bh = bx2 - bx1, by2 - by1
                    # Ignore giant boxes covering the entire head/hair
                    if bw > (x1 - x0) * 0.85 and bh > (y1 - y0) * 0.75:
                        continue
                    full_box = [x0 + bx1, y0 + by1, x0 + bx2, y0 + by2]
                    am = pipeline.segment_with_sam2(pil_comp, full_box)
                    # Only treat compact shapes as rigid accessories (not whole hair!)
                    if float((am > 0.5).sum()) < float((hair_mask > 0.5).sum()) * 0.35:
                        rigid_acc = np.maximum(rigid_acc, am)
            except Exception as exc:
                print(f"[HairFlow] Accessory shield warning: {exc}", flush=True)

    return hair_mask, rigid_acc


def _build_protection_mask(H: int, W: int, rig: dict, rigid_acc: np.ndarray) -> np.ndarray:
    """
    Build a smooth 0..1 protection mask (1 = keep completely rigid, 0 = allowed to move):
    Protects eyes, nose, mouth, central face, hands/fingers, and rigid accessories (headband/horns).
    """
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    prot = np.zeros((H, W), dtype=np.float32)

    # 1. Eyes + Nose + Lips + Core Face Protection (oriented along inter-ocular angle!)
    eyes = rig.get("eyes") or []
    if len(eyes) >= 2:
        e0, e1 = eyes[0], eyes[1]
        dx = float(e1["cx"]) - float(e0["cx"])
        dy = float(e1["cy"]) - float(e0["cy"])
        inter = max(18.0, math.hypot(dx, dy))
        ang = math.atan2(dy, dx)
        ca, sa = math.cos(ang), math.sin(ang)
        ex_x, ex_y = ca, sa
        ey_x, ey_y = -sa, ca

        # Protect each eye generously so eyelashes & irises never bend
        for e in eyes:
            rx = max(14.0, float(e["rx"]) * 1.55)
            ry = max(10.0, float(e["ry"]) * 1.95)
            px = xx - float(e["cx"])
            py = yy - float(e["cy"])
            lx = px * ex_x + py * ex_y
            ly = px * ey_x + py * ey_y
            d = np.hypot(lx / rx, ly / ry)
            prot = np.maximum(prot, 1.0 - _smoothstep(0.75, 1.25, d))

        # Protect nose + cheeks + mouth triangle below the eyes (leaves forehead bangs free!)
        mid_x = 0.5 * (float(e0["cx"]) + float(e1["cx"]))
        mid_y = 0.5 * (float(e0["cy"]) + float(e1["cy"]))
        fcx = mid_x + ey_x * inter * 0.48
        fcy = mid_y + ey_y * inter * 0.48
        px = xx - fcx
        py = yy - fcy
        lx = px * ex_x + py * ex_y
        ly = px * ey_x + py * ey_y
        # Slightly narrow oval hugging eyes -> nose -> lips -> chin without blocking side hair locks!
        d_face = np.hypot(lx / (inter * 0.72), ly / (inter * 0.78))
        prot = np.maximum(prot, 1.0 - _smoothstep(0.68, 1.08, d_face))
    elif rig.get("faceBox"):
        fx1, fy1, fx2, fy2 = rig["faceBox"]
        fcx, fcy = 0.5 * (fx1 + fx2), 0.5 * (fy1 + fy2)
        frx, fry = max(20.0, (fx2 - fx1) * 0.36), max(20.0, (fy2 - fy1) * 0.40)
        d = np.hypot((xx - fcx) / frx, (yy - (fcy + fry * 0.12)) / fry)
        prot = np.maximum(prot, 1.0 - _smoothstep(0.70, 1.12, d))

    # 2. Protect articulated hands & fingers (and handPivot) so hair behind them never warps fingers
    hands = rig.get("hands") or []
    for h in hands:
        wx, wy = float(h.get("wristX", 0)), float(h.get("wristY", 0))
        tx, ty = float(h.get("tipX", 0)), float(h.get("tipY", 0))
        rad = max(24.0, float(h.get("radius", 60.0)))
        span_x, span_y = tx - wx, ty - wy
        hlen = math.hypot(span_x, span_y)
        if hlen > 10.0:
            ax, ay = span_x / hlen, span_y / hlen
            rx, ry = xx - wx, yy - wy
            proj = np.clip((rx * ax + ry * ay) / hlen, 0.0, 1.0)
            cx_seg = wx + ax * proj * hlen
            cy_seg = wy + ay * proj * hlen
            d_hand = np.hypot(xx - cx_seg, yy - cy_seg) / (rad * 0.92)
            prot = np.maximum(prot, 1.0 - _smoothstep(0.55, 1.05, d_hand))
    hp_hand = rig.get("handPivot")
    if hp_hand and float(hp_hand.get("radius", 0)) > 15:
        hx, hy = float(hp_hand["cx"]), float(hp_hand["cy"])
        hr = float(hp_hand["radius"]) * 0.52
        d_hp = np.hypot(xx - hx, yy - hy) / max(18.0, hr)
        prot = np.maximum(prot, 1.0 - _smoothstep(0.55, 1.05, d_hp))

    # 3. Rigid accessories (headband, horns, crown)
    if float(rigid_acc.max()) > 0.1:
        sc = max(1.0, max(W, H) / 1920.0)
        kd = max(9, int(round(9 * sc))) | 1
        kb = max(13, int(round(13 * sc))) | 1
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kd, kd))
        acc_dil = cv2.dilate((rigid_acc > 0.35).astype(np.float32), k, iterations=1)
        acc_soft = cv2.GaussianBlur(acc_dil, (kb, kb), 0)
        prot = np.maximum(prot, np.clip(acc_soft * 1.15, 0.0, 1.0))

    return np.clip(prot, 0.0, 1.0)


def _compute_structure_tensor_flow(rgb: np.ndarray, hair_mask: np.ndarray, crown_x: float, crown_y: float):
    """
    Compute true local painted brushstroke tangent field inside hair using multi-scale
    Structure Tensor, consistently oriented root -> tip away from the scalp crown.
    """
    H, W = hair_mask.shape
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0

    # High-precision Scharr derivatives
    gx = cv2.Scharr(gray, cv2.CV_32F, 1, 0)
    gy = cv2.Scharr(gray, cv2.CV_32F, 0, 1)

    jxx = gx * gx
    jxy = gx * gy
    jyy = gy * gy

    # Multi-scale tensor smoothing (resolution-aware for 1080p / 2K / 4K)
    sc = max(0.75, max(W, H) / 1920.0)
    jxx_s = 0.45 * cv2.GaussianBlur(jxx, (0, 0), 4.5 * sc) + 0.55 * cv2.GaussianBlur(jxx, (0, 0), 11.0 * sc)
    jxy_s = 0.45 * cv2.GaussianBlur(jxy, (0, 0), 4.5 * sc) + 0.55 * cv2.GaussianBlur(jxy, (0, 0), 11.0 * sc)
    jyy_s = 0.45 * cv2.GaussianBlur(jyy, (0, 0), 4.5 * sc) + 0.55 * cv2.GaussianBlur(jyy, (0, 0), 11.0 * sc)

    # Eigenvector of SMALLEST eigenvalue = tangent direction along painted hair strands!
    theta = 0.5 * np.arctan2(2.0 * jxy_s, jxx_s - jyy_s) + (math.pi * 0.5)
    tx = np.cos(theta)
    ty = np.sin(theta)

    # Local stroke coherence (0 = flat patch, 1 = strong directional hair strands)
    diff = jxx_s - jyy_s
    coherence = np.sqrt(diff * diff + 4.0 * jxy_s * jxy_s) / (jxx_s + jyy_s + 1e-5)
    coherence = np.clip(coherence * 1.35, 0.0, 1.0)

    # Gravity + outward-from-crown reference vector (always points root -> tip!)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ref_x = (xx - crown_x) * 0.42
    ref_y = np.maximum(35.0, (yy - crown_y) * 1.10 + 45.0)
    ref_len = np.hypot(ref_x, ref_y) + 1e-5
    ref_x /= ref_len
    ref_y /= ref_len

    # Align tangent sign with root -> tip reference
    dot_ref = tx * ref_x + ty * ref_y
    flip = np.where(dot_ref < 0.0, -1.0, 1.0)
    tx *= flip
    ty *= flip

    # Blend painted brushstroke direction with smooth gravity prior where coherence is weak
    w_coh = np.clip(coherence * 0.85, 0.15, 0.88)
    vx = tx * w_coh + ref_x * (1.0 - w_coh)
    vy = ty * w_coh + ref_y * (1.0 - w_coh)

    # Smooth vector field cleanly so adjacent pixels inside a lock never jitter
    vx = cv2.GaussianBlur(vx, (0, 0), 7.5 * sc)
    vy = cv2.GaussianBlur(vy, (0, 0), 7.5 * sc)
    vlen = np.hypot(vx, vy) + 1e-5
    vx /= vlen
    vy /= vlen

    return vx.astype(np.float32), vy.astype(np.float32), coherence.astype(np.float32)


def _compute_flexibility_map(
    hair_mask: np.ndarray,
    prot_mask: np.ndarray,
    char_alpha: np.ndarray,
    crown_x: float,
    crown_y: float,
    head_r: float,
    eyes: list,
):
    """
    Compute smooth 0..1 root-to-tip flexibility:
      - 0.0 at scalp crown, headband/horns, eyes/face core, and hands
      - 0.18..0.42 on delicate forehead bangs
      - 0.45..1.00 progressively along side/back locks toward free tips & wispy edges!
    """
    H, W = hair_mask.shape
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    # Soft hair binary & bounding extent
    h_bin = (hair_mask > 0.25).astype(np.uint8)
    ys, xs = np.where(h_bin > 0)
    if len(ys) < 30:
        return np.zeros((H, W), dtype=np.float32)

    hair_top = float(ys.min())
    hair_bot = float(ys.max())
    hair_h = max(60.0, hair_bot - hair_top)

    # 1. Radial/vertical distance from scalp crown (0 at crown/scalp -> 1 at tips)
    dy_down = np.maximum(0.0, yy - crown_y)
    dx_side = np.abs(xx - crown_x)
    # Elliptical distance from scalp anchor
    scalp_dist = np.hypot(dx_side / max(40.0, head_r * 0.95), dy_down / max(60.0, hair_h * 0.72))
    base_flex = _smoothstep(0.18, 1.05, scalp_dist)

    # 2. Vertical length ramp (lower hair ends always sway freer than top of head)
    vert_flex = _smoothstep(hair_top + hair_h * 0.12, hair_top + hair_h * 0.78, yy)

    # 3. Free-air outer edge & wispy tip boost!
    # Pixels near the outer silhouette of the character (wisps floating in the air) get extra freedom!
    solid_char = (char_alpha > 0.5).astype(np.uint8)
    dist_to_air = cv2.distanceTransform(solid_char, cv2.DIST_L2, 5).astype(np.float32)
    outer_wisp = 1.0 - _smoothstep(8.0, max(36.0, head_r * 0.42), dist_to_air)

    # Combine smoothly: root anchored at top, fluid through mid-lengths & outer tips
    flex = np.clip(base_flex * 0.58 + vert_flex * 0.34 + outer_wisp * 0.26 * _smoothstep(0.12, 0.45, scalp_dist), 0.0, 1.0)

    # Keep top scalp cap firmly anchored so head top never detaches from background/headband
    scalp_lock = 1.0 - _smoothstep(hair_top, hair_top + hair_h * 0.22, yy)
    flex *= (1.0 - scalp_lock * 0.90)

    # Apply anatomical protection (face/eyes/horns/headband/hands = 0 movement!)
    flex *= (1.0 - prot_mask)

    # Extra-silky feathering so hair bends in one seamless organic curve (zero harsh edges!)
    sc = max(0.75, max(W, H) / 1920.0)
    k1 = max(15, int(round(15 * sc))) | 1
    k2 = max(21, int(round(21 * sc))) | 1
    hair_soft = cv2.GaussianBlur(np.clip(hair_mask, 0.0, 1.0), (k1, k1), 0)
    flex = cv2.GaussianBlur(flex * hair_soft, (k2, k2), 0)

    # Normalize gently so active tips reach ~0.92..1.00
    p96 = float(np.percentile(flex[h_bin > 0], 96)) if np.any(h_bin > 0) else 1.0
    if p96 > 0.15:
        flex = np.clip(flex / max(0.55, p96), 0.0, 1.0)

    # Re-enforce strict protection after normalization (guarantee zero eye/horn bleed!)
    flex *= (1.0 - prot_mask)
    flex *= np.clip(hair_soft * 1.25, 0.0, 1.0)
    return np.clip(flex, 0.0, 1.0).astype(np.float32)


def _compute_strand_phases(
    rgb: np.ndarray,
    hair_mask: np.ndarray,
    vx: np.ndarray,
    vy: np.ndarray,
    crown_x: float,
    crown_y: float,
):
    """
    Assign independent, strand-coherent phase offsets (0..1) so adjacent hair locks
    undulate out of phase like real separated Live2D hair strands — while staying
    100% coherent from root to tip along each individual lock!
    """
    H, W = hair_mask.shape
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    # Broad, silky macro-lock timing lag across the head (zero high-frequency striping or paint shear!)
    ang = np.arctan2(xx - crown_x, np.maximum(20.0, yy - crown_y))
    # Smooth progression across 3-4 broad natural lock groups (left back, left side, bangs, right shoulder)
    sector_wave = 0.5 + 0.36 * np.sin(ang * 2.8 + 0.35) + 0.12 * np.cos(ang * 5.2 - 0.6)
    phase = np.clip(sector_wave, 0.04, 0.96).astype(np.float32)

    # Anisotropic directional smoothing ALONG (vx, vy) so each lock moves as one unbroken ribbon
    step = max(5.0, min(H, W) * 0.010)
    for _ in range(5):
        mx_f = np.clip(xx + vx * step, 0, W - 1).astype(np.float32)
        my_f = np.clip(yy + vy * step, 0, H - 1).astype(np.float32)
        mx_b = np.clip(xx - vx * step, 0, W - 1).astype(np.float32)
        my_b = np.clip(yy - vy * step, 0, H - 1).astype(np.float32)
        p_f = cv2.remap(phase, mx_f, my_f, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        p_b = cv2.remap(phase, mx_b, my_b, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        phase = 0.36 * phase + 0.32 * p_f + 0.32 * p_b

    # Wide silky blur guarantees neighboring pixels never shear against each other
    sc = max(0.75, max(W, H) / 1920.0)
    phase = cv2.GaussianBlur(phase, (0, 0), 18.0 * sc)
    return np.clip(phase, 0.0, 1.0).astype(np.float32)


def generate_hair_flow_map(project_dir: str) -> dict:
    """
    Generate `projects/current/hair_flow.png` (RGBA) using AI Hair Segmentation +
    Structure Tensor Flow + Root-to-Tip Flexibility + Multi-Strand Phase Separation.
    """
    rgba = _get_character_rgba(project_dir)
    H, W = rgba.shape[:2]
    rgb = rgba[:, :, :3]
    char_alpha = rgba[:, :, 3].astype(np.float32) / 255.0
    rig = _load_rig(project_dir)

    # Locate scalp crown cleanly from eyes / headPivot / faceBox
    eyes = rig.get("eyes") or []
    hp = rig.get("headPivot") or {"cx": W * 0.5, "cy": H * 0.30, "radius": min(W, H) * 0.25}
    head_r = float(hp.get("radius", min(W, H) * 0.25))

    if len(eyes) >= 2:
        e0, e1 = eyes[0], eyes[1]
        dx = float(e1["cx"]) - float(e0["cx"])
        dy = float(e1["cy"]) - float(e0["cy"])
        inter = max(20.0, math.hypot(dx, dy))
        ang = math.atan2(dy, dx)
        # Up-axis perpendicular to eye line
        up_x, up_y = math.sin(ang), -math.cos(ang)
        mid_x = 0.5 * (float(e0["cx"]) + float(e1["cx"]))
        mid_y = 0.5 * (float(e0["cy"]) + float(e1["cy"]))
        crown_x = mid_x + up_x * inter * 1.18
        crown_y = mid_y + up_y * inter * 1.18
    else:
        crown_x = float(hp["cx"])
        crown_y = max(0.0, float(hp["cy"]) - head_r * 0.52)

    hair_mask, rigid_acc = _detect_hair_and_accessories(rgb, char_alpha, rig)
    prot_mask = _build_protection_mask(H, W, rig, rigid_acc)
    vx, vy, _ = _compute_structure_tensor_flow(rgb, hair_mask, crown_x, crown_y)
    flex = _compute_flexibility_map(hair_mask, prot_mask, char_alpha, crown_x, crown_y, head_r, eyes)
    phase = _compute_strand_phases(rgb, hair_mask, vx, vy, crown_x, crown_y)

    # Encode RGBA hair_flow.png:
    #   R = (vx * 0.5 + 0.5) * 255
    #   G = (vy * 0.5 + 0.5) * 255
    #   B = flex * 255
    #   A = 160 + phase * 95   (active hair); 255 on non-hair pixels (flex == 0)
    # Keeping A >= 160 guarantees HTML5 canvas never destroys RGB via alpha premultiplication!
    out = np.zeros((H, W, 4), dtype=np.uint8)
    active = flex > 0.015

    r_ch = np.where(active, np.clip((vx * 0.5 + 0.5) * 255.0, 0, 255), 128.0)
    g_ch = np.where(active, np.clip((vy * 0.5 + 0.5) * 255.0, 0, 255), 255.0)
    b_ch = np.clip(flex * 255.0, 0, 255)
    a_ch = np.where(active, np.clip(160.0 + phase * 95.0, 160.0, 255.0), 255.0)

    out[:, :, 0] = np.round(r_ch).astype(np.uint8)
    out[:, :, 1] = np.round(g_ch).astype(np.uint8)
    out[:, :, 2] = np.round(b_ch).astype(np.uint8)
    out[:, :, 3] = np.round(a_ch).astype(np.uint8)

    out_path = os.path.join(project_dir, "hair_flow.png")
    Image.fromarray(out, "RGBA").save(out_path)

    active_pct = round(float(active.sum()) / float(H * W) * 100.0, 2)
    return {
        "file": "hair_flow.png",
        "width": W,
        "height": H,
        "activePct": active_pct,
        "crown": [round(float(crown_x), 1), round(float(crown_y), 1)],
    }


def make_empty_hair_flow_map(project_dir: str) -> dict:
    """Reset hair_flow.png to a neutral zero-flexibility RGBA texture."""
    rgba = _get_character_rgba(project_dir)
    H, W = rgba.shape[:2]
    out = np.zeros((H, W, 4), dtype=np.uint8)
    out[:, :, 0] = 128
    out[:, :, 1] = 255
    out[:, :, 2] = 0
    out[:, :, 3] = 255
    out_path = os.path.join(project_dir, "hair_flow.png")
    Image.fromarray(out, "RGBA").save(out_path)
    return {"file": "hair_flow.png", "width": W, "height": H, "activePct": 0.0}
