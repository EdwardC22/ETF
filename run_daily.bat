@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
set "PY_EXE=C:\Python313\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"
"%PY_EXE%" "%~dp0etf_updater.py" daily --catchup
set EXIT_CODE=%ERRORLEVEL%
if not "%EXIT_CODE%"=="0" (
    echo [ERROR] etf_updater exited with code %EXIT_CODE%
)
exit /b %EXIT_CODE%
