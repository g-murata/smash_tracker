@echo off
setlocal
set "TRACKER_PYTHON=%~dp0.venv\Scripts\python.exe"
if exist "%TRACKER_PYTHON%" (
    "%TRACKER_PYTHON%" -B "%~dp0web_tracker.py" %*
) else (
    py -3 -B "%~dp0web_tracker.py" %*
)
if errorlevel 1 pause
