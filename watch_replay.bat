@echo off
rem Play a recorded run in the game window (with sound).
rem Double-click: plays the 1-1 to 2-2 clear. Or drag any .replay file onto this file.

setlocal
set "REPLAY=%~1"
if not defined REPLAY set "REPLAY=%~dp0replays\jev_1-1_to_2-2_clear.replay"

if not exist "%REPLAY%" (
    echo Replay not found: %REPLAY%
    pause
    exit /b 1
)

cd /d "%~dp0SuperMarioBros-C\build"
start "" smbc.exe --replay "%REPLAY%"
