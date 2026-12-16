"""
KaneMotion (Wallpaper Animation Studio) — Local Flask Server
Handles:
  - Serving the WebGL Studio & current project assets (no-cache)
  - Drag & Drop image upload -> Local GPU/CPU AI Pipeline (Grounding-DINO + SAM 2.1 + ViTMatte + Depth-Anything-V2 + LivePortrait)
  - Live progress polling (/api/status)
  - Saving calibrated eye rig & puppet pins (/api/rig)
  - Saving painted mask layers from the integrated Mask Brush (/api/mask/<layer>)
  - 1-Click Wallpaper Engine, Video & PSD Export
"""

import argparse
import base64
import io
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from flask import Flask, jsonify, request, send_from_directory
import numpy as np
from PIL import Image

mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.dirname(BASE_DIR)
OUTILS_DIR = APP_ROOT
ANIM_ROOT = APP_ROOT
for _p in (BASE_DIR, APP_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config as app_config


def _resolve_projects_root():
    return app_config.apply_environment()

PROJECTS_ROOT = _resolve_projects_root()
EXPORTS_DIR = os.path.join(PROJECTS_ROOT, "_exports")
os.makedirs(EXPORTS_DIR, exist_ok=True)

_STATE_LOCK = threading.RLock()
_ACTIVE_SLUG = None

def _safe_slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or "").strip()).strip("._-")
    return (s or "projet")[:72]

def _unique_slug(name: str) -> str:
    base = _safe_slug(name)
    cand = base
    i = 2
    while os.path.exists(os.path.join(PROJECTS_ROOT, cand)):
        cand = f"{base}_{i}"
        i += 1
    return cand

def _has_live2d_assets(d: str) -> bool:
    return (
        os.path.isfile(os.path.join(d, "character.png"))
        and os.path.isfile(os.path.join(d, "background.png"))
        and os.path.isfile(os.path.join(d, "rig.json"))
    )


def _is_valid_project_dir(d: str) -> bool:
    if not os.path.isdir(d):
        return False
    name = os.path.basename(d)
    if name.startswith(".") or name.startswith("_") or name.lower() in ("exports", "__pycache__"):
        return False
    if _has_live2d_assets(d):
        return True
    return any(
        os.path.isfile(os.path.join(d, f))
        for f in ("scene.png", "source.jpg")
    )

def list_projects():
    items = []
    try:
        entries = list(os.scandir(PROJECTS_ROOT))
    except OSError:
        entries = []
    for e in entries:
        if not e.is_dir() or not _is_valid_project_dir(e.path):
            continue
        p = e.path
        has_live2d = _has_live2d_assets(p)
        has_psd = os.path.isfile(os.path.join(p, "calques.psd"))
        w, h = 0, 0
        rig_p = os.path.join(p, "rig.json")
        if os.path.isfile(rig_p):
            try:
                with open(rig_p, "r", encoding="utf-8") as rf:
                    rj = json.load(rf)
                w, h = int(rj.get("width", 0)), int(rj.get("height", 0))
            except Exception:
                pass
        try:
            mtime = max(
                os.path.getmtime(os.path.join(p, f))
                for f in ("rig.json", "character.png", "scene.png", "source.jpg")
                if os.path.isfile(os.path.join(p, f))
            )
        except Exception:
            mtime = e.stat().st_mtime
        items.append({
            "dossier": e.name,
            "nom": e.name,
            "live2d": has_live2d,
            "psd": has_psd,
            "width": w,
            "height": h,
            "mtime": mtime,
        })
    items.sort(key=lambda x: -x["mtime"])
    return items

def _resolve_project_path(slug: str) -> str:
    if not slug or "/" in slug or "\\" in slug or slug in (".", ".."):
        raise ValueError("Nom de projet invalide")
    full = os.path.abspath(os.path.join(PROJECTS_ROOT, slug))
    if not full.startswith(os.path.abspath(PROJECTS_ROOT) + os.sep):
        raise ValueError("Chemin de projet invalide")
    return full

def active_slug() -> str:
    global _ACTIVE_SLUG
    with _STATE_LOCK:
        if _ACTIVE_SLUG:
            cur_dir = os.path.join(PROJECTS_ROOT, _ACTIVE_SLUG)
            if os.path.isdir(cur_dir) and (_is_valid_project_dir(cur_dir) or job_state.get("running")):
                return _ACTIVE_SLUG
        projs = list_projects()
        if projs:
            ready = [p for p in projs if p.get("live2d")]
            _ACTIVE_SLUG = (ready[0] if ready else projs[0])["dossier"]
            return _ACTIVE_SLUG
        default_dir = os.path.join(PROJECTS_ROOT, "current")
        os.makedirs(default_dir, exist_ok=True)
        _ACTIVE_SLUG = "current"
        return _ACTIVE_SLUG

def active_project_dir() -> str:
    d = os.path.join(PROJECTS_ROOT, active_slug())
    os.makedirs(d, exist_ok=True)
    return d

def set_active_slug(slug: str) -> str:
    global _ACTIVE_SLUG
    p = _resolve_project_path(slug)
    os.makedirs(p, exist_ok=True)
    with _STATE_LOCK:
        _ACTIVE_SLUG = os.path.basename(p)
        job_state["dossier"] = _ACTIVE_SLUG
        job_state["version"] = int(time.time() * 1000) % 2_000_000_000
    return p

def _find_ffmpeg() -> str:
    env_ff = os.environ.get("IMAGEIO_FFMPEG_EXE", "").strip()
    if env_ff and os.path.isfile(env_ff):
        return env_ff
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024  # 250 MB for 4K multi-layer PNG packs


@app.errorhandler(404)
@app.errorhandler(405)
@app.errorhandler(413)
@app.errorhandler(500)
def _json_api_errors(err):
    code = getattr(err, "code", 500) or 500
    if request.path.startswith("/api/"):
        msg = getattr(err, "description", str(err))
        if code == 413:
            msg = "Fichier trop volumineux (>250 Mo)."
        elif code == 404:
            msg = f"Route API introuvable ({request.path}). Redémarre KaneMotion si tu viens de mettre à jour."
        return _no_cache(jsonify({"error": msg})), code
    return str(err), code

video_jobs = {}

job_state = {
    "running": False,
    "step": "Prêt",
    "progress": 100,
    "error": None,
    "version": int(time.time()),
}


def _no_cache(resp):
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp


@app.route("/")
def serve_index():
    return _no_cache(send_from_directory(BASE_DIR, "index.html"))


@app.route("/projects/current/<path:filename>")
def serve_active_project_asset(filename):
    safe = os.path.normpath(filename)
    if safe.startswith("..") or os.path.isabs(safe):
        return "Forbidden", 403
    pdir = active_project_dir()
    full = os.path.join(pdir, safe)
    if not os.path.isfile(full):
        return "Not Found", 404
    return _no_cache(send_from_directory(pdir, filename))


@app.route("/exports/<path:filename>")
def serve_export_asset(filename):
    safe = os.path.normpath(filename)
    if safe.startswith("..") or os.path.isabs(safe):
        return "Forbidden", 403
    for base in (os.path.join(active_project_dir(), "a poster video"), EXPORTS_DIR):
        full = os.path.join(base, safe)
        if os.path.isfile(full):
            return _no_cache(send_from_directory(base, filename))
    return "Not Found", 404


@app.route("/<path:filename>")
def serve_static(filename):
    safe = os.path.normpath(filename)
    if safe.startswith("..") or os.path.isabs(safe):
        return "Forbidden", 403
    full = os.path.join(BASE_DIR, safe)
    if not os.path.isfile(full):
        return "Not Found", 404
    mime = None
    if filename.endswith(".mjs"):
        mime = "application/javascript"
    elif filename.endswith(".wasm"):
        mime = "application/wasm"
    return _no_cache(send_from_directory(BASE_DIR, filename, mimetype=mime))


@app.route("/api/project", methods=["GET"])
def api_get_project():
    pdir = active_project_dir()
    rig_path = os.path.join(pdir, "rig.json")
    rig = {}
    if os.path.isfile(rig_path):
        with open(rig_path, "r", encoding="utf-8") as f:
            rig = json.load(f)
    return _no_cache(jsonify({
        "appName": "KaneMotion",
        "appVersion": app_config.get_version(),
        "standalone": True,
        "dossier": active_slug(),
        "projects": list_projects(),
        "rig": rig,
        "version": job_state["version"],
        "hasProject": _has_live2d_assets(pdir),
        "hasScene": os.path.isfile(os.path.join(pdir, "scene.png")) or os.path.isfile(os.path.join(pdir, "source.jpg")),
        "hasPsd": os.path.isfile(os.path.join(pdir, "calques.psd")),
        "hasResetBackup": os.path.isdir(os.path.join(pdir, "_backup_before_reset")),
        "forgeConfigured": bool(os.environ.get("WEA_FORGE_URL")),
    }))


_BLANK_RESET_SETTINGS = {
    "charParallax": 0.0,
    "blinkL": 0.0,
    "blinkR": 0.0,
    "blinkSpeed": 1.0,
    "gazeX": 0.0,
    "gazeY": 0.0,
    "headYaw": 0.0,
    "headPitch": 0.0,
    "headTilt": 0.0,
    "smile": 0.0,
    "mouthOpen": 0.0,
    "eyebrow": 0.0,
    "blush": 0.0,
    "eyeGlow": 0.0,
    "breath": 0.0,
    "chestSwell": 0.0,
    "chestPhysics": 0.0,
    "breathSpeed": 0.85,
    "handGesture": 0.0,
    "bodySway": 0.0,
    "charHair": 0.0,
    "hairFlowAmp": 0.0,
    "hairFlowSpeed": 0.9,
    "hairTurbulence": 0.0,
    "hairSheen": 0.0,
    "capeWind": 0.0,
    "physics3": 0.0,
    "neckShadow": 0.0,
    "rimLight": 0.0,
    "emissive": 0.0,
    "gold": 0.0,
    "sparkle": 0.0,
    "lightPreset": "none",
    "relightAmp": 0.0,
    "specAmp": 0.0,
    "bgParallax": 0.0,
    "layerSep": 0.0,
    "contactShadow": 0.0,
    "edgeSoftness": 0.75,
    "bgWind": 0.0,
    "bgFlowAmp": 0.0,
    "bgFlowSpeed": 0.8,
    "bgFlowRipples": 0.0,
    "bgBlur": 0.0,
    "sunbeams": 0.0,
    "mist": 0.0,
    "dust": 0.0,
    "butterflies": 0.0,
    "embers": 0.0,
    "bubbles": 0.0,
    "bgExposure": 1.0,
    "autoBlink": False,
    "aliveGaze": False,
    "mouseTrack": False,
    "idleDrift": False,
    "audioDemo": False,
}


@app.route("/api/project/reset", methods=["POST"])
def api_reset_project():
    """
    Reset the active project so the user can animate everything from a 100% clean manual slate:
      - mode="blank": backs up current masks/rig/settings to _backup_before_reset/, wipes all
        char_masks, bg_masks, hair_flow, bg_flow, customZones, boneChains, pins, hands & detached
        extraLayers (preserving intact character.png, background.png, depth, normals & eye rig),
        and writes neutral zero-motion export_settings.json.
      - mode="restore": restores the snapshot saved in _backup_before_reset/.
    """
    if job_state["running"]:
        return jsonify({"error": "Attendez la fin du traitement IA en cours."}), 409

    payload = request.get_json(silent=True) or {}
    mode = str(payload.get("mode", "blank")).strip().lower()
    pdir = active_project_dir()
    backup_dir = os.path.join(pdir, "_backup_before_reset")
    backup_files = (
        "char_masks.png",
        "bg_masks.png",
        "hair_flow.png",
        "bg_flow.png",
        "rig.json",
        "export_settings.json",
        "character.png",
    )

    if mode == "restore":
        if not os.path.isdir(backup_dir):
            return jsonify({"error": "Aucune sauvegarde avant Reset disponible pour ce projet."}), 404
        for fn in backup_files:
            src_f = os.path.join(backup_dir, fn)
            dst_f = os.path.join(pdir, fn)
            if os.path.isfile(src_f):
                shutil.copy2(src_f, dst_f)
            elif fn == "export_settings.json" and os.path.isfile(dst_f):
                try:
                    os.remove(dst_f)
                except OSError:
                    pass
        job_state["version"] = int(time.time() * 1000) % 2_000_000_000
        return _no_cache(jsonify({
            "ok": True,
            "mode": "restore",
            "hasResetBackup": True,
            "version": job_state["version"],
        }))

    if not _has_live2d_assets(pdir):
        return jsonify({"error": "Aucun projet actif à réinitialiser."}), 400

    # 1. Save automatic 1-click undo snapshot before wiping
    os.makedirs(backup_dir, exist_ok=True)
    for fn in backup_files:
        src_f = os.path.join(pdir, fn)
        dst_f = os.path.join(backup_dir, fn)
        if os.path.isfile(src_f):
            shutil.copy2(src_f, dst_f)
        elif os.path.isfile(dst_f):
            try:
                os.remove(dst_f)
            except OSError:
                pass

    # 2. Restore intact character_orig.png if any extraLayers had subtracted chunks
    orig_char = os.path.join(pdir, "character_orig.png")
    char_png = os.path.join(pdir, "character.png")
    if os.path.isfile(orig_char):
        shutil.copy2(orig_char, char_png)

    with Image.open(char_png) as im:
        W, H = im.size

    # 3. Write clean blank unpremultiplied masks & neutral flow maps (0% automatic motion!)
    Image.fromarray(np.zeros((H, W, 4), dtype=np.uint8), "RGBA").save(os.path.join(pdir, "char_masks.png"))

    bg_m = np.zeros((H, W, 4), dtype=np.uint8)
    bg_m[:, :, 3] = 255
    Image.fromarray(bg_m, "RGBA").save(os.path.join(pdir, "bg_masks.png"))

    hf = np.zeros((H, W, 4), dtype=np.uint8)
    hf[:, :, 0] = 128
    hf[:, :, 1] = 255
    hf[:, :, 2] = 0
    hf[:, :, 3] = 255
    Image.fromarray(hf, "RGBA").save(os.path.join(pdir, "hair_flow.png"))

    bf = np.zeros((H, W, 4), dtype=np.uint8)
    bf[:, :, 0] = 128
    bf[:, :, 1] = 128
    bf[:, :, 2] = 0
    bf[:, :, 3] = 0
    Image.fromarray(bf, "RGBA").save(os.path.join(pdir, "bg_flow.png"))

    # 4. Clear zones, boneChains, pins, hands, and extraLayers in rig.json (preserve eye/face/depth calibration!)
    rig_path = os.path.join(pdir, "rig.json")
    rig = {}
    if os.path.isfile(rig_path):
        with open(rig_path, "r", encoding="utf-8") as f:
            rig = json.load(f)
    rig["customZones"] = []
    rig["boneChains"] = []
    rig["pins"] = []
    rig["hands"] = []
    rig["extraLayers"] = []
    with open(rig_path, "w", encoding="utf-8") as f:
        json.dump(rig, f, indent=2, ensure_ascii=False)

    # 5. Save neutral 0-motion export_settings.json so opening/reloading stays pure & untouched
    title = active_slug()
    exp_path = os.path.join(pdir, "export_settings.json")
    if os.path.isfile(exp_path):
        try:
            with open(exp_path, "r", encoding="utf-8") as f:
                old_exp = json.load(f)
            if old_exp.get("title"):
                title = old_exp["title"]
        except Exception:
            pass
    with open(exp_path, "w", encoding="utf-8") as f:
        json.dump({"title": title, "settings": dict(_BLANK_RESET_SETTINGS)}, f, indent=2, ensure_ascii=False)

    job_state["version"] = int(time.time() * 1000) % 2_000_000_000
    return _no_cache(jsonify({
        "ok": True,
        "mode": "blank",
        "hasResetBackup": True,
        "version": job_state["version"],
    }))


@app.route("/api/status", methods=["GET"])
def api_status():
    return _no_cache(jsonify(job_state))


@app.route("/api/upload", methods=["POST"])
def api_upload():
    if job_state["running"]:
        return jsonify({"error": "Un traitement IA est déjà en cours."}), 409

    if "file" not in request.files:
        return jsonify({"error": "Aucun fichier reçu."}), 400

    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Nom de fichier vide."}), 400

    ext = os.path.splitext(f.filename)[1].lower() or ".png"
    if ext not in [".png", ".jpg", ".jpeg", ".webp", ".bmp"]:
        return jsonify({"error": f"Format non supporté : {ext}"}), 400

    use_forge = str(request.form.get("forge", "")).lower() in ("1", "true", "yes")
    stem = os.path.splitext(os.path.basename(f.filename))[0]
    slug = _unique_slug(stem)
    target_dir = set_active_slug(slug)
    tmp_path = os.path.join(target_dir, f"_incoming{ext}")
    f.save(tmp_path)
    _start_pipeline_job(target_dir, tmp_path, use_forge_inpaint=use_forge)
    return jsonify({"started": True, "dossier": slug})


@app.route("/api/rig", methods=["POST"])
def api_save_rig():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "JSON invalide"}), 400
    skip_eyes = bool(data.pop("skipEyes", False))
    rig_path = os.path.join(active_project_dir(), "rig.json")
    with open(rig_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    # Regenerate neural LivePortrait blink atlas ONLY when eyes are calibrated (instant save for body zones!)
    regenerated_eyes = False
    char_path = os.path.join(active_project_dir(), "character.png")
    if (not skip_eyes) and data.get("eyes") and os.path.isfile(char_path):
        try:
            import numpy as np
            from PIL import Image
            char_rgb = np.array(Image.open(char_path).convert("RGB"))
            try:
                import liveportrait_engine
                closed_rgb, atlas_rgb, atlas_meta = liveportrait_engine.generate_liveportrait_blink_atlas(
                    char_rgb, data["eyes"], face_box=data.get("faceBox"), num_frames=4
                )
                Image.fromarray(atlas_rgb, "RGB").save(os.path.join(active_project_dir(), "eyes_blink_atlas.png"))
                Image.fromarray(closed_rgb, "RGB").save(os.path.join(active_project_dir(), "eyes_closed.png"))
                data["blinkAtlas"] = atlas_meta
                with open(rig_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
            except Exception:
                import pipeline
                closed_rgb = pipeline.generate_closed_eyes_texture(char_rgb, data["eyes"])
                Image.fromarray(closed_rgb, "RGB").save(os.path.join(active_project_dir(), "eyes_closed.png"))
            job_state["version"] = int(time.time())
            regenerated_eyes = True
        except Exception as exc:
            print(f"[Server] Eye regen warning: {exc}", flush=True)

    return jsonify({"ok": True, "regeneratedEyes": regenerated_eyes, "version": job_state["version"]})


@app.route("/api/mask/<layer>", methods=["POST"])
def api_save_mask(layer):
    allowed = {
        "bg_masks": "bg_masks.png",
        "char_masks": "char_masks.png",
        "hair_flow": "hair_flow.png",
        "bg_flow": "bg_flow.png",
    }
    if layer not in allowed:
        return jsonify({"error": "Calque inconnu"}), 400

    payload = request.get_json(silent=True) or {}
    target = os.path.join(active_project_dir(), allowed[layer])
    rgb_url = payload.get("rgbDataUrl", "")
    alp_url = payload.get("alphaDataUrl", "")
    if rgb_url.startswith("data:image/png;base64,") and alp_url.startswith("data:image/png;base64,"):
        from PIL import Image
        rgb_img = Image.open(io.BytesIO(base64.b64decode(rgb_url.split(",", 1)[1]))).convert("RGB")
        alp_img = Image.open(io.BytesIO(base64.b64decode(alp_url.split(",", 1)[1]))).convert("L")
        if alp_img.size != rgb_img.size:
            alp_img = alp_img.resize(rgb_img.size, Image.NEAREST)
        rgba = Image.merge("RGBA", (*rgb_img.split(), alp_img))
        rgba.save(target)
        job_state["version"] = int(time.time())
        return jsonify({"ok": True, "version": job_state["version"]})

    data_url = payload.get("dataUrl", "")
    if not data_url.startswith("data:image/png;base64,"):
        return jsonify({"error": "PNG base64 attendu"}), 400

    raw = base64.b64decode(data_url.split(",", 1)[1])
    with open(target, "wb") as f:
        f.write(raw)
    job_state["version"] = int(time.time())
    return jsonify({"ok": True, "version": job_state["version"]})


# =========================================================================
# 1-CLICK SURGICAL MULTI-LAYER DETACHMENT (SAM 2.1)
# =========================================================================
@app.route("/api/layers/preview", methods=["POST"])
def api_layers_preview():
    payload = request.get_json(silent=True) or {}
    pos_pts = payload.get("posPoints") or []
    neg_pts = payload.get("negPoints") or []
    gran = str(payload.get("granularity", "part"))
    if not pos_pts:
        return jsonify({"error": "Cliquez sur un élément pour le sélectionner."}), 400
    try:
        import layer_detach
        res = layer_detach.preview_detach(active_project_dir(), pos_pts, neg_pts, granularity=gran)
        return _no_cache(jsonify({"ok": True, **res}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/layers/detach", methods=["POST"])
def api_layers_detach():
    payload = request.get_json(silent=True) or {}
    pos_pts = payload.get("posPoints") or []
    neg_pts = payload.get("negPoints") or []
    if not pos_pts:
        return jsonify({"error": "Aucun point sélectionné."}), 400
    try:
        import layer_detach
        entry, rig = layer_detach.commit_detach_layer(
            active_project_dir(),
            name=str(payload.get("name", "")),
            pos_points=pos_pts,
            neg_points=neg_pts,
            granularity=str(payload.get("granularity", "part")),
            mode=str(payload.get("mode", "swing")),
            placement=str(payload.get("placement", "front")),
            amplitude=float(payload.get("amplitude", 1.0)),
            speed=float(payload.get("speed", 1.0)),
            follow_parent=float(payload["followParent"]) if "followParent" in payload and payload["followParent"] is not None else None,
            z_depth=float(payload.get("zDepth", 0.0)),
        )
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, "layer": entry, "rig": rig, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/layers/<layer_id>", methods=["PATCH", "DELETE"])
def api_layer_modify(layer_id):
    try:
        import layer_detach
        if request.method == "DELETE":
            rig = layer_detach.delete_detach_layer(active_project_dir(), layer_id)
            job_state["version"] = int(time.time())
            return _no_cache(jsonify({"ok": True, "rig": rig, "version": job_state["version"]}))
        patch = request.get_json(silent=True) or {}
        rig = layer_detach.update_detach_layer(active_project_dir(), layer_id, patch)
        if rig is None:
            return jsonify({"error": "Calque introuvable"}), 404
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, "rig": rig, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/layers/<layer_id>/mask", methods=["POST"])
def api_layer_refine_mask(layer_id):
    payload = request.get_json(silent=True) or {}
    data_url = str(payload.get("dataUrl", ""))
    if not data_url.startswith("data:image/png;base64,"):
        return jsonify({"error": "PNG base64 attendu"}), 400
    try:
        import layer_detach
        raw = base64.b64decode(data_url.split(",", 1)[1])
        entry, rig = layer_detach.refine_layer_mask(active_project_dir(), layer_id, raw)
        if entry is None:
            return jsonify({"error": "Calque introuvable"}), 404
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, "layer": entry, "rig": rig, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


# =========================================================================
# NANO BANANA 3 & EXTERNAL TRANSPARENT PNG LAYER IMPORT
# =========================================================================
def _read_uploaded_or_nb3_bytes():
    """Read PNG bytes from multipart 'file', JSON base64 'dataUrl', or already-saved 'nb3File'."""
    if "file" in request.files and request.files["file"].filename:
        return request.files["file"].read(), request.files["file"].filename
    payload = request.get_json(silent=True) or {}
    nb3_file = str(payload.get("nb3File", "")).strip()
    if nb3_file:
        safe = os.path.basename(nb3_file)
        fpath = os.path.join(active_project_dir(), "nb3_outputs", safe)
        if not os.path.isfile(fpath):
            raise FileNotFoundError("Fichier Nano Banana 3 introuvable")
        with open(fpath, "rb") as fh:
            return fh.read(), safe
    data_url = str(payload.get("dataUrl", ""))
    if "," in data_url and data_url.startswith("data:image/"):
        return base64.b64decode(data_url.split(",", 1)[1]), str(payload.get("filename", "layer.png"))
    raise ValueError("Aucun fichier image PNG fourni.")


@app.route("/api/layers/import-png", methods=["POST"])
def api_layers_import_png():
    try:
        import layer_detach
        raw, fname = _read_uploaded_or_nb3_bytes()
        src = request.form if request.files else (request.get_json(silent=True) or {})
        default_name = os.path.splitext(os.path.basename(fname))[0]
        name = str(src.get("name", "")).strip() or default_name or "Calque PNG"
        mode = str(src.get("mode", "swing"))
        placement = str(src.get("placement", "front"))
        amp = float(src.get("amplitude", 1.0))
        spd = float(src.get("speed", 1.0))
        sub_raw = src.get("subtractFromChar", False)
        subtract = str(sub_raw).lower() in ("1", "true", "yes", "on") if isinstance(sub_raw, str) else bool(sub_raw)
        align_raw = src.get("autoAlign", True)
        auto_align = str(align_raw).lower() not in ("0", "false", "no", "off") if isinstance(align_raw, str) else bool(align_raw)
        chroma_hint = str(src.get("chroma", "auto")).strip().lower() or "auto"
        fp_raw = src.get("followParent", None)
        follow_parent = float(fp_raw) if fp_raw not in (None, "") else None
        z_depth = float(src.get("zDepth", 0.0) or 0.0)

        entry, rig = layer_detach.import_png_layer(
            active_project_dir(), raw, name=name, mode=mode, placement=placement,
            amplitude=amp, speed=spd, subtract_from_char=subtract,
            chroma_hint=chroma_hint, auto_align=auto_align,
            follow_parent=follow_parent, z_depth=z_depth,
        )
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, "layer": entry, "rig": rig, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/layers/replace-core", methods=["POST"])
def api_layers_replace_core():
    try:
        import layer_detach
        raw, _ = _read_uploaded_or_nb3_bytes()
        src = request.form if request.files else (request.get_json(silent=True) or {})
        target = str(src.get("target", "background")).strip().lower()
        chroma_hint = str(src.get("chroma", "auto")).strip().lower() or "auto"
        align_raw = src.get("autoAlign", True)
        auto_align = str(align_raw).lower() not in ("0", "false", "no", "off") if isinstance(align_raw, str) else bool(align_raw)
        res = layer_detach.replace_core_layer(active_project_dir(), target, raw, chroma_hint=chroma_hint, auto_align=auto_align)
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, **res, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/layers/import-psd", methods=["POST"])
def api_layers_import_psd():
    try:
        import psd_exporter
        if "file" not in request.files or not request.files["file"].filename:
            return jsonify({"error": "Aucun fichier .psd reçu."}), 400
        raw = request.files["file"].read()
        res = psd_exporter.import_psd_into_project(active_project_dir(), raw)
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, **res, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/layers/import-pack", methods=["POST"])
def api_layers_import_pack():
    try:
        import layer_detach
        files = request.files.getlist("files")
        items = [(f.filename or f"layer_{i}.png", f.read()) for i, f in enumerate(files, 1) if f and f.filename]
        if not items:
            return jsonify({"error": "Aucun fichier PNG reçu."}), 400
        res = layer_detach.import_nb3_pack(active_project_dir(), items, exports_dir=EXPORTS_DIR, auto_psd=True)
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, **res, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/nb3/config", methods=["GET"])
def api_nb3_config():
    import nb3_bridge
    key = nb3_bridge.get_saved_api_key()
    return _no_cache(jsonify({
        "hasKey": bool(key),
        "maskedKey": nb3_bridge.mask_key(key),
    }))


@app.route("/api/nb3/prompt", methods=["POST"])
def api_nb3_prompt():
    import nb3_bridge
    from PIL import Image
    payload = request.get_json(silent=True) or {}
    task = str(payload.get("task", "bg_clean"))
    custom_element = str(payload.get("customElement", ""))
    chroma = str(payload.get("chroma", "green")).strip().lower() or "green"
    src_path = os.path.join(active_project_dir(), "source.jpg")
    W, H = (1920, 1080)
    if os.path.isfile(src_path):
        W, H = Image.open(src_path).size
    return _no_cache(jsonify({
        "ok": True,
        "prompt": nb3_bridge.build_nb3_prompt(task, custom_element, W, H, chroma=chroma),
        "width": W,
        "height": H,
    }))


@app.route("/api/nb3/key", methods=["POST"])
def api_nb3_save_key():
    import nb3_bridge
    payload = request.get_json(silent=True) or {}
    key = str(payload.get("apiKey", "")).strip()
    nb3_bridge.save_api_key(key)
    saved = nb3_bridge.get_saved_api_key()
    return _no_cache(jsonify({"ok": True, "hasKey": bool(saved), "maskedKey": nb3_bridge.mask_key(saved)}))


@app.route("/api/nb3/generate", methods=["POST"])
def api_nb3_generate():
    payload = request.get_json(silent=True) or {}
    try:
        import nb3_bridge
        res = nb3_bridge.run_nb3_api(
            active_project_dir(),
            api_key=str(payload.get("apiKey", "")),
            model=str(payload.get("model", "gemini-nano-banana-3")),
            task=str(payload.get("task", "full_pack")),
            custom_element=str(payload.get("customElement", "")),
            image_size=str(payload.get("imageSize", "2K")),
            custom_prompt=str(payload.get("customPrompt", "")),
            exports_dir=EXPORTS_DIR,
        )
        if res.get("packSummary"):
            job_state["version"] = int(time.time())
            res["version"] = job_state["version"]
        return _no_cache(jsonify({"ok": True, **res}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/nb3/<path:filename>")
def serve_nb3_output(filename):
    out_dir = os.path.join(active_project_dir(), "nb3_outputs")
    resp = send_from_directory(out_dir, filename)
    return _no_cache(resp)


# =========================================================================
# AI HAIR FLOW & MULTI-STRAND PHYSICS ENGINE (SAM 2.1 + STRUCTURE TENSOR)
# =========================================================================
@app.route("/api/hair/auto", methods=["POST"])
def api_hair_auto():
    try:
        import hair_flow
        res = hair_flow.generate_hair_flow_map(active_project_dir())
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, **res, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/hair/reset", methods=["POST"])
def api_hair_reset():
    try:
        import hair_flow
        res = hair_flow.make_empty_hair_flow_map(active_project_dir())
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, **res, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


# =========================================================================
# CONTINUOUS DIRECTIONAL BG FLOW MAP & ARTICULATED BONE CHAINS
# =========================================================================
@app.route("/api/bg-flow/auto", methods=["POST"])
def api_bg_flow_auto():
    payload = request.get_json(silent=True) or {}
    mode = str(payload.get("mode", "auto"))
    try:
        import bg_flow
        res = bg_flow.generate_bg_flow_map(active_project_dir(), mode=mode)
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, **res, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/bg-flow/reset", methods=["POST"])
def api_bg_flow_reset():
    try:
        import bg_flow
        res = bg_flow.make_empty_bg_flow_map(active_project_dir())
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, **res, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/bones/auto", methods=["POST"])
def api_bones_auto():
    try:
        import bg_flow
        res = bg_flow.generate_auto_bone_chains(active_project_dir())
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, **res, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/export", methods=["POST"])
def api_export_wallpaper_engine():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", "KaneMotion Wallpaper")).strip() or "KaneMotion Wallpaper"
    settings = payload.get("settings", {})

    safe_name = re.sub(r"[^A-Za-z0-9_\-]+", "_", title).strip("_") or "Wallpaper_Export"
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest_dir = os.path.join(EXPORTS_DIR, f"{safe_name}_{stamp}")
    dest_proj = os.path.join(dest_dir, "projects", "current")
    os.makedirs(dest_proj, exist_ok=True)

    # Copy core runtime files
    for fname in ["index.html", "style.css", "physics_tracker.js", "app.js"]:
        shutil.copy2(os.path.join(BASE_DIR, fname), os.path.join(dest_dir, fname))

    # Copy active project textures & rig
    for fname in [
        "source.jpg", "background.png", "character.png", "eyes_closed.png",
        "eyes_blink_atlas.png", "face_expr_atlas.png", "face_pose_atlas.png",
        "depth_bg.png", "depth_char.png", "normal_char.png", "normal_bg.png", "bg_masks.png", "char_masks.png",
        "char_parts.png", "hair_flow.png", "bg_flow.png", "rig.json"
    ]:
        src = os.path.join(active_project_dir(), fname)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(dest_proj, fname))
    layers_src = os.path.join(active_project_dir(), "layers")
    if os.path.isdir(layers_src):
        shutil.copytree(layers_src, os.path.join(dest_proj, "layers"), dirs_exist_ok=True)

    # Write embedded standalone default config so Wallpaper Engine boots with user's exact settings & UI hidden!
    with open(os.path.join(dest_proj, "export_settings.json"), "w", encoding="utf-8") as f:
        json.dump({"standalone": True, "settings": settings}, f, indent=2)

    # Generate official Wallpaper Engine project.json
    we_manifest = {
        "contentrating": "Everyone",
        "description": f"{title} — Créé avec KaneMotion (Wallpaper Animation Studio : Séparation IA Perso/Décor + Visage Animé).",
        "file": "index.html",
        "general": {
            "properties": {
                "showstudioui": {"order": 100, "text": "Afficher l'interface Studio", "type": "bool", "value": False},
                "bgparallax": {"order": 101, "text": "Décor : Parallaxe 3D", "type": "slider", "min": 0, "max": 2, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("bgParallax", 1.0))},
                "bgwind": {"order": 102, "text": "Décor : Vent & Ondulation", "type": "slider", "min": 0, "max": 2.5, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("bgWind", 1.0))},
                "bgblur": {"order": 103, "text": "Décor : Profondeur de champ (Flou)", "type": "slider", "min": 0, "max": 2, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("bgBlur", 0.35))},
                "sunbeams": {"order": 104, "text": "Décor : Rayons lumineux", "type": "slider", "min": 0, "max": 2, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("sunbeams", 1.0))},
                "charparallax": {"order": 105, "text": "Perso : Parallaxe 3D", "type": "slider", "min": 0, "max": 2, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("charParallax", 1.15))},
                "breath": {"order": 106, "text": "Perso : Respiration", "type": "slider", "min": 0, "max": 2, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("breath", 1.0))},
                "chestswell": {"order": 107, "text": "Perso : Gonflement poitrine", "type": "slider", "min": 0, "max": 2.5, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("chestSwell", 1.15))},
                "gestures": {"order": 108, "text": "Perso : Légers gestes (main & corps)", "type": "slider", "min": 0, "max": 2.0, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("handGesture", 1.0))},
                "charhair": {"order": 109, "text": "Perso : Physique Cheveux & Pendules", "type": "slider", "min": 0, "max": 2.5, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("charHair", 1.0))},
                "autoblink": {"order": 110, "text": "Perso : Clignement naturel", "type": "bool", "value": bool(settings.get("autoBlink", True))},
                "mousetrack": {"order": 111, "text": "Suivi de la souris", "type": "bool", "value": bool(settings.get("mouseTrack", True))},
                "emissive": {"order": 112, "text": "Lueur Émeraude / Magie", "type": "slider", "min": 0, "max": 2.5, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("emissive", 1.25))},
                "gold": {"order": 113, "text": "Scintillement Métal & Or", "type": "slider", "min": 0, "max": 2, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("gold", 1.0))},
                "dust": {"order": 114, "text": "Particules d'ambiance", "type": "slider", "min": 0, "max": 2, "step": 0.05, "fraction": True, "precision": 2, "value": float(settings.get("dust", 1.0))},
                "audioreactive": {"order": 115, "text": "Réactivité Audio", "type": "bool", "value": True},
            },
            "supportsaudioprocessing": True,
        },
        "preview": "projects/current/source.jpg",
        "tags": ["Anime", "Fantasy", "Relaxing", "Interactive"],
        "title": title,
        "type": "web",
        "visibility": "public",
    }
    with open(os.path.join(dest_dir, "project.json"), "w", encoding="utf-8") as f:
        json.dump(we_manifest, f, indent=2, ensure_ascii=False)

    return jsonify({"ok": True, "exportDir": dest_dir, "indexPath": os.path.join(dest_dir, "index.html")})


@app.route("/api/audit", methods=["GET"])
def api_audit():
    try:
        import normal_audit
        if not os.path.isfile(os.path.join(active_project_dir(), "normal_char.png")):
            try:
                normal_audit.generate_normal_maps(active_project_dir())
            except Exception:
                pass
        res = normal_audit.audit_project_layers(active_project_dir())
        return _no_cache(jsonify({"ok": True, **res}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/normals/rebuild", methods=["POST"])
def api_rebuild_normals():
    try:
        import normal_audit
        res = normal_audit.generate_normal_maps(active_project_dir())
        job_state["version"] = int(time.time())
        return _no_cache(jsonify({"ok": True, **res, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/export-psd", methods=["POST"])
def api_export_psd():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", "KaneMotion_Layers")).strip() or "KaneMotion_Layers"
    try:
        import psd_exporter
        res = psd_exporter.export_project_psd(active_project_dir(), EXPORTS_DIR, title=title)
        return _no_cache(jsonify({"ok": True, **res}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/export-scene", methods=["POST"])
def api_export_we_scene():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", "KaneMotion Scene")).strip() or "KaneMotion Scene"
    settings = payload.get("settings", {})
    install_to_we = bool(payload.get("installToWe", True))
    target_res = str(payload.get("targetRes", "auto")).strip() or "auto"
    tex_quality = str(payload.get("texQuality", "optimized")).strip().lower() or "optimized"
    if tex_quality not in ("optimized", "lossless"):
        tex_quality = "optimized"

    safe_name = re.sub(r"[^A-Za-z0-9_\-]+", "_", title).strip("_") or "WE_Scene"
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest_dir = os.path.join(EXPORTS_DIR, f"{safe_name}_Scene_{stamp}")
    try:
        import we_scene_exporter
        res = we_scene_exporter.export_we_scene(
            active_project_dir(),
            dest_dir,
            title,
            settings,
            install_to_we=install_to_we,
            target_res=target_res,
            tex_quality=tex_quality,
        )
        return jsonify({"ok": True, **res})
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


# =========================================================================
# PERFECT-LOOP VIDEO EXPORT (FFMPEG RAW RGBA PIPE)
# =========================================================================
CODEC_SPECS = {
    "mp4_h264": {
        "ext": ".mp4",
        "args": {
            "high": ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            "ultra": ["-c:v", "libx264", "-preset", "slow", "-crf", "13", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            "compact": ["-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
        },
    },
    "mp4_h264_nvenc": {
        "ext": ".mp4",
        "args": {
            "high": ["-c:v", "h264_nvenc", "-preset", "p6", "-cq", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            "ultra": ["-c:v", "h264_nvenc", "-preset", "p7", "-cq", "14", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            "compact": ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
        },
    },
    "mp4_hevc": {
        "ext": ".mp4",
        "args": {
            "high": ["-c:v", "hevc_nvenc", "-preset", "p6", "-cq", "20", "-tag:v", "hvc1", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            "ultra": ["-c:v", "hevc_nvenc", "-preset", "p7", "-cq", "15", "-tag:v", "hvc1", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            "compact": ["-c:v", "hevc_nvenc", "-preset", "p5", "-cq", "25", "-tag:v", "hvc1", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
        },
    },
    "mp4_av1_nvenc": {
        "ext": ".mp4",
        "args": {
            "high": ["-c:v", "av1_nvenc", "-preset", "p6", "-cq", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            "ultra": ["-c:v", "av1_nvenc", "-preset", "p7", "-cq", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            "compact": ["-c:v", "av1_nvenc", "-preset", "p5", "-cq", "28", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
        },
    },
    "webm_vp9": {
        "ext": ".webm",
        "args": {
            "high": ["-c:v", "libvpx-vp9", "-crf", "20", "-b:v", "0", "-row-mt", "1", "-deadline", "good", "-cpu-used", "2", "-pix_fmt", "yuv420p"],
            "ultra": ["-c:v", "libvpx-vp9", "-crf", "14", "-b:v", "0", "-row-mt", "1", "-deadline", "good", "-cpu-used", "1", "-pix_fmt", "yuv420p"],
            "compact": ["-c:v", "libvpx-vp9", "-crf", "28", "-b:v", "0", "-row-mt", "1", "-deadline", "good", "-cpu-used", "3", "-pix_fmt", "yuv420p"],
        },
    },
    "mov_prores": {
        "ext": ".mov",
        "args": {
            "high": ["-c:v", "prores_ks", "-profile:v", "3", "-vendor", "apl0", "-pix_fmt", "yuv422p10le"],
            "ultra": ["-c:v", "prores_ks", "-profile:v", "4", "-vendor", "apl0", "-pix_fmt", "yuva444p10le"],
            "compact": ["-c:v", "prores_ks", "-profile:v", "2", "-vendor", "apl0", "-pix_fmt", "yuv422p10le"],
        },
    },
    "gif_loop": {
        "ext": ".gif",
        "args": {
            "high": ["-vf", "split[s0][s1];[s0]palettegen=max_colors=256:stats_mode=diff[p];[s1][p]paletteuse=dither=sierra2_4a", "-loop", "0"],
            "ultra": ["-vf", "split[s0][s1];[s0]palettegen=max_colors=256:stats_mode=full[p];[s1][p]paletteuse=dither=floyd_steinberg", "-loop", "0"],
            "compact": ["-vf", "split[s0][s1];[s0]palettegen=max_colors=128:stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=3", "-loop", "0"],
        },
    },
}


@app.route("/api/video/start", methods=["POST"])
def api_video_start():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", "KaneMotion_Loop")).strip() or "KaneMotion_Loop"
    width = int(payload.get("width", 1920)) & ~1
    height = int(payload.get("height", 1080)) & ~1
    fps = int(payload.get("fps", 60))
    codec = str(payload.get("codec", "mp4_h264"))
    quality = str(payload.get("quality", "high"))

    spec = CODEC_SPECS.get(codec, CODEC_SPECS["mp4_h264"])
    codec_args = spec["args"].get(quality, spec["args"]["high"])

    safe_name = re.sub(r"[^A-Za-z0-9_\-]+", "_", title).strip("_") or "KaneMotion_Loop"
    stamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_name}_{width}x{height}_{fps}fps_{stamp}{spec['ext']}"
    vid_dir = os.path.join(active_project_dir(), "a poster video")
    os.makedirs(vid_dir, exist_ok=True)
    out_path = os.path.join(vid_dir, filename)

    cmd = [
        _find_ffmpeg(), "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgba",
        "-s", f"{width}x{height}",
        "-r", str(fps),
        "-i", "-",
        *codec_args,
        out_path,
    ]

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            bufsize=width * height * 4 * 2,
        )
    except FileNotFoundError:
        return jsonify({"error": "FFmpeg est introuvable dans le PATH."}), 500
    except Exception as exc:
        return jsonify({"error": f"Impossible de lancer FFmpeg : {exc}"}), 500

    job_id = uuid.uuid4().hex[:12]
    video_jobs[job_id] = {
        "proc": proc,
        "out_path": out_path,
        "filename": filename,
        "width": width,
        "height": height,
        "expected_bytes": width * height * 4,
        "frames": 0,
    }
    return jsonify({"jobId": job_id, "width": width, "height": height, "filename": filename})


@app.route("/api/video/frame/<job_id>", methods=["POST"])
def api_video_frame(job_id):
    job = video_jobs.get(job_id)
    if not job:
        return jsonify({"error": "Session vidéo introuvable"}), 404
    raw = request.get_data()
    if len(raw) != job["expected_bytes"]:
        return jsonify({"error": f"Taille de frame invalide ({len(raw)} vs {job['expected_bytes']})"}), 400
    try:
        job["proc"].stdin.write(raw)
        job["frames"] += 1
    except Exception as exc:
        return jsonify({"error": f"Erreur d'écriture FFmpeg : {exc}"}), 500
    return jsonify({"ok": True, "frames": job["frames"]})


@app.route("/api/video/finish/<job_id>", methods=["POST"])
def api_video_finish(job_id):
    job = video_jobs.pop(job_id, None)
    if not job:
        return jsonify({"error": "Session vidéo introuvable"}), 404
    proc = job["proc"]
    try:
        if proc.stdin:
            proc.stdin.flush()
            proc.stdin.close()
        _, stderr = proc.communicate(timeout=180)
        if proc.returncode != 0:
            err_txt = (stderr or b"").decode("utf-8", errors="replace")[-600:]
            return jsonify({"error": f"FFmpeg a échoué (code {proc.returncode}) : {err_txt}"}), 500
    except Exception as exc:
        proc.kill()
        return jsonify({"error": f"Erreur finalisation FFmpeg : {exc}"}), 500

    size_mb = round(os.path.getsize(job["out_path"]) / (1024 * 1024), 2) if os.path.isfile(job["out_path"]) else 0
    return jsonify({
        "ok": True,
        "outPath": job["out_path"],
        "filename": job["filename"],
        "downloadUrl": f"/exports/{job['filename']}",
        "frames": job["frames"],
        "sizeMB": size_mb,
    })


@app.route("/api/video/cancel/<job_id>", methods=["POST"])
def api_video_cancel(job_id):
    job = video_jobs.pop(job_id, None)
    if job:
        try:
            job["proc"].kill()
            if os.path.isfile(job["out_path"]):
                os.remove(job["out_path"])
        except Exception:
            pass
    return jsonify({"ok": True})


def _start_pipeline_job(target_dir: str, src_path: str, use_forge_inpaint: bool = False, cleanup_src: bool = True):
    """Lance le pipeline IA KaneMotion (Grounding-DINO + SAM 2.1 + ViTMatte + Big-LaMa + Depth + LivePortrait) en arrière-plan."""
    def run_job():
        job_state["running"] = True
        job_state["error"] = None
        job_state["dossier"] = os.path.basename(target_dir)
        job_state["step"] = "Initialisation des modèles IA sur GPU..."
        job_state["progress"] = 2
        try:
            import pipeline
            def on_prog(step, pct):
                job_state["step"] = step
                job_state["progress"] = pct

            for stale_name in ("character_orig.png", "background_orig.png", "hair_flow.png", "bg_flow.png", "export_settings.json"):
                stale_p = os.path.join(target_dir, stale_name)
                if os.path.isfile(stale_p):
                    os.remove(stale_p)
            layers_dir = os.path.join(target_dir, "layers")
            if os.path.isdir(layers_dir):
                shutil.rmtree(layers_dir)
            pipeline.process_image(target_dir_src := src_path, target_dir, progress_cb=on_prog, use_forge_inpaint=use_forge_inpaint)
            try:
                on_prog("Analyse IA des mèches & cartes de normales 3D...", 96)
                import hair_flow, normal_audit
                hair_flow.generate_hair_flow_map(target_dir)
                normal_audit.generate_normal_maps(target_dir)
            except Exception as hf_exc:
                print(f"[Server] HairFlow/Normals auto-gen warning: {hf_exc}", flush=True)
            if cleanup_src and os.path.exists(target_dir_src) and os.path.basename(target_dir_src).startswith("_incoming"):
                os.remove(target_dir_src)
            job_state["version"] = int(time.time() * 1000) % 2_000_000_000
            job_state["step"] = "Prêt"
            job_state["progress"] = 100
        except Exception as exc:
            import traceback
            traceback.print_exc()
            job_state["error"] = str(exc)
            job_state["step"] = f"Erreur : {exc}"
        finally:
            try:
                import pipeline
                pipeline.release_all_models()
            except Exception:
                pass
            job_state["running"] = False

    threading.Thread(target=run_job, daemon=True).start()


# =========================================================================
# MULTI-PROJETS & ROUTES ÉDITEUR EXTERNE OPTIONNEL
# =========================================================================
@app.route("/api/projets", methods=["GET"])
def api_list_projets():
    return _no_cache(jsonify(list_projects()))


@app.route("/api/projets/select", methods=["POST"])
def api_select_projet():
    if job_state["running"]:
        return jsonify({"error": "Attendez la fin du traitement IA en cours."}), 409
    payload = request.get_json(silent=True) or {}
    slug = str(payload.get("dossier", "")).strip()
    try:
        pdir = set_active_slug(slug)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    auto_extract = bool(payload.get("autoExtract", True))
    has_live2d = os.path.isfile(os.path.join(pdir, "character.png")) and os.path.isfile(os.path.join(pdir, "rig.json"))
    src_scene = os.path.join(pdir, "scene.png")
    if not has_live2d and auto_extract and os.path.isfile(src_scene):
        _start_pipeline_job(pdir, src_scene, use_forge_inpaint=False, cleanup_src=False)
        return _no_cache(jsonify({"ok": True, "dossier": active_slug(), "extracting": True, "version": job_state["version"]}))
    return _no_cache(jsonify({"ok": True, "dossier": active_slug(), "extracting": False, "version": job_state["version"]}))


@app.route("/api/projets/delete", methods=["POST"])
def api_delete_projet():
    if job_state["running"]:
        return jsonify({"error": "Impossible de supprimer pendant un traitement IA."}), 409
    payload = request.get_json(silent=True) or {}
    slug = str(payload.get("dossier", "")).strip()
    try:
        pdir = _resolve_project_path(slug)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if os.path.isdir(pdir):
        shutil.rmtree(pdir)
    global _ACTIVE_SLUG
    with _STATE_LOCK:
        if _ACTIVE_SLUG == slug:
            _ACTIVE_SLUG = None
    return _no_cache(jsonify({"ok": True, "actif": active_slug(), "projects": list_projects()}))


@app.route("/api/nouveau", methods=["POST"])
def api_kaneapp_nouveau():
    """Point d'entrée KaneApp (wea-new) : crée un projet depuis une image PNG/JPG ou un PSD Retouche (8BPS)."""
    if job_state["running"]:
        return jsonify({"error": "Un traitement IA est déjà en cours."}), 409
    payload = request.get_json(silent=True) or {}
    nom = str(payload.get("nom", "Illustration")).strip() or "Illustration"
    img_b64 = str(payload.get("image", ""))
    if "," in img_b64:
        img_b64 = img_b64.split(",", 1)[1]
    if not img_b64:
        return jsonify({"error": "Aucune image reçue."}), 400
    try:
        raw = base64.b64decode(img_b64)
    except Exception as exc:
        return jsonify({"error": f"Image base64 invalide : {exc}"}), 400

    slug = _unique_slug(nom)
    pdir = set_active_slug(slug)

    if raw[:4] == b"8BPS":
        # Document PSD envoyé depuis KaneApp Retouche : conserve les calques & masques directement !
        psd_path = os.path.join(pdir, "calques.psd")
        with open(psd_path, "wb") as f:
            f.write(raw)
        try:
            import psd_exporter, normal_audit, hair_flow
            # Si le projet est neuf (pas encore de source.jpg), composer un aperçu source.jpg + scene.png depuis le PSD
            src_jpg = os.path.join(pdir, "source.jpg")
            if not os.path.isfile(src_jpg):
                pw, ph, psd_layers = psd_exporter.read_multilayer_psd(raw)
                comp = Image.new("RGBA", (pw, ph), (0, 0, 0, 255))
                for lyr in psd_layers:
                    if not lyr.get("visible", True):
                        continue
                    comp = Image.alpha_composite(comp, Image.fromarray(lyr["rgba"], "RGBA"))
                comp_rgb = comp.convert("RGB")
                comp_rgb.save(src_jpg, quality=96)
                comp_rgb.save(os.path.join(pdir, "scene.png"))
                rig_p = os.path.join(pdir, "rig.json")
                if not os.path.isfile(rig_p):
                    with open(rig_p, "w", encoding="utf-8") as rf:
                        json.dump({"version": 5, "width": pw, "height": ph, "eyes": [], "extraLayers": []}, rf, indent=2)
            res = psd_exporter.import_psd_into_project(pdir, raw)
            if os.path.isfile(src_jpg) and not os.path.isfile(os.path.join(pdir, "scene.png")):
                Image.open(src_jpg).convert("RGB").save(os.path.join(pdir, "scene.png"))
            try:
                hair_flow.generate_hair_flow_map(pdir)
                normal_audit.generate_normal_maps(pdir)
            except Exception:
                pass
            job_state["version"] = int(time.time() * 1000) % 2_000_000_000
            return _no_cache(jsonify({"ok": True, "dossier": slug, "psd": True, **res}))
        except Exception as exc:
            import traceback
            traceback.print_exc()
            return jsonify({"error": f"Import PSD impossible : {exc}"}), 500

    # Image classique (PNG/JPG/WebP)
    scene_png = os.path.join(pdir, "scene.png")
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        if max(im.size) > 3840:
            ratio = 3840.0 / max(im.size)
            im = im.resize((int(round(im.width * ratio)), int(round(im.height * ratio))), Image.LANCZOS)
        im.save(scene_png)
        im.save(os.path.join(pdir, "source.jpg"), quality=96)
    except Exception as exc:
        return jsonify({"error": f"Image illisible : {exc}"}), 400

    _start_pipeline_job(pdir, scene_png, use_forge_inpaint=False, cleanup_src=False)
    return _no_cache(jsonify({"ok": True, "dossier": slug, "started": True}))


@app.route("/p/<dossier>/etat", methods=["GET"])
def api_kaneapp_etat(dossier):
    """Compatibilité animation-gpu.cjs : état d'exécution GPU du serveur."""
    etat = "en cours" if job_state["running"] else ("erreur" if job_state.get("error") else "pret")
    return _no_cache(jsonify({
        "etat": etat,
        "dossier": job_state.get("dossier") or dossier,
        "step": job_state.get("step", "Prêt"),
        "progress": job_state.get("progress", 100),
        "erreur": job_state.get("error"),
    }))


@app.route("/api/decoupe-calques", methods=["POST"])
def api_kaneapp_decoupe_calques():
    """Compatibilité Retouche KaneApp (animcut.js) : BiRefNet + DWPose + GrabCut + LaMa/Forge."""
    payload = request.get_json(silent=True) or {}
    img_b64 = str(payload.get("image", ""))
    alpha_b64 = str(payload.get("alpha", ""))
    if "," in img_b64:
        img_b64 = img_b64.split(",", 1)[1]
    if "," in alpha_b64:
        alpha_b64 = alpha_b64.split(",", 1)[1]
    if not img_b64 or not alpha_b64:
        return jsonify({"error": "Image et silhouette requises."}), 400
    try:
        import pipeline
        pipeline.release_all_models()
        import decoupe_membres
        img_rgb = np.array(Image.open(io.BytesIO(base64.b64decode(img_b64))).convert("RGB"))
        alpha_l = np.array(Image.open(io.BytesIO(base64.b64decode(alpha_b64))).convert("L"))
        journal = []
        res = decoupe_membres.decoupe(
            img_rgb,
            alpha_l,
            forge=bool(payload.get("forge", True)),
            journal=journal.append,
        )
        def _png_b64(arr, mode):
            buf = io.BytesIO()
            Image.fromarray(arr, mode).save(buf, format="PNG")
            return base64.b64encode(buf.getvalue()).decode("ascii")

        out_calques = []
        for c in res.get("calques", []):
            couleurs = c["couleurs"]
            masque = c.get("masque")
            out_calques.append({
                "nom": c["nom"],
                "role": c.get("role"),
                "groupe": c.get("groupe", "Personnage"),
                "famille": c.get("famille"),
                "x": int(c.get("x", 0)),
                "y": int(c.get("y", 0)),
                "couleurs": _png_b64(couleurs, "RGBA" if couleurs.ndim == 3 and couleurs.shape[2] == 4 else "RGB"),
                "masque": _png_b64(masque, "L") if masque is not None else None,
            })
        carte = res.get("carte")
        return _no_cache(jsonify({
            "ok": True,
            "taille": [int(img_rgb.shape[1]), int(img_rgb.shape[0])],
            "journal": journal,
            "carte": _png_b64(carte, "RGB") if carte is not None else None,
            "calques": out_calques,
        }))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/inpaint/forge", methods=["POST"])
def api_forge_inpaint_bg():
    """Affinage du décor reconstitué par diffusion locale Forge/Anima (ANIMATION_INPAINT)."""
    if job_state["running"]:
        return jsonify({"error": "Un traitement IA est déjà en cours."}), 409
    payload = request.get_json(silent=True) or {}
    force = max(0.10, min(0.60, float(payload.get("force", 0.30))))
    pdir = active_project_dir()
    char_p = os.path.join(pdir, "character.png")
    bg_p = os.path.join(pdir, "background.png")
    src_p = os.path.join(pdir, "source.jpg")
    if not (os.path.isfile(char_p) and os.path.isfile(bg_p) and os.path.isfile(src_p)):
        return jsonify({"error": "Projet incomplet : importez d'abord une illustration."}), 400
    try:
        import pipeline, normal_audit
        rgb = np.array(Image.open(src_p).convert("RGB"))
        bg_rgb = np.array(Image.open(bg_p).convert("RGB"))
        alpha = np.array(Image.open(char_p).convert("RGBA"))[:, :, 3].astype(np.float32) / 255.0
        if not os.path.isfile(os.path.join(pdir, "background_orig.png")):
            shutil.copy2(bg_p, os.path.join(pdir, "background_orig.png"))
        refined, ok = pipeline.refine_background_with_forge(rgb, bg_rgb, alpha, force=force)
        if not ok:
            return jsonify({"error": "Service de diffusion locale indisponible."}), 503
        Image.fromarray(refined, "RGB").save(bg_p)
        try:
            normal_audit.generate_normal_maps(pdir)
        except Exception:
            pass
        job_state["version"] = int(time.time() * 1000) % 2_000_000_000
        return _no_cache(jsonify({"ok": True, "version": job_state["version"]}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/export-puppet-scene", methods=["POST"])
def api_export_puppet_scene():
    """Export Scène Native Wallpaper Engine Puppet Warp (.mdl) via squelette DWPose & marionnettes d'Animation 4.3."""
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", active_slug() or "KaneMotion Scene")).strip() or "KaneMotion Scene"
    install_to_we = bool(payload.get("installToWe", True))
    try:
        import puppet_bridge
        res = puppet_bridge.export_puppet_scene(active_project_dir(), title, install_to_we=install_to_we)
        return _no_cache(jsonify(res))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/export-psd-kaneapp", methods=["POST"])
def api_export_psd_kaneapp():
    """Écrit calques.psd dans le projet actif pour l'ouvrir directement dans KaneApp Retouche."""
    pdir = active_project_dir()
    try:
        import psd_exporter
        res = psd_exporter.export_project_psd(pdir, pdir, title="calques")
        gen_psd = res.get("psdPath") or res.get("path")
        target = os.path.join(pdir, "calques.psd")
        if gen_psd and os.path.isfile(gen_psd) and os.path.abspath(gen_psd) != os.path.abspath(target):
            shutil.move(gen_psd, target)
        return _no_cache(jsonify({"ok": True, "dossier": active_slug(), "path": target}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/reload-psd-kaneapp", methods=["POST"])
def api_reload_psd_kaneapp():
    """Recharge calques.psd modifié depuis un éditeur externe vers le projet actif."""
    pdir = active_project_dir()
    psd_path = os.path.join(pdir, "calques.psd")
    if not os.path.isfile(psd_path):
        return jsonify({"error": "Aucun calques.psd dans ce projet."}), 404
    try:
        import psd_exporter, normal_audit
        with open(psd_path, "rb") as f:
            raw = f.read()
        res = psd_exporter.import_psd_into_project(pdir, raw)
        try:
            normal_audit.generate_normal_maps(pdir)
        except Exception:
            pass
        job_state["version"] = int(time.time() * 1000) % 2_000_000_000
        return _no_cache(jsonify({"ok": True, "version": job_state["version"], **res}))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/vram/free", methods=["POST"])
def api_vram_free():
    try:
        import pipeline
        pipeline.release_all_models()
    except Exception:
        pass
    return jsonify({"ok": True})


def lance(port: int = 8780, sans_navigateur: bool = False):
    ver = app_config.get_version()
    print(f"KaneMotion v{ver} (Wallpaper Animation Studio) running at http://127.0.0.1:{port} (projets: {PROJECTS_ROOT})", flush=True)
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="KaneMotion — Wallpaper Animation Studio")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8780")))
    parser.add_argument("--sans-navigateur", action="store_true")
    cli_args, _ = parser.parse_known_args()
    lance(port=cli_args.port, sans_navigateur=cli_args.sans_navigateur)
