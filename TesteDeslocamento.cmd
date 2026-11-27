@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0' -ArgumentList '%*'"
  exit /b
)
cd /d "%~dp0"
echo 1) Validando (nao move)...
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_auto_move.py
echo.
echo 2) Se a validacao passou, pressione uma tecla para o personagem ir ao recurso mais proximo.
pause
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_auto_move.py --execute --map-mode
echo.
pause
