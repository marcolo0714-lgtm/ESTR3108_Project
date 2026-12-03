$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
python -m trading_lab.runner run
if ($LASTEXITCODE -ne 0) {
    $experimentRunId = (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'experiment.json') -Raw | ConvertFrom-Json).run_id
    Write-Host "Experiment stopped. See runs/$experimentRunId/status.json. No website has been generated."
    exit $LASTEXITCODE
}
Write-Host 'Real experiment completed. Saved results are ready for website implementation.'
