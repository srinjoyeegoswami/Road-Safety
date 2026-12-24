@echo off
title SOS Server

rem --- always run from the Road-safety-project folder, wherever this file is ---
cd /d "%~dp0"
if not exist "app\main.py" cd /d "%USERPROFILE%\Desktop\Road-safety-project"
if not exist "app\main.py" (
  echo ERROR: Road-safety-project folder not found.
  echo Put this file inside the folder that contains the app, demo and sos folders.
  pause
  exit /b 1
)
echo Project folder: %cd%

echo [1/3] Checking port 8000...
set PORT=8000
netstat -ano | findstr ":%PORT% " | findstr LISTENING >nul
if not errorlevel 1 (
  echo Port 8000 is busy, stopping the old server...
  for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":%PORT% " ^| findstr LISTENING') do taskkill /PID %%p /F >nul 2>&1
  timeout /t 2 /nobreak >nul
)
netstat -ano | findstr ":%PORT% " | findstr LISTENING >nul
if not errorlevel 1 (
  set PORT=8010
  echo Port 8000 still busy, using port 8010 instead.
)

echo [2/3] Preparing Python environment...
if not exist venv ( python -m venv venv )
call venv\Scripts\activate

python -c "import fastapi, uvicorn, pydantic" >nul 2>&1
if errorlevel 1 (
  echo Installing requirements - please wait, progress is shown below...
  pip install -r requirements.txt
) else (
  echo Requirements already installed, skipping.
)

echo [3/3] Starting server on port %PORT%. The home page opens in 5 seconds.
echo.
echo   HOME (all links)     : http://127.0.0.1:%PORT%/
echo   Speed website        : http://127.0.0.1:%PORT%/demo/
echo   SOS page  : http://127.0.0.1:%PORT%/sos-app/
echo   Dashboard : http://127.0.0.1:%PORT%/demo/sos-dashboard.html
echo   Do NOT close this window while using the app.
echo.
start "" cmd /c "timeout /t 5 /nobreak >nul & start http://127.0.0.1:%PORT%/"
python -m uvicorn app.main:app --app-dir "%cd%" --host 0.0.0.0 --port %PORT%
echo.
echo Server stopped or crashed. Read the error above.
pause
