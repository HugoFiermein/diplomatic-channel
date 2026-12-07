@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw -m diplomatic_channel.app
    exit /b
)
py -3 -m diplomatic_channel.app
if errorlevel 1 pause
