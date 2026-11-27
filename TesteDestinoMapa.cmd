@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
echo Teste isolado: inicia destino por coordenadas do mapa.
echo O personagem tentara andar 600 unidades em X. Escolha uma area livre.
"C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 probe_map_position.py --execute
echo.
pause
