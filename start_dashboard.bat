@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
set "PY_EXE=C:\Python313\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"
"%PY_EXE%" "%~dp0etf_dashboard.py" --host 127.0.0.1 --port 8765 --open
