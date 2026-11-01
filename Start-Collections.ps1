$ErrorActionPreference = 'Stop'
$versionRoot = $PSScriptRoot
$pythonPath = Join-Path $versionRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $pythonPath)) {
    # Reuse installed dependencies locally; the application and data are separate.
    $pythonPath = Join-Path (Split-Path $versionRoot) 'collections-v3\.venv\Scripts\python.exe'
}
if (!(Test-Path -LiteralPath $pythonPath)) { throw 'Maak een .venv en installeer requirements.txt; zie README.md.' }
$healthUrl = 'http://127.0.0.1:9635/health'
try {
    $health = Invoke-RestMethod $healthUrl -TimeoutSec 2
    if ($health.version -eq '3.5.0') {
        Write-Output 'BRON 3.5 draait op http://127.0.0.1:9635/webui/'
        exit 0
    }
    throw 'Poort 9635 is al in gebruik door een andere versie.'
} catch {
    if ($_.Exception.Message -like 'Poort 9635*') { throw }
}
$logDirectory = Join-Path $versionRoot 'var\logs'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
# Local PostgreSQL hosts two separate databases. Hosted deployments use their own.
$workspaceRoot = Split-Path (Split-Path $versionRoot -Parent) -Parent
$pgControl = Join-Path $workspaceRoot 'tools\postgres-download\pgsql\bin\pg_ctl.exe'
$pgData = Join-Path (Split-Path $versionRoot) 'collections-v3\var\postgres'
if ((Test-Path -LiteralPath $pgControl) -and (Test-Path -LiteralPath (Join-Path $pgData 'PG_VERSION'))) {
    & $pgControl status -D $pgData *> $null
    if ($LASTEXITCODE -ne 0) {
        & $pgControl start -D $pgData -l (Join-Path $logDirectory 'postgres.log') -w -t 30
        if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL kon niet starten. Zie var\logs\postgres.log.' }
    }
}
$process = Start-Process -FilePath $pythonPath -ArgumentList @('-B','-u',('"{0}"' -f (Join-Path $versionRoot 'run.py'))) -WorkingDirectory $versionRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDirectory 'server.stdout.log') -RedirectStandardError (Join-Path $logDirectory 'server.stderr.log') -PassThru
$process.Id | Set-Content (Join-Path $logDirectory 'server.pid')
for ($attempt=0; $attempt -lt 30; $attempt++) {
    Start-Sleep -Seconds 1
    if ($process.HasExited) { throw 'BRON kon niet starten. Zie var\logs\server.stderr.log.' }
    try {
        $health = Invoke-RestMethod $healthUrl -TimeoutSec 1
        if ($health.version -eq '3.5.0') {
            Write-Output 'BRON 3.5: http://127.0.0.1:9635/webui/'
            exit 0
        }
    } catch { }
}
throw 'BRON is nog niet bereikbaar. Zie var\logs\server.stderr.log.'
