param([Parameter(Mandatory)][string]$Configuration,[string]$Origin,[switch]$CheckCredentialOnly)
$ErrorActionPreference = 'Stop'
$config = Get-Content -LiteralPath $Configuration -Raw | ConvertFrom-Json
if ($config.account_id -notmatch '^[a-f0-9]{32}$' -or $config.worker_name -notmatch '^[a-z0-9-]+$') { throw 'Invalid Worker configuration.' }
if (!$CheckCredentialOnly -and $Origin -notmatch '^https://[a-z0-9-]+\.trycloudflare\.com$') { throw 'Invalid tunnel origin.' }
$secure = Get-Content -LiteralPath $config.worker_token_file -Raw | ConvertTo-SecureString
$token = [Net.NetworkCredential]::new('', $secure).Password
$headers = @{Authorization='Bearer '+$token}
$endpoint = 'https://api.cloudflare.com/client/v4/accounts/{0}/workers/scripts/{1}/settings' -f $config.account_id,$config.worker_name
try {
    $current = Invoke-RestMethod -Uri $endpoint -Headers $headers -TimeoutSec 30
    if (!$current.success) { throw 'Read failed' }
    if ($CheckCredentialOnly) { return }
    $bindings = @($current.result.bindings | Where-Object { $null -ne $_ })
    if (@($bindings | Where-Object type -ne 'plain_text').Count) { throw 'Unexpected binding type' }
    $old = @($bindings | Where-Object name -eq 'BRON_ORIGIN')
    if ($old.Count -eq 1 -and $old[0].text -eq $Origin) { Write-Output 'Cloudflare already points to this verified tunnel.'; return }
    $updated = @($bindings | Where-Object name -ne 'BRON_ORIGIN') + @(@{type='plain_text';name='BRON_ORIGIN';text=$Origin})
    $settings = @{bindings=$updated;annotations=@{'workers/message'='BRON 3.5: verified authenticated origin'}} | ConvertTo-Json -Depth 20 -Compress
    $result = Invoke-RestMethod -Uri $endpoint -Method Patch -Headers $headers -Form @{settings=$settings} -TimeoutSec 45
    if (!$result.success) { throw 'Update failed' }
    $verified = Invoke-RestMethod -Uri $endpoint -Headers $headers -TimeoutSec 30
    $actual = @($verified.result.bindings | Where-Object name -eq 'BRON_ORIGIN')
    if (!$verified.success -or $actual.Count -ne 1 -or $actual[0].text -ne $Origin) { throw 'Readback failed' }
    $record = @{version='3.5.0';public_url=('https://'+$config.public_hostname+'/webui/');origin=$Origin;previous_origin=if($old.Count){$old[0].text}else{$null};verified_at=[DateTime]::UtcNow.ToString('o')}
    $record | ConvertTo-Json | Set-Content -LiteralPath (Join-Path (Split-Path $PSScriptRoot) 'var/logs/demo-deployment.json')
    Write-Output 'Cloudflare origin updated and read back successfully.'
} catch { throw 'Cloudflare update failed. Check connectivity and the scoped Worker credential; no success is assumed.' }
finally { $headers.Clear();$token=$null;$secure.Dispose() }
