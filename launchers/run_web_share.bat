@echo off
echo ========================================================================
echo          Hikayat Web RPG - Public Link Sharing Mode
echo ========================================================================
echo.
echo Launching with Automatic1111 / Forge WebUI style Cloudflare Tunnel...
echo A public https://*.trycloudflare.com link will be generated automatically.
echo Anyone with that link can play from any phone, PC, or network!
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
venv\Scripts\python.exe server.py --share --no-reload %*
pause
