@echo off
chcp 65001 >nul
title Tire95+ | Kenti Benim Gözümden Gör (1/5000 NİP Empati Atlası)
set "ATLAS_DIR=%~dp0"
set "PY_EXE=c:\PLN_AI_KIT\2026_PLN3113\.venv\Scripts\python.exe"

if not exist "%PY_EXE%" (
    echo [HATA] Python ortamı bulunamadı: %PY_EXE%
    pause
    exit /b 1
)

if not exist "%ATLAS_DIR%data\networks.pkl" (
    echo [1/2] Gerçek Tire verileri ve 1/5000 plan ETL boru hattı çalıştırılıyor...
    "%PY_EXE%" "%ATLAS_DIR%etl\build_data.py"
    if errorlevel 1 (
        echo [HATA] ETL sırasında hata oluştu.
        pause
        exit /b 1
    )
)

echo [2/2] Tire95+ yerel sunucusu başlatılıyor: http://127.0.0.1:8795
start "" "http://127.0.0.1:8795"
"%PY_EXE%" "%ATLAS_DIR%backend\server.py" --host 127.0.0.1 --port 8795
pause
