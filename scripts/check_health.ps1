$ErrorActionPreference = 'Stop'
$url = 'http://127.0.0.1:8602/documentassets/_stcore/health'
$result = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 20
if ($result.StatusCode -ne 200 -or $result.Content.Trim() -ne 'ok') { throw "Health check failed: $($result.StatusCode)" }
Write-Host 'Document Assets Search healthy.'
