@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python не найден. Установите Python 3.9+ с https://python.org
  echo При установке отметьте "Add Python to PATH".
  pause
  exit /b 1
)
python app.py
if errorlevel 1 pause
