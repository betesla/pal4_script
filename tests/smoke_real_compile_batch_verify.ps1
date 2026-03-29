$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$gameExe = "I:\Games\PAL4_game\launch.exe"
if (!(Test-Path $gameExe)) {
    throw "launch.exe not found: $gameExe"
}

$sourceTemplate = Join-Path $repoRoot ".test_tmp\\real_compile_bridge\\compile_smoke.cs"
if (!(Test-Path $sourceTemplate)) {
    throw "compile smoke source not found: $sourceTemplate"
}

$batchDir = Join-Path $repoRoot ".test_tmp\\real_compile_batch\\smoke_sources"
$resultDir = Join-Path $repoRoot ".test_tmp\\real_compile_batch\\smoke_run"
New-Item -ItemType Directory -Force -Path $batchDir | Out-Null
Copy-Item -LiteralPath $sourceTemplate -Destination (Join-Path $batchDir "BatchAlpha.cs") -Force
Copy-Item -LiteralPath $sourceTemplate -Destination (Join-Path $batchDir "BatchBeta.cs") -Force

python .\tools\real_compile_batch_verify.py --game-exe $gameExe --source-dir $batchDir --script-name "NewGame" --out-dir $resultDir

$summaryPath = Join-Path $resultDir "summary.json"
if (!(Test-Path $summaryPath)) {
    throw "batch summary.json not found"
}

$summary = Get-Content $summaryPath -Raw | ConvertFrom-Json
if ($summary.files -ne 2) {
    throw "expected 2 files in batch summary"
}
if ($summary.failed -ne 0) {
    throw "expected 0 failed files in batch summary"
}
if ($summary.success -ne 2) {
    throw "expected 2 successful files in batch summary"
}

Write-Output "OK real compile batch verify smoke passed"
