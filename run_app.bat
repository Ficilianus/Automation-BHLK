@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================================
echo   HIDRO TOOLKIT DASHBOARD - PELUNCUR APLIKASI WEB LOKAL
echo ============================================================

set "PYTHON_CMD="
where python >nul 2>nul
if %errorlevel%==0 (
    set "PYTHON_CMD=python"
) else if exist "%LocalAppData%\Programs\Python\Python310\python.exe" (
    set "PYTHON_CMD=%LocalAppData%\Programs\Python\Python310\python.exe"
) else (
    echo [ERROR] Python tidak ditemukan di PATH maupun AppData Python310.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Membuat virtual environment .venv ...
    "%PYTHON_CMD%" -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Gagal membuat virtual environment .venv.
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"

python -c "import fastapi, uvicorn, openpyxl, python_calamine, xlsxwriter, pandas, scipy, statsmodels, matplotlib, seaborn, reportlab, pptx" >nul 2>nul
if errorlevel 1 (
    echo [INFO] Menginstal dependensi dari requirements.txt ...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Gagal menginstal requirements.txt.
        pause
        exit /b 1
    )
)

echo [INFO] Membuka browser ke http://127.0.0.1:8000 ...
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000"

echo [INFO] Menjalankan server lokal di http://127.0.0.1:8000 (Tekan Ctrl+C untuk berhenti)
python -m app.server
pause
