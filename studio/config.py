"""
KaneMotion — Configuration & Path Resolution (standalone mode).

Reads optional `<app_root>/config.json`:
  {
    "projects": "C:\\Users\\...\\Documents\\KaneMotion",
    "hf_home":  "C:\\Users\\...\\AppData\\Local\\Programs\\KaneMotion\\hf"
  }

When `config.json` is absent (e.g. git clone / dev mode), defaults to:
  - projects: `<app_root>/projects`
  - models:   `<app_root>/models`
  - externes: `<app_root>/externes`
  - HF_HOME:  user default Hugging Face cache (or `HF_HOME` env var)
"""

import json
import os

STUDIO_DIR = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.dirname(STUDIO_DIR)
CONFIG_FILE = os.path.join(APP_ROOT, "config.json")
VERSION_FILE = os.path.join(APP_ROOT, "VERSION")


def get_version() -> str:
    if os.path.isfile(VERSION_FILE):
        try:
            with open(VERSION_FILE, "r", encoding="utf-8") as f:
                return f.read().strip() or "1.0.0"
        except Exception:
            pass
    return "1.0.0"


def load_config() -> dict:
    if os.path.isfile(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def apply_environment() -> str:
    """Apply config.json to environment variables and return the resolved projects directory."""
    cfg = load_config()
    hf_home = cfg.get("hf_home") or ""
    if hf_home:
        os.environ.setdefault("HF_HOME", os.path.abspath(hf_home))

    projects_dir = (
        os.environ.get("KANEMOTION_PROJECTS", "").strip()
        or os.environ.get("WEA_PROJETS", "").strip()
        or cfg.get("projects", "").strip()
        or cfg.get("projets", "").strip()
        or os.path.join(APP_ROOT, "projects")
    )
    projects_dir = os.path.abspath(projects_dir)
    os.makedirs(projects_dir, exist_ok=True)
    os.environ["KANEMOTION_PROJECTS"] = projects_dir
    os.environ.setdefault("WEA_PROJETS", projects_dir)
    return projects_dir
