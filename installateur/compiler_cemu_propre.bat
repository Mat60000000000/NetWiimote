@echo off
rem Compilation « propre » de Cemu NetWiimote : copie neutre du depot Cemu modifie dans %NW_BUILD% (par defaut
rem C:\NWBuild\Cemu), bibliotheques vcpkg recompilees SANS cache (aucun chemin de ton PC dans Cemu.exe).
rem Visual Studio (avec C++ et CMake) est trouve automatiquement par vswhere.
setlocal
if not defined NW_BUILD set "NW_BUILD=C:\NWBuild\Cemu"
set VSLANG=1033
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" (echo Visual Studio introuvable ^(vswhere.exe absent^). & exit /b 1)
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -latest -prerelease -products * -property installationPath`) do set "VSROOT=%%i"
if not defined VSROOT (echo Visual Studio introuvable. & exit /b 1)
call "%VSROOT%\Common7\Tools\VsDevCmd.bat" -arch=x64 -host_arch=x64
set "PATH=%VSROOT%\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja;%VSROOT%\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin;%PATH%"
set VCPKG_BINARY_SOURCES=clear
cd /d "%NW_BUILD%" || exit /b 1
if not exist out\build\Release\build.ninja (
  cmake -S . -B out\build\Release -G Ninja -DCMAKE_BUILD_TYPE=Release || exit /b 1
)
cmake --build out\build\Release || exit /b 1
echo BUILD_OK
