"""
Build `installer/dist/KaneMotion-Setup-<version>.exe` — a single standalone ~15-20 MB Windows installer.

Usage:
  python installer/build_setup.py
"""

import os
import shutil
import subprocess
import sys

INST_DIR = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.dirname(INST_DIR)
VERSION = open(os.path.join(APP_ROOT, "VERSION"), encoding="utf-8").read().strip()

try:
    import PyInstaller  # noqa: F401
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"], check=True)

payload = os.path.join(INST_DIR, "build", "app")
if os.path.exists(payload):
    shutil.rmtree(payload)

ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".gemini_key.json", "projects", "_*")
shutil.copytree(os.path.join(APP_ROOT, "studio"), os.path.join(payload, "studio"), ignore=ignore)

for fname in ("VERSION", "requirements.txt", "download_models.py", "launcher.pyw", "KaneMotion.bat", "README.md", "LICENSE", "CREDITS.md"):
    src = os.path.join(APP_ROOT, fname)
    if os.path.isfile(src):
        shutil.copy2(src, payload)

shutil.copy2(os.path.join(INST_DIR, "uninstall.pyw"), payload)
shutil.copy2(os.path.join(INST_DIR, "kanemotion.ico"), payload)

exe_name = f"KaneMotion-Setup-{VERSION}"
subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--name",
        exe_name,
        "--icon",
        os.path.join(INST_DIR, "kanemotion.ico"),
        "--add-data",
        f"{payload}{os.pathsep}app",
        "--distpath",
        os.path.join(INST_DIR, "dist"),
        "--workpath",
        os.path.join(INST_DIR, "build", "pyi"),
        "--specpath",
        os.path.join(INST_DIR, "build"),
        os.path.join(INST_DIR, "setup.py"),
    ],
    check=True,
)

out_exe = os.path.join(INST_DIR, "dist", exe_name + ".exe")
size_mb = os.path.getsize(out_exe) / (1024 * 1024)
print(f"OK: {out_exe} ({size_mb:.1f} MB)")
