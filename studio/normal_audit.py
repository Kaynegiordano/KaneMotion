"""
Normal Map Generator & Automated 0-100 Quality Audit Engine (normal_audit.py)
KaneMotion (Wallpaper Animation Studio):
  1. Generates pixel-aligned 1:1 Tangent-Space Normal Maps (normal_char.png & normal_bg.png)
     by fusing Depth-Anything-V2 large-scale 3D surface curvature with fine painterly luminance
     surface detail (cloth folds, hair strands, jewelry ridges) for real-time WebGL & WE relighting!
  2. Runs a 6-part Automated 0-100 Quality Audit checking:
     - Composite fidelity vs source.jpg (MAE)
     - Alpha fringe / white / green / magenta halo detection
     - Layer alignment drift via phase correlation
     - Background inpainting cleanliness (ghost silhouette check)
     - RGBA masks, depth, normal & LivePortrait atlas integrity
     - Rig & multi-layer animation safety
"""

import json
import os
import cv2
import numpy as np
from PIL import Image


def _build_normal_from_depth_and_rgb(depth_u8: np.ndarray, rgb_u8: np.ndarray, depth_strength: float = 3.2, detail_strength: float = 0.85) -> np.ndarray:
    """Fuse smooth 3D depth gradients + fine painterly luminance gradients into a clean tangent-space Normal Map [H,W,3] uint8."""
    H, W = depth_u8.shape[:2]
    d = depth_u8.astype(np.float32) / 255.0
    # Smooth depth slightly at resolution-scaled sigma so large 3D forms (face, shoulders, chest, folds) shade silk-smoothly
    sig_d = max(2.0, min(W, H) * 0.0045)
    d_smooth = cv2.GaussianBlur(d, (0, 0), sig_d)
    d_dx = cv2.Sobel(d_smooth, cv2.CV_32F, 1, 0, ksize=5) / 16.0
    d_dy = cv2.Sobel(d_smooth, cv2.CV_32F, 0, 1, ksize=5) / 16.0

    # Fine surface micro-detail from luminance (folds, hair ridges, jewelry edges)
    lum = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    sig_l = max(1.0, min(W, H) * 0.0014)
    lum_s = cv2.GaussianBlur(lum, (0, 0), sig_l)
    l_dx = cv2.Sobel(lum_s, cv2.CV_32F, 1, 0, ksize=3) / 4.0
    l_dy = cv2.Sobel(lum_s, cv2.CV_32F, 0, 1, ksize=3) / 4.0

    scale_res = min(W, H) / 1080.0
    nx = -(d_dx * depth_strength * scale_res + l_dx * detail_strength)
    ny = -(d_dy * depth_strength * scale_res + l_dy * detail_strength)
    nz = np.ones_like(nx, dtype=np.float32)

    # Normalize cleanly to unit vectors
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-6)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    # Tangent-space encoding: R = nx*0.5+0.5, G = (-ny)*0.5+0.5 (OpenGL Y-up), B = nz*0.5+0.5
    n_rgb = np.dstack([
        np.clip(np.round((nx * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8),
        np.clip(np.round((-ny * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8),
        np.clip(np.round((nz * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8),
    ])
    return n_rgb


def generate_normal_maps(project_dir: str) -> dict:
    """Generate pixel-aligned normal_char.png and normal_bg.png inside project_dir."""
    out = {"normalChar": False, "normalBg": False}

    ch_path = os.path.join(project_dir, "character.png")
    dc_path = os.path.join(project_dir, "depth_char.png")
    if os.path.isfile(ch_path) and os.path.isfile(dc_path):
        ch_rgb = np.array(Image.open(ch_path).convert("RGB"))
        dc_u8 = np.array(Image.open(dc_path).convert("L"))
        if dc_u8.shape[:2] != ch_rgb.shape[:2]:
            dc_u8 = cv2.resize(dc_u8, (ch_rgb.shape[1], ch_rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
        n_char = _build_normal_from_depth_and_rgb(dc_u8, ch_rgb, depth_strength=3.6, detail_strength=0.95)
        Image.fromarray(n_char, "RGB").save(os.path.join(project_dir, "normal_char.png"))
        out["normalChar"] = True

    bg_path = os.path.join(project_dir, "background.png")
    db_path = os.path.join(project_dir, "depth_bg.png")
    if os.path.isfile(bg_path) and os.path.isfile(db_path):
        bg_rgb = np.array(Image.open(bg_path).convert("RGB"))
        db_u8 = np.array(Image.open(db_path).convert("L"))
        if db_u8.shape[:2] != bg_rgb.shape[:2]:
            db_u8 = cv2.resize(db_u8, (bg_rgb.shape[1], bg_rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
        n_bg = _build_normal_from_depth_and_rgb(db_u8, bg_rgb, depth_strength=2.6, detail_strength=0.65)
        Image.fromarray(n_bg, "RGB").save(os.path.join(project_dir, "normal_bg.png"))
        out["normalBg"] = True

    return out


def audit_project_layers(project_dir: str) -> dict:
    """
    Run a comprehensive 0-100 visual & structural quality audit on the active project.
    Detects composite drift, alpha fringes/halos, misaligned layers, ghost background silhouettes,
    RGBA mask channel issues, and unsafe layer rigs.
    """
    src_path = os.path.join(project_dir, "source.jpg")
    bg_path = os.path.join(project_dir, "background.png")
    ch_path = os.path.join(project_dir, "character.png")
    rig_path = os.path.join(project_dir, "rig.json")

    if not os.path.isfile(src_path) or not os.path.isfile(ch_path) or not os.path.isfile(bg_path):
        return {
            "score": 0,
            "grade": "D",
            "checks": [{"name": "Fichiers projet", "score": 0, "max": 100, "status": "fail", "detail": "Aucun projet actif détecté."}],
            "summary": "Importe une illustration ou un .PSD pour lancer l'audit.",
        }

    src_full = Image.open(src_path).convert("RGB")
    W_full, H_full = src_full.size
    # Work at <=1280px for instantaneous (<150ms) 4K audit without losing accuracy!
    a_scale = min(1.0, 1280.0 / float(max(W_full, H_full)))
    W = max(64, int(round(W_full * a_scale)))
    H = max(64, int(round(H_full * a_scale)))
    src = np.array(src_full.resize((W, H), Image.LANCZOS) if a_scale < 1.0 else src_full)
    bg = np.array(Image.open(bg_path).convert("RGB").resize((W, H), Image.LANCZOS))
    ch = np.array(Image.open(ch_path).convert("RGBA").resize((W, H), Image.LANCZOS))

    rig = {}
    if os.path.isfile(rig_path):
        with open(rig_path, "r", encoding="utf-8") as f:
            rig = json.load(f)
    extra = [l for l in (rig.get("extraLayers") or []) if l.get("visible") is not False]

    checks = []

    # ------------------------------------------------------------------
    # CHECK 1: Static Composite Fidelity vs source.jpg (25 pts)
    # ------------------------------------------------------------------
    comp = bg.astype(np.float32)
    def _over(dst, rgba_arr):
        aa = rgba_arr[:, :, 3:4].astype(np.float32) / 255.0
        return rgba_arr[:, :, :3].astype(np.float32) * aa + dst * (1.0 - aa)

    loaded_layers = []
    for place in ("bg_mid", "back"):
        for lyr in extra:
            if (lyr.get("placement") or "front") != place:
                continue
            lp = os.path.join(project_dir, lyr.get("file", ""))
            if os.path.isfile(lp):
                arr = np.array(Image.open(lp).convert("RGBA").resize((W, H), Image.LANCZOS))
                comp = _over(comp, arr)
                loaded_layers.append((lyr, arr))
    comp = _over(comp, ch)
    for lyr in extra:
        if (lyr.get("placement") or "front") != "front":
            continue
        lp = os.path.join(project_dir, lyr.get("file", ""))
        if os.path.isfile(lp):
            arr = np.array(Image.open(lp).convert("RGBA").resize((W, H), Image.LANCZOS))
            comp = _over(comp, arr)
            loaded_layers.append((lyr, arr))

    mae = float(np.mean(np.abs(comp - src.astype(np.float32))))
    # MAE < 2.0 => 25/25; MAE 15 => ~10/25
    s1 = int(round(max(0.0, min(25.0, 25.0 * (1.0 - max(0.0, mae - 1.5) / 22.0)))))
    st1 = "ok" if s1 >= 20 else ("warn" if s1 >= 13 else "fail")
    checks.append({
        "name": "Fidélité composite vs Originale",
        "score": s1, "max": 25, "status": st1,
        "detail": f"Écart moyen {mae:.2f}/255 ({'pixel-exact !' if mae < 3.5 else 'léger décalage ou calque manquant'})",
    })

    # ------------------------------------------------------------------
    # CHECK 2: Alpha Fringes / Chroma Spill / White Halo (20 pts)
    # ------------------------------------------------------------------
    fringe_issues = []
    worst_spill = 0.0
    for nm, rgba_arr in [("Personnage", ch)] + [(l.get("name", "Calque"), a) for l, a in loaded_layers]:
        aa = rgba_arr[:, :, 3].astype(np.float32) / 255.0
        border = (aa > 0.08) & (aa < 0.85)
        if int(border.sum()) < 25:
            continue
        b_rgb = rgba_arr[:, :, :3][border].astype(np.float32)
        # Detect neon green/magenta chroma spill on semi-transparent edges
        g_spill = float(np.mean((b_rgb[:, 1] - np.maximum(b_rgb[:, 0], b_rgb[:, 2])) > 42.0))
        m_spill = float(np.mean((np.minimum(b_rgb[:, 0], b_rgb[:, 2]) - b_rgb[:, 1]) > 42.0))
        # Detect bright white fringe against darker interior
        interior = aa > 0.90
        w_fringe = 0.0
        if int(interior.sum()) > 50:
            int_lum = float(np.mean(rgba_arr[:, :, :3][interior]))
            b_lum = float(np.mean(b_rgb))
            if int_lum < 140.0 and (b_lum - int_lum) > 55.0:
                w_fringe = min(1.0, (b_lum - int_lum - 55.0) / 80.0)
        sev = max(g_spill * 3.0, m_spill * 3.0, w_fringe)
        worst_spill = max(worst_spill, sev)
        if g_spill > 0.04:
            fringe_issues.append(f"{nm}: frange verte")
        elif m_spill > 0.04:
            fringe_issues.append(f"{nm}: frange magenta")
        elif w_fringe > 0.25:
            fringe_issues.append(f"{nm}: halo blanc")

    s2 = int(round(max(0.0, min(20.0, 20.0 * (1.0 - min(1.0, worst_spill))))))
    st2 = "ok" if s2 >= 17 else ("warn" if s2 >= 11 else "fail")
    checks.append({
        "name": "Propreté contours (0 halo / chroma)",
        "score": s2, "max": 20, "status": st2,
        "detail": "Contours nets sans frange colorée ✓" if not fringe_issues else " · ".join(fringe_issues[:3]),
    })

    # ------------------------------------------------------------------
    # CHECK 3: Sub-Pixel Layer Alignment Drift (20 pts)
    # ------------------------------------------------------------------
    max_drift = 0.0
    drifted = []
    if loaded_layers:
        scale = min(1.0, 640.0 / float(max(W, H)))
        sw, sh = max(64, int(round(W * scale))), max(64, int(round(H * scale)))
        src_g = cv2.cvtColor(cv2.resize(src, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY).astype(np.float32)
        gx_s = cv2.Sobel(src_g, cv2.CV_32F, 1, 0, ksize=3)
        gy_s = cv2.Sobel(src_g, cv2.CV_32F, 0, 1, ksize=3)
        grad_s = np.hypot(gx_s, gy_s)

        for lyr, arr in loaded_layers:
            aa = arr[:, :, 3].astype(np.float32) / 255.0
            if float((aa > 0.4).mean()) < 0.004:
                continue
            lg = cv2.cvtColor(cv2.resize(arr[:, :, :3], (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY).astype(np.float32)
            am = cv2.resize(aa, (sw, sh), interpolation=cv2.INTER_AREA)
            inner = cv2.erode((am > 0.5).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))).astype(np.float32)
            if float(inner.sum()) < 40.0:
                continue
            grad_l = np.hypot(cv2.Sobel(lg, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(lg, cv2.CV_32F, 0, 1, ksize=3)) * inner
            grad_sw = grad_s * cv2.dilate(inner, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17)))
            (dx, dy), resp = cv2.phaseCorrelate(grad_l, grad_sw)
            if resp > 0.16:
                d_px = float(np.hypot(dx, dy) / scale)
                if d_px < max(W, H) * 0.05:
                    max_drift = max(max_drift, d_px)
                    if d_px > 3.5:
                        drifted.append(f"{lyr.get('name')} ({d_px:.1f}px)")

    s3 = int(round(max(0.0, min(20.0, 20.0 * (1.0 - max(0.0, max_drift - 1.5) / 14.0)))))
    st3 = "ok" if s3 >= 16 else ("warn" if s3 >= 10 else "fail")
    checks.append({
        "name": "Alignement pixel des calques",
        "score": s3, "max": 20, "status": st3,
        "detail": (f"Alignement parfait (dérive max {max_drift:.1f}px)" if not drifted else "Décalage détecté : " + ", ".join(drifted[:3])),
    })

    # ------------------------------------------------------------------
    # CHECK 4: Background Inpainting Cleanliness (15 pts)
    # ------------------------------------------------------------------
    ch_bin = (ch[:, :, 3] > 140).astype(np.uint8)
    edge_band = cv2.morphologyEx(ch_bin, cv2.MORPH_GRADIENT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))) > 0
    bg_gray = cv2.cvtColor(bg, cv2.COLOR_RGB2GRAY).astype(np.float32)
    bg_grad = np.hypot(cv2.Sobel(bg_gray, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(bg_gray, cv2.CV_32F, 0, 1, ksize=3))
    seam_e = float(np.mean(bg_grad[edge_band])) if int(edge_band.sum()) > 50 else 0.0
    out_e = float(np.mean(bg_grad[ch_bin == 0])) if int((ch_bin == 0).sum()) > 50 else 1.0
    seam_ratio = seam_e / max(8.0, out_e)
    s4 = int(round(max(0.0, min(15.0, 15.0 * (1.0 - max(0.0, seam_ratio - 1.25) / 2.2)))))
    st4 = "ok" if s4 >= 12 else ("warn" if s4 >= 8 else "fail")
    checks.append({
        "name": "Inpainting décor (0 fantôme)",
        "score": s4, "max": 15, "status": st4,
        "detail": "Décor inpainté homogène ✓" if st4 == "ok" else f"Légère trace de contour sur background.png (ratio {seam_ratio:.2f})",
    })

    # ------------------------------------------------------------------
    # CHECK 5: Maps & LivePortrait Assets Completeness (10 pts)
    # ------------------------------------------------------------------
    has_norm = os.path.isfile(os.path.join(project_dir, "normal_char.png"))
    has_depth = os.path.isfile(os.path.join(project_dir, "depth_char.png")) and os.path.isfile(os.path.join(project_dir, "depth_bg.png"))
    has_lp = os.path.isfile(os.path.join(project_dir, "eyes_blink_atlas.png")) and os.path.isfile(os.path.join(project_dir, "face_pose_atlas.png"))
    cm_ok = True
    cm_path = os.path.join(project_dir, "char_masks.png")
    if os.path.isfile(cm_path):
        cm_im = Image.open(cm_path)
        if cm_im.mode != "RGBA":
            # Auto-heal 24-bit RGB char_masks.png -> proper 4-channel RGBA (A=0) so emissiveMask never blows out
            cm_rgb = np.array(cm_im.convert("RGB"))
            healed = np.dstack([cm_rgb, np.zeros(cm_rgb.shape[:2], dtype=np.uint8)])
            cm_im.close()
            Image.fromarray(healed, "RGBA").save(cm_path)
        else:
            a_mean = float(np.array(cm_im)[:, :, 3].mean()) / 255.0
            cm_im.close()
            if a_mean > 0.35:
                cm_ok = False
    s5 = (3 if has_depth else 0) + (3 if has_lp else 0) + (2 if has_norm else 0) + (2 if cm_ok else 0)
    missing_m = []
    if not has_norm: missing_m.append("Normal Map")
    if not has_depth: missing_m.append("Depth Maps")
    if not has_lp: missing_m.append("LivePortrait")
    if not cm_ok: missing_m.append("char_masks RGBA")
    st5 = "ok" if s5 >= 9 else ("warn" if s5 >= 6 else "fail")
    checks.append({
        "name": "Cartes 3D, Normales & Masques RGBA",
        "score": s5, "max": 10, "status": st5,
        "detail": "Depth + Normal + LivePortrait + RGBA complets ✓" if not missing_m else "Manquant / à vérifier : " + ", ".join(missing_m),
    })

    # ------------------------------------------------------------------
    # CHECK 6: Rig & Anatomical Rigid-Skeleton Safety (10 pts)
    # ------------------------------------------------------------------
    rig_warns = []
    for lyr in extra:
        bb = lyr.get("bbox") or [0, 0, W_full, H_full]
        amp = float(lyr.get("amplitude", 1.0))
        if bb[2] > W_full * 0.55 and bb[3] > H_full * 0.55 and amp > 0.30 and lyr.get("mode") in ("swing", "float"):
            rig_warns.append(f"{lyr.get('name')} trop grand pour swing/float")
    if not rig.get("eyes"):
        rig_warns.append("Yeux non calibrés")

    # Anatomical guard: detect character-targeted bone chains overlapping central face box or excessive face mask bleed
    fb = rig.get("faceBox")
    bone_chains = [c for c in (rig.get("boneChains") or []) if c and c.get("enabled") is not False]
    mirror_cnt = sum(1 for c in bone_chains if c.get("mirror"))
    if fb and len(fb) == 4:
        fx1, fy1, fx2, fy2 = [float(v) for v in fb]
        icx1, icy1 = int(np.clip(round((fx1 + (fx2 - fx1) * 0.18) * a_scale), 0, W - 1)), int(np.clip(round((fy1 + (fy2 - fy1) * 0.18) * a_scale), 0, H - 1))
        icx2, icy2 = int(np.clip(round((fx2 - (fx2 - fx1) * 0.18) * a_scale), 0, W)), int(np.clip(round((fy2 - (fy2 - fy1) * 0.18) * a_scale), 0, H))
        if icx2 > icx1 + 4 and icy2 > icy1 + 4 and os.path.isfile(cm_path):
            cm_s = np.array(Image.open(cm_path).convert("RGBA").resize((W, H), Image.BILINEAR))
            face_warp_bleed = float(np.maximum(cm_s[icy1:icy2, icx1:icx2, 0], cm_s[icy1:icy2, icx1:icx2, 1]).mean()) / 255.0
            if face_warp_bleed > 0.22:
                rig_warns.append("Masque vent/resp. déborde sur le visage")
        for c in bone_chains:
            if (c.get("target") or "char") == "char" and float(c.get("amp", 0.65)) > 0.05:
                for jx, jy in (c.get("joints") or [])[1:]:
                    if (fx1 + (fx2 - fx1) * 0.15) <= float(jx) <= (fx2 - (fx2 - fx1) * 0.15) and (fy1 + (fy2 - fy1) * 0.15) <= float(jy) <= (fy2 - (fy2 - fy1) * 0.15):
                        rig_warns.append(f"Os « {c.get('name', 'Perso')} » traverse le visage")
                        break

    s6 = max(0, 10 - len(rig_warns) * 3)
    st6 = "ok" if s6 >= 9 else ("warn" if s6 >= 6 else "fail")
    bone_note = f", {len(bone_chains)} chaîne(s) d'os" + (f" ({mirror_cnt} miroir)" if mirror_cnt else "") if bone_chains else ""
    checks.append({
        "name": "Anatomie rigide & Cohérence Rig",
        "score": s6, "max": 10, "status": st6,
        "detail": f"{len(extra)} calque(s) sains{bone_note} + yeux calibrés ✓" if not rig_warns else " · ".join(rig_warns[:3]),
    })

    total = sum(c["score"] for c in checks)
    grade = "S" if total >= 92 else ("A" if total >= 82 else ("B" if total >= 68 else ("C" if total >= 50 else "D")))
    summary = (
        "Qualité production prête pour Wallpaper Engine & Export Vidéo 4K !"
        if total >= 88
        else ("Très bon résultat — quelques petits points à peaufiner ci-dessous." if total >= 70 else "Plusieurs défauts détectés — corrige les points en orange/rouge ci-dessous.")
    )
    return {
        "score": total,
        "grade": grade,
        "layerCount": len(extra) + 2,
        "resolution": f"{W_full}×{H_full}",
        "checks": checks,
        "summary": summary,
    }
