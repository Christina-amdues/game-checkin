@echo off
rem Double-click to open the game check-in app.
cd /d "%~dp0"
where pyw >nul 2>nul
if %errorlevel%==0 (
    start "" pyw "game_checkin.pyw"
) else (
    start "" pythonw "game_checkin.pyw"
)