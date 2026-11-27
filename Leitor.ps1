param([Parameter(Mandatory=$true)][string]$PipeName)
$ErrorActionPreference='Stop'
$readerLaunchLog=Join-Path $PSScriptRoot 'native_analysis\reader_launch.json'
trap {
    @{started=$false;error=$_.Exception.Message;attacks=$false} | ConvertTo-Json | Set-Content -LiteralPath $readerLaunchLog -Encoding UTF8
    exit 1
}
if ($PipeName -notmatch '^AionRebuildReadOnly-[0-9a-f]{32}$') { throw 'Nome do canal invalido.' }
$readerClients=@(Get-Process -Name AION2 -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowHandle -ne 0})
if ($readerClients.Count -eq 0) {
    @{started=$false;reason='game_not_running';attacks=$false} | ConvertTo-Json | Set-Content -LiteralPath $readerLaunchLog -Encoding UTF8
    Write-Host 'AION2 nao esta aberto. Aguarde o jogo voltar e entre no personagem.'
    exit 2
}
if ($readerClients.Count -ne 1) { throw 'Abra uma unica janela do AION2.' }
$readerClientId=$readerClients[0].Id
$readerImage=(Get-CimInstance Win32_Process -Filter "ProcessId=$readerClientId").ExecutablePath
if (-not $readerImage -or [IO.Path]::GetFileName($readerImage) -ine 'AION2.exe') { throw 'Cliente nao identificado.' }
Set-Location -LiteralPath $PSScriptRoot
@{started=$true;launcher_pid=$PID;game_pid=$readerClientId;attacks=$false} | ConvertTo-Json | Set-Content -LiteralPath $readerLaunchLog -Encoding UTF8
& 'C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe' -X utf8 -B (Join-Path $PSScriptRoot 'reader_server.py') --pid $readerClientId --image $readerImage --pipe-name $PipeName
@{started=$true;finished=$true;exit_code=$LASTEXITCODE;attacks=$false} | ConvertTo-Json | Set-Content -LiteralPath $readerLaunchLog -Encoding UTF8
exit $LASTEXITCODE
