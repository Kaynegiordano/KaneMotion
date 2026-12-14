"""
KaneMotion — Desktop Launcher (Wallpaper Animation Studio)

Starts the local Flask/WebGL studio server silently without a console window,
opens the Studio in a native app-mode window (Edge/Chrome --app or default browser),
and provides a compact control bar to reopen the studio, open the projects folder,
or shut down cleanly.

Usage:
  pythonw launcher.pyw                # launch KaneMotion
  python  launcher.pyw --shortcut     # create Desktop shortcut
"""

import os
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser

APP_ROOT = os.path.dirname(os.path.abspath(__file__))
STUDIO_DIR = os.path.join(APP_ROOT, "studio")
for _p in (STUDIO_DIR, APP_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config as app_config

APP_NAME = "KaneMotion"
APP_SUBTITLE = "Wallpaper Animation Studio"
DEFAULT_PORT = 8780
NO_CONSOLE = 0x08000000 if os.name == "nt" else 0


def _find_icon() -> str:
    for cand in (
        os.path.join(APP_ROOT, "kanemotion.ico"),
        os.path.join(APP_ROOT, "installer", "kanemotion.ico"),
    ):
        if os.path.isfile(cand):
            return cand
    return r"%SystemRoot%\System32\imageres.dll,186"


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.25)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _find_free_port(start: int = DEFAULT_PORT) -> int:
    for p in range(start, start + 30):
        if not _port_open(p):
            return p
    return start


def _is_kanemotion_running(port: int) -> bool:
    if not _port_open(port):
        return False
    try:
        import urllib.request, json
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/project", timeout=0.6) as r:
            data = json.loads(r.read().decode("utf-8", errors="ignore"))
            return data.get("appName") == "KaneMotion" or "hasProject" in data
    except Exception:
        return False


def _open_studio_window(url: str):
    """Open KaneMotion in a clean chromeless desktop app window (Edge/Chrome --app), fallback to browser."""
    if os.name == "nt":
        candidates = [
            os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(os.environ.get("ProgramFiles", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
            shutil.which("msedge") or "",
            shutil.which("chrome") or "",
        ]
        for exe in candidates:
            if exe and os.path.isfile(exe):
                try:
                    subprocess.Popen(
                        [exe, f"--app={url}", "--window-size=1600,940"],
                        creationflags=NO_CONSOLE,
                    )
                    return
                except Exception:
                    pass
    webbrowser.open(url)


def create_desktop_shortcut():
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    if not os.path.isfile(pyw):
        pyw = sys.executable
    ico = _find_icon()
    ps = (
        f"$b=[Environment]::GetFolderPath('Desktop');"
        f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $b '{APP_NAME}.lnk'));"
        f"$s.TargetPath='{pyw}';"
        f"$s.Arguments='\"{os.path.abspath(__file__)}\"';"
        f"$s.WorkingDirectory='{APP_ROOT}';"
        f"$s.IconLocation='{ico}';"
        f"$s.Description='{APP_NAME} — {APP_SUBTITLE}';"
        f"$s.Save();"
        f"Write-Output (Join-Path $b '{APP_NAME}.lnk')"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    print(res.stdout.strip())


def main():
    if "--shortcut" in sys.argv or "--raccourci" in sys.argv:
        create_desktop_shortcut()
        return

    projects_root = app_config.apply_environment()
    version = app_config.get_version()

    # If KaneMotion is already running on the default port, just open the window again!
    if _is_kanemotion_running(DEFAULT_PORT):
        _open_studio_window(f"http://127.0.0.1:{DEFAULT_PORT}/")
        return

    port = _find_free_port(DEFAULT_PORT)
    url = f"http://127.0.0.1:{port}/"

    # Start Flask server cleanly in a background thread via Werkzeug
    from werkzeug.serving import make_server
    import server as km_server

    httpd = make_server("127.0.0.1", port, km_server.app, threaded=True)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    # Build sleek dark desktop control window
    import tkinter as tk

    root = tk.Tk()
    root.title(f"{APP_NAME} v{version}")
    root.geometry("410x176")
    root.resizable(False, False)
    root.configure(bg="#11161f")
    ico = _find_icon()
    if ico.lower().endswith(".ico") and os.path.isfile(ico):
        try:
            root.iconbitmap(ico)
        except Exception:
            pass

    frame = tk.Frame(root, bg="#11161f", padx=18, pady=16)
    frame.pack(fill="both", expand=True)

    title_row = tk.Frame(frame, bg="#11161f")
    title_row.pack(fill="x")
    tk.Label(
        title_row, text="Kane", font=("Segoe UI", 15, "bold"), fg="#f2f6ff", bg="#11161f"
    ).pack(side="left")
    tk.Label(
        title_row, text="Motion", font=("Segoe UI", 15, "bold"), fg="#45e39c", bg="#11161f"
    ).pack(side="left")
    tk.Label(
        title_row, text=f"  v{version}", font=("Segoe UI", 9), fg="#7f8ea3", bg="#11161f"
    ).pack(side="left", pady=(5, 0))

    tk.Label(
        frame,
        text=f"{APP_SUBTITLE} — serveur local actif ({url})",
        font=("Segoe UI", 9),
        fg="#a6b3c6",
        bg="#11161f",
    ).pack(anchor="w", pady=(4, 2))
    tk.Label(
        frame,
        text="Fermer cette fenetre arrete proprement KaneMotion.",
        font=("Segoe UI", 9),
        fg="#6e7c91",
        bg="#11161f",
    ).pack(anchor="w", pady=(0, 14))

    btns = tk.Frame(frame, bg="#11161f")
    btns.pack(fill="x", side="bottom")

    def _btn(parent, text, cmd, primary=False, danger=False):
        bg = "#2dc983" if primary else ("#b83a47" if danger else "#1d2534")
        fg = "#08140f" if primary else "#e6edf8"
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=bg,
            fg=fg,
            activebackground=bg,
            activeforeground=fg,
            relief="flat",
            bd=0,
            padx=12,
            pady=6,
            cursor="hand2",
            font=("Segoe UI", 9, "bold" if primary else "normal"),
        )

    def _open_projects():
        os.makedirs(projects_root, exist_ok=True)
        if os.name == "nt":
            os.startfile(projects_root)

    def _shutdown():
        try:
            import pipeline
            pipeline.release_all_models()
        except Exception:
            pass
        try:
            httpd.shutdown()
        except Exception:
            pass
        root.destroy()

    _btn(btns, "Ouvrir le Studio", lambda: _open_studio_window(url), primary=True).pack(side="left")
    _btn(btns, "Dossier Projets", _open_projects).pack(side="left", padx=(8, 0))
    _btn(btns, "Quitter", _shutdown, danger=True).pack(side="right")

    root.protocol("WM_DELETE_WINDOW", _shutdown)
    root.after(350, lambda: _open_studio_window(url))
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        tb = traceback.format_exc()
        log_path = os.path.join(APP_ROOT, "launcher_error.log")
        try:
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(tb)
        except Exception:
            pass
        try:
            import tkinter as tk
            from tkinter import messagebox
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror(
                f"{APP_NAME} — Erreur au démarrage",
                f"Impossible de démarrer {APP_NAME}.\n\n{tb[-900:]}\n\nJournal : {log_path}",
            )
            r.destroy()
        except Exception:
            print(tb, file=sys.stderr)
        sys.exit(1)
