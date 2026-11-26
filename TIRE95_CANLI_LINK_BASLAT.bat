@echo off
chcp 65001 >nul
title Tire95+ | Canlı İnternet Paylaşım Tüneli (Cloudflare)
set "ATLAS_DIR=%~dp0"
set "PY_EXE=c:\PLN_AI_KIT\2026_PLN3113\.venv\Scripts\python.exe"

echo [1/2] Yerel Tire95+ Web ve CBS Sunucusu arka planda başlatılıyor...
start /b "" "%PY_EXE%" "%ATLAS_DIR%backend\server.py" --host 127.0.0.1 --port 8795

timeout /t 2 /nobreak >nul

echo [2/2] Güvenli Cloudflare HTTPS internet tüneli başlatılıyor...
if not exist "%ATLAS_DIR%tools" mkdir "%ATLAS_DIR%tools"
if not exist "%ATLAS_DIR%tools\cloudflared.exe" (
    echo Cloudflared tünel aracı ilk kullanım için indiriliyor...
    powershell -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe' -OutFile '%ATLAS_DIR%tools\cloudflared.exe'"
)
echo.
echo =========================================================================
echo  Kalıcı İnternet Adresiniz: https://tire95.bm-geo.com
echo  (Bu pencere açık olduğu sürece siteniz tüm dünyada 7/24 yayındadır.)
echo =========================================================================
echo.
"%ATLAS_DIR%tools\cloudflared.exe" tunnel run tire95
pause
