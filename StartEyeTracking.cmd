@echo off
setlocal
cd /d "%~dp0"
set "GAZE_PYTHON=C:\vnu\lab\project\pet-project\.conda\python.exe"
if exist "%~dp0.venv\Scripts\python.exe" set "GAZE_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%GAZE_PYTHON%" set "GAZE_PYTHON=python"
"%GAZE_PYTHON%" -B -X utf8 "%~dp0notebooks\web_app.py"
if errorlevel 1 pause
