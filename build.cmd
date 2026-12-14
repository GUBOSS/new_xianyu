@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3.12 -m venv .venv
if errorlevel 1 exit /b 1
set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip install -r requirements.txt || exit /b 1
"%PY%" -m pip check || exit /b 1
"%PY%" -m unittest discover -v || exit /b 1
"%PY%" -m PyInstaller --noconfirm --windowed --onedir --name XianyuMonitor --add-data "extension;extension" --collect-all apscheduler --copy-metadata APScheduler main.py || exit /b 1
if not exist dist\XianyuMonitor\XianyuMonitor.exe exit /b 1
xcopy /E /I /Y extension dist\XianyuMonitor\extension >nul || exit /b 1
echo Build OK
