r"""
KaneMotion (Wallpaper Animation Studio) — 1-Click Standalone Windows Installer

Compiled into a single ~15-20 MB `KaneMotion-Setup-<version>.exe` by `installer/build_setup.py`.
Installs everything automatically with zero prerequisites:
  1. Studio files (bundled inside the exe)
  2. Portable Python 3.12 (`astral-sh/python-build-standalone`) inside `<app>\python`
  3. PyTorch (CUDA if an NVIDIA GPU is detected, otherwise CPU) & studio libraries
  4. Open-source AI models (`download_models.py`: Grounding-DINO, SAM 2.1, ViTMatte,
     Depth-Anything-V2, Big-LaMa, LivePortrait)
  5. `config.json`, Desktop + Start Menu shortcuts, and Windows Uninstall entry

Re-running a newer Setup updates the app in-place while keeping downloaded models & projects.
"""

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_NAME = "KaneMotion"
APP_SUBTITLE = "Wallpaper Animation Studio"
PAYLOAD = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "app")
VERSION = (
    open(os.path.join(PAYLOAD, "VERSION"), encoding="utf-8").read().strip()
    if os.path.isfile(os.path.join(PAYLOAD, "VERSION"))
    else "1.0.0"
)
DEF_APP = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Programs", APP_NAME)
DEF_PROJ = os.path.join(os.path.expanduser("~"), "Documents", APP_NAME)
NO_CONSOLE = 0x08000000
HEADERS = {"User-Agent": "KaneMotion-Setup"}


def has_nvidia_gpu() -> bool:
    try:
        r = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, creationflags=NO_CONSOLE)
        return r.returncode == 0
    except Exception:
        return False


class InstallerUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.q = queue.Queue()
        self.done = False
        root.title(f"Installation de {APP_NAME} {VERSION}")
        root.geometry("650x470")
        root.resizable(False, False)
        ico = os.path.join(PAYLOAD, "kanemotion.ico")
        if os.path.isfile(ico):
            try:
                root.iconbitmap(ico)
            except Exception:
                pass
        self.show_welcome()

    def clear_frame(self):
        for w in self.root.winfo_children():
            w.destroy()
        f = ttk.Frame(self.root, padding=20)
        f.pack(fill="both", expand=True)
        return f

    def show_welcome(self):
        f = self.clear_frame()
        ttk.Label(f, text=f"{APP_NAME} — {APP_SUBTITLE}", font=("Segoe UI", 15, "bold")).pack(anchor="w")
        ttk.Label(
            f,
            text=f"Version {VERSION} — Animez vos illustrations par IA locale (export Wallpaper Engine, Vidéo & PSD)",
            foreground="#555",
        ).pack(anchor="w", pady=(2, 16))

        self.v_app = tk.StringVar(value=DEF_APP)
        self.v_proj = tk.StringVar(value=DEF_PROJ)
        for label, var in (
            ("Dossier du logiciel et des modèles IA", self.v_app),
            ("Dossier de vos projets", self.v_proj),
        ):
            ttk.Label(f, text=label).pack(anchor="w")
            row = ttk.Frame(f)
            row.pack(fill="x", pady=(2, 10))
            ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True)
            ttk.Button(
                row,
                text="Parcourir…",
                command=lambda v=var: v.set(filedialog.askdirectory(initialdir=os.path.dirname(v.get())) or v.get()),
            ).pack(side="left", padx=(6, 0))

        self.gpu = has_nvidia_gpu()
        self.v_desktop = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Créer un raccourci sur le Bureau", variable=self.v_desktop).pack(anchor="w", pady=(4, 12))

        gpu_msg = (
            "✓ Carte graphique NVIDIA détectée : PyTorch CUDA (accélération GPU) sera installé."
            if self.gpu
            else "⚠ Aucune carte NVIDIA détectée : version CPU (fonctionne, mais l'analyse IA sera plus lente)."
        )
        ttk.Label(f, text=gpu_msg, foreground="#1e824c" if self.gpu else "#b86b00").pack(anchor="w")
        ttk.Label(
            f,
            text="Téléchargement automatique d'environ 9 à 11 Go (Python portable, PyTorch, modèles IA).\n"
                 "Prévoir ~15 Go d'espace disque libre. Aucun prérequis à installer manuellement.",
            foreground="#555",
        ).pack(anchor="w", pady=(8, 0))

        btns = ttk.Frame(f)
        btns.pack(side="bottom", fill="x")
        ttk.Button(btns, text="Installer", command=self.start_install).pack(side="right")
        ttk.Button(btns, text="Annuler", command=self.root.destroy).pack(side="right", padx=8)

    def start_install(self):
        self.app_dir = os.path.abspath(self.v_app.get())
        self.proj_dir = os.path.abspath(self.v_proj.get())
        self.desktop = self.v_desktop.get()

        f = self.clear_frame()
        ttk.Label(f, text=f"Installation de {APP_NAME} en cours…", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.lbl_step = ttk.Label(f, text="", font=("Segoe UI", 10))
        self.lbl_step.pack(anchor="w", pady=(8, 2))
        self.bar = ttk.Progressbar(f, maximum=100)
        self.bar.pack(fill="x")
        self.lbl_detail = ttk.Label(f, text="", foreground="#555")
        self.lbl_detail.pack(anchor="w", pady=(2, 8))
        self.txt = tk.Text(f, height=13, font=("Consolas", 8), bg="#f4f4f4", relief="flat")
        self.txt.pack(fill="both", expand=True)

        self.root.protocol(
            "WM_DELETE_WINDOW",
            lambda: (self.done or messagebox.askyesno(APP_NAME, "Interrompre l'installation ?")) and self.root.destroy(),
        )
        threading.Thread(target=self.run_install, daemon=True).start()
        self.root.after(100, self.pump_queue)

    def pump_queue(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "step":
                    self.lbl_step.config(text=val)
                    self.lbl_detail.config(text="")
                    self.bar.config(mode="indeterminate")
                    self.bar.start(15)
                elif kind == "pct":
                    self.bar.stop()
                    self.bar.config(mode="determinate", value=val[0])
                    self.lbl_detail.config(text=val[1])
                elif kind == "log":
                    self.txt.insert("end", val + "\n")
                    self.txt.see("end")
                elif kind == "done":
                    self.show_result(*val)
                    return
        except queue.Empty:
            pass
        self.root.after(100, self.pump_queue)

    def step(self, title: str):
        self.q.put(("step", title))
        self.q.put(("log", "== " + title))

    def log(self, line: str):
        self.q.put(("log", line))

    def download_with_progress(self, url: str, dest: str, label: str):
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req) as resp, open(dest + ".part", "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            got = 0
            t0 = time.time()
            while True:
                buf = resp.read(1 << 20)
                if not buf:
                    break
                out.write(buf)
                got += len(buf)
                if total:
                    speed = (got / (1 << 20)) / max(time.time() - t0, 0.1)
                    self.q.put(("pct", (100 * got / total, f"{label} : {got / (1 << 20):.0f} / {total / (1 << 20):.0f} Mo ({speed:.1f} Mo/s)")))
        os.replace(dest + ".part", dest)

    def run_cmd(self, cmd: list[str], env=None):
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=NO_CONSOLE,
        )
        for line in proc.stdout:
            line = line.rstrip()
            if not line:
                continue
            self.log(line[:200])
            if line.startswith(">>"):
                self.q.put(("pct", (0, line[2:].strip())))
            m = re.match(r"(Collecting|Downloading|Installing collected packages:?)\s*(.*)", line)
            if m:
                self.q.put(("pct", (0, m.group(0)[:110])))
        if proc.wait() != 0:
            raise RuntimeError("Commande en échec : " + " ".join(cmd[:4]))

    def run_install(self):
        try:
            app = self.app_dir
            py = os.path.join(app, "python", "python.exe")
            os.makedirs(app, exist_ok=True)
            os.makedirs(self.proj_dir, exist_ok=True)

            self.step("1/6  Copie des fichiers KaneMotion")
            for item in os.listdir(PAYLOAD):
                src = os.path.join(PAYLOAD, item)
                dst = os.path.join(app, item)
                if os.path.isdir(src):
                    if os.path.exists(dst):
                        shutil.rmtree(dst)
                    shutil.copytree(src, dst)
                else:
                    shutil.copy2(src, dst)

            with open(os.path.join(app, "config.json"), "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "projects": self.proj_dir,
                        "hf_home": os.path.join(app, "hf"),
                        "version": VERSION,
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )

            if not os.path.isfile(py):
                self.step("2/6  Téléchargement de Python 3.12 portable")
                rel = json.loads(
                    urllib.request.urlopen(
                        urllib.request.Request(
                            "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest",
                            headers=HEADERS,
                        )
                    ).read().decode("utf-8")
                )
                asset = next(
                    x for x in rel["assets"]
                    if re.fullmatch(r"cpython-3\.12\.\d+\+\d+-x86_64-pc-windows-msvc-install_only\.tar\.gz", x["name"])
                )
                tgz = os.path.join(app, "python.tar.gz")
                self.download_with_progress(asset["browser_download_url"], tgz, "Python " + asset["name"].split("+")[0][8:])
                self.step("2/6  Décompression de Python portable")
                with tarfile.open(tgz) as tf:
                    tf.extractall(app)
                os.remove(tgz)
            else:
                self.log("Python portable déjà présent.")

            env = dict(
                os.environ,
                HF_HOME=os.path.join(app, "hf"),
                KANEMOTION_PROJECTS=self.proj_dir,
                PYTHONIOENCODING="utf-8",
                PYTHONUTF8="1",
            )

            self.step("3/6  Installation de PyTorch " + ("CUDA (GPU)" if self.gpu else "CPU") + " (~3 Go)")
            self.run_cmd([py, "-m", "pip", "install", "--upgrade", "pip", "--no-warn-script-location"], env)
            idx = "https://download.pytorch.org/whl/cu128" if self.gpu else "https://download.pytorch.org/whl/cpu"
            self.run_cmd([py, "-m", "pip", "install", "torch", "torchvision", "--index-url", idx, "--no-warn-script-location"], env)

            self.step("4/6  Installation des bibliothèques KaneMotion")
            self.run_cmd([py, "-m", "pip", "install", "-r", os.path.join(app, "requirements.txt"), "--no-warn-script-location"], env)

            self.step("5/6  Téléchargement automatique des modèles IA (~7 Go)")
            self.run_cmd([py, "-u", os.path.join(app, "download_models.py")], env)

            self.step("6/6  Création des raccourcis et du désinstalleur")
            self.create_shortcuts(app)

            self.q.put(("done", (True, "")))
        except Exception as exc:
            self.log(f"ERREUR : {type(exc).__name__}: {exc}")
            self.q.put(("done", (False, str(exc))))

    def create_shortcuts(self, app: str):
        pyw = os.path.join(app, "python", "pythonw.exe")
        launcher = os.path.join(app, "launcher.pyw")
        uninst = os.path.join(app, "uninstall.pyw")
        ico = os.path.join(app, "kanemotion.ico")
        ps = [
            f"$w=New-Object -ComObject WScript.Shell; "
            f"$m=Join-Path ([Environment]::GetFolderPath('Programs')) '{APP_NAME}'; "
            f"New-Item -ItemType Directory -Force $m | Out-Null"
        ]
        targets = ["$m"] + (["[Environment]::GetFolderPath('Desktop')"] if self.desktop else [])
        for loc in targets:
            ps.append(
                f"$s=$w.CreateShortcut((Join-Path ({loc}) '{APP_NAME}.lnk')); "
                f"$s.TargetPath='{pyw}'; $s.Arguments='\"{launcher}\"'; "
                f"$s.WorkingDirectory='{app}'; $s.IconLocation='{ico}'; "
                f"$s.Description='{APP_NAME} — {APP_SUBTITLE}'; $s.Save()"
            )
        ps.append(
            f"$s=$w.CreateShortcut((Join-Path $m 'Désinstaller {APP_NAME}.lnk')); "
            f"$s.TargetPath='{pyw}'; $s.Arguments='\"{uninst}\"'; $s.IconLocation='{ico}'; $s.Save()"
        )
        reg_key = f"HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{APP_NAME}"
        ps.append(f"New-Item -Force '{reg_key}' | Out-Null; $p='{reg_key}'")
        for k, v in (
            ("DisplayName", f"{APP_NAME} ({APP_SUBTITLE})"),
            ("DisplayVersion", VERSION),
            ("Publisher", "Kaynegiordano"),
            ("InstallLocation", app),
            ("UninstallString", f'"{pyw}" "{uninst}"'),
            ("DisplayIcon", ico),
            ("URLInfoAbout", "https://github.com/Kaynegiordano/KaneMotion"),
        ):
            ps.append(f"Set-ItemProperty $p '{k}' '{v}'")
        ps.append("Set-ItemProperty $p 'NoModify' 1 -Type DWord; Set-ItemProperty $p 'NoRepair' 1 -Type DWord")
        res = subprocess.run(["powershell", "-NoProfile", "-Command", "; ".join(ps)], capture_output=True, text=True, creationflags=NO_CONSOLE)
        if res.returncode:
            self.log(res.stderr[-400:])

    def show_result(self, ok: bool, err: str):
        self.done = True
        f = self.clear_frame()
        if ok:
            ttk.Label(f, text=f"{APP_NAME} est installé ✓", font=("Segoe UI", 15, "bold")).pack(anchor="w")
            where = "le Menu Démarrer et sur le Bureau" if self.desktop else "le Menu Démarrer"
            ttk.Label(
                f,
                text=f"{APP_NAME} ({APP_SUBTITLE}) est prêt dans {where}.\nVos projets sont enregistrés dans :\n{self.proj_dir}",
                foreground="#333",
            ).pack(anchor="w", pady=12)
            btns = ttk.Frame(f)
            btns.pack(side="bottom", fill="x")
            ttk.Button(
                btns,
                text="Lancer KaneMotion maintenant",
                command=lambda: (
                    subprocess.Popen(
                        [os.path.join(self.app_dir, "python", "pythonw.exe"), os.path.join(self.app_dir, "launcher.pyw")],
                        cwd=self.app_dir,
                    ),
                    self.root.destroy(),
                ),
            ).pack(side="right")
            ttk.Button(btns, text="Fermer", command=self.root.destroy).pack(side="right", padx=8)
        else:
            ttk.Label(f, text="L'installation a échoué", font=("Segoe UI", 15, "bold"), foreground="#c33").pack(anchor="w")
            ttk.Label(
                f,
                text=err + "\n\nVérifiez votre connexion internet et l'espace disque, puis relancez le Setup :\n"
                           "tout ce qui est déjà téléchargé est conservé automatiquement.",
                wraplength=590,
            ).pack(anchor="w", pady=12)
            ttk.Button(f, text="Fermer", command=self.root.destroy).pack(side="bottom", anchor="e")


if __name__ == "__main__":
    root = tk.Tk()
    InstallerUI(root)
    root.mainloop()
