$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$gameExe = "I:\Games\PAL4_game\launch.exe"
if (!(Test-Path $gameExe)) {
    throw "launch.exe not found: $gameExe"
}

$baselineDir = Join-Path $repoRoot ".test_tmp\\real_compile_compare\\baseline"
$candidateDir = Join-Path $repoRoot ".test_tmp\\real_compile_compare\\candidate"
$outDir = Join-Path $repoRoot ".test_tmp\\real_compile_compare\\run"
New-Item -ItemType Directory -Force -Path $baselineDir | Out-Null
New-Item -ItemType Directory -Force -Path $candidateDir | Out-Null

$buildScript = Join-Path $repoRoot "tools\\build_real_compile_bridge.ps1"
& powershell -ExecutionPolicy Bypass -File $buildScript -OutDir ".test_tmp\\real_compile_bridge\\bin"

$good = @'
void NewGame()
{
    return;
}
'@

$bad = @'
void NewGame()
{
    missing_call();
    return;
}
'@

Set-Content -Path (Join-Path $baselineDir "Alpha.cs") -Value $good -Encoding ascii
Set-Content -Path (Join-Path $baselineDir "Beta.cs") -Value $good -Encoding ascii
Set-Content -Path (Join-Path $candidateDir "Alpha.cs") -Value $good -Encoding ascii
Set-Content -Path (Join-Path $candidateDir "Beta.cs") -Value $bad -Encoding ascii

python .\tools\real_compile_compare.py --skip-build --attempt-count 2 --game-exe $gameExe --candidate-dir $candidateDir --baseline-dir $baselineDir --script-name "NewGame" --out-dir $outDir

$summaryPath = Join-Path $outDir "summary.json"
if (!(Test-Path $summaryPath)) {
    throw "compare summary.json not found"
}

$summary = Get-Content $summaryPath -Raw | ConvertFrom-Json
if ($summary.regressions -ne 1) {
    throw "expected exactly 1 regression"
}
if ($summary.matched_pass -ne 1) {
    throw "expected exactly 1 matched pass"
}

foreach ($field in @("unstable_candidate", "unstable_baseline", "unstable_either")) {
    if ($null -eq $summary.$field) {
        throw "missing compare summary field: $field"
    }
    if ($summary.$field -lt 0) {
        throw "expected non-negative $field"
    }
}

$betaRegression = $summary.regression_items | Where-Object { $_.module_name -eq "Beta" }
if ($null -eq $betaRegression) {
    throw "expected Beta regression item"
}
if ($betaRegression.candidate.attempts_run -ne 2) {
    throw "expected candidate attempts_run=2 for Beta regression"
}
if ($betaRegression.baseline.attempts_run -ne 2) {
    throw "expected baseline attempts_run=2 for Beta regression"
}

Write-Output "OK real compile compare smoke passed"
