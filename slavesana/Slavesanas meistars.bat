@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
if exist "%~dp0..\python\python.exe" set "PY=%~dp0..\python\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Rakstu vietu meistars\python\python.exe" set "PY=%LOCALAPPDATA%\Programs\Rakstu vietu meistars\python\python.exe"
if not defined PY set "PY=python"
"%PY%" -c "import PySide6, numpy, av, riki; riki.ffmpeg()" 2>nul
if errorlevel 1 (
  echo Pirmo reizi: uzstadu vajadzigas dalas, vajag internetu...
  "%PY%" -m pip install -r prasibas.txt
  if errorlevel 1 ( echo Neizdevas. Vajag Python 3.10 vai jaunaku: python.org & pause & exit /b 1 )
)
start "" "%PY:python.exe=pythonw.exe%" main.py %*
