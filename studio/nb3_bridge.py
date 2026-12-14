"""
Nano Banana 3 Bridge for Live 2D Wallpaper Studio (nb3_bridge.py)
Provides:
  1. Calibrated, pixel-registered Nano Banana 3 prompts (ready to copy-paste into the Gemini app
     with zero API cost!).
  2. Optional direct Google Gemini Interactions API runner (using the user's own Google AI Studio
     API key, stored locally in .gemini_key.json) supporting gemini-nano-banana-3,
     gemini-nano-banana-2.1, and gemini-3-pro-image.
"""

import base64
import json
import os
import time
import urllib.error
import urllib.request
from PIL import Image

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = os.path.join(BASE_DIR, ".gemini_key.json")
NB3_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
NB3_API_REVISION = "2026-05-20"


def get_saved_api_key() -> str:
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    if os.path.isfile(KEY_FILE):
        try:
            with open(KEY_FILE, "r", encoding="utf-8") as f:
                return str(json.load(f).get("apiKey", "")).strip()
        except Exception:
            return ""
    return ""


def save_api_key(key: str):
    key = (key or "").strip()
    if not key:
        if os.path.isfile(KEY_FILE):
            os.remove(KEY_FILE)
        return
    with open(KEY_FILE, "w", encoding="utf-8") as f:
        json.dump({"apiKey": key}, f, indent=2)


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 10:
        return "***"
    return f"{key[:6]}...{key[-4:]}"


def build_nb3_prompt(
    task: str,
    custom_element: str = "",
    width: int = 1920,
    height: int = 1080,
    chroma: str = "green",
) -> str:
    """Return a battle-tested, structured KEEP/REMOVE/INPAINT Nano Banana 3 prompt for Gemini App & API."""
    elem = (custom_element or "la cape ou l'arme").strip()
    ar = _aspect_ratio_str(width, height)

    align_rule = (
        f"CRITICAL LIVE2D LAYER REGISTRATION RULES (DO NOT VIOLATE):\n"
        f"1. EXACT CANVAS LOCK: Preserve the exact {ar} aspect ratio ({width}x{height}), exact framing, exact zoom, and exact pixel coordinates of every kept pixel.\n"
        f"2. ZERO RESTYLE: Do NOT redraw, beautify, sharpen, shift, crop, zoom, re-light, or alter the face, colors, or painterly brushwork of the original illustration.\n"
        f"3. SINGLE FULL-CANVAS IMAGE: Output ONLY ONE single full-frame image (NO grid, NO collage, NO side-by-side, NO text, NO frame)."
    )

    if chroma == "magenta":
        key_name = "pure flat solid magenta (#FF00FF / RGB 255,0,255)"
        bg_rule = (
            "CHROMA KEY RULE: Replace EVERY removed pixel with 100% FLAT, UNLIT, SOLID pure magenta (#FF00FF / RGB 255,0,255). "
            "No cast shadow, no gradients, no glow spill, no vignette, no pattern — strictly uniform flat #FF00FF."
        )
    elif chroma == "transparent":
        key_name = "100% transparent alpha (RGBA PNG)"
        bg_rule = (
            "ALPHA TRANSPARENCY RULE: Isolated on a transparent background. No cast shadow. "
            "Output a genuine 4-channel RGBA PNG where EVERY removed pixel has alpha=0, preserving crisp anti-aliased hair strands with zero halo."
        )
    else:
        key_name = "pure flat solid neon green (#00FF00 / RGB 0,255,0)"
        bg_rule = (
            "CHROMA KEY RULE: Replace EVERY removed pixel with 100% FLAT, UNLIT, SOLID pure neon green (#00FF00 / RGB 0,255,0). "
            "No cast shadow, no gradients, no atmospheric mist on the green, no vignette, no pattern — strictly uniform flat #00FF00."
        )

    if task == "bg_clean":
        return (
            f"{align_rule}\n\n"
            "LAYER ROLE: LAYER 0 — CLEAN BACKGROUND ONLY (INPAINTED)\n"
            "- REMOVE COMPLETELY: The entire main character, including all flying hair strands, braids, clothing, jewelry, weapons, and cast shadows from the character.\n"
            "- KEEP 100% UNCHANGED: Every visible background detail (sky, clouds, water, architecture, trees, bokeh lights, particles) in its exact original pixel coordinates.\n"
            "- INPAINT BEHIND CHARACTER: Seamlessly reconstruct the hidden background behind the removed character using the exact same painterly texture, color gradient, blur/depth-of-field, and lighting direction — leaving ZERO ghost silhouette or dark smudge."
        )

    if task == "body_under":
        return (
            f"{align_rule}\n{bg_rule}\n\n"
            "LAYER ROLE: CLEAN UNDER-BODY LAYER (LIVE2D OCCLUSION FILL)\n"
            f"- KEEP 100% UNCHANGED: The main character (face, eyes, hair, torso, clothes) in exact pixel coordinates.\n"
            f"- REMOVE COMPLETELY: The entire background (replace with {key_name}) AND remove ONLY the overlapping foreground element « {elem} ».\n"
            f"- INPAINT UNDERNEATH: Seamlessly paint/reconstruct the hidden skin, neck, face, hair, or clothing that lies directly underneath « {elem} » in the exact original brushwork and lighting, so when « {elem} » animates on a separate layer on top, ZERO gap or ghost ever appears."
        )

    if task == "char_rgba":
        return (
            f"{align_rule}\n{bg_rule}\n\n"
            "LAYER ROLE: MAIN CHARACTER ISOLATED\n"
            "- KEEP 100% UNCHANGED: ONLY the main character, preserving every original painted detail, delicate flying hair tips, lace/cloth edges, earrings, and accessories in exact pixel coordinates.\n"
            f"- REMOVE COMPLETELY: The entire background environment, bokeh, sky, and scenery — replace cleanly with {key_name}."
        )

    if task == "back_hair":
        return (
            f"{align_rule}\n{bg_rule}\n\n"
            "LAYER ROLE: BACK HAIR LAYER (BEHIND NECK & SHOULDERS)\n"
            "- KEEP 100% UNCHANGED: ONLY the hair located BEHIND the head, neck, shoulders, and torso (including long braids, back curls, or hair tails) in exact pixel coordinates.\n"
            f"- REMOVE COMPLETELY: The background, face, eyes, ears, skin, neck, shoulders, clothes, front bangs, and foreground jewelry — replace with {key_name}.\n"
            "- CRITICAL LIVE2D INPAINT: Extend and seamlessly fill in the missing back-hair sheet slightly behind where the neck and shoulders covered it (matching exact hair color, flow, and shadow), so swaying the back hair never reveals an empty gap."
        )

    if task == "front_hair":
        return (
            f"{align_rule}\n{bg_rule}\n\n"
            "LAYER ROLE: FOREGROUND HAIR WISPS & BANGS ONLY\n"
            "- KEEP 100% UNCHANGED: ONLY the loose outer foreground hair strands, bangs, and side locks floating in front of the face, cheeks, shoulders, or wind-swept outer tips, in exact pixel coordinates.\n"
            f"- REMOVE COMPLETELY: The face, eyes, skin, lips, ears, clothing, back hair mass, and background — replace cleanly with {key_name}."
        )

    if task == "cloth_part":
        return (
            f"{align_rule}\n{bg_rule}\n\n"
            f"LAYER ROLE: ISOLATED FLOWING CLOTH / CAPE / DRESS PANEL\n"
            f"- KEEP 100% UNCHANGED: ONLY « {elem} » (the flowing cloth, skirt folds, cape, sleeve, or ribbon) with exact original brushwork, folds, and pixel coordinates.\n"
            f"- REMOVE COMPLETELY: Everything else (skin, hair, rest of body, and entire background) — replace cleanly with {key_name}."
        )

    if task == "limb_prop":
        return (
            f"{align_rule}\n{bg_rule}\n\n"
            f"LAYER ROLE: ISOLATED ARTICULATED LIMB / EARRING / WEAPON\n"
            f"- KEEP 100% UNCHANGED: ONLY « {elem} » (arm, hand, earring, sword, scythe, staff, or prop) with crisp clean edges in exact original pixel coordinates.\n"
            f"- REMOVE COMPLETELY: Everything else (rest of character and entire background) — replace cleanly with {key_name}."
        )

    if task == "mid_creature":
        return (
            f"{align_rule}\n{bg_rule}\n\n"
            f"LAYER ROLE: MID-GROUND Z-LAYER (CREATURE / DRAGON / HANGING VINE / PROP)\n"
            f"- KEEP 100% UNCHANGED: ONLY « {elem} » in its exact pixel coordinates and original painterly style.\n"
            f"- REMOVE COMPLETELY: The main character and the rest of the background — replace cleanly with {key_name}.\n"
            f"- INPAINT OCCLUDED AREA: Where the main character overlapped « {elem} », cleanly reconstruct the missing middle portion of « {elem} » so it can undulate freely behind the character with zero holes."
        )

    if task == "hair_layers":
        return (
            f"{align_rule}\n{bg_rule}\n\n"
            "LAYER ROLE: BACK HAIR LAYER (RUN FRONT HAIR IN A SECOND MESSAGE FOR MAXIMUM QUALITY)\n"
            "- KEEP 100% UNCHANGED: ONLY the hair hanging behind the head, neck, and shoulders in exact pixel coordinates, cleanly inpainting the hair sheet hidden behind the neck/shoulders.\n"
            f"- REMOVE COMPLETELY: Face, body, clothing, and background — replace cleanly with {key_name}."
        )

    if task == "custom_element":
        return (
            f"{align_rule}\n{bg_rule}\n\n"
            f"LAYER ROLE: CUSTOM ISOLATED ELEMENT\n"
            f"- KEEP 100% UNCHANGED: ONLY « {elem} » with exact original painted texture, delicate edges, and exact pixel coordinates.\n"
            f"- REMOVE COMPLETELY: Everything else in the image — replace cleanly with {key_name}."
        )

    # full_pack — DEFAULT MASTER PROMPT FOR MAXIMUM CLEAN LIVE2D / ZIPZI MULTI-LAYER DECOMPOSITION + PSD!
    return (
        f"{align_rule}\n"
        f"{bg_rule}\n\n"
        "MASTER TASK — FULL LIVE2D / WALLPAPER ENGINE MULTI-LAYER DECOMPOSITION (MAXIMUM CLEAN SEPARATION):\n"
        "Decompose this illustration into the MAXIMUM number of clean, pixel-registered, full-canvas animation layers, "
        "strictly ordered BACK-TO-FRONT so every single moving part can animate independently with ZERO stretching and ZERO holes:\n\n"
        "1. [01_background_clean] : Complete background environment ONLY (sky, clouds, water, scenery, bokeh) with the character, "
        "hair, clothes, and props 100% removed and cleanly inpainted in the exact same painterly texture & lighting.\n"
        "2. [02_midground_elements] (only if present in the image, e.g. dragon, hanging vine, tree branch, lantern, wings behind character) : "
        f"ONLY that mid-ground element isolated on {key_name}, with any area covered by the character cleanly inpainted.\n"
        "3. [03_back_hair] : ONLY all hair behind the head, neck, shoulders, and back (including long braids, back curls, hair tails) "
        f"on {key_name} — cleanly inpainting the hidden hair sheet behind the neck/shoulders so swaying never reveals gaps.\n"
        "4. [04_character_body_clean] : Main character core (head, face, eyes, neck, shoulders, torso, base outfit) on "
        f"{key_name}, with back hair, loose front wisps, dangling jewelry/weapons, and detached flowing cloth removed and cleanly inpainted underneath.\n"
        "5. [05_front_hair_wisps] : ONLY loose foreground hair strands, bangs, and wind-swept outer wisps in front of the face/cheeks/shoulders "
        f"on {key_name} (ZERO face, ZERO skin, ZERO eyes).\n"
        "6. [06_flowing_cloth_cape] (if present: cape, skirt folds, dress hem, ribbons, sleeves) : ONLY the flowing cloth pieces isolated on "
        f"{key_name}.\n"
        "7. [07_limbs_weapons_jewelry] (if present: articulated arm/hand, sword/scythe/staff, dangling earrings, floating accessories) : "
        f"ONLY those foreground articulated props/limbs isolated on {key_name}.\n\n"
        "OUTPUT FORMAT (CRITICAL):\n"
        "- Every layer MUST be its OWN separate full-canvas image at the EXACT same framing and aspect ratio (NEVER merge layers into a 2x2 grid or collage!).\n"
        "- If your environment supports exporting a real multi-layer .PSD file with these exact transparent RGBA layers named 01..07, generate and provide the downloadable .PSD directly; "
        "otherwise generate each full-canvas layer image cleanly one by one in order (01 → 07) so I can drop them straight into Live 2D Wallpaper Studio to auto-build the .PSD!"
    )


def _aspect_ratio_str(w: int, h: int) -> str:
    r = w / max(1.0, float(h))
    choices = [
        (16 / 9, "16:9"),
        (21 / 9, "21:9"),
        (4 / 3, "4:3"),
        (3 / 2, "3:2"),
        (1.0, "1:1"),
        (9 / 16, "9:16"),
        (3 / 4, "3:4"),
        (2 / 3, "2:3"),
    ]
    return min(choices, key=lambda item: abs(item[0] - r))[1]


def _extract_images_from_interaction(resp_json: dict) -> list[bytes]:
    """Extract all base64 PNG/JPEG image payloads from a Gemini Interactions API response."""
    raw_imgs: list[bytes] = []
    seen = set()

    def _collect_blocks(blocks):
        if not isinstance(blocks, list):
            return
        for blk in blocks:
            if not isinstance(blk, dict):
                continue
            btype = blk.get("type", "")
            data_b64 = blk.get("data")
            if btype == "image" and isinstance(data_b64, str) and len(data_b64) > 100:
                if data_b64 not in seen:
                    seen.add(data_b64)
                    raw_imgs.append(base64.b64decode(data_b64))

    _collect_blocks(resp_json.get("outputs"))
    for step in resp_json.get("steps") or []:
        if isinstance(step, dict) and step.get("type") in ("model_output", "output", ""):
            _collect_blocks(step.get("content"))
    # Fallback for classic generateContent-like structure if ever returned
    for cand in resp_json.get("candidates") or []:
        parts = ((cand or {}).get("content") or {}).get("parts") or []
        for p in parts:
            inline = (p or {}).get("inlineData") or (p or {}).get("inline_data")
            if isinstance(inline, dict) and isinstance(inline.get("data"), str):
                d = inline["data"]
                if d not in seen:
                    seen.add(d)
                    raw_imgs.append(base64.b64decode(d))
    return raw_imgs


def _call_nb3_single(
    api_key: str,
    model: str,
    src_b64: str,
    prompt: str,
    ar: str,
    image_size: str,
) -> list[bytes]:
    """Execute one Gemini Interactions API call and return all decoded image bytes."""
    payload = {
        "model": model or "gemini-nano-banana-3",
        "input": [
            {"type": "image", "mime_type": "image/jpeg", "data": src_b64},
            {"type": "text", "text": prompt},
        ],
        "response_modalities": ["IMAGE"],
        "generation_config": {
            "image_config": {
                "aspect_ratio": ar,
                "image_size": image_size if image_size in ("1K", "2K", "4K") else "2K",
            }
        },
    }

    req_headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    if "nano-banana-3" in (model or ""):
        req_headers["Api-Revision"] = NB3_API_REVISION

    req = urllib.request.Request(
        NB3_ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers=req_headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=150) as resp:
            resp_data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as he:
        err_body = he.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Erreur API Gemini ({he.code}) : {err_body}") from he
    except Exception as exc:
        raise RuntimeError(f"Échec connexion API Gemini : {exc}") from exc

    inter_id = resp_data.get("id")
    status = str(resp_data.get("status", "")).lower()
    t0 = time.time()
    while inter_id and status in ("in_progress", "pending", "queued") and (time.time() - t0) < 180:
        time.sleep(2.0)
        poll_req = urllib.request.Request(
            f"{NB3_ENDPOINT}/{inter_id}",
            headers={"x-goog-api-key": api_key, **({"Api-Revision": NB3_API_REVISION} if "nano-banana-3" in (model or "") else {})},
            method="GET",
        )
        with urllib.request.urlopen(poll_req, timeout=60) as presp:
            resp_data = json.loads(presp.read().decode("utf-8", errors="replace"))
            status = str(resp_data.get("status", "")).lower()

    imgs = _extract_images_from_interaction(resp_data)
    if not imgs:
        raise RuntimeError(f"Le modèle n'a renvoyé aucune image (status={status or 'unknown'}). Essaie gemini-nano-banana-2.1 si gemini-nano-banana-3 n'est pas encore activé sur ta clé API.")
    return imgs


def run_nb3_api(
    project_dir: str,
    api_key: str,
    model: str = "gemini-nano-banana-3",
    task: str = "full_pack",
    custom_element: str = "",
    image_size: str = "2K",
    custom_prompt: str = "",
    exports_dir: str | None = None,
) -> dict:
    """
    Call Google's official Gemini Interactions API with source.jpg + calibrated prompt.
    When task == 'full_pack', runs a complete multi-layer decomposition (Décor + Cheveux Arrière +
    Personnage + Mèches Avant + Vêtement/Props), auto-assembles all layers into projects/current/,
    AND automatically exports a ready-to-use multi-layer .PSD!
    """
    api_key = (api_key or get_saved_api_key()).strip()
    if not api_key:
        raise ValueError("Aucune clé API Gemini renseignée. Crée-en une sur aistudio.google.com/apikey ou utilise l'onglet App Gemini (gratuit).")

    src_path = os.path.join(project_dir, "source.jpg")
    if not os.path.isfile(src_path):
        raise FileNotFoundError("source.jpg introuvable dans le projet actif.")

    pil_src = Image.open(src_path).convert("RGB")
    W, H = pil_src.size
    with open(src_path, "rb") as f:
        src_b64 = base64.b64encode(f.read()).decode("ascii")

    ar = _aspect_ratio_str(W, H)
    out_dir = os.path.join(project_dir, "nb3_outputs")
    os.makedirs(out_dir, exist_ok=True)
    stamp = int(time.time())
    results = []
    pack_items: list[tuple[str, bytes]] = []

    if task == "full_pack":
        # Run 5 surgical pixel-registered calls for maximum clean multi-layer quality!
        stages = [
            ("01_background_clean", "bg_clean", "", "transparent"),
            ("02_back_hair", "back_hair", "", "green"),
            ("03_character_body", "char_rgba", "", "green"),
            ("04_front_hair", "front_hair", "", "green"),
            ("05_cloth_props", "cloth_part", custom_element or "les pans de robe, cape, rubans ou accessoires mobiles", "green"),
        ]
        for idx, (tag, st_task, st_elem, st_chroma) in enumerate(stages, start=1):
            st_prompt = build_nb3_prompt(st_task, st_elem, W, H, chroma=st_chroma)
            imgs = _call_nb3_single(api_key, model, src_b64, st_prompt, ar, image_size)
            raw_bytes = imgs[0]
            fname = f"nb3_{tag}_{stamp}.png"
            fpath = os.path.join(out_dir, fname)
            with open(fpath, "wb") as fh:
                fh.write(raw_bytes)
            pack_items.append((fname, raw_bytes))
            results.append({"filename": fname, "url": f"/nb3/{fname}", "index": idx, "label": tag})

        # Auto-assemble the full pack into projects/current/ AND build the multi-layer .PSD!
        import layer_detach
        pack_summary = layer_detach.import_nb3_pack(project_dir, pack_items, exports_dir=exports_dir)
        return {
            "model": model,
            "task": task,
            "count": len(results),
            "images": results,
            "packSummary": pack_summary,
            "psdPath": pack_summary.get("psdPath"),
            "psdFilename": pack_summary.get("psdFilename"),
        }

    prompt = (custom_prompt or "").strip() or build_nb3_prompt(task, custom_element, W, H, chroma="green")
    imgs = _call_nb3_single(api_key, model, src_b64, prompt, ar, image_size)
    for idx, raw_bytes in enumerate(imgs, start=1):
        fname = f"nb3_{task}_{stamp}_{idx}.png"
        fpath = os.path.join(out_dir, fname)
        with open(fpath, "wb") as fh:
            fh.write(raw_bytes)
        results.append({
            "filename": fname,
            "url": f"/nb3/{fname}",
            "index": idx,
        })

    return {
        "model": model,
        "task": task,
        "count": len(results),
        "images": results,
    }
