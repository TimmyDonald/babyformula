param(
    [switch]$Rebuild,
    [int]$Port = 8899
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Root

if ($Rebuild -or -not (Test-Path -LiteralPath "data/formula.db")) {
    python server/build_db.py
    if ($LASTEXITCODE -ne 0) { throw "Database rebuild failed" }
    python server/gen_standalone.py
    if ($LASTEXITCODE -ne 0) { throw "Offline export failed" }
}

$env:PORT = "$Port"
Write-Host "本地地址：http://127.0.0.1:$Port"
python server/server.py
