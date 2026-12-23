@echo off
title Jarvis
cd /d "%~dp0"
if not exist "%USERPROFILE%\.jarvis\models\whisper\model.bin" if not exist "%USERPROFILE%\.jarvis\models\whisper-small\model.bin" (
    echo First run: installing Jarvis. This downloads up to 5 GB and can take a while.
    powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 || (pause & exit /b 1)
)
if "%~1"=="" (
    start "" "%USERPROFILE%\.jarvis\venv\Scripts\pythonw.exe" -m jarvis
    exit /b
)
"%USERPROFILE%\.jarvis\venv\Scripts\python.exe" -m jarvis %*
if errorlevel 1 pause
