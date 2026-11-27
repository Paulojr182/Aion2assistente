@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
rem === RAIO DO FARM (distancia a partir de onde voce iniciar). Mude o numero abaixo. ===
set RAIO=5000
echo FARM CONTINUO: vai sempre ao spot mais proximo (chao ou alto) dentro do raio de %RAIO%, coleta, se defende e segue. Sem spot: espera nascer.
echo Pode tirar o mouse do jogo. Nos spots ALTOS, no ajuste final, ele traz o jogo para frente e usa o mouse por alguns segundos, depois devolve.
echo Para parar: Ctrl+C nesta janela.
pause
echo Registrando postura em paralelo, somente leitura.
if not exist "native_analysis" mkdir "native_analysis"
powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath 'C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe' -ArgumentList @('-X','utf8','probe_flight_posture.py','--label','bot') -WorkingDirectory (Get-Location).Path -RedirectStandardOutput (Join-Path (Get-Location).Path 'native_analysis\flight_posture_bot_console.log') -RedirectStandardError (Join-Path (Get-Location).Path 'native_analysis\flight_posture_bot_error.log')"
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_gather_routine.py --spots 0 --radius %RAIO% --flight
echo.
pause
