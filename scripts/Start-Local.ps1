$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
try {
    $python = $null
    $localPython = Join-Path $root '.venv/Scripts/python.exe'
    if (Test-Path -LiteralPath $localPython) {
        & $localPython -c 'import sys; sys.exit(0 if (3,12) <= sys.version_info[:2] <= (3,13) else 1)' 2>$null
        if ($LASTEXITCODE -eq 0) { $python = $localPython }
    }
    if (!$python -and (Get-Command py -ErrorAction SilentlyContinue)) {
        foreach ($version in @('-3.12', '-3.13')) {
            $ErrorActionPreference = 'Continue'
            $found = & py $version -c 'import sys; print(sys.executable)' 2>$null
            $ErrorActionPreference = 'Stop'
            if ($LASTEXITCODE -eq 0 -and $found -and (Test-Path -LiteralPath ([string]$found))) {
                $python = [string]$found
                break
            }
        }
    }
    if (!$python -and (Get-Command python -ErrorAction SilentlyContinue)) {
        $systemPython = (Get-Command python).Source
        if ($systemPython -notmatch 'WindowsApps') {
            & $systemPython -c 'import sys; sys.exit(0 if (3,12) <= sys.version_info[:2] <= (3,13) else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { $python = $systemPython }
        }
    }
    if (!$python) {
        throw 'Installeer Python 3.12 of 3.13 (inclusief de Python launcher) via https://www.python.org/downloads/windows/ en open BRON opnieuw. De overige instellingen verschijnen daarna in je browser.'
    }
    & $python -B (Join-Path $PSScriptRoot 'local_starter.py')
    if ($LASTEXITCODE -ne 0) { throw 'BRON kon niet starten. Controleer of deze map schrijfbaar is. Bekijk var/local-starter/server.log voor startmeldingen.' }
} catch {
    $message = $_.Exception.Message
    Write-Host $message -ForegroundColor Red
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show($message, 'BRON starten', 'OK', 'Information') | Out-Null
    exit 1
}
