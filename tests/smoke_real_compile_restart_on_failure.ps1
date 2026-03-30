$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$gameExe = "I:\Games\PAL4_game\launch.exe"
if (!(Test-Path $gameExe)) {
    throw "launch.exe not found: $gameExe"
}

$sourceRoot = Join-Path $repoRoot ".test_tmp\\real_compile_batch\\structured_all_attempt2_sources"
if (!(Test-Path (Join-Path $sourceRoot "Q02.cs"))) {
    throw "missing source: Q02.cs"
}
if (!(Test-Path (Join-Path $sourceRoot "Q08.cs"))) {
    throw "missing source: Q08.cs"
}

$buildScript = Join-Path $repoRoot "tools\\build_real_compile_bridge.ps1"
& powershell -ExecutionPolicy Bypass -File $buildScript -OutDir ".test_tmp\\real_compile_bridge\\bin"

$batchDir = Join-Path $repoRoot ".test_tmp\\real_compile_batch\\restart_failure_smoke_sources"
$resultDir = Join-Path $repoRoot ".test_tmp\\real_compile_batch\\restart_failure_smoke_run"
New-Item -ItemType Directory -Force -Path $batchDir | Out-Null
Copy-Item -LiteralPath (Join-Path $sourceRoot "Q02.cs") -Destination (Join-Path $batchDir "Q02.cs") -Force
Copy-Item -LiteralPath (Join-Path $sourceRoot "Q08.cs") -Destination (Join-Path $batchDir "Q08.cs") -Force

python .\tools\real_compile_batch_verify.py --skip-build --attempt-count 1 --game-exe $gameExe --source-dir $batchDir --out-dir $resultDir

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
if ($first.source_name -ne "Q02.cs" -or $second.source_name -ne "Q08.cs") {
    throw "expected sorted sources Q02.cs then Q08.cs"
}
if (-not $first.session_restarted_after_attempt) {
    throw "expected Q02 failure to trigger session restart"
}
if ($first.pid -eq $second.pid) {
    throw "expected Q08 to run in a new launch.exe pid after Q02 failure"
}

Write-Output "OK real compile restart-on-failure smoke passed"
