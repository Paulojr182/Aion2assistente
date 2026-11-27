@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
echo Coleta como jogador: vai ate 1 spot, para quando aparecer F, coleta ate esgotar, se defende de 1 mob. Depois de iniciar, TIRE O MOUSE DO JOGO.
echo Para parar: Ctrl+C nesta janela.
pause
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_gather_routine.py --spots 1
echo.
pause
