@echo off
echo =======================================================
echo          Hikayat Web RPG Server
echo =======================================================
echo.
echo  - To play on THIS PC, your browser will open automatically at:
echo    http://localhost:8000  (pass --no-browser to disable)
echo.
echo  - To play on your SMARTPHONE (Same Wi-Fi), open:
echo    http://<YOUR-PC-LAN-IP>:8000
echo.
echo  - To share with friends OUTSIDE your Wi-Fi (Automatic1111/Forge style):
echo    Run: run_web.bat --share
echo    Or double-click: launchers\run_web_share.bat
echo.
echo  - To play privately on your own devices via Tailscale:
echo    Double-click: launchers\run_web_tailscale.bat
echo.
echo =======================================================
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
    echo Error: Virtual environment not found at venv\Scripts\python.exe
    echo Please create it with: python -m venv venv ^&^& venv\Scripts\python.exe -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)
venv\Scripts\python.exe server.py %*
pause
