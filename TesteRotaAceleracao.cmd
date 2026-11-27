@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
echo 1) Lendo as opcoes de movimento (nao move)...
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_path_accel.py
echo.
echo 2) Pressione uma tecla e depois TIRE O MOUSE DE CIMA DO JOGO (deixe sobre esta janela, sem clicar).
pause
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_path_accel.py --execute
echo.
pause
