"""
KaneMotion — Windows Uninstaller
Removes the application, embedded Python, downloaded AI models, shortcuts, and registry entry.
User projects are preserved untouched.
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox

APP_NAME = "KaneMotion"
APP_ROOT = os.path.dirname(os.path.abspath(__file__))
NO_CONSOLE = 0x08000000

cfg_path = os.path.join(APP_ROOT, "config.json")
cfg = json.load(open(cfg_path, encoding="utf-8")) if os.path.isfile(cfg_path) else {}

root = tk.Tk()
root.withdraw()

proj_dir = cfg.get("projects", "")
if not messagebox.askyesno(
    APP_NAME,
    f"Désinstaller {APP_NAME} ?\n\n"
    f"Le logiciel, Python portable et les modèles IA ({APP_ROOT}) seront supprimés.\n"
    f"Vos projets sont conservés dans :\n{proj_dir}",
):
    sys.exit(0)

with socket.socket() as s:
    s.settimeout(0.3)
    if s.connect_ex(("127.0.0.1", 8780)) == 0:
        messagebox.showwarning(APP_NAME, f"Fermez d'abord {APP_NAME} (bouton « Quitter ») avant de désinstaller.")
        sys.exit(0)

ps = (
    f"$m=Join-Path ([Environment]::GetFolderPath('Programs')) '{APP_NAME}'; "
    f"if (Test-Path $m) {{ Remove-Item -Recurse -Force $m }}; "
    f"$b=Join-Path ([Environment]::GetFolderPath('Desktop')) '{APP_NAME}.lnk'; "
    f"if (Test-Path $b) {{ Remove-Item -Force $b }}; "
    f"Remove-Item -Force -ErrorAction SilentlyContinue 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{APP_NAME}'"
)
subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=NO_CONSOLE)

bat = os.path.join(tempfile.gettempdir(), "uninstall_kanemotion.cmd")
with open(bat, "w", encoding="mbcs") as f:
    f.write(f'@echo off\r\ntimeout /t 3 /nobreak >nul\r\nrmdir /s /q "{APP_ROOT}"\r\ndel "%~f0"\r\n')
subprocess.Popen(["cmd", "/c", bat], creationflags=NO_CONSOLE | 0x00000008)

messagebox.showinfo(APP_NAME, f"{APP_NAME} a été désinstallé.\nVos projets restent disponibles dans :\n{proj_dir}")
