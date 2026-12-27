"""
Native Wallpaper Engine Scene Project Exporter ("type": "scene")
Generates a 100% native, editable Wallpaper Engine Scene project powered by our
exact Studio custom GLSL/HLSL shaders (effects/live2d_bg & effects/live2d_char):
  - project.json ("type": "scene", "file": "scene.json")
  - scene.json (Decor + Brume Arriere + Personnage/Yeux LivePortrait IA + Poussieres + Petales)
  - Native TEXV0005 / TEXI0001 / TEXB0003 binary .tex textures (RGBA8888 + R8 depth)
  - Custom native WE effects with live Inspector sliders directly inside Wallpaper Engine Editor!
"""

import io
import json
import math
import os
import re
import shutil
import struct
import cv2
import numpy as np
from PIL import Image

from we_custom_shaders import write_custom_we_effects, write_detached_layer_we_effect


WE_DEFAULT_PROJECTS_DIRS = [
    r"C:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine\projects\myprojects",
    r"C:\Program Files\Steam\steamapps\common\wallpaper_engine\projects\myprojects",
    r"D:\SteamLibrary\steamapps\common\wallpaper_engine\projects\myprojects",
    r"E:\SteamLibrary\steamapps\common\wallpaper_engine\projects\myprojects",
    r"F:\SteamLibrary\steamapps\common\wallpaper_engine\projects\myprojects",
    r"C:\SteamLibrary\steamapps\common\wallpaper_engine\projects\myprojects",
]


def _discover_steam_we_dirs():
    """Auto-discover Wallpaper Engine across all Steam library folders via Windows Registry + libraryfolders.vdf."""
    found = []
    steam_roots = []
    try:
        import winreg
        for hive, subkey, valname in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
        ):
            try:
                with winreg.OpenKey(hive, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, valname)
                    if val and os.path.isdir(val):
                        steam_roots.append(os.path.normpath(val))
            except OSError:
                pass
    except Exception:
        pass

    lib_roots = list(steam_roots)
    for sroot in steam_roots:
        vdf = os.path.join(sroot, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            try:
                with open(vdf, "r", encoding="utf-8", errors="ignore") as f:
                    txt = f.read()
                for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
                    p = m.group(1).replace("\\\\", "\\")
                    if os.path.isdir(p) and p not in lib_roots:
                        lib_roots.append(p)
            except Exception:
                pass

    for root in lib_roots:
        cand = os.path.join(root, "steamapps", "common", "wallpaper_engine", "projects", "myprojects")
        if os.path.isdir(cand) and cand not in found:
            found.append(cand)
    for p in WE_DEFAULT_PROJECTS_DIRS:
        if os.path.isdir(p) and p not in found:
            found.append(p)
    return found

ACCENT_RGB = {
    "gold": (1.0, 0.82, 0.36),
    "ice": (0.46, 0.82, 1.0),
    "ruby": (1.0, 0.24, 0.30),
    "emerald": (0.22, 1.0, 0.48),
    "violet": (0.76, 0.46, 1.0),
}

THEME_SUN_TINT = {
    "sakura": (0.84, 0.89, 0.97),
    "temple": (1.0, 0.90, 0.68),
    "embers": (1.0, 0.68, 0.38),
    "mystic": (0.72, 0.86, 1.0),
    "petals": (1.0, 0.92, 0.72),
    "emerald": (0.95, 0.92, 0.66),
}


def find_wallpaper_engine_root():
    dirs = _discover_steam_we_dirs()
    if dirs:
        return os.path.dirname(os.path.dirname(dirs[0]))
    return None


def find_wallpaper_engine_myprojects():
    dirs = _discover_steam_we_dirs()
    return dirs[0] if dirs else None


def _find_preset_file(assets_presets: str, preferred_group: str, rel_path: str):
    """Locate a Wallpaper Engine preset JSON (e.g. particles/presets/leaves5.json) under assets/presets/<group>/."""
    rel_norm = rel_path.replace("/", os.sep)
    if preferred_group:
        cand = os.path.join(assets_presets, preferred_group, rel_norm)
        if os.path.isfile(cand):
            return cand
    if os.path.isdir(assets_presets):
        for grp in os.listdir(assets_presets):
            cand = os.path.join(assets_presets, grp, rel_norm)
            if os.path.isfile(cand):
                return cand
    return None


def _copy_we_preset_deps(we_root: str, dest_dir: str, preset_specs: list[tuple[str, str]]):
    """Recursively copy official Wallpaper Engine particle preset JSONs, all child particles, and their materials."""
    if not we_root:
        return
    assets_presets = os.path.join(we_root, "assets", "presets")
    visited: set[str] = set()
    queue: list[tuple[str, str]] = []
    for group, pname in set(preset_specs):
        queue.append((group, f"particles/presets/{pname}.json"))

    while queue:
        group, rel_p = queue.pop(0)
        rel_p = rel_p.replace("\\", "/")
        if rel_p in visited:
            continue
        visited.add(rel_p)

        src_p = _find_preset_file(assets_presets, group, rel_p)
        if not src_p:
            continue
        dst_p = os.path.join(dest_dir, rel_p.replace("/", os.sep))
        os.makedirs(os.path.dirname(dst_p), exist_ok=True)
        shutil.copy2(src_p, dst_p)

        try:
            with open(src_p, "r", encoding="utf-8") as fh:
                pdata = json.load(fh)
        except Exception:
            continue

        mat_rel = pdata.get("material")
        if isinstance(mat_rel, str) and mat_rel:
            src_m = _find_preset_file(assets_presets, group, mat_rel)
            if src_m:
                dst_m = os.path.join(dest_dir, mat_rel.replace("/", os.sep))
                os.makedirs(os.path.dirname(dst_m), exist_ok=True)
                shutil.copy2(src_m, dst_m)

        children = pdata.get("children") or []
        if isinstance(children, list):
            for ch in children:
                if isinstance(ch, dict):
                    ch_name = ch.get("name")
                    if isinstance(ch_name, str) and ch_name.endswith(".json"):
                        queue.append((group, ch_name))


def _next_pow2(n: int) -> int:
    p = 1
    while p < n:
        p <<= 1
    return p


def _pad_pow2_rgba(rgba: np.ndarray, transparent_pad: bool = False) -> tuple[np.ndarray, int, int, int, int]:
    """Pad RGBA uint8 image to power-of-2 canvas for 100% DirectX11/WE compatibility."""
    h, w = rgba.shape[:2]
    tw, th = _next_pow2(w), _next_pow2(h)
    if tw == w and th == h:
        return np.ascontiguousarray(rgba, dtype=np.uint8), tw, th, w, h
    if transparent_pad:
        padded = cv2.copyMakeBorder(rgba, 0, th - h, 0, tw - w, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
    else:
        padded = cv2.copyMakeBorder(rgba, 0, th - h, 0, tw - w, cv2.BORDER_REPLICATE)
    return np.ascontiguousarray(padded, dtype=np.uint8), tw, th, w, h


def _pad_pow2_gray(gray: np.ndarray) -> tuple[np.ndarray, int, int, int, int]:
    h, w = gray.shape[:2]
    tw, th = _next_pow2(w), _next_pow2(h)
    if tw == w and th == h:
        return np.ascontiguousarray(gray, dtype=np.uint8), tw, th, w, h
    padded = cv2.copyMakeBorder(gray, 0, th - h, 0, tw - w, cv2.BORDER_REPLICATE)
    return np.ascontiguousarray(padded, dtype=np.uint8), tw, th, w, h


def _clean_transparent_rgb(rgba: np.ndarray, bleed_px: int | None = None) -> np.ndarray:
    """Zero out invisible RGB pixels strictly outside a bleed margin around alpha > 0.
    Eliminates megabytes of incompressible hidden RGB noise while preserving clean bilinear edges."""
    if rgba.ndim != 3 or rgba.shape[2] < 4:
        return rgba
    alpha = rgba[:, :, 3]
    if int(alpha.min()) > 0:
        return rgba
    if int(alpha.max()) == 0:
        return np.zeros_like(rgba)
    if bleed_px is None:
        h, w = alpha.shape[:2]
        bleed_px = max(5, int(round(6.0 * max(h, w) / 1080.0)))
    k = bleed_px * 2 + 1
    keep = cv2.dilate((alpha > 0).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0
    out = rgba.copy()
    out[~keep, :3] = 0
    return out


def _mask_pow2_size(w: int, h: int, max_dim: int = 1024) -> tuple[int, int]:
    """Select an optimal power-of-2 resolution (<= max_dim) preserving rough aspect ratio for GPU masks/depth."""
    if w <= 4 and h <= 4:
        return w, h
    aspect = float(w) / max(1.0, float(h))
    if aspect >= 1.25:
        tw, th = max_dim, max(256, max_dim // 2)
    elif aspect <= 0.80:
        tw, th = max(256, max_dim // 2), max_dim
    else:
        tw, th = max_dim, max_dim
    tw = min(tw, _next_pow2(max(4, w)))
    th = min(th, _next_pow2(max(4, h)))
    return tw, th


def _resize_mask(arr: np.ndarray, max_dim: int = 1024) -> np.ndarray:
    h, w = arr.shape[:2]
    tw, th = _mask_pow2_size(w, h, max_dim=max_dim)
    if w == tw and h == th:
        return np.ascontiguousarray(arr, dtype=np.uint8)
    interp = cv2.INTER_AREA if (tw < w or th < h) else cv2.INTER_LINEAR
    return np.ascontiguousarray(cv2.resize(arr, (tw, th), interpolation=interp), dtype=np.uint8)


def write_we_tex_rgba(
    rgba: np.ndarray,
    out_tex_path: str,
    transparent_pad: bool = False,
    codec: str = "png",
    jpeg_quality: int = 94,
    opaque_rgb: bool = False,
):
    """Write native Wallpaper Engine TEXV0005/TEXI0001/TEXB0003 RGBA8888 .tex + .tex-json.
    Supports native WE FreeImage PNG (free_fmt=13, 100% lossless) and JPEG (free_fmt=2) compression."""
    arr = np.ascontiguousarray(rgba, dtype=np.uint8)
    if transparent_pad and arr.ndim == 3 and arr.shape[2] == 4:
        arr = _clean_transparent_rgb(arr)

    ih, iw = arr.shape[:2]
    tw, th = _next_pow2(iw), _next_pow2(ih)

    if codec == "jpeg":
        rgb = arr[:, :, :3] if arr.ndim == 3 and arr.shape[2] >= 3 else arr
        buf = io.BytesIO()
        Image.fromarray(rgb, "RGB").save(
            buf, format="JPEG", quality=int(jpeg_quality), subsampling=0, optimize=True
        )
        payload = buf.getvalue()
        header = (
            b"TEXV0005\x00"
            + b"TEXI0001\x00"
            + struct.pack("<7I", 0, 2, tw, th, iw, ih, 0xFF000000)
            + b"TEXB0003\x00"
            + struct.pack("<Ii6I", 1, 2, 1, iw, ih, 0, 0, len(payload))
        )
    elif codec == "png":
        buf = io.BytesIO()
        if opaque_rgb and arr.ndim == 3 and arr.shape[2] >= 3:
            Image.fromarray(arr[:, :, :3], "RGB").save(buf, format="PNG", compress_level=6)
        else:
            Image.fromarray(arr, "RGBA").save(buf, format="PNG", compress_level=6)
        payload = buf.getvalue()
        header = (
            b"TEXV0005\x00"
            + b"TEXI0001\x00"
            + struct.pack("<7I", 0, 2, tw, th, iw, ih, 0xFF000000)
            + b"TEXB0003\x00"
            + struct.pack("<Ii6I", 1, 13, 1, iw, ih, 0, 0, len(payload))
        )
    else:
        padded, tw, th, iw, ih = _pad_pow2_rgba(arr, transparent_pad=transparent_pad)
        payload = padded.tobytes()
        raw_len = len(payload)
        header = (
            b"TEXV0005\x00"
            + b"TEXI0001\x00"
            + struct.pack("<7I", 0, 2, tw, th, iw, ih, 0xFF000000)
            + b"TEXB0003\x00"
            + struct.pack("<Ii6I", 1, -1, 1, tw, th, 0, raw_len, raw_len)
        )

    os.makedirs(os.path.dirname(out_tex_path), exist_ok=True)
    with open(out_tex_path, "wb") as f:
        f.write(header)
        f.write(payload)
    tex_meta = {"clampuvs": True, "format": "rgba8888", "nomip": True}
    if tw != iw or th != ih:
        tex_meta["nonpoweroftwo"] = True
    with open(out_tex_path + "-json", "w", encoding="utf-8") as f:
        json.dump(tex_meta, f, indent=2)


def write_we_tex_r8(gray: np.ndarray, out_tex_path: str):
    """Write native Wallpaper Engine R8 (fmt=9) .tex for depth maps."""
    padded, tw, th, iw, ih = _pad_pow2_gray(gray)
    raw = padded.tobytes()
    raw_len = len(raw)
    header = (
        b"TEXV0005\x00"
        + b"TEXI0001\x00"
        + struct.pack("<7I", 9, 2, tw, th, iw, ih, 0xFF000000)
        + b"TEXB0003\x00"
        + struct.pack("<Ii6I", 1, -1, 1, tw, th, 0, raw_len, raw_len)
    )
    os.makedirs(os.path.dirname(out_tex_path), exist_ok=True)
    with open(out_tex_path, "wb") as f:
        f.write(header)
        f.write(raw)
    tex_meta = {"clampuvs": True, "format": "r8", "nomip": True}
    if tw != iw or th != ih:
        tex_meta["nonpoweroftwo"] = True
    with open(out_tex_path + "-json", "w", encoding="utf-8") as f:
        json.dump(tex_meta, f, indent=2)


def _make_dust_mote_rgba(size: int = 128, theme: str = "sakura") -> np.ndarray:
    """Generate the exact soft glowing radial bokeh dust mote sprite matching KaneMotion."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    nx = (xx / (size - 1) - 0.5) * 2.0
    ny = (yy / (size - 1) - 0.5) * 2.0
    r = np.clip(np.hypot(nx, ny), 0.0, 1.0)

    # Exact Studio 3-stop soft radial bokeh gradient (0.0 -> 0.5 -> 1.0)
    if theme == "sakura":
        c0 = np.array([235.0, 240.0, 252.0], dtype=np.float32)
        c1 = np.array([255.0, 200.0, 218.0], dtype=np.float32)
        c2 = np.array([200.0, 170.0, 195.0], dtype=np.float32)
    elif theme == "embers":
        c0 = np.array([255.0, 235.0, 165.0], dtype=np.float32)
        c1 = np.array([255.0, 112.0, 42.0], dtype=np.float32)
        c2 = np.array([210.0, 45.0, 15.0], dtype=np.float32)
    elif theme == "mystic":
        c0 = np.array([215.0, 240.0, 255.0], dtype=np.float32)
        c1 = np.array([110.0, 178.0, 255.0], dtype=np.float32)
        c2 = np.array([70.0, 120.0, 240.0], dtype=np.float32)
    elif theme == "emerald":
        c0 = np.array([145.0, 255.0, 195.0], dtype=np.float32)
        c1 = np.array([55.0, 235.0, 145.0], dtype=np.float32)
        c2 = np.array([20.0, 190.0, 95.0], dtype=np.float32)
    else:
        c0 = np.array([255.0, 246.0, 214.0], dtype=np.float32)
        c1 = np.array([255.0, 212.0, 132.0], dtype=np.float32)
        c2 = np.array([245.0, 185.0, 85.0], dtype=np.float32)

    w1 = np.clip(r * 2.0, 0.0, 1.0)[:, :, None]
    w2 = np.clip((r - 0.5) * 2.0, 0.0, 1.0)[:, :, None]
    rgb = np.where((r < 0.5)[:, :, None], c0 * (1.0 - w1) + c1 * w1, c1 * (1.0 - w2) + c2 * w2)

    # Smooth luminous core fading softly to zero at radius 1.0 (matches Studio's 0.85 -> 0.35 -> 0.0)
    a = np.where(r < 0.5, 0.90 - 0.52 * (r * 2.0), 0.38 * np.power(1.0 - (r - 0.5) * 2.0, 1.6))
    a = np.clip(a, 0.0, 1.0)

    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(a * 255.0, 0, 255).astype(np.uint8)
    return rgba


def _write_custom_dust_particles(dest_dir: str, W: int, H: int, theme: str, sun_x: float):
    """Create Studio-matched dual-depth (BG + FG) floating twinkling bokeh dust motes."""
    mote_rgba = _make_dust_mote_rgba(128, theme=theme)
    tex_path = os.path.join(dest_dir, "materials", "particle", "live2d_dust_mote.tex")
    write_we_tex_rgba(mote_rgba, tex_path, transparent_pad=True)

    mat_dir = os.path.join(dest_dir, "materials", "presets")
    part_dir = os.path.join(dest_dir, "particles", "presets")
    os.makedirs(mat_dir, exist_ok=True)
    os.makedirs(part_dir, exist_ok=True)

    mat_json = {
        "passes": [{
            "blending": "additive",
            "combos": {},
            "constantshadervalues": {},
            "cullmode": "nocull",
            "depthtest": "disabled",
            "depthwrite": "disabled",
            "shader": "genericparticle",
            "textures": ["particle/live2d_dust_mote"],
        }]
    }
    with open(os.path.join(mat_dir, "live2d_dust.json"), "w", encoding="utf-8") as f:
        json.dump(mat_json, f, indent=2)

    is_rising = theme in ("embers", "mystic")
    vx_dir = -1.0 if sun_x >= 0.5 else 1.0
    box_x = round(W * 0.54)
    box_y = round(H * 0.54)
    res_scale = max(0.65, W / 1920.0)

    def _make_dust_sys(rate, maxcount, size_min, size_max, v_scale, osc_scale):
        s_min = round(size_min * res_scale, 1)
        s_max = round(size_max * res_scale, 1)
        vs = v_scale * res_scale
        osc = osc_scale * res_scale
        vx1, vx2 = sorted([round(vx_dir * 4 * vs, 1), round(vx_dir * 16 * vs, 1)])
        if is_rising:
            vy1, vy2 = round(8 * vs, 1), round(22 * vs, 1)
        else:
            vy1, vy2 = round(-14 * vs, 1), round(-3 * vs, 1)
        return {
            "children": [],
            "controlpoint": [{"flags": 0, "id": i, "offset": "0 0 0"} for i in range(8)],
            "emitter": [{
                "distancemax": f"{box_x} {box_y} 0",
                "id": 10,
                "name": "boxrandom",
                "origin": "0 0 0",
                "rate": rate,
            }],
            "flags": 0,
            "initializer": [
                {"id": 2, "min": 10, "max": 18, "name": "lifetimerandom"},
                {"exponent": 1.6, "id": 3, "min": s_min, "max": s_max, "name": "sizerandom"},
                {"id": 4, "min": f"{vx1} {vy1} 0", "max": f"{vx2} {vy2} 0", "name": "velocityrandom"},
                {"id": 5, "min": "255 255 255", "max": "225 225 235", "name": "colorrandom"},
                {"id": 6, "name": "turbulentvelocityrandom", "offset": 1.5, "scale": 0.4, "speedmin": round(4 * res_scale, 1), "speedmax": round(14 * res_scale, 1)},
            ],
            "material": "materials/presets/live2d_dust.json",
            "maxcount": maxcount,
            "operator": [
                {"gravity": "0 0 0", "id": 11, "name": "movement"},
                {
                    "id": 12,
                    "name": "oscillateposition",
                    "mask": "1 0.8 0",
                    "scalemin": round(osc * 0.5, 1),
                    "scalemax": round(osc, 1),
                    "frequencymin": 0.28,
                    "frequencymax": 0.58,
                    "phasemin": 0,
                    "phasemax": 6.283,
                },
                {
                    "id": 13,
                    "name": "oscillatealpha",
                    "frequencymin": 1.4,
                    "frequencymax": 3.2,
                    "scalemin": 0.28,
                    "scalemax": 1.0,
                },
                {"fadeintime": 0.16, "fadeouttime": 0.80, "id": 14, "name": "alphafade"},
            ],
            "renderer": [{"id": 1, "name": "sprite"}],
            "starttime": 12,
        }

    # Exact KaneMotion dual-depth floating dust motes (soft dreamy bokeh spheres!)
    bg_dust = _make_dust_sys(rate=2.8, maxcount=38, size_min=7, size_max=20, v_scale=0.75, osc_scale=12.0)
    fg_dust = _make_dust_sys(rate=2.4, maxcount=30, size_min=10, size_max=28, v_scale=1.0, osc_scale=16.0)
    with open(os.path.join(part_dir, "live2d_dust_bg.json"), "w", encoding="utf-8") as f:
        json.dump(bg_dust, f, indent=2)
    with open(os.path.join(part_dir, "live2d_dust_fg.json"), "w", encoding="utf-8") as f:
        json.dump(fg_dust, f, indent=2)


def _make_sakura_petal_rgba(size: int = 256, golden: bool = False) -> np.ndarray:
    """Generate the exact sleek, elongated translucent petal sprite matching KaneMotion."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    nx = (xx / (size - 1) - 0.5) * 2.18   # horizontal long axis (-1.09 .. +1.09)
    ny = (yy / (size - 1) - 0.5) * 2.18   # vertical short axis

    # Exact KaneMotion sleek elongated silhouette (1.0 x 0.44 ellipse with soft dreamy edge!)
    d = np.hypot(nx / 0.88, ny / 0.38)
    mask = 1.0 - np.clip((d - 0.80) / 0.22, 0.0, 1.0)
    mask = mask * mask * (3.0 - 2.0 * mask)
    mask = cv2.GaussianBlur(mask, (0, 0), 1.6)

    # Exact KaneMotion 3-stop horizontal gradient across the petal
    u = np.clip((nx / 0.88) * 0.5 + 0.5, 0.0, 1.0)
    if golden:
        c0 = np.array([210.0, 155.0, 58.0], dtype=np.float32)
        c1 = np.array([255.0, 228.0, 138.0], dtype=np.float32)
        c2 = np.array([185.0, 128.0, 42.0], dtype=np.float32)
    else:
        c0 = np.array([255.0, 175.0, 198.0], dtype=np.float32)
        c1 = np.array([255.0, 228.0, 238.0], dtype=np.float32)
        c2 = np.array([215.0, 115.0, 145.0], dtype=np.float32)

    w_left = np.clip(u * 2.0, 0.0, 1.0)[:, :, None]
    w_right = np.clip((u - 0.5) * 2.0, 0.0, 1.0)[:, :, None]
    rgb_l = c0 * (1.0 - w_left) + c1 * w_left
    rgb_r = c1 * (1.0 - w_right) + c2 * w_right
    rgb = np.where((u < 0.5)[:, :, None], rgb_l, rgb_r)

    # Subtle translucent alpha gradient matching Studio (0.85 -> 0.95 -> 0.72)
    a_grad = np.where(u < 0.5, 0.85 + 0.10 * (u * 2.0), 0.95 - 0.23 * ((u - 0.5) * 2.0))

    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(mask * a_grad * 240.0, 0, 255).astype(np.uint8)
    return rgba


def _write_custom_sakura_particles(dest_dir: str, W: int, H: int, theme: str, sun_x: float):
    """Create sleek KaneMotion-matched petal sprite + calm dual-depth (BG + FG) WE particle systems."""
    golden = (theme == "petals")
    petal_rgba = _make_sakura_petal_rgba(256, golden=golden)
    tex_path = os.path.join(dest_dir, "materials", "particle", "live2d_sakura_petal.tex")
    write_we_tex_rgba(petal_rgba, tex_path, transparent_pad=True)

    mat_dir = os.path.join(dest_dir, "materials", "presets")
    part_dir = os.path.join(dest_dir, "particles", "presets")
    os.makedirs(mat_dir, exist_ok=True)
    os.makedirs(part_dir, exist_ok=True)

    mat_json = {
        "passes": [{
            "blending": "translucent",
            "combos": {},
            "constantshadervalues": {},
            "cullmode": "nocull",
            "depthtest": "disabled",
            "depthwrite": "disabled",
            "shader": "genericparticle",
            "textures": ["particle/live2d_sakura_petal"],
        }]
    }
    with open(os.path.join(mat_dir, "live2d_sakura.json"), "w", encoding="utf-8") as f:
        json.dump(mat_json, f, indent=2)

    # Calm, dreamy drift matching KaneMotion's gentle floating petals
    vx_dir = -1.0 if sun_x >= 0.5 else 1.0
    col_min = "255 245 220" if golden else "255 240 246"
    col_max = "255 220 155" if golden else "255 210 226"

    box_x = round(W * 0.56)
    box_y = round(H * 0.56)
    res_scale = max(0.65, W / 1920.0)

    def _make_system(rate, maxcount, size_min, size_max, v_scale, osc_min, osc_max):
        s_min = round(size_min * res_scale, 1)
        s_max = round(size_max * res_scale, 1)
        vs = v_scale * res_scale
        vx1, vx2 = sorted([round(vx_dir * 6 * vs, 1), round(vx_dir * 22 * vs, 1)])
        vy1, vy2 = sorted([round(-7 * vs, 1), round(-20 * vs, 1)])
        return {
            "children": [],
            "controlpoint": [{"flags": 0, "id": i, "offset": "0 0 0"} for i in range(8)],
            "emitter": [{
                "distancemax": f"{box_x} {box_y} 0",
                "id": 10,
                "name": "boxrandom",
                "origin": "0 0 0",
                "rate": rate,
            }],
            "flags": 4,
            "initializer": [
                {"id": 2, "min": 12, "max": 20, "name": "lifetimerandom"},
                {"exponent": 1.3, "id": 3, "min": s_min, "max": s_max, "name": "sizerandom"},
                {"id": 4, "min": f"{vx1} {vy1} 0", "max": f"{vx2} {vy2} 0", "name": "velocityrandom"},
                {"id": 5, "min": col_min, "max": col_max, "name": "colorrandom"},
                {"id": 6, "min": "0 0 0", "max": "6.283 6.283 6.283", "name": "rotationrandom"},
                {"id": 7, "min": "-0.85 -1.10 -0.75", "max": "0.85 1.10 0.75", "name": "angularvelocityrandom"},
            ],
            "material": "materials/presets/live2d_sakura.json",
            "maxcount": maxcount,
            "operator": [
                {"gravity": f"0 {round(-1.5 * res_scale, 2)} 0", "id": 11, "name": "movement"},
                {
                    "id": 12,
                    "name": "oscillateposition",
                    "mask": "1 0.45 0",
                    "scalemin": round(osc_min * res_scale, 1),
                    "scalemax": round(osc_max * res_scale, 1),
                    "frequencymin": 0.35,
                    "frequencymax": 0.65,
                    "phasemin": 0,
                    "phasemax": 6.283,
                },
                {"force": "0 0 0", "id": 13, "name": "angularmovement"},
                {"fadeintime": 0.18, "fadeouttime": 0.80, "id": 14, "name": "alphafade"},
            ],
            "renderer": [{"id": 1, "name": "sprite"}],
            "starttime": 14,
        }

    # Exact delicate Studio proportions & calm density (sleek 11..19px BG, 15..25px FG!)
    bg_sys = _make_system(
        rate=1.6, maxcount=24, size_min=11, size_max=19, v_scale=0.75, osc_min=8, osc_max=16,
    )
    fg_sys = _make_system(
        rate=1.3, maxcount=18, size_min=15, size_max=25, v_scale=1.0, osc_min=10, osc_max=22,
    )
    with open(os.path.join(part_dir, "live2d_sakura_bg.json"), "w", encoding="utf-8") as f:
        json.dump(bg_sys, f, indent=2)
    with open(os.path.join(part_dir, "live2d_sakura_fg.json"), "w", encoding="utf-8") as f:
        json.dump(fg_sys, f, indent=2)


def _write_image_model_and_material(
    dest_dir: str,
    tex_name: str,
    rgba: np.ndarray,
    blending: str = "translucent",
    codec: str = "png",
    opaque_rgb: bool = False,
):
    """Create materials/<tex_name>.tex, materials/<tex_name>.json, and models/<tex_name>.json."""
    mat_dir = os.path.join(dest_dir, "materials")
    mod_dir = os.path.join(dest_dir, "models")
    os.makedirs(mat_dir, exist_ok=True)
    os.makedirs(mod_dir, exist_ok=True)

    ih, iw = rgba.shape[:2]
    write_we_tex_rgba(
        rgba,
        os.path.join(mat_dir, f"{tex_name}.tex"),
        transparent_pad=(blending == "translucent"),
        codec=codec,
        opaque_rgb=opaque_rgb,
    )

    mat_json = {
        "passes": [
            {
                "blending": blending,
                "combos": {"VERSION": 2},
                "cullmode": "nocull",
                "depthtest": "disabled",
                "depthwrite": "disabled",
                "shader": "genericimage2",
                "textures": [tex_name],
            }
        ]
    }
    with open(os.path.join(mat_dir, f"{tex_name}.json"), "w", encoding="utf-8") as f:
        json.dump(mat_json, f, indent=2)

    mod_json = {
        "height": int(ih),
        "material": f"materials/{tex_name}.json",
        "width": int(iw),
    }
    with open(os.path.join(mod_dir, f"{tex_name}.json"), "w", encoding="utf-8") as f:
        json.dump(mod_json, f, indent=2)


def _make_butterfly_rgba(size: int = 128, accent_rgb=(0.22, 1.0, 0.55)) -> np.ndarray:
    """Create a luminous symmetric translucent butterfly sprite (RGBA)."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    u = (xx - (size - 1) * 0.5) / (size * 0.44)
    v = (yy - (size - 1) * 0.5) / (size * 0.44)
    au = np.abs(u)
    # Upper wing ellipse (tilted up-outward) + lower wing ellipse
    u1 = (au - 0.44) * 0.85 + (v + 0.22) * 0.52
    v1 = -(au - 0.44) * 0.52 + (v + 0.22) * 0.85
    w_up = np.exp(-((u1 / 0.46) ** 2 + (v1 / 0.28) ** 2) * 2.2)
    u2 = (au - 0.30) * 0.90 - (v - 0.30) * 0.42
    v2 = (au - 0.30) * 0.42 + (v - 0.30) * 0.90
    w_lo = np.exp(-((u2 / 0.32) ** 2 + (v2 / 0.24) ** 2) * 2.4)
    body = np.exp(-((au / 0.08) ** 2 + (v / 0.42) ** 2) * 2.8)
    aura = np.exp(-(u * u + v * v) * 2.1) * 0.38
    alpha = np.clip(np.maximum(np.maximum(w_up, w_lo * 0.88), body) * 0.95 + aura, 0.0, 1.0)
    core = np.clip(body * 1.1 + np.maximum(w_up, w_lo) * 0.55, 0.0, 1.0)
    ar, ag, ab = accent_rgb
    r = np.clip(ar * 0.72 + core * 0.55, 0.0, 1.0)
    g = np.clip(ag * 0.78 + core * 0.52, 0.0, 1.0)
    b = np.clip(ab * 0.82 + core * 0.55, 0.0, 1.0)
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., 0] = np.round(r * 255).astype(np.uint8)
    rgba[..., 1] = np.round(g * 255).astype(np.uint8)
    rgba[..., 2] = np.round(b * 255).astype(np.uint8)
    rgba[..., 3] = np.round(alpha * 255).astype(np.uint8)
    return rgba


def _make_ember_rgba(size: int = 64) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    r = np.sqrt(((xx - (size - 1) * 0.5) / (size * 0.45)) ** 2 + ((yy - (size - 1) * 0.5) / (size * 0.45)) ** 2)
    core = np.exp(-r * r * 14.0)
    halo = np.exp(-r * r * 3.2) * 0.65
    alpha = np.clip(core + halo, 0.0, 1.0)
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., 0] = np.clip(np.round((1.0 * core + 1.0 * halo) * 255), 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(np.round((0.96 * core + 0.56 * halo) * 255), 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(np.round((0.78 * core + 0.14 * halo) * 255), 0, 255).astype(np.uint8)
    rgba[..., 3] = np.round(alpha * 255).astype(np.uint8)
    return rgba


def _make_bubble_rgba(size: int = 64) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    u = (xx - (size - 1) * 0.5) / (size * 0.42)
    v = (yy - (size - 1) * 0.5) / (size * 0.42)
    r = np.sqrt(u * u + v * v)
    ring = np.exp(-((r - 0.78) / 0.14) ** 2) * 0.85
    fill = np.clip(1.0 - r, 0.0, 1.0) * 0.18
    glint = np.exp(-(((u + 0.30) ** 2 + (v + 0.30) ** 2) / 0.045)) * 0.95
    alpha = np.clip(ring + fill + glint, 0.0, 1.0)
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., 0] = np.clip(np.round((0.68 + 0.32 * glint) * 255), 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(np.round((0.96 + 0.04 * glint) * 255), 0, 255).astype(np.uint8)
    rgba[..., 2] = 255
    rgba[..., 3] = np.round(alpha * 255).astype(np.uint8)
    return rgba


def _write_ambient_life_particles(dest_dir: str, W: int, H: int, accent_rgb=(0.22, 1.0, 0.55), kind: str = "butterflies"):
    """Write native Wallpaper Engine particle presets for Ambient Butterflies, Embers, or Water Bubbles."""
    mat_dir = os.path.join(dest_dir, "materials", "presets")
    part_dir = os.path.join(dest_dir, "particles", "presets")
    os.makedirs(mat_dir, exist_ok=True)
    os.makedirs(part_dir, exist_ok=True)
    res_scale = max(0.65, W / 1920.0)
    box_x = round(W * 0.48)
    box_y = round(H * 0.46)

    if kind == "butterflies":
        tex_name = "live2d_butterfly_sprite"
        write_we_tex_rgba(_make_butterfly_rgba(128, accent_rgb), os.path.join(dest_dir, "materials", "particle", f"{tex_name}.tex"), transparent_pad=True)
        mat_name = "live2d_butterflies"
        preset_name = "live2d_butterflies"
        rate, maxcount = 1.6, 14
        s_min, s_max = round(26 * res_scale, 1), round(52 * res_scale, 1)
        vmin, vmax = f"{round(-18*res_scale,1)} {round(-12*res_scale,1)} 0", f"{round(22*res_scale,1)} {round(18*res_scale,1)} 0"
        osc_pos = round(34 * res_scale, 1)
        freq_min, freq_max = 0.45, 0.95
        life_min, life_max = 9, 16
    elif kind == "embers":
        tex_name = "live2d_ember_sprite"
        write_we_tex_rgba(_make_ember_rgba(64), os.path.join(dest_dir, "materials", "particle", f"{tex_name}.tex"), transparent_pad=True)
        mat_name = "live2d_embers"
        preset_name = "live2d_embers"
        rate, maxcount = 5.5, 42
        s_min, s_max = round(6 * res_scale, 1), round(18 * res_scale, 1)
        vmin, vmax = f"{round(18*res_scale,1)} {round(14*res_scale,1)} 0", f"{round(52*res_scale,1)} {round(38*res_scale,1)} 0"
        osc_pos = round(22 * res_scale, 1)
        freq_min, freq_max = 0.5, 1.15
        life_min, life_max = 6, 12
    else:
        tex_name = "live2d_bubble_sprite"
        write_we_tex_rgba(_make_bubble_rgba(64), os.path.join(dest_dir, "materials", "particle", f"{tex_name}.tex"), transparent_pad=True)
        mat_name = "live2d_bubbles"
        preset_name = "live2d_bubbles"
        rate, maxcount = 4.2, 34
        s_min, s_max = round(8 * res_scale, 1), round(22 * res_scale, 1)
        vmin, vmax = f"{round(-6*res_scale,1)} {round(16*res_scale,1)} 0", f"{round(8*res_scale,1)} {round(36*res_scale,1)} 0"
        osc_pos = round(18 * res_scale, 1)
        freq_min, freq_max = 0.4, 0.85
        life_min, life_max = 7, 13

    mat_json = {
        "passes": [{
            "blending": "additive",
            "combos": {},
            "constantshadervalues": {},
            "cullmode": "nocull",
            "depthtest": "disabled",
            "depthwrite": "disabled",
            "shader": "genericparticle",
            "textures": [f"particle/{tex_name}"],
        }]
    }
    with open(os.path.join(mat_dir, f"{mat_name}.json"), "w", encoding="utf-8") as f:
        json.dump(mat_json, f, indent=2)

    p_json = {
        "children": [],
        "controlpoint": [{"flags": 0, "id": i, "offset": "0 0 0"} for i in range(8)],
        "emitter": [{
            "distancemax": f"{box_x} {box_y} 0",
            "id": 10,
            "name": "boxrandom",
            "origin": "0 0 0",
            "rate": rate,
        }],
        "flags": 0,
        "initializer": [
            {"id": 2, "min": life_min, "max": life_max, "name": "lifetimerandom"},
            {"exponent": 1.3, "id": 3, "min": s_min, "max": s_max, "name": "sizerandom"},
            {"id": 4, "min": vmin, "max": vmax, "name": "velocityrandom"},
            {"id": 5, "min": "255 255 255", "max": "230 245 255", "name": "colorrandom"},
            {"id": 6, "name": "turbulentvelocityrandom", "offset": 1.4, "scale": 0.45, "speedmin": round(6 * res_scale, 1), "speedmax": round(18 * res_scale, 1)},
        ],
        "material": f"materials/presets/{mat_name}.json",
        "maxcount": maxcount,
        "operator": [
            {"gravity": "0 0 0", "id": 11, "name": "movement"},
            {
                "id": 12,
                "name": "oscillateposition",
                "mask": "1 0.85 0",
                "scalemin": round(osc_pos * 0.45, 1),
                "scalemax": osc_pos,
                "frequencymin": freq_min,
                "frequencymax": freq_max,
                "phasemin": 0,
                "phasemax": 6.283185,
            },
            {
                "id": 13,
                "name": "oscillatealpha",
                "scalemin": 0.45,
                "scalemax": 1.0,
                "frequencymin": 0.55 if kind != "butterflies" else 2.2,
                "frequencymax": 1.25 if kind != "butterflies" else 3.8,
                "phasemin": 0,
                "phasemax": 6.283185,
            },
            {"fadeintime": 0.18, "fadeouttime": 0.78, "id": 14, "name": "alphafade"},
        ],
        "renderer": [{"id": 1, "name": "sprite"}],
        "sequencemultiplier": 1,
        "starttime": 8,
    }
    if kind == "butterflies":
        p_json["operator"].append({
            "id": 15,
            "name": "oscillatesize",
            "scalemin": 0.62,
            "scalemax": 1.08,
            "frequencymin": 2.4,
            "frequencymax": 3.8,
            "phasemin": 0,
            "phasemax": 6.283185,
        })
    with open(os.path.join(part_dir, f"{preset_name}.json"), "w", encoding="utf-8") as f:
        json.dump(p_json, f, indent=2)


def _resolve_scene_resolution(W: int, H: int, target_res: str = "auto") -> tuple[int, int]:
    """
    Resolve the Wallpaper Engine scene orthogonalprojection (width, height) so WE / Steam Workshop
    assigns the exact intended resolution tag (1920x1080, 2560x1440, 3840x2160, 3440x1440, Portrait)
    instead of downgrading slightly off-aspect images (e.g. 1920x1059 -> 1366x768).
    """
    tr = str(target_res or "auto").strip().lower()
    if tr == "source":
        return int(W), int(H)
    m = re.match(r"^(\d{3,4})x(\d{3,4})$", tr)
    if m:
        return int(m.group(1)), int(m.group(2))

    # "auto": pick the highest standard Wallpaper Engine resolution supported by the source image
    aspect = W / max(1.0, float(H))
    if 1.55 <= aspect <= 2.05:
        if W >= 3400 or H >= 1900:
            return 3840, 2160
        if W >= 2300 or H >= 1300:
            return 2560, 1440
        if W >= 1700 or H >= 960:
            return 1920, 1080
        return 1280, 720
    if aspect > 2.05:
        if W >= 3100:
            return 3440, 1440
        if W >= 2300:
            return 2560, 1080
        return int(W), int(H)
    if aspect < 0.72:
        if H >= 3400:
            return 2160, 3840
        if H >= 2300:
            return 1440, 2560
        if H >= 1700:
            return 1080, 1920
        return int(W), int(H)
    return int(W), int(H)


def export_we_scene(
    project_dir: str,
    dest_dir: str,
    title: str,
    settings: dict,
    install_to_we: bool = True,
    target_res: str = "auto",
    tex_quality: str = "optimized",
) -> dict:
    """
    Export the active KaneMotion project as a 100% NATIVE Wallpaper Engine Scene ("type": "scene")
    using our exact Studio GLSL/HLSL custom effects (effects/live2d_bg & effects/live2d_char)!
    """
    # Clean dest_dir first so no stale files remain from older exports
    if os.path.isdir(dest_dir):
        shutil.rmtree(dest_dir)
    os.makedirs(dest_dir, exist_ok=True)
    masks_dir = os.path.join(dest_dir, "materials", "masks")
    os.makedirs(masks_dir, exist_ok=True)

    with open(os.path.join(project_dir, "rig.json"), "r", encoding="utf-8") as f:
        rig = json.load(f)

    source_img = Image.open(os.path.join(project_dir, "source.jpg")).convert("RGB")
    W, H = source_img.size
    scene_w, scene_h = _resolve_scene_resolution(W, H, target_res=target_res)
    # Cover scale ensures 100% fill of the standard WE canvas (zero black borders) + 5.5% parallax bleed
    cover_scale = max(scene_w / max(1.0, float(W)), scene_h / max(1.0, float(H)))
    layer_scale = round(cover_scale * 1.055, 5)
    layer_scale_str = f"{layer_scale:.5f} {layer_scale:.5f} 1.00000"
    res_scale = max(0.65, scene_w / 1920.0)

    # Preview thumbnail (512px wide JPEG)
    prev_h = max(64, int(round(H * (512.0 / W))))
    source_img.resize((512, prev_h), Image.LANCZOS).save(os.path.join(dest_dir, "preview.jpg"), quality=92)

    bg_rgba = np.array(Image.open(os.path.join(project_dir, "background.png")).convert("RGBA"))
    char_rgba = np.array(Image.open(os.path.join(project_dir, "character.png")).convert("RGBA"))
    depth_bg = np.array(Image.open(os.path.join(project_dir, "depth_bg.png")).convert("L"))
    depth_char = np.array(Image.open(os.path.join(project_dir, "depth_char.png")).convert("L"))
    bg_masks = np.array(Image.open(os.path.join(project_dir, "bg_masks.png")).convert("RGBA"))
    cm_pil = Image.open(os.path.join(project_dir, "char_masks.png"))
    if cm_pil.mode != "RGBA":
        cm_rgb = np.array(cm_pil.convert("RGB"))
        char_masks = np.dstack([cm_rgb, np.zeros(cm_rgb.shape[:2], dtype=np.uint8)])
    else:
        char_masks = np.array(cm_pil)
        if float((char_masks[:, :, 3] >= 254).mean()) > 0.96:
            char_masks[:, :, 3] = 0

    parts_path = os.path.join(project_dir, "char_parts.png")
    has_parts = os.path.isfile(parts_path)
    char_parts = np.array(Image.open(parts_path).convert("RGBA")) if has_parts else np.zeros((4, 4, 4), dtype=np.uint8)

    atlas_path = os.path.join(project_dir, "eyes_blink_atlas.png")
    blink_meta = rig.get("blinkAtlas") if os.path.isfile(atlas_path) else None
    blink_atlas = np.array(Image.open(atlas_path).convert("RGBA")) if blink_meta else np.zeros((4, 4, 4), dtype=np.uint8)

    hair_flow_path = os.path.join(project_dir, "hair_flow.png")
    has_hair_flow = os.path.isfile(hair_flow_path)
    if has_hair_flow:
        hair_flow_rgba = np.array(Image.open(hair_flow_path).convert("RGBA"))
    else:
        hair_flow_rgba = np.zeros((4, 4, 4), dtype=np.uint8)
        hair_flow_rgba[:, :, 0] = 128
        hair_flow_rgba[:, :, 1] = 255
        hair_flow_rgba[:, :, 3] = 255

    bg_flow_path = os.path.join(project_dir, "bg_flow.png")
    has_bg_flow = os.path.isfile(bg_flow_path)
    if has_bg_flow:
        bg_flow_rgba = np.array(Image.open(bg_flow_path).convert("RGBA"))
    else:
        bg_flow_rgba = np.zeros((4, 4, 4), dtype=np.uint8)
        bg_flow_rgba[:, :, 0] = 128
        bg_flow_rgba[:, :, 1] = 128
        bg_flow_rgba[:, :, 2] = 0
        bg_flow_rgba[:, :, 3] = 128

    # 1. Write core RGBA image layers (.tex + material + model)
    # Use high-fidelity JPEG (Q94 4:4:4) for opaque background in "optimized" mode, or 100% lossless PNG in "lossless" mode.
    # Translucent layers (character, extra layers) always use 100% lossless PNG with zeroed invisible RGB!
    tq = str(tex_quality or "optimized").strip().lower()
    bg_codec = "png" if tq == "lossless" else "jpeg"
    _write_image_model_and_material(dest_dir, "background", bg_rgba, blending="normal", codec=bg_codec, opaque_rgb=True)
    _write_image_model_and_material(dest_dir, "character", char_rgba, blending="translucent", codec="png")

    # 2. Write all Studio auxiliary maps directly as compact native .tex (power-of-2 <= 1024px for GPU masks & depth)!
    depth_bg_opt = _resize_mask(depth_bg, max_dim=1024)
    depth_char_opt = _resize_mask(depth_char, max_dim=1024)
    bg_masks_opt = np.zeros((4, 4, 4), dtype=np.uint8) if int(bg_masks.max()) == 0 else _resize_mask(bg_masks, max_dim=1024)
    char_masks_opt = np.zeros((4, 4, 4), dtype=np.uint8) if int(char_masks.max()) == 0 else _resize_mask(char_masks, max_dim=1024)
    char_parts_opt = np.zeros((4, 4, 4), dtype=np.uint8) if (not has_parts or int(char_parts.max()) == 0) else _resize_mask(char_parts, max_dim=1024)
    if has_hair_flow and int(hair_flow_rgba[:, :, 2].max()) > 0:
        hair_flow_opt = _resize_mask(hair_flow_rgba, max_dim=1024)
    else:
        hair_flow_opt = np.zeros((4, 4, 4), dtype=np.uint8)
        hair_flow_opt[:, :, 0] = 128
        hair_flow_opt[:, :, 1] = 255
        hair_flow_opt[:, :, 3] = 255
    if has_bg_flow and (int(bg_flow_rgba[:, :, 2].max()) > 0 or int(bg_flow_rgba[:, :, 3].max()) > 128):
        bg_flow_opt = _resize_mask(bg_flow_rgba, max_dim=1024)
    else:
        bg_flow_opt = np.zeros((4, 4, 4), dtype=np.uint8)
        bg_flow_opt[:, :, 0] = 128
        bg_flow_opt[:, :, 1] = 128
        bg_flow_opt[:, :, 2] = 0
        bg_flow_opt[:, :, 3] = 128

    write_we_tex_r8(depth_bg_opt, os.path.join(masks_dir, "depth_bg.tex"))
    write_we_tex_rgba(bg_masks_opt, os.path.join(masks_dir, "bg_masks.tex"), codec="png")
    write_we_tex_r8(depth_char_opt, os.path.join(masks_dir, "depth_char.tex"))
    write_we_tex_rgba(char_masks_opt, os.path.join(masks_dir, "char_masks.tex"), codec="png")
    write_we_tex_rgba(char_parts_opt, os.path.join(masks_dir, "char_parts.tex"), codec="png")
    write_we_tex_rgba(blink_atlas, os.path.join(masks_dir, "eyes_blink_atlas.tex"), codec="png", opaque_rgb=bool(blink_meta))
    write_we_tex_rgba(hair_flow_opt, os.path.join(masks_dir, "hair_flow.tex"), codec="png")
    write_we_tex_rgba(bg_flow_opt, os.path.join(masks_dir, "bg_flow.tex"), codec="png")

    # 3. Assemble Exact Studio Uniforms + Rig Constants & Write our 2 Native Custom WE Shaders!
    theme = str(settings.get("fxTheme", "sakura"))
    sun_tint = THEME_SUN_TINT.get(theme, THEME_SUN_TINT["sakura"])
    accent_key = str(settings.get("accentColor", "emerald"))
    accent_rgb = ACCENT_RGB.get(accent_key, ACCENT_RGB["emerald"])

    bg_vals = {
        "bgparallax": round(float(settings.get("bgParallax", 0.42)), 3),
        "bgwind": round(float(settings.get("bgWind", 0.85)), 3),
        "bgflowamp": round(float(settings.get("bgFlowAmp", 0.85)), 3),
        "bgflowspeed": round(float(settings.get("bgFlowSpeed", 0.80)), 3),
        "bgflowripples": round(float(settings.get("bgFlowRipples", 0.70)), 3),
        "sparkle": round(float(settings.get("sparkle", 0.0)), 3),
        "shine": round(float(settings.get("shine", 0.38)), 3),
        "shinespeed": round(float(settings.get("shineSpeed", 0.85)), 3),
        "bgblur": round(float(settings.get("bgBlur", 0.12)), 3),
        "bgbokeh": round(float(settings.get("bgBokeh", 0.28)), 3),
        "sunbeams": round(float(settings.get("sunbeams", 1.05)), 3),
        "sunoriginx": round(float(settings.get("sunOriginX", 0.92)), 3),
        "suntint": f"{sun_tint[0]:.3f} {sun_tint[1]:.3f} {sun_tint[2]:.3f}",
        "accentcolor": f"{accent_rgb[0]:.3f} {accent_rgb[1]:.3f} {accent_rgb[2]:.3f}",
        "bgexposure": round(float(settings.get("bgExposure", 1.0)), 3),
        "_has_bg_flow": 1.0 if has_bg_flow else 0.0,
    }

    hp = rig.get("headPivot") or {"cx": W * 0.5, "cy": H * 0.35, "radius": min(W, H) * 0.18}
    cp = rig.get("chestPivot") or {"cx": W * 0.5, "cy": H * 0.65, "radius": min(W, H) * 0.18}

    hands = rig.get("hands") or []
    h1 = hands[0] if len(hands) >= 1 else {"wristX": 0, "wristY": 0, "tipX": 0, "tipY": 0, "radius": 0, "strength": 0}
    h2 = hands[1] if len(hands) >= 2 else {"wristX": 0, "wristY": 0, "tipX": 0, "tipY": 0, "radius": 0, "strength": 0}

    eyes = rig.get("eyes") or []
    eye_l = eyes[0] if len(eyes) >= 1 else {"cx": 0, "cy": 0, "rx": 0, "ry": 0, "angle": 0}
    eye_r = eyes[1] if len(eyes) >= 2 else {"cx": 0, "cy": 0, "rx": 0, "ry": 0, "angle": 0}
    eye_ang_rad = math.radians(float(eye_l.get("angle", 0.0)))

    if blink_meta:
        atlas_rect_tuple = (float(blink_meta["x"]), float(blink_meta["y"]), float(blink_meta["w"]), float(blink_meta["h"]))
        atlas_frames = float(blink_meta.get("frames", 4))
    else:
        atlas_rect_tuple = (0.0, 0.0, 0.0, 0.0)
        atlas_frames = 0.0

    char_vals = {
        "charparallax": round(float(settings.get("charParallax", 0.45)), 3),
        "layersep": round(float(settings.get("layerSep", 0.16)), 3),
        "breath": round(float(settings.get("breath", 0.85)), 3),
        "chestswell": round(float(settings.get("chestSwell", 0.80)), 3),
        "breathspeed": round(float(settings.get("breathSpeed", 0.85)), 3),
        "handgesture": round(float(settings.get("handGesture", 0.85)), 3),
        "bodysway": round(float(settings.get("bodySway", 0.25)), 3),
        "charhair": round(float(settings.get("charHair", 0.90)), 3),
        "hairflowamp": round(float(settings.get("hairFlowAmp", 1.00)), 3),
        "hairflowspeed": round(float(settings.get("hairFlowSpeed", 0.90)), 3),
        "hairturb": round(float(settings.get("hairTurbulence", 0.65)), 3),
        "hairsheen": round(float(settings.get("hairSheen", 0.28)), 3),
        "capewind": round(float(settings.get("capeWind", 0.0)), 3),
        "customzonesamp": 1.0,
        "bonechainsamp": 1.0,
        "blinkspeed": round(float(settings.get("blinkSpeed", 1.0)), 3),
        "eyeglow": round(float(settings.get("eyeGlow", 0.35)), 3),
        "gold": round(float(settings.get("gold", 0.50)), 3),
        "sparkle": round(float(settings.get("sparkle", 0.0)), 3),
        "shine": round(float(settings.get("shine", 0.38)), 3),
        "shinespeed": round(float(settings.get("shineSpeed", 0.85)), 3),
        "emissive": round(float(settings.get("emissive", 0.45)), 3),
        "edgesoftness": round(float(settings.get("edgeSoftness", 0.75)), 3),
        "contactshadow": round(float(settings.get("contactShadow", 0.25)), 3),
        "accentcolor": f"{accent_rgb[0]:.3f} {accent_rgb[1]:.3f} {accent_rgb[2]:.3f}",
        "relightamp": round(0.0 if str(settings.get("lightPreset", "none")) == "none" else float(settings.get("relightAmp", 0.65)), 3),
        "specamp": round(float(settings.get("specAmp", 0.45)), 3),
        "keycolor": {
            "golden": "1.000 0.780 0.460",
            "moonlight": "0.620 0.880 1.000",
            "cyber": "0.180 0.940 1.000",
            "candle": "1.000 0.620 0.280",
            "flashlight": "1.000 0.940 0.820",
        }.get(str(settings.get("lightPreset", "none")), "1.000 0.780 0.460"),
        "fillcolor": {
            "golden": "0.460 0.520 0.850",
            "moonlight": "0.240 0.300 0.580",
            "cyber": "1.000 0.240 0.760",
            "candle": "0.220 0.180 0.320",
            "flashlight": "0.320 0.380 0.540",
        }.get(str(settings.get("lightPreset", "none")), "0.460 0.520 0.850"),
    }

    rig_consts = {
        "headPivot": (float(hp["cx"]), float(hp["cy"]), float(hp["radius"])),
        "chestPivot": (float(cp["cx"]), float(cp["cy"]), float(cp["radius"])),
        "hand1": (float(h1["wristX"]), float(h1["wristY"]), float(h1["tipX"]), float(h1["tipY"])),
        "hand1Meta": (float(h1.get("radius", 0.0)), float(h1.get("strength", 0.0))),
        "hand2": (float(h2["wristX"]), float(h2["wristY"]), float(h2["tipX"]), float(h2["tipY"])),
        "hand2Meta": (float(h2.get("radius", 0.0)), float(h2.get("strength", 0.0))),
        "eyeL": (float(eye_l["cx"]), float(eye_l["cy"]), float(eye_l["rx"]), float(eye_l["ry"])),
        "eyeR": (float(eye_r["cx"]), float(eye_r["cy"]), float(eye_r["rx"]), float(eye_r["ry"])),
        "eyeAngle": (math.cos(eye_ang_rad), math.sin(eye_ang_rad)),
        "atlasRect": atlas_rect_tuple,
        "atlasFrames": atlas_frames,
        "hasParts": 1.0 if has_parts else 0.0,
        "hasHairFlow": 1.0 if has_hair_flow else 0.0,
        "customZones": rig.get("customZones") or [],
        "boneChains": rig.get("boneChains") or [],
    }

    write_custom_we_effects(dest_dir, W, H, bg_vals, char_vals, rig_consts)

    bg_shader_vals = {k: v for k, v in bg_vals.items() if not k.startswith("_")}
    bg_effect = {
        "file": "effects/live2d_bg/effect.json",
        "id": 500,
        "name": "KaneMotion — Decor Shader",
        "passes": [{
            "constantshadervalues": bg_shader_vals,
            "id": 501,
            "textures": [None, "masks/depth_bg", "masks/bg_masks", "masks/bg_flow"],
        }],
        "visible": True,
    }

    char_effect = {
        "file": "effects/live2d_char/effect.json",
        "id": 600,
        "name": "KaneMotion — Personnage & Visage IA",
        "passes": [{
            "constantshadervalues": char_vals,
            "id": 601,
            "textures": [
                None,
                "masks/depth_char",
                "masks/char_masks",
                "masks/char_parts",
                "masks/eyes_blink_atlas",
                "masks/hair_flow",
            ],
        }],
        "visible": True,
    }

    # 6. Subtle Native WE Atmospheric Particles (Sandwich Behind & Front of Character)
    mid_particles = []
    fg_particles = []
    mist_val = float(settings.get("mist", 1.0))
    dust_val = float(settings.get("dust", 1.0))

    if mist_val > 0.05:
        mid_particles.append({
            "angles": "0.000 0.000 0.000",
            "color": "0.62 0.68 0.78" if theme == "sakura" else "0.84 0.78 0.70",
            "id": 150,
            "instanceoverride": {
                "alpha": round(min(1.0, 0.22 * mist_val), 2),
                "rate": round(min(2.0, 0.55 * mist_val), 2),
                "size": round(0.90 * res_scale, 2),
            },
            "name": "Brume Atmosphere (Arriere)",
            "origin": f"{scene_w * 0.42:.3f} {scene_h * 0.36:.3f} 0.000",
            "parallaxDepth": "0.180 0.180",
            "particle": "particles/presets/fog1.json",
            "scale": f"{res_scale:.3f} {res_scale:.3f} 1.000",
            "visible": True,
        })

    if dust_val > 0.05:
        sun_x = float(settings.get("sunOriginX", 0.92))
        # Studio-matched dual-depth floating twinkling dust motes (behind AND in front of character!)
        _write_custom_dust_particles(dest_dir, scene_w, scene_h, theme, sun_x)
        mid_particles.append({
            "angles": "0.000 0.000 0.000",
            "color": "1.0 1.0 1.0",
            "id": 155,
            "instanceoverride": {
                "alpha": round(min(1.0, 0.42 * dust_val), 2),
                "rate": round(min(2.5, 1.0 * dust_val), 2),
                "size": 1.0,
            },
            "name": "Poussieres Volantes (Arriere)",
            "origin": f"{scene_w * 0.50:.3f} {scene_h * 0.50:.3f} 0.000",
            "parallaxDepth": "0.160 0.160",
            "particle": "particles/presets/live2d_dust_bg.json",
            "scale": "1.000 1.000 1.000",
            "visible": True,
        })
        fg_particles.append({
            "angles": "0.000 0.000 0.000",
            "color": "1.0 1.0 1.0",
            "id": 340,
            "instanceoverride": {
                "alpha": round(min(1.0, 0.55 * dust_val), 2),
                "rate": round(min(2.5, 1.0 * dust_val), 2),
                "size": 1.0,
            },
            "name": "Poussieres Volantes (Avant)",
            "origin": f"{scene_w * 0.50:.3f} {scene_h * 0.50:.3f} 0.000",
            "parallaxDepth": "0.360 0.360",
            "particle": "particles/presets/live2d_dust_fg.json",
            "scale": "1.000 1.000 1.000",
            "visible": True,
        })
        if theme in ("sakura", "petals"):
            _write_custom_sakura_particles(dest_dir, scene_w, scene_h, theme, sun_x)
            # Behind-character distant sakura petals (true 3D depth sandwich!)
            mid_particles.append({
                "angles": "0.000 0.000 0.000",
                "color": "1.0 1.0 1.0",
                "id": 160,
                "instanceoverride": {
                    "alpha": round(min(1.0, 0.34 * dust_val), 2),
                    "rate": round(min(2.5, 1.0 * dust_val), 2),
                    "size": 1.0,
                },
                "name": "Petales Sakura (Arriere)" if theme == "sakura" else "Petales d'Or (Arriere)",
                "origin": f"{scene_w * 0.50:.3f} {scene_h * 0.50:.3f} 0.000",
                "parallaxDepth": "0.180 0.180",
                "particle": "particles/presets/live2d_sakura_bg.json",
                "scale": "1.000 1.000 1.000",
                "visible": True,
            })
            # Foreground delicate translucent petals matching KaneMotion!
            fg_particles.append({
                "angles": "0.000 0.000 0.000",
                "color": "1.0 1.0 1.0",
                "id": 350,
                "instanceoverride": {
                    "alpha": round(min(1.0, 0.48 * dust_val), 2),
                    "rate": round(min(2.5, 1.0 * dust_val), 2),
                    "size": 1.0,
                },
                "name": "Petales Sakura (Avant)" if theme == "sakura" else "Petales d'Or (Avant)",
                "origin": f"{scene_w * 0.50:.3f} {scene_h * 0.50:.3f} 0.000",
                "parallaxDepth": "0.340 0.340",
                "particle": "particles/presets/live2d_sakura_fg.json",
                "scale": "1.000 1.000 1.000",
                "visible": True,
            })
        elif theme in ("embers", "temple"):
            fg_particles.append({
                "angles": "0.000 0.000 0.000",
                "color": "1.0 0.65 0.35" if theme == "embers" else "1.0 0.88 0.58",
                "id": 350,
                "instanceoverride": {
                    "alpha": round(min(1.0, 0.55 * dust_val), 2),
                    "rate": round(min(2.0, 0.40 * dust_val), 2),
                    "size": round(0.58 * res_scale, 2),
                },
                "name": "Braises Lumineuses (Avant)",
                "origin": f"{scene_w * 0.5:.3f} {scene_h * 0.45:.3f} 0.000",
                "parallaxDepth": "0.400 0.400",
                "particle": "particles/presets/ember_small.json",
                "scale": f"{res_scale:.3f} {res_scale:.3f} 1.000",
                "visible": True,
            })

    # 6a. Native WE Ambient Life Emitters (Butterflies, Wind Embers, Luminous Water Bubbles!)
    bf_val = float(settings.get("butterflies", 0.0))
    em_val = float(settings.get("embers", 0.0))
    bb_val = float(settings.get("bubbles", 0.0))
    if bf_val > 0.04:
        _write_ambient_life_particles(dest_dir, scene_w, scene_h, accent_rgb, kind="butterflies")
        fg_particles.append({
            "angles": "0.000 0.000 0.000",
            "color": "1.0 1.0 1.0",
            "id": 360,
            "instanceoverride": {
                "alpha": round(min(1.0, 0.72 * bf_val), 2),
                "rate": round(min(2.5, 1.0 * bf_val), 2),
                "size": 1.0,
            },
            "name": "Papillons Lumineux",
            "origin": f"{scene_w * 0.50:.3f} {scene_h * 0.50:.3f} 0.000",
            "parallaxDepth": "0.320 0.320",
            "particle": "particles/presets/live2d_butterflies.json",
            "scale": "1.000 1.000 1.000",
            "visible": True,
        })
    if em_val > 0.04:
        _write_ambient_life_particles(dest_dir, scene_w, scene_h, accent_rgb, kind="embers")
        fg_particles.append({
            "angles": "0.000 0.000 0.000",
            "color": "1.0 1.0 1.0",
            "id": 365,
            "instanceoverride": {
                "alpha": round(min(1.0, 0.78 * em_val), 2),
                "rate": round(min(2.5, 1.0 * em_val), 2),
                "size": 1.0,
            },
            "name": "Braises & Etincelles",
            "origin": f"{scene_w * 0.50:.3f} {scene_h * 0.50:.3f} 0.000",
            "parallaxDepth": "0.360 0.360",
            "particle": "particles/presets/live2d_embers.json",
            "scale": "1.000 1.000 1.000",
            "visible": True,
        })
    if bb_val > 0.04:
        _write_ambient_life_particles(dest_dir, scene_w, scene_h, accent_rgb, kind="bubbles")
        mid_particles.append({
            "angles": "0.000 0.000 0.000",
            "color": "1.0 1.0 1.0",
            "id": 170,
            "instanceoverride": {
                "alpha": round(min(1.0, 0.65 * bb_val), 2),
                "rate": round(min(2.5, 1.0 * bb_val), 2),
                "size": 1.0,
            },
            "name": "Bulles & Reflets Eau",
            "origin": f"{scene_w * 0.50:.3f} {scene_h * 0.50:.3f} 0.000",
            "parallaxDepth": "0.220 0.220",
            "particle": "particles/presets/live2d_bubbles.json",
            "scale": "1.000 1.000 1.000",
            "visible": True,
        })

    # 6b. Export any surgically detached extraLayers (Z-Mid behind mid-particles, Back behind Character, Front in front!)
    extra_bg_mid_objs = []
    extra_back_objs = []
    extra_front_objs = []
    extra_layers = rig.get("extraLayers") or []
    layer_sep_val = float(settings.get("layerSep", 0.16))
    breath_spd_val = float(settings.get("breathSpeed", 0.85))
    body_sway_val = float(settings.get("bodySway", 0.35))
    breath_amp_val = float(settings.get("breath", 0.85))
    for idx, lyr in enumerate(extra_layers, start=1):
        if lyr.get("visible") is False:
            continue
        lpath = os.path.join(project_dir, lyr.get("file", ""))
        if not os.path.isfile(lpath):
            continue
        l_rgba = np.array(Image.open(lpath).convert("RGBA"))
        tname = f"extra_layer_{idx}"
        eff_name = f"live2d_layer_{idx}"
        lname = str(lyr.get("name") or f"Calque {idx}")
        place = str(lyr.get("placement", "front"))
        fp_val = float(lyr.get("followParent", 0.0 if place == "bg_mid" else 0.72))
        zd_val = float(lyr.get("zDepth", 0.0))
        _write_image_model_and_material(dest_dir, tname, l_rgba, blending="translucent")
        all_bones = rig.get("boneChains") or []
        lyr_bones = [c for c in all_bones if c and c.get("target") == lyr.get("id")]
        write_detached_layer_we_effect(
            dest_dir, eff_name, lname, W, H, lyr, layer_sep_val, breath_spd_val,
            layer_chains=lyr_bones, body_sway=body_sway_val, breath_amp=breath_amp_val,
            all_layers=extra_layers, all_bones=all_bones,
            head_pivot=rig_consts["headPivot"], chest_pivot=rig_consts["chestPivot"],
            chest_swell=float(settings.get("chestSwell", 0.80)),
            shine_val=float(settings.get("shine", 0.38)),
            shine_speed=float(settings.get("shineSpeed", 0.85)),
            accent_col=char_vals["accentcolor"],
        )
        obj_entry = {
            "alignment": "center",
            "alpha": 1.0,
            "angles": "0.00000 0.00000 0.00000",
            "brightness": 1.0,
            "color": "1.00000 1.00000 1.00000",
            "colorBlendMode": 0,
            "copybackground": False,
            "effects": [{
                "file": f"effects/{eff_name}/effect.json",
                "id": 700 + idx * 10,
                "name": f"KaneMotion — Calque : {lname}",
                "passes": [{
                    "constantshadervalues": {
                        "amp": round(float(lyr.get("amplitude", 1.0)), 3),
                        "speed": round(float(lyr.get("speed", 1.0)), 3),
                        "layersep": round(layer_sep_val, 3),
                        "breathspeed": round(breath_spd_val, 3),
                        "bonechainsamp": 1.0,
                        "followparent": round(fp_val, 3),
                        "zdepth": round(zd_val, 3),
                        "shine": round(float(settings.get("shine", 0.38)), 3),
                        "shinespeed": round(float(settings.get("shineSpeed", 0.85)), 3),
                        "accentcolor": char_vals["accentcolor"],
                    },
                    "id": 701 + idx * 10,
                    "textures": [None],
                }],
                "visible": True,
            }],
            "id": 220 + idx,
            "image": f"models/{tname}.json",
            "locktransforms": False,
            "name": f"Calque : {lname}",
            "origin": f"{scene_w * 0.5:.3f} {scene_h * 0.5:.3f} 0.000",
            "parallaxDepth": "0.080 0.080",
            "perspective": False,
            "scale": layer_scale_str,
            "size": f"{W:.3f} {H:.3f}",
            "solid": False,
            "visible": True,
        }
        if place == "bg_mid":
            extra_bg_mid_objs.append(obj_entry)
        elif place == "back":
            extra_back_objs.append(obj_entry)
        else:
            extra_front_objs.append(obj_entry)

    # 7. Build Ultra-Clean Native scene.json!
    # Both Background and Character share identical scale (1.055) & parallaxDepth (0.080)
    # so 100% of the depth separation is driven cleanly by our exact Studio shaders (ZERO edge drift!)
    objects = [
        {
            "alignment": "center",
            "alpha": 1.0,
            "angles": "0.00000 0.00000 0.00000",
            "brightness": 1.0,
            "color": "1.00000 1.00000 1.00000",
            "colorBlendMode": 0,
            "copybackground": False,
            "effects": [bg_effect],
            "id": 10,
            "image": "models/background.json",
            "locktransforms": False,
            "name": "Decor (Arriere-plan IA)",
            "origin": f"{scene_w * 0.5:.3f} {scene_h * 0.5:.3f} 0.000",
            "parallaxDepth": "0.080 0.080",
            "perspective": False,
            "scale": layer_scale_str,
            "size": f"{W:.3f} {H:.3f}",
            "solid": True,
            "visible": True,
        },
        *extra_bg_mid_objs,
        *mid_particles,
        *extra_back_objs,
        {
            "alignment": "center",
            "alpha": 1.0,
            "angles": "0.00000 0.00000 0.00000",
            "brightness": 1.0,
            "color": "1.00000 1.00000 1.00000",
            "colorBlendMode": 0,
            "copybackground": False,
            "effects": [char_effect],
            "id": 20,
            "image": "models/character.json",
            "locktransforms": False,
            "name": "Personnage (Detourage IA + LivePortrait)",
            "origin": f"{scene_w * 0.5:.3f} {scene_h * 0.5:.3f} 0.000",
            "parallaxDepth": "0.080 0.080",
            "perspective": False,
            "scale": layer_scale_str,
            "size": f"{W:.3f} {H:.3f}",
            "solid": False,
            "visible": True,
        },
        *extra_front_objs,
        *fg_particles,
    ]

    scene_json = {
        "camera": {
            "center": "0.00000 0.00000 -1.00000",
            "eye": "0.00000 0.00000 0.00000",
            "up": "0.00000 1.00000 0.00000",
        },
        "general": {
            "ambientcolor": "0.30000 0.30000 0.30000",
            "bloom": False,
            "bloomhdrfeather": 0.1,
            "bloomhdriterations": 8,
            "bloomhdrscatter": 1.619,
            "bloomhdrstrength": 0.5,
            "bloomhdrthreshold": 1.0,
            "bloomstrength": 0.35,
            "bloomthreshold": 0.90,
            "camerafade": True,
            "cameraparallax": True,
            "cameraparallaxamount": 0.14,
            "cameraparallaxdelay": 0.12,
            "cameraparallaxmouseinfluence": 0.85,
            "camerapreview": True,
            "camerashake": False,
            "camerashakeamplitude": 0.25,
            "camerashakeroughness": 0.8,
            "camerashakespeed": 1.5,
            "clearcolor": "0.04000 0.04000 0.05000",
            "clearenabled": True,
            "farz": 10000.0,
            "fov": 50.0,
            "hdr": False,
            "nearz": 0.01,
            "orthogonalprojection": {
                "height": scene_h,
                "width": scene_w,
            },
            "skylightcolor": "0.30000 0.30000 0.30000",
            "zoom": 1.0,
        },
        "objects": objects,
        "version": 0,
    }

    with open(os.path.join(dest_dir, "scene.json"), "w", encoding="utf-8") as f:
        json.dump(scene_json, f, indent=2, ensure_ascii=False)

    # 8. Official Wallpaper Engine Scene project.json
    project_json = {
        "contentrating": "Everyone",
        "description": f"{title} — Scene Wallpaper Engine native creee avec KaneMotion (Wallpaper Animation Studio : Decor/Perso separes, Faisceau volumetrique, Respiration, Cheveux, Zones & Clignements LivePortrait 4 etapes).",
        "file": "scene.json",
        "general": {
            "properties": {
                "schemecolor": {
                    "order": 0,
                    "text": "ui_browse_properties_scheme_color",
                    "type": "color",
                    "value": "0.15 0.16 0.20",
                }
            },
            "supportsaudioprocessing": True,
        },
        "preview": "preview.jpg",
        "tags": ["Anime", "Fantasy", "Relaxing"],
        "title": title,
        "type": "scene",
        "visibility": "public",
    }
    with open(os.path.join(dest_dir, "project.json"), "w", encoding="utf-8") as f:
        json.dump(project_json, f, indent=2, ensure_ascii=False)

    # 9. Recursively copy required WE particle presets
    we_root = find_wallpaper_engine_root()
    used_presets = []
    if mist_val > 0.05:
        used_presets.append(("fog", "fog1"))
    if dust_val > 0.05 and theme in ("embers", "temple"):
        used_presets.append(("ember", "ember_small"))
    _copy_we_preset_deps(we_root, dest_dir, used_presets)

    # 10. Install directly into Wallpaper Engine's projects\myprojects\<safe_slug>
    # Preserve Steam Workshop publication link (workshopid / workshopurl / preview.gif) if updating an existing project!
    installed_we_dir = None
    if install_to_we:
        we_my = find_wallpaper_engine_myprojects()
        if we_my:
            safe_slug = re.sub(r"[^A-Za-z0-9_\-]+", "_", title).strip("_").lower() or "kanemotion_scene"
            installed_we_dir = os.path.join(we_my, safe_slug)
            preserved_meta = {}
            preserved_preview_bytes = None
            preserved_preview_name = None
            old_proj_path = os.path.join(installed_we_dir, "project.json")
            if os.path.isfile(old_proj_path):
                try:
                    with open(old_proj_path, "r", encoding="utf-8") as fh:
                        old_proj = json.load(fh)
                    for k in ("workshopid", "workshopurl", "version", "ratingsex", "ratingviolence", "snapshotformat", "snapshotoverlay"):
                        if k in old_proj:
                            preserved_meta[k] = old_proj[k]
                    old_prev = old_proj.get("preview")
                    if isinstance(old_prev, str) and old_prev.lower().endswith(".gif"):
                        old_prev_path = os.path.join(installed_we_dir, old_prev)
                        if os.path.isfile(old_prev_path):
                            with open(old_prev_path, "rb") as pf:
                                preserved_preview_bytes = pf.read()
                            preserved_preview_name = old_prev
                except Exception:
                    pass
            if os.path.exists(installed_we_dir):
                shutil.rmtree(installed_we_dir)
            shutil.copytree(dest_dir, installed_we_dir)
            if preserved_meta or preserved_preview_bytes:
                inst_proj_path = os.path.join(installed_we_dir, "project.json")
                with open(inst_proj_path, "r", encoding="utf-8") as fh:
                    inst_proj = json.load(fh)
                inst_proj.update(preserved_meta)
                if preserved_preview_bytes and preserved_preview_name:
                    with open(os.path.join(installed_we_dir, preserved_preview_name), "wb") as pf:
                        pf.write(preserved_preview_bytes)
                    inst_proj["preview"] = preserved_preview_name
                with open(inst_proj_path, "w", encoding="utf-8") as fh:
                    json.dump(inst_proj, fh, indent=2, ensure_ascii=False)

    total_bytes = sum(
        os.path.getsize(os.path.join(dp, fn))
        for dp, _, fns in os.walk(dest_dir)
        for fn in fns
    )

    return {
        "exportDir": dest_dir,
        "scenePath": os.path.join(dest_dir, "scene.json"),
        "installedWeDir": installed_we_dir,
        "layersCount": len(objects),
        "blinkStages": int(atlas_frames),
        "sceneWidth": int(scene_w),
        "sceneHeight": int(scene_h),
        "sourceWidth": int(W),
        "sourceHeight": int(H),
        "sizeMb": round(total_bytes / (1024 * 1024), 2),
        "texQuality": tq,
    }
