param([string]$Configuration = 'secrets/demo-host.json')
$ErrorActionPreference = 'Stop'
if (!$IsWindows -or $PSVersionTable.PSVersion.Major -lt 7) { throw 'Use PowerShell 7 on Windows.' }
$root = Split-Path $PSScriptRoot
. (Join-Path $PSScriptRoot 'Test-DemoOrigin.ps1')
if (![IO.Path]::IsPathRooted($Configuration)) { $Configuration = Join-Path $root $Configuration }
$config = Get-Content -LiteralPath $Configuration -Raw | ConvertFrom-Json
if ($config.public_hostname -notmatch '^[a-z0-9][a-z0-9.-]+\.workers\.dev$') { throw 'Invalid public hostname.' }
if ($config.port -ne 9635) { throw 'This launcher serves BRON 3.5 on port 9635.' }
$logRoot = Join-Path $root 'var/logs'
New-Item -ItemType Directory -Force -Path $logRoot | Out-Null
try { $lock = [IO.File]::Open((Join-Path $logRoot 'demo-start.lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
catch { throw 'Another demo start is in progress.' }
try {
    & (Join-Path $PSScriptRoot 'Sync-DemoOrigin.ps1') -Configuration $Configuration -CheckCredentialOnly
    if ($config.pg_control -and $config.pg_data) {
        & $config.pg_control status -D $config.pg_data *> $null
        if ($LASTEXITCODE -ne 0) {
            & $config.pg_control start -D $config.pg_data -l (Join-Path $logRoot 'postgres.log') -w -t 30
            if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL failed to start.' }
        }
    }
    $base = 'http://127.0.0.1:9635'
    $health = $null
    try { $health = Invoke-RestMethod "$base/health" -TimeoutSec 3 } catch {}
    if (!$health) {
        $savedEnv = $env:BRON_ENV_FILE
        try {
            $env:BRON_ENV_FILE = $config.env_file
            if ($env:BRON_DEV_USER) { throw 'Remove the development identity from this shell before starting the demo.' }
            $app = Start-Process -FilePath $config.python -ArgumentList @('-B','-u',('"{0}"' -f (Join-Path $root 'run.py'))) -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logRoot 'server.stdout.log') -RedirectStandardError (Join-Path $logRoot 'server.stderr.log') -PassThru
            $app.Id | Set-Content -LiteralPath (Join-Path $logRoot 'server.pid')
        } finally { $env:BRON_ENV_FILE = $savedEnv }
        for ($attempt = 0; $attempt -lt 45; $attempt++) {
            Start-Sleep -Seconds 1
            if ($app.HasExited) { throw 'BRON stopped. Inspect var/logs/server.stderr.log.' }
            try { $health = Invoke-RestMethod "$base/health" -TimeoutSec 2; break } catch {}
        }
    }
    if ($health.version -ne '3.5.0' -or $health.status -ne 'healthy') { throw 'The origin is not healthy BRON 3.5.0.' }
    foreach ($headers in @(@{}, @{Host=$config.public_hostname})) {
        $identity = Invoke-WebRequest "$base/api/me" -Headers $headers -SkipHttpErrorCheck -TimeoutSec 5
        if ($identity.StatusCode -ne 401) { throw 'The origin must reject anonymous users. No tunnel was published.' }
    }
    $pidFile = Join-Path $logRoot 'tunnel.pid'
    $originFile = Join-Path $logRoot 'tunnel-origin.txt'
    $origin = $null
    if (Test-Path -LiteralPath $pidFile) {
        $oldPid = [int](Get-Content -LiteralPath $pidFile)
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $oldPid"
        if ($process) {
            if ([IO.Path]::GetFullPath($process.ExecutablePath) -ne [IO.Path]::GetFullPath($config.cloudflared) -or $process.CommandLine -notlike '*http://127.0.0.1:9635*') { throw 'The saved tunnel PID belongs to another process.' }
            $candidate = Get-Content -LiteralPath $originFile -Raw -ErrorAction SilentlyContinue
            if (!$candidate) { $candidate=[regex]::Match([string](Get-Content (Join-Path $logRoot 'tunnel.stderr.log') -Raw -ErrorAction SilentlyContinue),'https://[a-z0-9-]+\.trycloudflare\.com').Value }
            if ($candidate -and $candidate.Trim() -match '^https://[a-z0-9-]+\.trycloudflare\.com$') {
                if (Test-DemoOrigin -Origin $candidate.Trim()) { $origin=$candidate.Trim() }
            }
            if (!$origin) { Stop-Process -Id $oldPid -ErrorAction Stop }
        }
    }
    if (!$origin) {
        $stderr = Join-Path $logRoot 'tunnel.stderr.log'
        $tunnel = Start-Process -FilePath $config.cloudflared -ArgumentList @('tunnel','--no-autoupdate','--url',$base,'--http-host-header',$config.public_hostname) -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logRoot 'tunnel.stdout.log') -RedirectStandardError $stderr -PassThru
        $tunnel.Id | Set-Content -LiteralPath $pidFile
        for ($attempt=0; $attempt -lt 60; $attempt++) {
            Start-Sleep -Seconds 1
            if ($tunnel.HasExited) { throw 'The tunnel stopped. Inspect its log.' }
            $log = Get-Content -LiteralPath $stderr -Raw -ErrorAction SilentlyContinue
            $match = [regex]::Match([string]$log,'https://[a-z0-9-]+\.trycloudflare\.com')
            if (!$match.Success -or $log -notmatch 'Registered tunnel connection') { continue }
            if (!(Test-DemoOrigin -Origin $match.Value)) { continue }
            $origin=$match.Value; break
        }
        if (!$origin) { throw 'No healthy tunnel was obtained; public routing is unchanged.' }
    }
    $origin | Set-Content -LiteralPath $originFile
    & (Join-Path $PSScriptRoot 'Sync-DemoOrigin.ps1') -Configuration $Configuration -Origin $origin
    $public = 'https://'+$config.public_hostname+'/webui/'
    $edge = Invoke-WebRequest $public -SkipHttpErrorCheck -MaximumRedirection 0 -TimeoutSec 15 -ErrorAction SilentlyContinue
    if ($edge.StatusCode -ne 302 -or [string]$edge.Headers.Location -notlike 'https://*.cloudflareaccess.com/*') { throw 'The public Cloudflare login was not confirmed.' }
    Write-Output "BRON 3.5.0 is serving through $public"
    Write-Output 'Keep this PC awake and online. A signed-in answer/source check is still required after deployment.'
} finally { $lock.Dispose() }
