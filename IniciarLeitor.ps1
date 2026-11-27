$ErrorActionPreference='Stop'
$readerSessionDirectory=Join-Path $PSScriptRoot 'native_analysis'
$readerExistingGames=@(Get-Process -Name AION2 -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowHandle -ne 0})
if ($readerExistingGames.Count -eq 0) {
    New-Item -ItemType Directory -Path $readerSessionDirectory -Force | Out-Null
    @{started=$false;reason='game_not_running';attacks=$false} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $readerSessionDirectory 'reader_launch.json') -Encoding UTF8
    Write-Host 'AION2 nao esta aberto. O leitor precisa do cliente em execucao.'
    Write-Host 'Abra o jogo e entre no personagem quando o servico voltar; depois execute o leitor.'
    exit 2
}
$readerIdentity=[Security.Principal.WindowsIdentity]::GetCurrent()
$readerPrincipal=New-Object Security.Principal.WindowsPrincipal($readerIdentity)
if (-not $readerPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $readerArguments=@('-NoProfile','-ExecutionPolicy','RemoteSigned','-File',('"{0}"' -f $PSCommandPath))
    try {
        $readerChild=Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList $readerArguments -Verb RunAs -PassThru -Wait -WindowStyle Hidden
        exit $readerChild.ExitCode
    } catch {
        Write-Host 'O Windows nao autorizou a inicializacao do leitor de somente leitura.'
        exit 1
    }
}
$readerLocalName='AionRebuildReadOnly-'+[Guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Path $readerSessionDirectory -Force | Out-Null
@{pipe_name=$readerLocalName;read_only=$true;max_lifetime_seconds=1800;max_requests=64;started_utc=[DateTime]::UtcNow.ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $readerSessionDirectory 'reader_session.json') -Encoding UTF8
Write-Host 'Leitor de diagnostico: somente leitura, no maximo 30 minutos ou 64 consultas.'
Write-Host 'Nenhum ataque sera iniciado. Feche esta janela para encerrar o leitor.'
& (Join-Path $PSScriptRoot 'Leitor.ps1') -PipeName $readerLocalName
exit $LASTEXITCODE
