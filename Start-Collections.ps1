$ErrorActionPreference = 'Stop'
# Compatibility entry point: use the same local installation as Start-BRON.vbs.
& (Join-Path $PSScriptRoot 'scripts/Start-Local.ps1')
exit $LASTEXITCODE
