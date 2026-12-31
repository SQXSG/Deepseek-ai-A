@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" goto nopython
if not exist ".venv\installed.txt" (
  echo Installing packages, please wait...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
  echo ok> ".venv\installed.txt"
)
".venv\Scripts\python.exe" fatfish.py || goto failed
exit /b 0
:nopython
echo Python was not found. Install it from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH".
pause
exit /b 1
:failed
echo.
echo Something went wrong. Copy the message above when asking for help.
pause
exit /b 1
