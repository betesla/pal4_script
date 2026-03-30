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

$buildScript = Join-Path $repoRoot "tools\\build_real_compile_bridge.ps1"
& powershell -ExecutionPolicy Bypass -File $buildScript -OutDir ".test_tmp\\real_compile_bridge\\bin"

$batchDir = Join-Path $repoRoot ".test_tmp\\real_compile_batch\\smoke_sources"
$resultDir = Join-Path $repoRoot ".test_tmp\\real_compile_batch\\smoke_run"
New-Item -ItemType Directory -Force -Path $batchDir | Out-Null
Copy-Item -LiteralPath $sourceTemplate -Destination (Join-Path $batchDir "BatchAlpha.cs") -Force
Copy-Item -LiteralPath $sourceTemplate -Destination (Join-Path $batchDir "BatchBeta.cs") -Force
Copy-Item -LiteralPath $sourceTemplate -Destination (Join-Path $batchDir "BatchGamma.cs") -Force

python .\tools\real_compile_batch_verify.py --skip-build --attempt-count 2 --game-exe $gameExe --source-dir $batchDir --script-name "NewGame" --offset 1 --limit 2 --out-dir $resultDir

$summaryPath = Join-Path $resultDir "summary.json"
if (!(Test-Path $summaryPath)) {
    throw "batch summary.json not found"
}

$summary = Get-Content $summaryPath -Raw | ConvertFrom-Json
if ($summary.files -ne 2) {
    throw "expected 2 files in batch summary"
}
if ($summary.offset -ne 1) {
    throw "expected offset=1 in batch summary"
}
if ($summary.limit -ne 2) {
    throw "expected limit=2 in batch summary"
}
if ($summary.failed -ne 0) {
    throw "expected 0 failed files in batch summary"
}
if ($summary.success -ne 2) {
    throw "expected 2 successful files in batch summary"
}
if ($summary.unstable -ne 0) {
    throw "expected 0 unstable files in batch summary"
}
if ($summary.selected_files.Count -ne 2) {
    throw "expected 2 selected_files entries in batch summary"
}
if ($summary.selected_files[0] -ne "BatchBeta.cs" -or $summary.selected_files[1] -ne "BatchGamma.cs") {
    throw "expected offset/limit to select BatchBeta.cs and BatchGamma.cs"
}

foreach ($item in $summary.results) {
    if ($item.attempts_run -ne 2) {
        throw "expected attempts_run=2 for $($item.source_name)"
    }
    if ($item.compile_success_count -ne 2) {
        throw "expected compile_success_count=2 for $($item.source_name)"
    }
    if ($item.compile_failure_count -ne 0) {
        throw "expected compile_failure_count=0 for $($item.source_name)"
    }
    if ($item.request_id -le 0) {
        throw "expected positive request_id for $($item.source_name)"
    }
}

$pidCount = ($summary.results | Select-Object -ExpandProperty pid | Select-Object -Unique | Measure-Object).Count
if ($pidCount -ne 1) {
    throw "expected exactly one reused launch.exe pid in batch smoke"
}

Write-Output "OK real compile batch verify smoke passed"
