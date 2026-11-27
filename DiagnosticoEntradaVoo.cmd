@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_flight_input_controls.py
echo.
pause
