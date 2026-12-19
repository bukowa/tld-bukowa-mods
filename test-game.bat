@rem test-game.bat [slot], e.g. test-game.bat sandbox22. Without a slot: the save set with setup.bat -TestSave
@powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\game\start-game.ps1" %*
@if errorlevel 1 pause
