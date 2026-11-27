param([switch]$ExecuteCycle,[switch]$WaitBackground,[switch]$NextTarget,[switch]$ExecuteNextTarget,[switch]$ExecuteLease)
$ErrorActionPreference='Stop'
$projectDir=$PSScriptRoot
$clients=@(Get-Process -Name AION2 -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })
if ($clients.Count -ne 1) { throw 'É necessária uma única janela do cliente AION2.' }
$gameProcess=$clients[0]
if ([int][bool]$ExecuteCycle + [int][bool]$ExecuteLease + [int][bool]($NextTarget -or $ExecuteNextTarget) -gt 1) { throw 'Escolha apenas uma ação.' }
$reportName=if ($NextTarget -or $ExecuteNextTarget) { 'next_target_'+$(if ($ExecuteNextTarget) {'once'} else {'validation'}) } elseif ($ExecuteLease) { 'macro_native_lease' } else { 'macro_native_'+$(if ($ExecuteCycle) {'cycle'} else {'validation'}) }
$pythonExe='C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe'
$arguments=@('-X','utf8','-B',(Join-Path $projectDir 'probe_native_macro.py'),'--pid',$gameProcess.Id,'--window',$gameProcess.MainWindowHandle.ToInt64(),
    '--output',(Join-Path $projectDir ('native_analysis\'+$reportName+'.json')))
if ($ExecuteCycle) { $arguments+='--execute-cycle' }
if ($WaitBackground) { $arguments+='--wait-background' }
if ($NextTarget) { $arguments+='--next-target' }
if ($ExecuteNextTarget) { $arguments+='--execute-next-target' }
if ($ExecuteLease) { $arguments+='--execute-lease' }
& $pythonExe @arguments
if ($LASTEXITCODE -ne 0) { throw 'O processo do probe Macro falhou.' }
