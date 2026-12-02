@echo off
rem Lanceur NetWiimote : Python 3.13 de preference (py -3.13), sinon le Python par defaut (py).
rem La premiere fois, installe le module pywebview s'il manque (hidapi est installe par le lanceur au besoin).
cd /d "%~dp0"
rem Installation par le setup : son Python embarque (pywebview et hidapi deja dedans), rien a installer.
if exist "%~dp0python\pythonw.exe" (
  start "" "%~dp0python\pythonw.exe" "%~dp0app.py"
  exit /b 0
)
set "PYCMD="
py -3.13 -c "import sys" >nul 2>&1 && set "PYCMD=py -3.13"
if not defined PYCMD py -c "import sys" >nul 2>&1 && set "PYCMD=py"
if not defined PYCMD (
  echo Python est introuvable. Installe Python 3.13, par exemple avec :
  echo     winget install -e --id Python.Python.3.13
  echo puis relance ce fichier.
  pause
  exit /b 1
)
%PYCMD% -c "import webview" >nul 2>&1
if errorlevel 1 (
  echo Premiere fois : installation du module pywebview, patiente...
  %PYCMD% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo L'installation a echoue. Essaie a la main :  %PYCMD% -m pip install pywebview
    pause
    exit /b 1
  )
)
%PYCMD% "%~dp0app.py"
if errorlevel 1 pause
