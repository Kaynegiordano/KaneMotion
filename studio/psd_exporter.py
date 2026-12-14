"""
Standards-Compliant Multi-Layer RGBA .PSD Exporter (psd_exporter.py)
Exports the active Live 2D Wallpaper Studio project (Background, Z-Mid, Back, Character, Front layers)
as a clean Adobe Photoshop .PSD (8-bit RGB+Alpha, PackBits RLE, Unicode layer names, tight layer bounds)
ready to open directly in Zipzi 2D, Live2D Cubism, Photoshop, or Krita!
"""

import json
import os
import re
import struct
import time
import numpy as np
from PIL import Image


def _packbits_encode_row(row_bytes: bytes) -> bytes:
    """Adobe PackBits RLE encoder for a single 8-bit scanline."""
    n = len(row_bytes)
    if n == 0:
        return b""
    out = bytearray()
    i = 0
    while i < n:
        # Check for run of >=3 identical bytes
        run_len = 1
        b0 = row_bytes[i]
        while i + run_len < n and run_len < 128 and row_bytes[i + run_len] == b0:
            run_len += 1
        if run_len >= 3:
            out.append((257 - run_len) & 0xFF)
            out.append(b0)
            i += run_len
        else:
            # Literal run (stop before a run of >=3 identical bytes)
            lit_start = i
            i += 1
            while i < n and (i - lit_start) < 128:
                if i + 2 < n and row_bytes[i] == row_bytes[i + 1] == row_bytes[i + 2]:
                    break
                i += 1
            lit_len = i - lit_start
            out.append(lit_len - 1)
            out.extend(row_bytes[lit_start:i])
    return bytes(out)


def _encode_plane_rle(plane_2d: np.ndarray) -> tuple[list[int], bytes]:
    """Encode a 2D uint8 plane [H, W] with PackBits RLE; returns (row_byte_counts, rle_payload)."""
    counts = []
    chunks = []
    # Memoryview row iteration is fast and zero-copy
    plane_c = np.ascontiguousarray(plane_2d, dtype=np.uint8)
    for r in range(plane_c.shape[0]):
        enc = _packbits_encode_row(plane_c[r].tobytes())
        counts.append(len(enc))
        chunks.append(enc)
    return counts, b"".join(chunks)


def _encode_channel_block(plane_2d: np.ndarray) -> bytes:
    """Encode a single layer channel: uint16 compression=1 + row byte counts + RLE data."""
    if plane_2d.size == 0:
        return struct.pack(">H", 0)
    counts, payload = _encode_plane_rle(plane_2d)
    hdr = struct.pack(">H", 1) + struct.pack(f">{len(counts)}H", *counts)
    return hdr + payload


def _pascal_name_padded4(name: str) -> bytes:
    """PSD Pascal string (ASCII-safe fallback, padded to multiple of 4 bytes including length byte)."""
    ascii_s = name.encode("latin-1", errors="replace")[:255]
    raw = bytes([len(ascii_s)]) + ascii_s
    rem = len(raw) % 4
    if rem:
        raw += b"\x00" * (4 - rem)
    return raw


def _luni_block(name: str) -> bytes:
    """Adobe 'luni' Unicode layer name tagged block so accents render cleanly in Zipzi 2D / Photoshop / Krita."""
    utf16 = name.encode("utf-16-be")
    char_count = len(name)
    body = struct.pack(">I", char_count) + utf16
    if len(body) % 2:
        body += b"\x00"
    # Pad to 4-byte boundary for strict Photoshop/Zipzi readers
    while len(body) % 4:
        body += b"\x00"
    return b"8BIMluni" + struct.pack(">I", len(body)) + body


def _tight_crop_rgba(rgba: np.ndarray, full_canvas: bool = False) -> tuple[tuple[int, int, int, int], np.ndarray]:
    """Return ((top, left, bottom, right), cropped_rgba). Empty layers get (0,0,0,0)."""
    H, W = rgba.shape[:2]
    if full_canvas:
        return (0, 0, H, W), rgba
    ys, xs = np.where(rgba[:, :, 3] > 2)
    if len(xs) == 0:
        return (0, 0, 0, 0), np.zeros((0, 0, 4), dtype=np.uint8)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    return (y0, x0, y1, x1), rgba[y0:y1, x0:x1]


def write_multilayer_psd(layers: list[dict], out_path: str, width: int, height: int):
    """
    Write a valid 8-bit RGBA multi-layer Adobe .PSD file.
    `layers` must be ordered BOTTOM-to-TOP, each dict:
      {"name": str, "rgba": np.ndarray(H,W,4,uint8), "visible": bool, "full_canvas": bool}
    """
    # 1. File Header (26 bytes)
    header = struct.pack(">4sH6sHIIHH", b"8BPS", 1, b"\x00" * 6, 4, height, width, 8, 3)

    # 2. Color Mode Data (empty) + 3. Image Resources (empty)
    color_mode = struct.pack(">I", 0)
    image_res = struct.pack(">I", 0)

    # 4. Layer Records & Channel Image Data
    layer_records = bytearray()
    channel_datas = bytearray()
    composite = np.zeros((height, width, 4), dtype=np.float32)

    for lyr in layers:
        rgba = np.ascontiguousarray(lyr["rgba"], dtype=np.uint8)
        visible = bool(lyr.get("visible", True))
        name = str(lyr.get("name", "Layer")).strip() or "Layer"
        (top, left, bottom, right), crop = _tight_crop_rgba(rgba, full_canvas=bool(lyr.get("full_canvas", False)))

        # Composite onto merged preview (alpha-over)
        if visible:
            src_a = rgba[:, :, 3:4].astype(np.float32) / 255.0
            src_rgb = rgba[:, :, :3].astype(np.float32)
            dst_a = composite[:, :, 3:4]
            dst_rgb = composite[:, :, :3]
            out_a = src_a + dst_a * (1.0 - src_a)
            safe_a = np.maximum(out_a, 1e-5)
            composite[:, :, :3] = (src_rgb * src_a + dst_rgb * dst_a * (1.0 - src_a)) / safe_a
            composite[:, :, 3:4] = out_a

        # Encode channels in order: Alpha (-1), R (0), G (1), B (2)
        ch_specs = [
            (-1, crop[:, :, 3] if crop.size else np.zeros((0, 0), dtype=np.uint8)),
            (0, crop[:, :, 0] if crop.size else np.zeros((0, 0), dtype=np.uint8)),
            (1, crop[:, :, 1] if crop.size else np.zeros((0, 0), dtype=np.uint8)),
            (2, crop[:, :, 2] if crop.size else np.zeros((0, 0), dtype=np.uint8)),
        ]
        ch_info_bytes = bytearray()
        for ch_id, plane in ch_specs:
            encoded = _encode_channel_block(plane)
            ch_info_bytes.extend(struct.pack(">hI", ch_id, len(encoded)))
            channel_datas.extend(encoded)

        flags = 0 if visible else 2  # bit 1 = hidden
        extra_data = (
            struct.pack(">I", 0)  # Layer mask data
            + struct.pack(">I", 0)  # Layer blending ranges
            + _pascal_name_padded4(name)
            + _luni_block(name)
        )
        layer_records.extend(struct.pack(">iiiiH", top, left, bottom, right, 4))
        layer_records.extend(ch_info_bytes)
        layer_records.extend(b"8BIMnorm")
        layer_records.extend(struct.pack(">BBBBI", 255, 0, flags, 0, len(extra_data)))
        layer_records.extend(extra_data)

    layer_info_body = struct.pack(">h", len(layers)) + bytes(layer_records) + bytes(channel_datas)
    if len(layer_info_body) % 2:
        layer_info_body += b"\x00"
    layer_info_section = struct.pack(">I", len(layer_info_body)) + layer_info_body
    global_mask_info = struct.pack(">I", 0)
    layer_and_mask_body = layer_info_section + global_mask_info
    layer_and_mask_section = struct.pack(">I", len(layer_and_mask_body)) + layer_and_mask_body

    # 5. Merged Image Data Section (R, G, B, A planar RLE)
    comp_u8 = np.clip(np.round(composite), 0, 255).astype(np.uint8)
    comp_u8[:, :, 3] = np.clip(np.round(composite[:, :, 3] * 255.0), 0, 255).astype(np.uint8)
    all_counts = []
    all_planes = []
    for ch_idx in (0, 1, 2, 3):
        cnts, rle = _encode_plane_rle(comp_u8[:, :, ch_idx])
        all_counts.extend(cnts)
        all_planes.append(rle)
    merged_section = struct.pack(">H", 1) + struct.pack(f">{len(all_counts)}H", *all_counts) + b"".join(all_planes)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(header)
        f.write(color_mode)
        f.write(image_res)
        f.write(layer_and_mask_section)
        f.write(merged_section)


def export_project_psd(project_dir: str, exports_dir: str, title: str = "Live2D_Layers") -> dict:
    """
    Bundle the active Studio project into a clean multi-layer .PSD ordered bottom-to-top:
      1. Background (full canvas)
      2. Z-Mid detached layers (dragons, vines, mid-ground props)
      3. Back detached layers (back hair, capes, wings)
      4. Character (main body)
      5. Front detached layers (front hair wisps, arms, weapons, foreground props)
    """
    bg_path = os.path.join(project_dir, "background.png")
    ch_path = os.path.join(project_dir, "character.png")
    rig_path = os.path.join(project_dir, "rig.json")

    if not os.path.isfile(bg_path) or not os.path.isfile(ch_path):
        raise FileNotFoundError("Aucun projet actif à exporter en PSD (background.png / character.png introuvables).")

    bg_pil = Image.open(bg_path).convert("RGBA")
    W, H = bg_pil.size
    ch_pil = Image.open(ch_path).convert("RGBA")
    if ch_pil.size != (W, H):
        ch_pil = ch_pil.resize((W, H), Image.LANCZOS)

    rig = {}
    if os.path.isfile(rig_path):
        with open(rig_path, "r", encoding="utf-8") as f:
            rig = json.load(f)

    extra_layers = rig.get("extraLayers") or []

    def _load_extra(placement_key):
        out = []
        for lyr in extra_layers:
            pl = str(lyr.get("placement", "front"))
            if pl != placement_key:
                continue
            fpath = os.path.join(project_dir, lyr.get("file", ""))
            if not os.path.isfile(fpath):
                continue
            im = Image.open(fpath).convert("RGBA")
            if im.size != (W, H):
                im = im.resize((W, H), Image.LANCZOS)
            out.append({
                "name": str(lyr.get("name") or "Calque"),
                "rgba": np.array(im, dtype=np.uint8),
                "visible": lyr.get("visible") is not False,
                "full_canvas": False,
            })
        return out

    ordered_layers = [
        {
            "name": "Decor (Background)",
            "rgba": np.array(bg_pil, dtype=np.uint8),
            "visible": True,
            "full_canvas": True,
        },
        *_load_extra("bg_mid"),
        *_load_extra("back"),
        {
            "name": "Personnage (Character)",
            "rgba": np.array(ch_pil, dtype=np.uint8),
            "visible": True,
            "full_canvas": False,
        },
        *_load_extra("front"),
    ]

    safe_name = re.sub(r"[^A-Za-z0-9_\-]+", "_", title).strip("_") or "Live2D_Layers"
    stamp = time.strftime("%Y%m%d_%H%M%S")
    fname = f"{safe_name}_{stamp}.psd"
    out_path = os.path.join(exports_dir, fname)

    write_multilayer_psd(ordered_layers, out_path, W, H)
    size_mb = round(os.path.getsize(out_path) / (1024 * 1024), 2)
    return {
        "psdPath": out_path,
        "filename": fname,
        "width": W,
        "height": H,
        "layerCount": len(ordered_layers),
        "layerNames": [l["name"] for l in ordered_layers],
        "sizeMb": size_mb,
    }


# =========================================================================
# STANDARDS-COMPLIANT MULTI-LAYER .PSD READER & AUTO-IMPORTER
# =========================================================================
def _packbits_decode_row(data: bytes, offset: int, expected_len: int) -> tuple[bytes, int]:
    """Decode a single Adobe PackBits RLE scanline of `expected_len` bytes."""
    out = bytearray()
    n = len(data)
    pos = offset
    while len(out) < expected_len and pos < n:
        hdr = data[pos]
        pos += 1
        if hdr == 128:
            continue
        elif hdr < 128:
            count = hdr + 1
            out.extend(data[pos:pos + count])
            pos += count
        else:
            count = 257 - hdr
            if pos < n:
                out.extend(bytes([data[pos]]) * count)
                pos += 1
    if len(out) < expected_len:
        out.extend(b"\x00" * (expected_len - len(out)))
    return bytes(out[:expected_len]), pos


def _decode_channel_bytes(raw: bytes, bw: int, bh: int) -> np.ndarray:
    """Decode one PSD layer channel payload (compression 0=Raw or 1=PackBits RLE) into [bh, bw] uint8."""
    if bw <= 0 or bh <= 0 or len(raw) < 2:
        return np.zeros((max(0, bh), max(0, bw)), dtype=np.uint8)
    comp = struct.unpack_from(">H", raw, 0)[0]
    if comp == 0:
        need = bw * bh
        buf = raw[2:2 + need]
        if len(buf) < need:
            buf = buf + b"\x00" * (need - len(buf))
        return np.frombuffer(buf, dtype=np.uint8).reshape((bh, bw)).copy()
    if comp == 1:
        counts_end = 2 + 2 * bh
        row_counts = struct.unpack_from(f">{bh}H", raw, 2)
        pos = counts_end
        rows = bytearray()
        for rlen in row_counts:
            row_chunk = raw[pos:pos + rlen]
            dec, _ = _packbits_decode_row(row_chunk, 0, bw)
            rows.extend(dec)
            pos += rlen
        return np.frombuffer(bytes(rows), dtype=np.uint8).reshape((bh, bw)).copy()
    raise ValueError(f"Compression PSD non supportée (code={comp}). Enregistre en PSD 8-bit standard (RLE ou Brut).")


def read_multilayer_psd(psd_bytes: bytes) -> tuple[int, int, list[dict]]:
    """
    Parse an 8-bit RGB/RGBA multi-layer Adobe .PSD binary into bottom-to-top full-canvas RGBA layers.
    Supports Photoshop, Krita, GIMP, Zipzi 2D, and Live 2D Wallpaper Studio PSD exports!
    """
    if len(psd_bytes) < 34 or psd_bytes[:4] != b"8BPS":
        raise ValueError("Fichier invalide : signature Adobe PSD ('8BPS') introuvable.")

    sig, version, _res, channels, H, W, depth, color_mode = struct.unpack_from(">4sH6sHIIHH", psd_bytes, 0)
    if version != 1:
        raise ValueError("Les fichiers PSB (>2 Go, version 2) ne sont pas supportés — utilise le format .PSD standard.")
    if depth != 8 or color_mode != 3:
        raise ValueError(f"Seuls les PSD RGB 8-bit sont supportés (reçu depth={depth}, mode={color_mode}).")

    pos = 26
    # Skip Color Mode Data
    cm_len = struct.unpack_from(">I", psd_bytes, pos)[0]
    pos += 4 + cm_len
    # Skip Image Resources
    ir_len = struct.unpack_from(">I", psd_bytes, pos)[0]
    pos += 4 + ir_len

    # Layer and Mask Information Section
    lm_len = struct.unpack_from(">I", psd_bytes, pos)[0]
    pos += 4
    if lm_len == 0:
        raise ValueError("Ce fichier PSD ne contient aucun calque séparé.")

    li_len = struct.unpack_from(">I", psd_bytes, pos)[0]
    pos += 4
    if li_len == 0:
        raise ValueError("Section calques PSD vide.")

    raw_count = struct.unpack_from(">h", psd_bytes, pos)[0]
    pos += 2
    layer_count = abs(raw_count)

    records = []
    for idx in range(layer_count):
        top, left, bottom, right, n_ch = struct.unpack_from(">iiiiH", psd_bytes, pos)
        pos += 18
        ch_list = []
        for _ in range(n_ch):
            ch_id, ch_len = struct.unpack_from(">hI", psd_bytes, pos)
            pos += 6
            ch_list.append((ch_id, ch_len))
        blend_sig = psd_bytes[pos:pos + 4]
        if blend_sig != b"8BIM":
            raise ValueError(f"Structure de calque PSD corrompue au calque #{idx + 1}.")
        pos += 8  # 8BIM + blend key
        opacity, clipping, flags, _filler, extra_len = struct.unpack_from(">BBBBI", psd_bytes, pos)
        pos += 8
        extra_end = pos + extra_len

        # Skip layer mask data & blending ranges
        mask_len = struct.unpack_from(">I", psd_bytes, pos)[0]
        pos += 4 + mask_len
        ranges_len = struct.unpack_from(">I", psd_bytes, pos)[0]
        pos += 4 + ranges_len

        # Pascal layer name (padded to multiple of 4 bytes including length byte)
        name_len = psd_bytes[pos]
        name = psd_bytes[pos + 1:pos + 1 + name_len].decode("latin-1", errors="replace")
        padded_len = (1 + name_len + 3) & ~3
        pos += padded_len

        # Scan tagged blocks inside extra_data for Unicode name ('luni') & folder markers ('lsct')
        is_divider = False
        while pos + 12 <= extra_end:
            bsig = psd_bytes[pos:pos + 4]
            if bsig not in (b"8BIM", b"8B64"):
                break
            bkey = psd_bytes[pos + 4:pos + 8]
            blen = struct.unpack_from(">I", psd_bytes, pos + 8)[0]
            bdata = psd_bytes[pos + 12:pos + 12 + blen]
            if bkey == b"luni" and len(bdata) >= 4:
                n_chars = struct.unpack_from(">I", bdata, 0)[0]
                if 4 + n_chars * 2 <= len(bdata):
                    u_name = bdata[4:4 + n_chars * 2].decode("utf-16-be", errors="replace").rstrip("\x00")
                    if u_name.strip():
                        name = u_name
            elif bkey in (b"lsct", b"lsdk") and len(bdata) >= 4:
                sec_type = struct.unpack_from(">I", bdata, 0)[0]
                if sec_type in (1, 2, 3):  # open/closed folder or bounding divider
                    is_divider = True
            pos += 12 + ((blen + 1) & ~1)
        pos = extra_end

        records.append({
            "name": name.strip() or f"Calque {idx + 1}",
            "bounds": (top, left, bottom, right),
            "channels": ch_list,
            "opacity": opacity / 255.0,
            "visible": not bool(flags & 2),
            "is_divider": is_divider,
        })

    # Decode channel image data for every layer in record order
    out_layers = []
    for rec in records:
        top, left, bottom, right = rec["bounds"]
        bw = max(0, right - left)
        bh = max(0, bottom - top)
        decoded = {}
        for ch_id, ch_len in rec["channels"]:
            chunk = psd_bytes[pos:pos + ch_len]
            pos += ch_len
            if ch_id in (-1, 0, 1, 2) and bw > 0 and bh > 0 and not rec["is_divider"]:
                decoded[ch_id] = _decode_channel_bytes(chunk, bw, bh)

        if rec["is_divider"] or bw == 0 or bh == 0:
            continue

        crop_rgba = np.zeros((bh, bw, 4), dtype=np.uint8)
        crop_rgba[:, :, 0] = decoded.get(0, np.zeros((bh, bw), dtype=np.uint8))
        crop_rgba[:, :, 1] = decoded.get(1, np.zeros((bh, bw), dtype=np.uint8))
        crop_rgba[:, :, 2] = decoded.get(2, np.zeros((bh, bw), dtype=np.uint8))
        a_plane = decoded.get(-1, np.full((bh, bw), 255, dtype=np.uint8))
        if rec["opacity"] < 0.995:
            a_plane = np.clip(np.round(a_plane.astype(np.float32) * rec["opacity"]), 0, 255).astype(np.uint8)
        crop_rgba[:, :, 3] = a_plane

        # Blit cropped layer onto full (H, W) canvas cleanly (clipping out-of-bounds margins)
        full_rgba = np.zeros((H, W, 4), dtype=np.uint8)
        sy0 = max(0, -top)
        sx0 = max(0, -left)
        dy0 = max(0, top)
        dx0 = max(0, left)
        copy_h = min(bh - sy0, H - dy0)
        copy_w = min(bw - sx0, W - dx0)
        if copy_h > 0 and copy_w > 0:
            full_rgba[dy0:dy0 + copy_h, dx0:dx0 + copy_w] = crop_rgba[sy0:sy0 + copy_h, sx0:sx0 + copy_w]

        if int(full_rgba[:, :, 3].max()) < 6:
            continue

        out_layers.append({
            "name": rec["name"],
            "rgba": full_rgba,
            "visible": rec["visible"],
        })

    return W, H, out_layers


def _infer_layer_anim_mode(name: str, placement: str) -> tuple[str, float, float, float]:
    """
    Guess tasteful, subtle animation mode, amplitude, speed & followParent from French/English layer names.
    Uses strict word-boundary regex so 'wing' NEVER accidentally matches 'flowing'!
    Returns (mode, amplitude, speed, follow_parent).
    """
    low = re.sub(r"[_\-\.]+", " ", name.lower())
    def has_word(*words):
        return any(re.search(rf"\b{re.escape(w)}", low) for w in words)

    # Static / heavy resting props -> pure 3D parallax (amplitude 0.0, user can raise anytime!)
    if has_word("candelabra", "chandelier", "bougeoir", "candle", "sofa", "canape", "canapé", "chair", "table", "pillar", "statue", "rock", "rocher", "furniture", "frame"):
        return "float", 0.0, 0.65, 0.0
    if has_word("book", "livre", "crown", "couronne"):
        return "float", 0.06, 0.65, 0.55 if placement == "front" else 0.0
    if has_word("dragon", "serpent", "queue", "tail", "liane", "vine", "tentac"):
        return "serpent", 0.30, 0.68, 0.0 if placement == "bg_mid" else 0.45
    if has_word("machoire", "mâchoire", "jaw", "aile", "ailes", "wing", "wings"):
        return "breathe_part", 0.35, 0.72, 0.35
    if has_word("hair", "cheveu", "cheveux", "tresse", "braid", "meche", "mèche", "wisp", "frange", "bang"):
        # Subtle silky breeze, 100% locked to head!
        return "ribbon", 0.16, 0.68, 1.0
    if has_word("cape", "robe", "dress", "jupe", "skirt", "voile", "veil", "cloth", "fabric", "drap", "ruban", "ribbon", "manche", "sleeve"):
        # Gentle cloth breathe/sway — never violent!
        return "cape", 0.16, 0.62, 0.85 if placement != "bg_mid" else 0.0
    if has_word("boucle", "earring", "pendant", "chain", "chaine", "chaîne", "anklet", "bijou", "jewel"):
        return "swing", 0.22, 0.78, 0.92
    if has_word("bras", "arm", "main", "hand", "epee", "épée", "sword", "faux", "scythe", "arme", "weapon", "staff", "baton", "limb"):
        return "swing", 0.24, 0.75, 0.88
    if placement == "bg_mid":
        # Midground elements (draped cape/crown/prop behind char) -> super gentle or pure 3D parallax!
        return "cape", 0.08, 0.55, 0.0
    return "float", 0.10, 0.65, 0.75


def _split_disconnected_components(rgba: np.ndarray, base_name: str, min_area_frac: float = 0.0025) -> list[tuple[str, np.ndarray]]:
    """
    If a single PSD prop layer (e.g. '07_limbs_weapons_jewelry') packs multiple widely-separated
    objects across the canvas (like a heavy candelabra on the far left + an open book in the center
    + dangling anklet chains), automatically split them into independent layers so each gets its own
    exact pivot, bounding box, and depth instead of swinging everything around one wrong center!
    """
    import cv2

    H, W = rgba.shape[:2]
    a_bin = (rgba[:, :, 3] > 20).astype(np.uint8)
    total_px = float(H * W)
    # Only consider splitting if the layer's bounding box spans a huge region (>42% of width or height)
    ys, xs = np.where(a_bin > 0)
    if len(xs) < 20:
        return [(base_name, rgba)]
    bw = int(xs.max() - xs.min())
    bh = int(ys.max() - ys.min())
    if bw < W * 0.42 and bh < H * 0.48:
        return [(base_name, rgba)]

    # Dilate moderately (~2.2% of image size) so close parts of the SAME object stay merged (e.g. book pages, candelabra arms)
    k = max(15, int(round(min(W, H) * 0.024))) | 1
    merged = cv2.dilate(a_bin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n_cc, labels, stats, centroids = cv2.connectedComponentsWithStats(merged)

    valid = []
    for lbl in range(1, n_cc):
        # Count actual non-dilated alpha pixels in this component
        comp_mask = (labels == lbl) & (a_bin > 0)
        area = int(comp_mask.sum())
        if area / total_px >= min_area_frac:
            cx, cy = float(centroids[lbl][0]), float(centroids[lbl][1])
            valid.append((cx, cy, lbl, area))

    if len(valid) <= 1 or len(valid) > 6:
        return [(base_name, rgba)]

    # Sort left-to-right for predictable naming
    valid.sort(key=lambda item: item[0])
    parts = []
    for idx, (cx, cy, lbl, area) in enumerate(valid, start=1):
        # Soft mask strictly around this component
        comp_zone = cv2.dilate((labels == lbl).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        sub_rgba = rgba.copy()
        sub_rgba[comp_zone == 0] = 0
        # Give descriptive suffix so user can recognize each split piece immediately!
        pos_tag = "Gauche" if cx < W * 0.33 else ("Droite" if cx > W * 0.66 else "Centre")
        parts.append((f"{base_name} ({pos_tag} #{idx})", sub_rgba))
    return parts


def import_psd_into_project(project_dir: str, psd_bytes: bytes) -> dict:
    """
    Import a full multi-layer .PSD directly into Live 2D Wallpaper Studio!
    - Automatically maps Background, Main Character, and every Z-Mid / Back / Front layer in exact Z-order.
    - Auto-splits widely-separated props (e.g. candelabra + book + anklets) into independent layers!
    - Sets subtle, tasteful animation defaults, locks hair pivots to the scalp, clears stale pins/bones,
      and zeros hair_flow.png when dedicated hair layers exist so hair is NEVER double-deformed!
    """
    import io
    import cv2
    import layer_detach

    psd_w, psd_h, layers = read_multilayer_psd(psd_bytes)
    if not layers:
        raise ValueError("Aucun calque image non-vide trouvé dans ce fichier PSD.")

    # Pick background layer (named bg/decor or bottom-most >=80% opaque layer)
    bg_idx = None
    for i, lyr in enumerate(layers):
        low = lyr["name"].lower()
        cov = float((lyr["rgba"][:, :, 3] > 20).mean())
        if any(k in low for k in ("decor", "décor", "background", "arriere-plan", "arrière-plan", "fond", "ciel", "sky", "01_")) or (i == 0 and cov >= 0.80):
            bg_idx = i
            break

    # Pick main character layer (named perso/character/body or largest non-bg transparent layer)
    char_idx = None
    for i, lyr in enumerate(layers):
        if i == bg_idx:
            continue
        low = lyr["name"].lower()
        if any(k in low for k in ("perso", "character", "corps", "body")) and "hair" not in low:
            char_idx = i
            break
    if char_idx is None:
        best_cov = 0.0
        for i, lyr in enumerate(layers):
            if i == bg_idx:
                continue
            cov = float((lyr["rgba"][:, :, 3] > 20).mean())
            if cov > best_cov and cov >= 0.05:
                best_cov = cov
                char_idx = i

    def _to_png_bytes(rgba_arr: np.ndarray) -> bytes:
        buf = io.BytesIO()
        Image.fromarray(rgba_arr, "RGBA").save(buf, format="PNG")
        return buf.getvalue()

    # Clear previous extra layers & stale pins/bones/zones before assembling the new PSD stack
    rig = layer_detach._load_rig(project_dir)
    for old_lyr in (rig.get("extraLayers") or []):
        for k in ("file", "maskFile"):
            p = os.path.join(project_dir, old_lyr.get(k, ""))
            if os.path.isfile(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
    rig["extraLayers"] = []
    rig["pins"] = []
    rig["boneChains"] = []
    rig["customZones"] = []
    layer_detach._save_rig(project_dir, rig)

    summary = {
        "psdSize": [psd_w, psd_h],
        "totalLayers": len(layers),
        "backgroundReplaced": False,
        "characterReplaced": False,
        "layersAdded": [],
    }

    if bg_idx is not None:
        layer_detach.replace_core_layer(project_dir, "background", _to_png_bytes(layers[bg_idx]["rgba"]), chroma_hint="auto", auto_align=False)
        summary["backgroundReplaced"] = True

    if char_idx is not None:
        layer_detach.replace_core_layer(project_dir, "character", _to_png_bytes(layers[char_idx]["rgba"]), chroma_hint="auto", auto_align=False)
        summary["characterReplaced"] = True

    has_separate_hair = False
    for i, lyr in enumerate(layers):
        if i == bg_idx or i == char_idx:
            continue
        low = lyr["name"].lower()
        if any(k in low for k in ("hair", "cheveu", "wisp", "meche", "mèche", "tresse", "braid")):
            has_separate_hair = True
        if char_idx is not None and i < char_idx:
            if any(k in low for k in ("dragon", "liane", "arbre", "tree", "mid", "plan z", "bg_mid", "02_")):
                placement = "bg_mid"
            else:
                placement = "back"
        else:
            placement = "front"

        # Auto-split multi-prop layers (e.g. '07_limbs_weapons_jewelry' holding candelabra + book + chains)
        should_split = any(k in low for k in ("prop", "limb", "weapon", "jewel", "access", "07_", "02_mid"))
        sub_items = _split_disconnected_components(lyr["rgba"], lyr["name"]) if should_split else [(lyr["name"], lyr["rgba"])]

        for sub_name, sub_rgba in sub_items:
            mode, amp, spd, fp = _infer_layer_anim_mode(sub_name, placement)
            # Detect edge-anchored static foreground framing props (e.g. candelabra touching left/right border!)
            H_s, W_s = sub_rgba.shape[:2]
            ys_s, xs_s = np.where(sub_rgba[:, :, 3] > 20)
            is_edge_prop = False
            if len(xs_s) > 20 and should_split:
                touches_edge = (int(xs_s.min()) <= 8 or int(xs_s.max()) >= W_s - 9) and (int(ys_s.max()) - int(ys_s.min()) > H_s * 0.45)
                if touches_edge:
                    is_edge_prop = True
                    mode, amp, spd, fp = "float", 0.0, 0.60, 0.0

            entry, rig = layer_detach.import_png_layer(
                project_dir,
                _to_png_bytes(sub_rgba),
                name=sub_name,
                mode=mode,
                placement=placement,
                amplitude=amp,
                speed=spd,
                subtract_from_char=False,
                chroma_hint="auto",
                auto_align=False,
                follow_parent=fp,
                z_depth=0.14 if is_edge_prop else 0.0,
            )
            # Anchor hair layers cleanly at the TOP-CENTER of their bounding box (scalp root!)
            if any(k in low for k in ("hair", "cheveu", "wisp", "meche", "mèche", "tresse", "braid")):
                bb = entry.get("bbox") or [0, 0, W_s, H_s]
                entry["pivotX"] = round(float(bb[0] + bb[2] * 0.5), 1)
                entry["pivotY"] = round(float(bb[1] + bb[3] * 0.08), 1)
                entry["headLocked"] = True
                layer_detach._save_rig(project_dir, rig)
            if not lyr["visible"]:
                entry["visible"] = False
                layer_detach._save_rig(project_dir, rig)
            summary["layersAdded"].append(entry["name"])

    # When dedicated hair layers are imported from PSD, clear hair_flow.png on main character
    # so the underlying character scalp isn't double-warped underneath the hair layers!
    if has_separate_hair:
        src_path = os.path.join(project_dir, "source.jpg")
        if os.path.isfile(src_path):
            W0, H0 = Image.open(src_path).size
            empty_hf = np.zeros((H0, W0, 4), dtype=np.uint8)
            empty_hf[:, :, 0] = 128
            empty_hf[:, :, 1] = 128
            empty_hf[:, :, 2] = 128
            Image.fromarray(empty_hf, "RGBA").save(os.path.join(project_dir, "hair_flow.png"))

    # Regenerate fresh pixel-aligned Normal Maps for the new PSD layers
    try:
        import normal_audit
        normal_audit.generate_normal_maps(project_dir)
    except Exception as n_exc:
        print(f"[PSD Import] Normal map warning: {n_exc}", flush=True)

    summary["rig"] = layer_detach._load_rig(project_dir)
    return summary
