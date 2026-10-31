@echo off
rem Play one deathless cleared run of every level, 1-1 to 8-4, back to back in one window.
rem The playlist is rebuilt from the newest test runs first (agent\make_playlist.py).

setlocal
cd /d "%~dp0agent"
set "PYTHON="
where python >nul 2>&1 && set "PYTHON=python"
if not defined PYTHON if exist "%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe" set "PYTHON=%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe"
if defined PYTHON "%PYTHON%" make_playlist.py "%~dp0all_levels.playlist"

cd /d "%~dp0SuperMarioBros-C\build"
start "" smbc.exe --playlist "%~dp0all_levels.playlist"
