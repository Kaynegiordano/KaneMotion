"""
KaneMotion — Automatic AI Model Downloader

Downloads all open-source AI models required by KaneMotion locally (idempotent —
already-downloaded models are skipped automatically):
  1. Big-LaMa TorchScript (`models/big-lama.pt`, ~196 MB) — background reconstruction
  2. Hugging Face cache (`HF_HOME`):
     - IDEA-Research/grounding-dino-base (character/face/eye/hair detection)
     - facebook/sam2.1-hiera-large (precision segmentation)
     - hustvl/vitmatte-base-composition-1k (hair-strand alpha matting)
     - depth-anything/Depth-Anything-V2-Large-hf (3D depth & normal maps)
  3. LivePortrait weights (`models/liveportrait/`) & source (`externes/LivePortrait/`)
     - KwaiVGI/LivePortrait (4-stage neural eye blink & 3D head pose)

Usage:
  python download_models.py
"""

import hashlib
import io
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

APP_ROOT = os.path.dirname(os.path.abspath(__file__))
STUDIO_DIR = os.path.join(APP_ROOT, "studio")
if STUDIO_DIR not in sys.path:
    sys.path.insert(0, STUDIO_DIR)

import config as app_config

app_config.apply_environment()

MODELS_DIR = os.path.join(APP_ROOT, "models")
EXTERNES_DIR = os.path.join(APP_ROOT, "externes")
os.makedirs(MODELS_DIR, exist_ok=True)
os.makedirs(EXTERNES_DIR, exist_ok=True)

BIG_LAMA_URL = "https://github.com/Sanster/models/releases/download/add_big_lama/big-lama.pt"
BIG_LAMA_MD5 = "e3aa4aaa15225a33ec84f9f4bc47e500"

HF_REPOS = [
    ("Grounding-DINO (detection)", "IDEA-Research/grounding-dino-base"),
    ("SAM 2.1 Large (decoupe IA)", "facebook/sam2.1-hiera-large"),
    ("ViTMatte (cheveux fins)", "hustvl/vitmatte-base-composition-1k"),
    ("Depth-Anything-V2 Large (profondeur 3D)", "depth-anything/Depth-Anything-V2-Large-hf"),
]


def step(msg: str):
    print(f">> {msg}", flush=True)


def md5_file(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download_file(url: str, dest: str, expected_md5: str | None = None):
    if os.path.isfile(dest):
        if not expected_md5 or md5_file(dest) == expected_md5:
            print(f"[OK] {os.path.basename(dest)} deja present.", flush=True)
            return
        print(f"[WARN] Somme de controle invalide, re-telechargement de {os.path.basename(dest)}...", flush=True)
    step(f"Telechargement de {os.path.basename(dest)}...")
    tmp = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "KaneMotion-Setup"})
    with urllib.request.urlopen(req) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out, length=1 << 20)
    os.replace(tmp, dest)
    if expected_md5 and md5_file(dest) != expected_md5:
        print(f"[WARN] MD5 inattendu pour {dest}", flush=True)
    print(f"[OK] {os.path.basename(dest)}", flush=True)


def main():
    from huggingface_hub import snapshot_download

    # 1. Big-LaMa
    download_file(BIG_LAMA_URL, os.path.join(MODELS_DIR, "big-lama.pt"), BIG_LAMA_MD5)

    # 2. Hugging Face vision models
    for label, repo_id in HF_REPOS:
        step(f"Modele {label} ({repo_id})...")
        snapshot_download(repo_id)
        print(f"[OK] {repo_id}", flush=True)

    # 3. LivePortrait weights
    step("Modele LivePortrait (clignements & visage 3D)...")
    lp_weights = os.path.join(MODELS_DIR, "liveportrait")
    snapshot_download(
        "KwaiVGI/LivePortrait",
        local_dir=lp_weights,
        allow_patterns=["liveportrait/*", "insightface/*"],
    )
    print("[OK] LivePortrait (poids)", flush=True)

    # 4. LivePortrait source code
    lp_src = os.path.join(EXTERNES_DIR, "LivePortrait")
    if not os.path.isdir(os.path.join(lp_src, "src")):
        step("Telechargement du moteur LivePortrait (code source)...")
        if os.path.isdir(lp_src):
            shutil.rmtree(lp_src, ignore_errors=True)
        if shutil.which("git"):
            subprocess.run(
                ["git", "clone", "--depth", "1", "https://github.com/KwaiVGI/LivePortrait", lp_src],
                check=True,
            )
        else:
            req = urllib.request.Request(
                "https://codeload.github.com/KwaiVGI/LivePortrait/zip/refs/heads/main",
                headers={"User-Agent": "KaneMotion-Setup"},
            )
            data = urllib.request.urlopen(req).read()
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                zf.extractall(EXTERNES_DIR)
            extracted = os.path.join(EXTERNES_DIR, "LivePortrait-main")
            if os.path.isdir(extracted):
                os.replace(extracted, lp_src)
        print("[OK] LivePortrait (code)", flush=True)
    else:
        print("[OK] LivePortrait (code) deja present.", flush=True)

    step("Tous les modeles IA KaneMotion sont prets !")


if __name__ == "__main__":
    main()
