@rem run-tests.bat [mod], e.g. run-tests.bat ChaosLoot. Runs the tests in a hidden game. Add -Show to watch.
@powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\game\run-tests.ps1" %*
@if errorlevel 1 pause
