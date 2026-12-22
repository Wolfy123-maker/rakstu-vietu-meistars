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
  if errorlevel 1 "%PY%" -m pip install PySide6 numpy av imageio-ffmpeg
  if errorlevel 1 ( echo Neizdevas. Vajag Python 3.10 vai jaunaku: python.org & pause & exit /b 1 )
)
rem Seju meklesana (gudra kadresana) ir papildu dala: ja to neizdodas uzstadit, programma strada ari bez tas.
rem Megina ne biezak ka reizi 3 dienas (riki.due), lai bez interneta programma neatvertos leni.
"%PY%" -c "import cv2; cv2.FaceDetectorYN" 2>nul
if errorlevel 1 (
  "%PY%" -c "import sys, riki; sys.exit(0 if riki.due('opencv', 3) else 1)" 2>nul
  if not errorlevel 1 (
    echo Uzstadu seju meklesanas dalu ^(OpenCV^), vajag internetu...
    "%PY%" -m pip install --upgrade --only-binary :all: --retries 1 --timeout 10 opencv-python-headless
    "%PY%" -c "import cv2; cv2.FaceDetectorYN" 2>nul
    if errorlevel 1 echo Seju meklesanu neizdevas uzstadit - programma stradas bez tas. Nakamreiz meginasu pec 3 dienam.
  )
)
rem Cilveku atpazisana (kadri no aizmugures) ar onnxruntime ir ap 2x atraka; bez ta programma to reikina ar OpenCV vai strada bez tas.
rem Tapat ka OpenCV: megina ne biezak ka reizi 3 dienas un nekad neaptur palaisanu.
"%PY%" -c "import onnxruntime" 2>nul
if errorlevel 1 (
  "%PY%" -c "import sys, riki; sys.exit(0 if riki.due('onnxruntime', 3) else 1)" 2>nul
  if not errorlevel 1 (
    echo Uzstadu cilveku atpazisanas dalu ^(onnxruntime^), vajag internetu...
    "%PY%" -m pip install --upgrade --only-binary :all: --retries 1 --timeout 10 onnxruntime
    "%PY%" -c "import onnxruntime" 2>nul
    if errorlevel 1 echo Cilveku atpazisanas dalu neizdevas uzstadit - programma stradas bez tas. Nakamreiz meginasu pec 3 dienam.
  )
)
start "" "%PY:python.exe=pythonw.exe%" main.py %*
