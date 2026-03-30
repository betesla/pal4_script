param(
    [switch]$Rebuild
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

if ($Rebuild) {
    & .\build_gcc.ps1
    if ($LASTEXITCODE -ne 0) {
        throw "build_gcc.ps1 failed with exit code $LASTEXITCODE"
    }
}

$outDir = Join-Path $repoRoot ".test_tmp\m01_near_source_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$outFile = Join-Path $outDir "func2001.near.cs"

$toolOutput = & python .\tools\decompile_csb.py .\datas\M01.csb --function-name func2001 --format pal4-near-source --out $outFile 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M01 func2001 near-source failed: $($toolOutput | Out-String)"
}

if (-not (Test-Path -LiteralPath $outFile)) {
    throw "M01 near-source output was not written: $outFile"
}

$content = Get-Content -Raw -LiteralPath $outFile
if ($content -notmatch 'giCameraPrepare\("MC001"\);') {
    throw "camera prepare string recovery missing"
}
if ($content -notmatch 'giPlayerDoAction\(0, "J13", -1, false\);') {
    throw "player action string recovery missing"
}
if ($content -notmatch 'giSetPortrait\("101C", false\);') {
    throw "portrait string recovery missing"
}
if ($content -notmatch 'giTalk\("云天河') {
    throw "dialogue order recovery missing"
}
if ($content -notmatch '"40029"\);') {
    throw "dialogue id recovery missing"
}

Write-Host "M01 near-source smoke passed."
Write-Host "Output: $outFile"
