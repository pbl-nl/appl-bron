$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'scripts/Start-Local.ps1')
exit $LASTEXITCODE
