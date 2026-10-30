@echo off
rem Builds the patched engine with MSYS2 (UCRT64). Install MSYS2 and these packages first:
rem   pacman -S git mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja ^
rem             mingw-w64-ucrt-x86_64-SDL2 mingw-w64-ucrt-x86_64-boost flex bison

setlocal
if not exist C:\msys64\usr\bin\bash.exe (
    echo MSYS2 was not found at C:\msys64. Install it from https://www.msys2.org/
    pause
    exit /b 1
)
set MSYSTEM=UCRT64
set CHERE_INVOKING=1
cd /d "%~dp0"
C:\msys64\usr\bin\bash.exe -lc "./setup.sh"
pause
