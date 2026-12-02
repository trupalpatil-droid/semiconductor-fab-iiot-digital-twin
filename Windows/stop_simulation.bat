@echo off
setlocal
cd /d "%~dp0.."
.venv\Scripts\python.exe scripts\manage.py stop simulation
