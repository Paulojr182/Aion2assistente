$ErrorActionPreference='Stop'
$projectDir=$PSScriptRoot
$clients=@(Get-Process -Name AION2 -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })
if ($clients.Count -ne 1) { throw 'É necessária uma única janela do cliente AION2.' }
$gameProcess=$clients[0]
$pythonExe='C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe'
& $pythonExe -X utf8 -B (Join-Path $projectDir 'probe_game_background.py') --pid $gameProcess.Id --window $gameProcess.MainWindowHandle.ToInt64() --output (Join-Path $projectDir 'native_analysis\background_probe_game.json')
if ($LASTEXITCODE -ne 0) { throw 'O processo do probe de validação falhou.' }
