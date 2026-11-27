@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
echo Conferindo versao do jogo... > "data\recalibracao.log"
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 recalibrar_versao.py >> "data\recalibracao.log" 2>&1
type "data\recalibracao.log"
echo.
pause
