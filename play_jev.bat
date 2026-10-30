@echo off
rem Let TypeSafe's Jev play Super Mario Bros. 1-1 in a live window, then optionally watch the replay with sound.
rem Extra arguments are passed to jev_agent.py, e.g.  play_jev.bat --max-decisions 200
rem Uses the API key in .env next to this file. Each run makes paid API calls.
rem Close the game window to stop early; the run is still saved.

setlocal
cd /d "%~dp0agent"

rem Find Python: PATH first, then the Microsoft Store install location
set "PYTHON="
where python >nul 2>&1 && set "PYTHON=python"
if not defined PYTHON if exist "%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe" set "PYTHON=%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe"
if not defined PYTHON (
    echo Python was not found. Install Python 3 or add it to PATH.
    pause
    exit /b 1
)

echo Jev is playing. Watch the game window; close it to stop early.
echo.
"%PYTHON%" jev_agent.py --live %*
if errorlevel 1 (
    echo.
    echo jev_agent.py failed. See the messages above.
    pause
    exit /b 1
)

rem Run folders are named by timestamp, so the newest sorts first
set "RUN="
for /f "delims=" %%d in ('dir /b /ad /o-n runs') do if not defined RUN set "RUN=%%d"
echo.
echo Log: %~dp0agent\runs\%RUN%\decisions.jsonl
echo.

choice /c YN /m "Watch the replay with sound"
if errorlevel 2 exit /b 0

cd /d "%~dp0SuperMarioBros-C\build"
start "" smbc.exe --replay "%~dp0agent\runs\%RUN%\run.replay"
