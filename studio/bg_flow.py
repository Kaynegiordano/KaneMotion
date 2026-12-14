"""
WLOP-Grade Background Directional Flow Map & Articulated Bone Chain Generator.

1. Background Flow Map (`bg_flow.png`):
   RGBA texture encoding continuous Valve/Wallpaper-Engine Dual-Phase Flow:
     - R: flow direction X (128 = 0, 0..255 => -1..+1)
     - G: flow direction Y (128 = 0, 0..255 => -1..+1)
     - B: flow strength (0 = static crisp rock/architecture, 255 = full flow)
     - A: surface type:
         < 120       => Smooth Clouds / Mist / Fog
         120 .. 194  => Calm Water / River / Pool (anisotropic ripples & fine Voronoi caustics)
         195 .. 234  => Waterfall / Rapids (fast streaming flow & white-water foam streaks)
         >= 235      => Concentric Ripples (radial outward waves around foot/stone/impact)

2. Articulated Bone Chains (`rig.boneChains`):
   Auto-generates multi-joint hierarchical chains (2..4 joints per chain)
   for detached/NB3 hair/cape layers (tracing their real medial silhouette
   from anchor pivot to farthest tip) and for the character's main flow axes.
"""

import json
import math
import os
import time
import cv2
import numpy as np
from PIL import Image


def _flow_dims(W: int, H: int, max_side: int = 960):
    scale = min(1.0, float(max_side) / float(max(W, H, 1)))
    fw = max(64, int(round(W * scale)))
    fh = max(64, int(round(H * scale)))
    return fw, fh


def make_empty_bg_flow_map(project_dir: str) -> dict:
    bg_path = os.path.join(project_dir, "background.png")
    if os.path.isfile(bg_path):
        W, H = Image.open(bg_path).size
    else:
        W, H = 1920, 1080
    fw, fh = _flow_dims(W, H)
    arr = np.zeros((fh, fw, 4), dtype=np.uint8)
    arr[..., 0] = 128
    arr[..., 1] = 128
    arr[..., 2] = 0
    arr[..., 3] = 128
    out_path = os.path.join(project_dir, "bg_flow.png")
    Image.fromarray(arr, "RGBA").save(out_path)
    return {"path": out_path, "width": fw, "height": fh, "coveragePct": 0.0, "mode": "empty"}


def generate_bg_flow_map(project_dir: str, mode: str = "auto") -> dict:
    """
    Generate a clean directional flow map for background.png.
    mode:
      - 'auto'   : Detects water/aqua vs sky/clouds/mist automatically
      - 'water'  : Focuses on aquatic / reflective surfaces with gentle ripples
      - 'clouds' : Focuses on sky / clouds / atmospheric mist with silky drift
    """
    bg_path = os.path.join(project_dir, "background.png")
    if not os.path.isfile(bg_path):
        raise FileNotFoundError("background.png introuvable.")

    bg_img = Image.open(bg_path).convert("RGB")
    W, H = bg_img.size
    fw, fh = _flow_dims(W, H)
    rgb = np.array(bg_img.resize((fw, fh), Image.Resampling.LANCZOS), dtype=np.uint8)

    depth_path = os.path.join(project_dir, "depth_bg.png")
    if os.path.isfile(depth_path):
        depth = np.array(
            Image.open(depth_path).convert("L").resize((fw, fh), Image.Resampling.BILINEAR),
            dtype=np.float32,
        ) / 255.0
    else:
        depth = np.full((fh, fw), 0.35, dtype=np.float32)

    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV).astype(np.float32)
    h_deg = hsv[..., 0] * 2.0        # 0..360
    sat = hsv[..., 1] / 255.0        # 0..1
    val = hsv[..., 2] / 255.0        # 0..1

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad_mag = np.sqrt(gx * gx + gy * gy)
    smooth_tex = 1.0 - np.clip(cv2.GaussianBlur(grad_mag, (0, 0), 3.0) * 2.6, 0.0, 1.0)

    yy, xx = np.mgrid[0:fh, 0:fw].astype(np.float32)
    yn = yy / max(1.0, fh - 1.0)
    xn = xx / max(1.0, fw - 1.0)

    # 1a. Calm Water / Pool / River likelihood: aqua/emerald-teal/blue reflective surfaces in lower frame
    lower_water_bias = np.clip((yn - 0.44) / 0.26, 0.0, 1.0)
    # Cover BOTH emerald-teal forest pools (142..180 deg) AND turquoise/blue water (180..238 deg)
    in_aqua = np.clip(1.0 - np.abs(h_deg - 188.0) / 56.0, 0.0, 1.0)
    # Cool blue-vs-red test cleanly rejects warm lilies/skin (B-R < 0) & warm yellow-green moss/foliage (H < 125)!
    not_warm_foliage = np.clip((h_deg - 122.0) / 22.0, 0.0, 1.0)
    r_f = rgb[..., 0].astype(np.float32) / 255.0
    g_f = rgb[..., 1].astype(np.float32) / 255.0
    b_f = rgb[..., 2].astype(np.float32) / 255.0
    cool_tint = np.clip((b_f - r_f - 0.008) / 0.055, 0.0, 1.0)
    water_hue = in_aqua * not_warm_foliage * cool_tint * np.clip((sat - 0.08) / 0.18, 0.0, 1.0) * np.clip((val - 0.05) / 0.16, 0.0, 1.0) * lower_water_bias
    near_aqua = cv2.GaussianBlur(water_hue, (0, 0), max(10.0, fw * 0.038))
    # Bright specular ripples & concentric foam rings sitting inside/next to pools!
    water_spec = np.clip((near_aqua - 0.06) / 0.24, 0.0, 1.0) * np.clip((val - 0.36) / 0.30, 0.0, 1.0) * np.clip((b_f - r_f + 0.02) / 0.07, 0.0, 1.0) * lower_water_bias
    calm_water = np.clip(water_hue * 1.65 + water_spec * 1.15, 0.0, 1.0)
    calm_water *= (0.55 + 0.45 * smooth_tex)
    calm_water = cv2.GaussianBlur(calm_water, (0, 0), max(5.0, fw * 0.014))
    calm_water = np.clip((calm_water - 0.08) / 0.36, 0.0, 1.0)

    # 1b. Waterfall / Rapids likelihood: cool-white/blue-grey vertical chutes (|gx| > |gy|!)
    abs_gx = cv2.GaussianBlur(np.abs(gx), (0, 0), 3.0)
    abs_gy = cv2.GaussianBlur(np.abs(gy), (0, 0), 3.0)
    vert_streak = np.clip((abs_gx - abs_gy * 0.96) / (abs_gx + abs_gy + 0.020), 0.0, 1.0)
    wf_cool = np.clip((b_f - r_f - 0.012) / 0.044, 0.0, 1.0)
    wf_bright = np.clip((val - 0.22) / 0.28, 0.0, 1.0) * np.clip((0.42 - sat) / 0.30, 0.0, 1.0) * wf_cool
    wf_mid_bias = np.clip((yn - 0.14) / 0.12, 0.0, 1.0) * np.clip((0.92 - yn) / 0.15, 0.0, 1.0)
    wf_core = wf_bright * np.clip(vert_streak * 2.8 + 0.45 * np.clip((val - 0.46) / 0.28, 0.0, 1.0), 0.0, 1.0) * wf_mid_bias
    wf_core = cv2.GaussianBlur(wf_core, (0, 0), max(5.5, fw * 0.015))
    waterfall_mask = np.clip((wf_core - 0.09) / 0.28, 0.0, 1.0)

    water_mask = np.maximum(calm_water, waterfall_mask)

    # 2. Sky / Clouds / Atmospheric Mist likelihood: ONLY very far depth + very smooth texture (excludes trees/branches/mountains!)
    very_smooth = np.clip((smooth_tex - 0.55) / 0.35, 0.0, 1.0)
    far_depth = np.clip((0.36 - depth) / 0.28, 0.0, 1.0)
    sky_blue = np.clip(1.0 - np.abs(h_deg - 215.0) / 42.0, 0.0, 1.0) * np.clip(sat * 1.5, 0.0, 1.0)
    mist_bright = np.clip((val - 0.62) / 0.28, 0.0, 1.0) * np.clip((0.28 - sat) / 0.22, 0.0, 1.0)
    upper_bias = np.clip(1.05 - yn * 1.35, 0.0, 1.0)
    cloud_mask = np.clip((far_depth * 0.75 + sky_blue * 0.45 + mist_bright * 0.45) * upper_bias * very_smooth, 0.0, 1.0)
    cloud_mask = cv2.GaussianBlur(cloud_mask, (0, 0), max(5.0, fw * 0.014))
    cloud_mask = np.clip((cloud_mask - 0.28) / 0.48, 0.0, 1.0)

    water_cov = float((water_mask > 0.22).mean())
    cloud_cov = float((cloud_mask > 0.25).mean())

    chosen_mode = mode
    if mode == "auto":
        if water_cov >= 0.08:
            chosen_mode = "water"
        elif cloud_cov >= 0.14:
            chosen_mode = "clouds"
        else:
            chosen_mode = "clouds"

    if chosen_mode == "water":
        strength = water_mask
        is_wf = waterfall_mask > (calm_water * 0.85 + 0.08)
        # Waterfalls flow straight downward (0, +1); calm pools drift gently horizontally/diagonally
        swirl = np.sin(xn * math.pi * 2.4 + yn * 2.0) * 0.16
        fx = np.where(is_wf, swirl * 0.22, 0.82 + swirl).astype(np.float32)
        fy = np.where(is_wf, 0.98, 0.34 + np.cos(xn * 5.0) * 0.12).astype(np.float32)
        # Encode Alpha: 216 = Waterfall/Rapids, 162 = Calm Water/Pool, 128 = neutral
        surface_alpha = np.where(
            strength > 0.08,
            np.where(is_wf, 216, 162),
            128,
        ).astype(np.uint8)
    else:
        strength = cloud_mask
        # Silky atmospheric cloud/mist drift (left -> right with soft upward thermal lift)
        drift = np.sin(yn * math.pi * 1.8 + xn * 1.2) * 0.12
        fx = np.full((fh, fw), 0.96, dtype=np.float32)
        fy = (-0.06 + drift).astype(np.float32)
        surface_alpha = np.full((fh, fw), 82, dtype=np.uint8)

    # Normalize direction vectors
    mag = np.sqrt(fx * fx + fy * fy) + 1e-6
    fx = fx / mag
    fy = fy / mag

    # Blend direction toward neutral (0,0) where strength is tiny
    w_dir = np.clip(strength * 2.5, 0.0, 1.0)
    out = np.zeros((fh, fw, 4), dtype=np.uint8)
    out[..., 0] = np.clip(np.round(128.0 + fx * w_dir * 126.0), 0, 255).astype(np.uint8)
    out[..., 1] = np.clip(np.round(128.0 + fy * w_dir * 126.0), 0, 255).astype(np.uint8)
    out[..., 2] = np.clip(np.round(strength * 225.0), 0, 255).astype(np.uint8)
    out[..., 3] = surface_alpha

    out_path = os.path.join(project_dir, "bg_flow.png")
    Image.fromarray(out, "RGBA").save(out_path)
    cov_pct = round(float((strength > 0.18).mean()) * 100.0, 1)
    return {
        "path": out_path,
        "width": fw,
        "height": fh,
        "coveragePct": cov_pct,
        "mode": chosen_mode,
        "waterPct": round(water_cov * 100.0, 1),
        "cloudPct": round(cloud_cov * 100.0, 1),
    }


def _trace_layer_chain(alpha_u8: np.ndarray, pivot_xy, W: int, H: int, num_joints: int = 4):
    """
    Trace an articulated multi-joint skeleton chain along an RGBA layer's silhouette,
    starting from its anchor pivot and stepping along the medial axis to its farthest tip.
    """
    ys, xs = np.where(alpha_u8 > 40)
    if len(xs) < 60:
        return None
    px0, py0 = float(pivot_xy[0]), float(pivot_xy[1])
    dx = xs.astype(np.float32) - px0
    dy = ys.astype(np.float32) - py0
    dists = np.sqrt(dx * dx + dy * dy)
    max_d = float(np.percentile(dists, 98.5))
    if max_d < max(W, H) * 0.04:
        return None

    # Find farthest tip direction using top 5% farthest pixels' centroid
    tip_mask = dists >= np.percentile(dists, 94.0)
    tip_x = float(xs[tip_mask].mean())
    tip_y = float(ys[tip_mask].mean())

    axis_x = tip_x - px0
    axis_y = tip_y - py0
    axis_len = math.hypot(axis_x, axis_y) + 1e-6
    ux, uy = axis_x / axis_len, axis_y / axis_len

    # Project all silhouette points along anchor->tip axis and compute medial centroid at each slice
    proj = (xs - px0) * ux + (ys - py0) * uy
    perp = -(xs - px0) * uy + (ys - py0) * ux
    p_min = max(0.0, float(np.percentile(proj, 3.0)))
    p_max = float(np.percentile(proj, 97.0))
    span = max(30.0, p_max - p_min)

    joints = [[round(px0, 1), round(py0, 1)]]
    widths = []
    for k in range(1, num_joints):
        frac = k / float(num_joints - 1)
        target_p = p_min + span * frac
        band = np.abs(proj - target_p) <= span * 0.16
        if band.sum() >= 20:
            jx = float(xs[band].mean())
            jy = float(ys[band].mean())
            # Estimate local half-width across perpendicular axis
            w_local = float(np.percentile(np.abs(perp[band] - np.median(perp[band])), 88))
            widths.append(w_local)
        else:
            jx = px0 + ux * target_p
            jy = py0 + uy * target_p
        joints.append([round(jx, 1), round(jy, 1)])

    radius = max(36.0, min(min(W, H) * 0.14, (float(np.median(widths)) * 1.15) if widths else span * 0.24))
    return joints, round(radius, 1)


def generate_auto_bone_chains(project_dir: str) -> dict:
    """
    Build smart WLOP-grade starter bone chains for:
      - Detached / NB3 hair, veil, cape, and ribbon layers (silky 4-joint chains)
      - Character lower-body / tail / hair / head flow axis when clearly articulated
    """
    rig_path = os.path.join(project_dir, "rig.json")
    if not os.path.isfile(rig_path):
        raise FileNotFoundError("rig.json introuvable.")
    with open(rig_path, "r", encoding="utf-8") as f:
        rig = json.load(f)

    W = int(rig.get("width", 1920))
    H = int(rig.get("height", 1080))
    chains = []

    # 1. Auto-chain every detached / NB3 layer (ideal for Back Hair, Front Wisps, Capes, Veils!)
    extra_layers = rig.get("extraLayers") or []
    for idx, lay in enumerate(extra_layers):
        if len(chains) >= 4:
            break
        rel_file = lay.get("file", "")
        fpath = os.path.join(project_dir, rel_file)
        if not rel_file or not os.path.isfile(fpath):
            continue
        im = Image.open(fpath).convert("RGBA")
        if im.size != (W, H):
            im = im.resize((W, H), Image.Resampling.BILINEAR)
        alpha = np.array(im)[..., 3]
        piv = [float(lay.get("pivotX", W * 0.5)), float(lay.get("pivotY", H * 0.25))]
        traced = _trace_layer_chain(alpha, piv, W, H, num_joints=4)
        if not traced:
            continue
        joints, radius = traced
        is_back = str(lay.get("placement", "front")) == "back"
        mode = str(lay.get("mode", "ribbon"))
        is_rigid = mode == "swing"
        c_style = "limb" if is_rigid else ("cloth" if mode == "cape" else ("silk" if is_back else "ribbon"))
        chains.append({
            "id": f"chain_auto_{idx + 1}",
            "name": f"Chaîne — {lay.get('name', f'Calque {idx + 1}')}",
            "target": lay["id"],
            "style": c_style,
            "joints": joints,
            "radius": radius,
            "taper": 0.78 if is_rigid else 0.72,
            "amp": 0.65 if is_back else (0.55 if not is_rigid else 0.45),
            "speed": 0.92 if is_back else 1.05,
            "stiffness": 0.72 if is_rigid else (0.30 if is_back else 0.36),
            "phase": round(idx * 1.15, 2),
            "enabled": True,
        })

    # 2. Auto-chain main Character's extended lower body / tail / skirt if it extends away from chestPivot
    char_path = os.path.join(project_dir, "character.png")
    if os.path.isfile(char_path) and len(chains) < 6:
        cim = Image.open(char_path).convert("RGBA")
        if cim.size != (W, H):
            cim = cim.resize((W, H), Image.Resampling.BILINEAR)
        c_alpha = np.array(cim)[..., 3]
        head_raw = rig.get("headPivot") or {}
        chest_raw = rig.get("chestPivot") or {}
        hx = float(head_raw["cx"] if isinstance(head_raw, dict) and "cx" in head_raw else (head_raw[0] if isinstance(head_raw, list) else W * 0.5))
        hy = float(head_raw["cy"] if isinstance(head_raw, dict) and "cy" in head_raw else (head_raw[1] if isinstance(head_raw, list) else H * 0.32))
        hr = float(head_raw["radius"] if isinstance(head_raw, dict) and "radius" in head_raw else (head_raw[2] if isinstance(head_raw, list) else W * 0.14))
        cx = float(chest_raw["cx"] if isinstance(chest_raw, dict) and "cx" in chest_raw else (chest_raw[0] if isinstance(chest_raw, list) else W * 0.5))
        cy = float(chest_raw["cy"] if isinstance(chest_raw, dict) and "cy" in chest_raw else (chest_raw[1] if isinstance(chest_raw, list) else H * 0.54))
        cr = float(chest_raw["radius"] if isinstance(chest_raw, dict) and "radius" in chest_raw else (chest_raw[2] if isinstance(chest_raw, list) else W * 0.16))

        # Mask out head & upper chest so we trace only the trailing body / tail / skirt / dress
        ys, xs = np.where(c_alpha > 48)
        if len(xs) > 200:
            dist_head = np.hypot(xs - hx, ys - hy)
            dist_chest = np.hypot(xs - cx, ys - cy)
            far_body = (dist_head > hr * 1.35) & (dist_chest > cr * 0.75)
            if far_body.sum() > 400:
                sub_alpha = np.zeros_like(c_alpha)
                sub_alpha[ys[far_body], xs[far_body]] = 255
                # Start chain near lower chest / waist boundary closest to the trailing mass
                fx_mean = float(xs[far_body].mean())
                fy_mean = float(ys[far_body].mean())
                vdx = fx_mean - cx
                vdy = fy_mean - cy
                vlen = math.hypot(vdx, vdy) + 1e-6
                waist_x = cx + (vdx / vlen) * cr * 0.55
                waist_y = cy + (vdy / vlen) * cr * 0.55
                traced_body = _trace_layer_chain(sub_alpha, [waist_x, waist_y], W, H, num_joints=3)
                if traced_body:
                    b_joints, b_rad = traced_body
                    # Check length is meaningful (>= 12% of max dim)
                    span_b = math.hypot(b_joints[-1][0] - b_joints[0][0], b_joints[-1][1] - b_joints[0][1])
                    if span_b >= max(W, H) * 0.12:
                        chains.append({
                            "id": "chain_auto_body",
                            "name": "Membre / Traîne (Articulé)",
                            "target": "char",
                            "style": "limb",
                            "joints": b_joints,
                            "radius": round(min(min(W, H) * 0.14, max(b_rad, min(W, H) * 0.08)), 1),
                            "taper": 0.80,
                            "amp": 0.45,
                            "speed": 0.78,
                            "stiffness": 0.68,
                            "phase": 0.5,
                            "enabled": True,
                        })

    rig["boneChains"] = chains
    with open(rig_path, "w", encoding="utf-8") as f:
        json.dump(rig, f, indent=2, ensure_ascii=False)

    return {"boneChains": chains, "count": len(chains), "rig": rig}
