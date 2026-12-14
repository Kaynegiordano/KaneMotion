@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   KaneMotion (Wallpaper Animation Studio) — Installation
echo   Installation locale automatique (PyTorch + Modeles IA)
echo ============================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERREUR] Python 3.11+ est introuvable dans le PATH.
    echo Telechargez l'installateur 1-clic KaneMotion-Setup.exe depuis GitHub Releases
    echo ou installez Python 3.12 en cochant "Add python.exe to PATH".
    pause
    exit /b 1
)

if not exist "venv\Scripts\python.exe" (
    echo === 1/5 Creation de l'environnement virtuel Python ===
    python -m venv venv || goto :error
)

set "PY=%~dp0venv\Scripts\python.exe"
"%PY%" -m pip install --upgrade pip --no-warn-script-location || goto :error

echo.
echo === 2/5 Detection GPU et installation de PyTorch ===
nvidia-smi -L >nul 2>&1
if %errorlevel%==0 (
    echo Carte NVIDIA detectee : installation de PyTorch CUDA...
    "%PY%" -m pip install --upgrade torch torchvision --index-url https://download.pytorch.org/whl/cu128 --no-warn-script-location || goto :error
) else (
    echo Aucune carte NVIDIA detectee : installation de PyTorch CPU...
    "%PY%" -m pip install --upgrade torch torchvision --index-url https://download.pytorch.org/whl/cpu --no-warn-script-location || goto :error
)

echo.
echo === 3/5 Installation des bibliotheques KaneMotion ===
"%PY%" -m pip install -r requirements.txt --no-warn-script-location || goto :error

echo.
echo === 4/5 Telechargement automatique des modeles IA (~7 Go) ===
"%PY%" -u download_models.py || goto :error

echo.
echo === 5/5 Creation du raccourci sur le Bureau ===
"%PY%" launcher.pyw --shortcut

echo.
echo ============================================================
echo   Installation terminee !
echo   Double-cliquez sur "KaneMotion" sur le Bureau ou KaneMotion.bat
echo ============================================================
pause
exit /b 0

:error
echo.
echo [ERREUR] L'installation a echoue (voir le message ci-dessus).
echo Relancez Install.bat : tout ce qui est deja telecharge est conserve.
pause
exit /b 1
