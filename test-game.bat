@rem Starts the game in a window, directly in the test save (setup.bat -TestSave sandbox22).
@powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\game\start-game.ps1"
@if errorlevel 1 pause
