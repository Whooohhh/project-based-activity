@echo off
setlocal
cd /d "%~dp0frontend"
if errorlevel 1 (
  echo Cannot open the frontend folder.
  pause
  exit /b 1
)
if exist "dist\index.html" goto backend
if not exist "node_modules" (
  echo Installing frontend packages...
  call npm install
  if errorlevel 1 (
    echo npm install failed. Check that Node.js 18 or newer is installed.
    pause
    exit /b 1
  )
)
echo Building the frontend...
call npm run build
if errorlevel 1 (
  echo Frontend build failed.
  pause
  exit /b 1
)
:backend
cd /d "%~dp0backend"
if errorlevel 1 (
  echo Cannot open the backend folder.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating the Python environment...
  if exist "%USERPROFILE%\AppData\Local\Python\pythoncore-3.14-64\python.exe" (
    "%USERPROFILE%\AppData\Local\Python\pythoncore-3.14-64\python.exe" -m venv .venv
  ) else (
    py -3 -m venv .venv 2>nul
    if errorlevel 1 python -m venv .venv
  )
)
if not exist ".venv\Scripts\python.exe" (
  echo Python environment was not created. Check that Python 3.11 or newer is installed.
  pause
  exit /b 1
)
echo Installing required packages...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo Package installation failed. Check your internet connection.
  pause
  exit /b 1
)
echo Starting the forecast site...
".venv\Scripts\python.exe" run.py
pause
