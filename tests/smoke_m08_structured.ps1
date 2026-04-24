param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\m08_structured_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$m08Out = Join-Path $outDir "M08.structured.cs"

$toolOutput = & python .\tools\decompile_csb.py .\datas\M08.csb --format pal4-structured --out $m08Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M08 pal4-structured failed: $($toolOutput | Out-String)"
}

$content = Get-Content -Raw -LiteralPath $m08Out

if ($content -match '/\* cond \*/') {
    throw "M08 structured output should not retain placeholder conditions after FCMP_IMM recovery"
}
if ($content -notmatch 'if \(giPlayerCurrentGetPosY\(\) < 130\.0\)') {
    throw "M08 structured output should recover the shared player Y threshold as giPlayerCurrentGetPosY() < 130.0"
}
if ($content -match 'giCameraCtrlYPR\(0\.0,\s*/\* float \*/,\s*0\.0,\s*true\)') {
    throw "M08/func7003 should no longer leave giCameraCtrlYPR pitch as an unresolved /* float */ placeholder"
}
if ($content -notmatch 'giCameraCtrlYPR\(0\.0,\s*.*7\.0.*,\s*0\.0,\s*true\)') {
    throw "M08/func7003 should recover the pitch-adjust expression used by giCameraCtrlYPR"
}
if ($content -match 'unresolved') {
    throw "M08 structured output should be free of unresolved markers"
}

Write-Host "M08 structured smoke passed."
Write-Host "Output: $m08Out"
