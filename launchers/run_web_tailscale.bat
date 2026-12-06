@echo off
echo ========================================================================
echo          Hikayat Web RPG - Private Tailscale Remote Play Mode
echo ========================================================================
echo.
echo Launching with private Tailscale access (no public internet exposure)...
echo Open the displayed Tailscale URL from your phone, tablet, or laptop on
echo any Wi-Fi or 4G/5G network while signed into Tailscale.
echo.
echo ========================================================================
cd /d "%~dp0.."
if not exist "venv\Scripts\python.exe" (
    echo Error: Virtual environment not found at venv\Scripts\python.exe
    echo Please create it with: python -m venv venv ^&^& venv\Scripts\python.exe -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)
venv\Scripts\python.exe server.py --share --share-provider tailscale --no-reload %*
pause
