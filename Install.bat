@echo off
cd /d "%~dp0"
echo Installing Jarvis. This can take 10 minutes or more.
echo.
py -3.13 --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.13 was not found. Install it from https://www.python.org/downloads/ and run this again.
  pause
  exit /b 1
)
echo [1/4] Jarvis himself
py -3.13 -m pip install -r requirements.txt || goto failed
echo [2/4] Browser control
py -3.13 -m playwright install chromium || goto failed
echo [3/4] Finger control
py -3.13 -m venv hand\.venv || goto failed
hand\.venv\Scripts\python.exe -m pip install -r hand\requirements.txt || goto failed
echo [4/4] Wake word
py -3.13 -m venv wake\.venv || goto failed
wake\.venv\Scripts\python.exe -m pip install -r wake\requirements.txt || goto failed
echo.
echo Done. Double-click "Start Jarvis.bat". For opening by voice: Settings (F9), Startup.
pause
exit /b 0
:failed
echo.
echo Something went wrong. The message above says what.
pause
exit /b 1
