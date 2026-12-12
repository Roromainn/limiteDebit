@echo off
cd /d "%~dp0"
py -m pip install --user pydivert psutil pystray pillow || (pause & exit /b 1)
start "" pyw limiteur.py
