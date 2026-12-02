@echo off
rem ============================================================================================
rem  NetWiimote - installateur "tout en un" pour les amis, puis lancement du lanceur.
rem  Verifie et installe si besoin : Python 3.13, sc2dsu, modules pywebview et hidapi.
rem  Option :  INSTALLER_ET_JOUER.bat --verifier   (dit seulement ce qui manque, n'installe rien)
rem  Journal : installation.txt (a envoyer a l'hote en cas de souci)
rem ============================================================================================
setlocal EnableExtensions
cd /d "%~dp0"
set "LOG=%~dp0installation.txt"
set "CHECK="
if /i "%~1"=="--verifier" set "CHECK=1"
set "MISSING="
set "FAILED="
> "%LOG%" echo NetWiimote - installation du %DATE% %TIME%
>>"%LOG%" echo Dossier : %~dp0

rem Installation par le setup : Python embarque (pywebview et hidapi deja dedans) : rien a installer, ni winget ni pip.
if exist "%~dp0python\pythonw.exe" (
  call :say "Python du paquet (installation par le setup) : rien a installer"
  if defined CHECK (
    pause
    exit /b 0
  )
  call :say "Ouverture du lanceur..."
  start "" "%~dp0python\pythonw.exe" "%~dp0app.py"
  exit /b 0
)

echo.
echo  NetWiimote : verification de ce qu'il faut pour jouer...
if defined CHECK echo  (mode verification : rien ne sera installe)
echo.

set "HAVE_WINGET="
where winget >nul 2>&1 && set "HAVE_WINGET=1"

rem ------------------------------------------------------------------ 1) Python 3.13
set "PY="
call :findpy
if defined PY (
  call :say "Python 3.13 : deja la"
  goto :sc2dsu
)
if defined CHECK (
  call :say "Python 3.13 : MANQUANT"
  set "MISSING=1"
  goto :sc2dsu
)
if not defined HAVE_WINGET goto :nowinget
call :say "Python 3.13 : installation (1 a 3 minutes, patiente)..."
winget install -e --id Python.Python.3.13 --scope user --silent --accept-package-agreements --accept-source-agreements >>"%LOG%" 2>&1
call :findpy
if defined PY (
  call :say "Python 3.13 : installe"
  goto :sc2dsu
)
rem repli : un autre Python deja present
py -c "import sys" >nul 2>&1 && set "PY=py"
if defined PY (
  call :say "Python 3.13 : ECHEC de l'installation, j'essaie avec le Python deja present (py)"
  goto :sc2dsu
)
call :say "Python 3.13 : ECHEC de l'installation (voir installation.txt)"
set "FAILED=1"
goto :fin

rem ------------------------------------------------------------------ 2) sc2dsu (Steam Controller)
:sc2dsu
set "SC2="
call :findsc2
if defined SC2 (
  call :say "sc2dsu : deja la"
  goto :modules
)
if defined CHECK (
  call :say "sc2dsu : MANQUANT"
  set "MISSING=1"
  goto :modules
)
if not defined HAVE_WINGET goto :nowinget
call :say "sc2dsu : installation..."
winget install -e --id NightHammer1000.sc2dsu --accept-package-agreements --accept-source-agreements >>"%LOG%" 2>&1
call :findsc2
if defined SC2 (
  call :say "sc2dsu : installe"
) else (
  call :say "sc2dsu : ECHEC (la Steam Controller ne marchera pas ; les Wiimotes oui). Voir installation.txt"
  set "FAILED=1"
)

rem ------------------------------------------------------------------ 3) modules pywebview et hidapi
:modules
if not defined PY goto :fin
>>"%LOG%" echo Python utilise : %PY%
call :module webview pywebview "la fenetre du lanceur"
call :module hid hidapi "les Wiimotes"
goto :fin

:module
rem %1 = nom a importer, %2 = paquet pip, %3 = a quoi il sert
%PY% -c "import %~1" >nul 2>&1
if not errorlevel 1 (
  call :say "module %~2 : deja la"
  goto :eof
)
if defined CHECK (
  call :say "module %~2 : MANQUANT"
  set "MISSING=1"
  goto :eof
)
call :say "module %~2 (%~3) : installation..."
%PY% -m pip install --disable-pip-version-check %~2 >>"%LOG%" 2>&1
%PY% -c "import %~1" >nul 2>&1
if errorlevel 1 (
  call :say "module %~2 : ECHEC (voir installation.txt)"
  set "FAILED=1"
) else (
  call :say "module %~2 : installe"
)
goto :eof

:nowinget
call :say "winget est introuvable : installe 'App Installer' depuis le Microsoft Store, puis relance ce fichier."
set "FAILED=1"
goto :fin

rem ------------------------------------------------------------------ fin
:fin
echo.
if defined CHECK (
  if defined MISSING (call :say "Resultat : il manque quelque chose (relance sans --verifier pour l'installer).") else (call :say "Resultat : tout est deja installe.")
  pause
  exit /b 0
)
if defined FAILED (
  call :say "Quelque chose n'a pas pu etre installe. Envoie le fichier installation.txt a l'hote."
  if not defined PY (
    pause
    exit /b 1
  )
  echo  J'essaie quand meme d'ouvrir le lanceur...
  echo.
)
call :say "Ouverture du lanceur..."
%PY% "%~dp0app.py"
if errorlevel 1 (
  call :say "Le lanceur s'est arrete avec une erreur. Envoie installation.txt a l'hote."
  pause
)
exit /b 0

:findpy
rem Python 3.13 : lanceur py, sinon par son chemin (installation classique, ou gestionnaire d'installation Python)
py -3.13 -c "import sys" >nul 2>&1 && set "PY=py -3.13"
if defined PY goto :eof
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY="%LOCALAPPDATA%\Programs\Python\Python313\python.exe""
if defined PY goto :eof
if exist "%LOCALAPPDATA%\Python\pythoncore-3.13-64\python.exe" set "PY="%LOCALAPPDATA%\Python\pythoncore-3.13-64\python.exe""
goto :eof

:findsc2
rem sc2dsu : dans le PATH, ou la ou winget le met (Links, ou Packages : le PATH n'est relu que par les nouvelles fenetres)
where sc2dsu >nul 2>&1 && set "SC2=1"
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\sc2dsu.exe" set "SC2=1"
for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\NightHammer1000.sc2dsu_*") do if exist "%%D\sc2dsu.exe" set "SC2=1"
goto :eof

:say
echo  %~1
>>"%LOG%" echo %~1
goto :eof
