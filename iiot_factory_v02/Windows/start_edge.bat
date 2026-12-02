@echo off
cd /d "%~dp0.."
.venv\Scripts\python.exe edge_processor.py --mqtt
