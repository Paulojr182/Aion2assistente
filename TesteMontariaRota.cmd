@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
echo Monta no pet (C) e vai ate o recurso pela rota do jogo. Fique A PE e longe do recurso.
echo Depois de apertar a tecla, TIRE O MOUSE DE CIMA DO JOGO.
pause
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_ride_route.py
echo.
pause
