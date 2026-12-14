@echo off
cd /d "%~dp0"
if exist "python\pythonw.exe" (
    start "" "python\pythonw.exe" "launcher.pyw"
    exit /b 0
)
if exist "venv\Scripts\pythonw.exe" (
    start "" "venv\Scripts\pythonw.exe" "launcher.pyw"
    exit /b 0
)
where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "launcher.pyw"
    exit /b 0
)
echo KaneMotion n'est pas encore installe. Lancez Install.bat d'abord.
pause
