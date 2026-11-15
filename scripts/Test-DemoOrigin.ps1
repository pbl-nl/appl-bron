function Test-DemoOrigin {
    param([Parameter(Mandatory)][string]$Origin)
    if ($Origin -notmatch '^https://[a-z0-9-]+\.trycloudflare\.com$') { return $false }
    try {
        $health=Invoke-RestMethod ($Origin+'/health') -TimeoutSec 5
        $identity=Invoke-WebRequest ($Origin+'/api/me') -SkipHttpErrorCheck -TimeoutSec 5
        return ($health.version -eq '4.3.1' -and $health.status -eq 'healthy' -and $identity.StatusCode -eq 401)
    } catch {
        # Some local DNS resolvers cache NXDOMAIN for a newly created tunnel.
        # Query Cloudflare DNS over HTTPS and retain hostname/TLS verification;
        # do not change system DNS, the hosts file or certificate settings.
        try {
            $hostname=([Uri]$Origin).DnsSafeHost
            $dns=Invoke-RestMethod ('https://cloudflare-dns.com/dns-query?name='+$hostname+'&type=A') -Headers @{Accept='application/dns-json'} -TimeoutSec 10
            $address=@($dns.Answer | Where-Object { $_.type -eq 1 -and $_.name -eq $hostname -and $_.data -match '^\d{1,3}(\.\d{1,3}){3}$' }) | Select-Object -First 1
            if ($dns.Status -ne 0 -or !$address) { return $false }
            $resolve=$hostname+':443:'+$address.data
            $body=& curl.exe --silent --show-error --max-time 10 --resolve $resolve --fail ($Origin+'/health') 2>$null
            if ($LASTEXITCODE -ne 0) { return $false }
            $health=($body -join "`n") | ConvertFrom-Json
            $status=& curl.exe --silent --show-error --max-time 10 --resolve $resolve --output NUL --write-out '%{http_code}' ($Origin+'/api/me') 2>$null
            return ($LASTEXITCODE -eq 0 -and $health.version -eq '4.3.1' -and $health.status -eq 'healthy' -and $status -eq '401')
        } catch { return $false }
    }
}
