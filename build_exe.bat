@echo off
setlocal
cd /d "%~dp0"

py -m PyInstaller ^
  --clean ^
  --noconfirm ^
  --onefile ^
  --windowed ^
  --name MADE68_Lighting ^
  --hidden-import hid ^
  made68_gui.py

echo.
echo Build finished. EXE path:
echo %~dp0dist\MADE68_Lighting.exe
