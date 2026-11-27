$ErrorActionPreference = 'Stop'
$nativePhase = 'startup'
$nativeRunId = [Guid]::NewGuid().ToString()
$nativeLogDirectory = Join-Path $PSScriptRoot 'native_analysis'
New-Item -ItemType Directory -Path $nativeLogDirectory -Force | Out-Null
$nativeStatusPath = Join-Path $nativeLogDirectory 'diagnostic_status.json'
@{run_id=$nativeRunId;phase=$nativePhase;finished=$false;attacks=$false;started_utc=[DateTime]::UtcNow.ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath $nativeStatusPath -Encoding UTF8
trap {
    @{run_id=$nativeRunId;phase=$nativePhase;finished=$true;success=$false;attacks=$false;error=$_.Exception.Message;finished_utc=[DateTime]::UtcNow.ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath $nativeStatusPath -Encoding UTF8
    Write-Host $_.Exception.Message
    exit 1
}
$nativeUser = [Security.Principal.WindowsIdentity]::GetCurrent()
$nativePrincipal = New-Object Security.Principal.WindowsPrincipal($nativeUser)
if (-not $nativePrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    @{run_id=$nativeRunId;phase='privilege_check';finished=$true;success=$false;attacks=$false;error='Administrator privilege required'} | ConvertTo-Json | Set-Content -LiteralPath $nativeStatusPath -Encoding UTF8
    Write-Host 'Clique com o botao direito em Diagnosticar.cmd e escolha Executar como administrador.'
    exit 1
}
Set-Location -LiteralPath $PSScriptRoot
$nativePython = 'C:\Users\Paulinho7\AppData\Local\Programs\Python\Python312\python.exe'
$nativePhase = 'find_game_window'
$nativeClients = @(Get-Process -Name AION2 -ErrorAction Stop | Where-Object { $_.MainWindowHandle -ne 0 })
if ($nativeClients.Count -ne 1) {
    throw 'Nao foi possivel identificar uma unica janela de AION2. Abra o jogo e entre no mundo.'
}
$nativeClientId = $nativeClients[0].Id
$nativeClientImage = (Get-CimInstance Win32_Process -Filter "ProcessId=$nativeClientId").ExecutablePath
if (-not $nativeClientImage -or [IO.Path]::GetFileName($nativeClientImage) -ine 'AION2.exe') {
    throw 'Nao foi possivel conferir o executavel do cliente.'
}
Write-Host 'Diagnostico somente de leitura. Nao envia teclas, nao injeta codigo e nao ataca.'
$nativePhase = 'read_process_header'
& $nativePython -X utf8 -B (Join-Path $PSScriptRoot 'probe_native.py') --pid $nativeClientId --image $nativeClientImage
if ($LASTEXITCODE -ne 0) { throw 'O diagnostico Python encontrou um erro.' }
$nativeReportPath = Join-Path $PSScriptRoot 'native_analysis\live_readonly_report.json'
$nativeReport = Get-Content -LiteralPath $nativeReportPath -Raw | ConvertFrom-Json
if ($nativeReport.connected_readonly) {
    $nativePhase = 'compare_code_profiles'
    Write-Host 'Leitura do cliente confirmada. Conferindo assinaturas de compatibilidade...'
    & $nativePython -X utf8 -B (Join-Path $PSScriptRoot 'probe_native_profiles.py') --pid $nativeClientId --image $nativeClientImage
    if ($LASTEXITCODE -ne 0) { throw 'A verificacao de assinaturas encontrou um erro.' }
    Write-Host 'Buscando metadados com modelos de instrucao; somente leitura, busca limitada a 2 MiB.'
    $nativePhase = 'recover_metadata'
    & $nativePython -X utf8 -B (Join-Path $PSScriptRoot 'recover_metadata_roots.py') --pid $nativeClientId --image $nativeClientImage
    if ($LASTEXITCODE -ne 0) { throw 'A recuperacao de metadados encontrou um erro.' }
} else {
    Write-Host 'Leitura nao confirmada. O motivo foi salvo no relatorio. Nenhum ataque foi iniciado.'
}
@{run_id=$nativeRunId;phase='finished';finished=$true;success=[bool]$nativeReport.connected_readonly;attacks=$false;finished_utc=[DateTime]::UtcNow.ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath $nativeStatusPath -Encoding UTF8
Write-Host 'Relatorios salvos na pasta native_analysis.'
