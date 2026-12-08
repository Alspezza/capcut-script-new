@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."

echo ============================================
echo  CapCut Sound ^& HUD Tool - сборка для Windows
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo Python не найден. Установите Python 3.10+ с https://python.org
  echo При установке отметьте "Add Python to PATH".
  pause
  exit /b 1
)

python -m pip install --upgrade pip pyinstaller
if errorlevel 1 goto :error

python -m unittest discover -s tests
if errorlevel 1 goto :error

python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name CapCutSoundHudTool ^
  --icon "assets\icon.ico" ^
  app.py
if errorlevel 1 goto :error

echo.
echo Готово: dist\CapCutSoundHudTool.exe
echo.
pause
exit /b 0

:error
echo.
echo Сборка не удалась. Смотрите сообщения выше.
pause
exit /b 1
