@echo off
cd /d "%~dp0"
set "PY=python"
if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" manage.py migrate --noinput || goto failed
"%PY%" manage.py runserver 127.0.0.1:8016
:failed
pause
