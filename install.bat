@echo off
cd /d "%~dp0"
if not exist "installer.py" goto notextracted
py -3 -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
  py -3 installer.py
  goto end
)
python -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
  python installer.py
  goto end
)
echo Python was not found.
echo Install 64-bit Python and tick "Add python.exe to PATH", then run install.bat again.
echo Press any key to open the download page.
pause >nul
start "" https://www.python.org/downloads/
exit /b 1
:notextracted
echo Please extract the whole ZIP first, then run install.bat from the extracted folder.
pause
exit /b 1
:end
if errorlevel 1 pause
