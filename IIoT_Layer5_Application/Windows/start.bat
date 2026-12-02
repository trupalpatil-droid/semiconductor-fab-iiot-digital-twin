@echo off
setlocal
cd /d "%~dp0.."
if not exist .venv\Scripts\python.exe (
  echo Run Windows\setup.bat first.
  exit /b 1
)
.venv\Scripts\python.exe server.py %*
