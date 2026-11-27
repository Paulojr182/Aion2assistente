@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
echo 1) So pedindo a rota ao jogo (nao move)...
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_goto_spot.py --plan-only
echo.
echo 2) Se a rota apareceu, pressione uma tecla: ele segue a rota correndo e coleta (F).
pause
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_goto_spot.py --collect --ride --sprint
echo.
pause
