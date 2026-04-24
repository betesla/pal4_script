$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$gameExe = "I:\Games\PAL4_game\launch.exe"
if (!(Test-Path $gameExe)) {
    throw "launch.exe not found: $gameExe"
}

$sourceTemplate = Join-Path $repoRoot "spec\\real_compile_smoke.cs"
if (!(Test-Path $sourceTemplate)) {
    throw "compile smoke source not found: $sourceTemplate"
}

& (Join-Path $PSScriptRoot "ensure_real_compile_bridge.ps1")

$batchDir = Join-Path $repoRoot ".test_tmp\\real_compile_batch\\restart_failure_smoke_sources"
$resultDir = Join-Path $repoRoot ".test_tmp\\real_compile_batch\\restart_failure_smoke_run"
New-Item -ItemType Directory -Force -Path $batchDir | Out-Null

$brokenPath = Join-Path $batchDir "BrokenAlpha.cs"
$brokenSource = @"
void BrokenAlpha()
{
    if (
}
"@
[System.IO.File]::WriteAllText($brokenPath, $brokenSource, [System.Text.Encoding]::ASCII)

$validPath = Join-Path $batchDir "ValidBeta.cs"
Copy-Item -LiteralPath $sourceTemplate -Destination $validPath -Force

python .\tools\real_compile_batch_verify.py --skip-build --attempt-count 1 --game-exe $gameExe --source-dir $batchDir --script-name "NewGame" --out-dir $resultDir

$summaryPath = Join-Path $resultDir "summary.json"
if (!(Test-Path $summaryPath)) {
    throw "restart failure smoke summary.json not found"
}

$summary = Get-Content $summaryPath -Raw | ConvertFrom-Json
if ($summary.files -ne 2) {
    throw "expected 2 files in restart failure smoke summary"
}

$first = $summary.results[0]
$second = $summary.results[1]
if ($first.source_name -ne "BrokenAlpha.cs" -or $second.source_name -ne "ValidBeta.cs") {
    throw "expected sorted sources BrokenAlpha.cs then ValidBeta.cs"
}
if (-not $first.session_restarted_after_attempt) {
    throw "expected BrokenAlpha failure to trigger session restart"
}
if ($first.pid -eq $second.pid) {
    throw "expected ValidBeta to run in a new launch.exe pid after BrokenAlpha failure"
}
if (-not $second.compile_success) {
    throw "expected ValidBeta to compile successfully after session restart"
}

Write-Output "OK real compile restart-on-failure smoke passed"
