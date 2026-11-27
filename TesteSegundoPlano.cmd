@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
echo Teste de segundo plano: deixe o MOUSE PARADO EM CIMA DESTA JANELA o tempo todo.
echo O personagem vai: correr 2 s, girar a camera, e andar 1,5 s para o lado. Area aberta, sem mobs.
pause
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_background_test.py
echo.
pause
