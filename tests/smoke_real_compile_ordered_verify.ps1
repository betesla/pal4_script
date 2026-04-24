$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

& (Join-Path $PSScriptRoot "ensure_real_compile_bridge.ps1")

$workDir = Join-Path $repoRoot ".test_tmp\ordered_verify_smoke"
$sourceDir = Join-Path $workDir "source"
$outDir = Join-Path $workDir "out"
New-Item -ItemType Directory -Force -Path $sourceDir | Out-Null
if (Test-Path $outDir) {
    Remove-Item $outDir -Recurse -Force
}

$sourceTemplate = Join-Path $repoRoot "spec\real_compile_smoke.cs"
Copy-Item -LiteralPath $sourceTemplate -Destination (Join-Path $sourceDir "Q02.cs") -Force
Copy-Item -LiteralPath $sourceTemplate -Destination (Join-Path $sourceDir "M01.cs") -Force
Copy-Item -LiteralPath $sourceTemplate -Destination (Join-Path $sourceDir "script.cs") -Force

python .\tools\real_compile_ordered_verify.py --skip-build --attempt-count 1 --game-exe I:\Games\PAL4_game\launch.exe --source-dir $sourceDir --out-dir $outDir

$summaryPath = Join-Path $outDir "summary.json"
if (!(Test-Path $summaryPath)) {
    throw "ordered verify summary.json not found"
}

$summary = Get-Content $summaryPath -Raw | ConvertFrom-Json
if ($summary.files -ne 3) {
    throw "expected 3 files in ordered verify summary"
}
if ($summary.failed -ne 0) {
    throw "expected ordered verify smoke to have 0 failed files"
}
if ($summary.selected_files[0] -ne "M01.cs" -or $summary.selected_files[1] -ne "Q02.cs" -or $summary.selected_files[2] -ne "script.cs") {
    throw "expected paired-mq order M01.cs, Q02.cs, script.cs"
}

Write-Output "OK real compile ordered verify smoke passed"
