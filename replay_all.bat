@echo off
rem Play every recorded level back to back (1-1 onward). Close a game window to skip to the next level.
rem Optional: a starting level, e.g.  replay_all.bat 4-1

setlocal
cd /d "%~dp0agent"
set "PYTHON="
where python >nul 2>&1 && set "PYTHON=python"
if not defined PYTHON if exist "%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe" set "PYTHON=%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe"
if not defined PYTHON (
    echo Python was not found.
    pause
    exit /b 1
)
"%PYTHON%" replay_all.py %*
pause
