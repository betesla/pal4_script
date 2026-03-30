param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$smokeDataDir = Join-Path $repoRoot ".test_tmp\batch_smoke_datas"
$outDir = Join-Path $repoRoot ".test_tmp\batch_smoke_structured"

Remove-Item -LiteralPath $smokeDataDir -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $outDir -Recurse -Force -ErrorAction SilentlyContinue

New-Item -ItemType Directory -Force -Path $smokeDataDir | Out-Null
Copy-Item -LiteralPath (Join-Path $repoRoot "datas\script.csb") -Destination (Join-Path $smokeDataDir "script.csb")
Copy-Item -LiteralPath (Join-Path $repoRoot "datas\M15.csb") -Destination (Join-Path $smokeDataDir "M15.csb")

$toolOutput = & python .\tools\decompile_all_csb.py --format pal4-structured --data-dir $smokeDataDir --out-dir $outDir 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_all_csb.py batch smoke failed: $($toolOutput | Out-String)"
}

$summaryPath = Join-Path $outDir "SUMMARY.md"
$summaryJsonPath = Join-Path $outDir "SUMMARY.json"
$scriptOut = Join-Path $outDir "script.structured.cs"
$m15Out = Join-Path $outDir "M15.structured.cs"

if (-not (Test-Path -LiteralPath $summaryPath)) {
    throw "batch smoke summary missing: $summaryPath"
}
if (-not (Test-Path -LiteralPath $summaryJsonPath)) {
    throw "batch smoke summary json missing: $summaryJsonPath"
}
if (-not (Test-Path -LiteralPath $scriptOut)) {
    throw "batch smoke script output missing: $scriptOut"
}
if (-not (Test-Path -LiteralPath $m15Out)) {
    throw "batch smoke M15 output missing: $m15Out"
}

$summary = Get-Content -Raw -LiteralPath $summaryPath
if ($summary -notmatch '- success: 2') {
    throw "batch smoke summary success count incorrect"
}
if ($summary -notmatch '- failed: 0') {
    throw "batch smoke summary failed count incorrect"
}

$summaryRows = Get-Content -Raw -LiteralPath $summaryJsonPath | ConvertFrom-Json
if (($summaryRows | Where-Object { -not $_.ok }).Count -ne 0) {
    throw "batch smoke summary json still reports failed rows"
}

$scriptContent = Get-Content -Raw -LiteralPath $scriptOut
if ($scriptContent -notmatch 'void NewGame\(\)') {
    throw "batch smoke script output missing NewGame signature"
}

$m15Content = Get-Content -Raw -LiteralPath $m15Out
if ($m15Content -notmatch 'void func7021\(int arg0, int arg1, int arg2, int arg3, int arg4, int arg5, int arg6, int arg7, int arg8, int arg9\)') {
    throw "batch smoke M15 output missing typed signature"
}

Write-Host "PAL4 batch decompile smoke passed."
Write-Host "Outputs: $scriptOut ; $m15Out"
