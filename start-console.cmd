@echo off
REM Double-click this to open the research console. Builds the frontend the
REM first time, then starts the local server and opens a browser.
setlocal
cd /d "%~dp0"

set PY=research\.venv\Scripts\python.exe

if not exist "%PY%" (
  echo The Python environment is missing.
  echo Run this once from the repo root:
  echo     py -3.12 -m venv research\.venv
  echo     research\.venv\Scripts\python.exe -m pip install -r requirements.txt
  pause
  exit /b 1
)

if not exist "research\models\face_landmarker.task" (
  echo Downloading the Face Landmarker model...
  "%PY%" research\scripts\fetch_models.py || goto :fail
)

if not exist "web\dist\index.html" (
  echo Building the frontend ^(first run only^)...
  pushd web
  if not exist "node_modules" call npm install --no-fund --no-audit || goto :fail
  call npm run build || goto :fail
  popd
)

"%PY%" research\server\app.py %*
goto :eof

:fail
echo.
echo Setup failed - see the messages above.
pause
exit /b 1
