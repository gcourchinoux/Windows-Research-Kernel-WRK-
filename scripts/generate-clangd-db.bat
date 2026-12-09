@echo off
setlocal EnableExtensions

set "ARCH=%~1"
if "%ARCH%"=="" set "ARCH=amd64"

if /I not "%ARCH%"=="amd64" if /I not "%ARCH%"=="x86" (
    echo Usage: scripts\generate-clangd-db.bat [x86 ^| amd64]
    exit /b 1
)

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"

set "PYTHON="
where py.exe >nul 2>nul
if %ERRORLEVEL% EQU 0 set "PYTHON=py.exe -3"

if not defined PYTHON (
    where python.exe >nul 2>nul
    if %ERRORLEVEL% EQU 0 set "PYTHON=python.exe"
)

if not defined PYTHON (
    echo Python 3 est requis pour generer compile_commands.json.
    echo Installez Python 3 puis relancez ce script.
    exit /b 1
)

%PYTHON% "%~dp0generate-clangd-db.py" --root "%ROOT%" --arch "%ARCH%"
exit /b %ERRORLEVEL%
