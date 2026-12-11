$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$env:NATURE30_SILVER_PASSWORD = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
$result = 0
try {
    docker compose --profile elt-demo run --build --rm pipeline-demo
    $result = $LASTEXITCODE
}
finally {
    docker compose --profile elt-demo stop silver-demo | Out-Null
    Remove-Item Env:NATURE30_SILVER_PASSWORD -ErrorAction SilentlyContinue
}
exit $result
