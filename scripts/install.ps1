$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = 'C:\Program Files\Python313\python.exe'
if (-not (Test-Path $python)) { throw "Python 3.13 not found: $python" }
& $python -m venv (Join-Path $root '.venv')
if ($LASTEXITCODE -ne 0) { throw 'Could not create virtual environment.' }
& (Join-Path $root '.venv\Scripts\python.exe') -m pip install -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'pip install failed. Check proxy settings.' }
Write-Host 'Installation completed.'
