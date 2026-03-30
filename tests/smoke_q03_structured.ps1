param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\q03_structured_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$q03Out = Join-Path $outDir "Q03.structured.cs"

$toolOutput = & python .\tools\decompile_csb.py .\datas\Q03.csb --format pal4-structured --out $q03Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q03 pal4-structured failed: $($toolOutput | Out-String)"
}

$content = Get-Content -Raw -LiteralPath $q03Out

if ($content -notmatch 'void func1007\(\)') {
    throw "Q03 should still contain func1007 scene-entry routing"
}
if ($content -notmatch 'void func3001\(\)') {
    throw "Q03 should still contain func3001 scripted cutscene body"
}
if ($content -notmatch 'global_mvar < 100200 && global_mvar >= 100100') {
    throw "Q03 func1007 should expose the simplified entry routing condition"
}
if ($content -notmatch 'global_mvar < 90100') {
    throw "Q03 func1007 should keep the low-range entrance branch"
}
if ($content -notmatch 'global_mvar >= 101501') {
    throw "Q03 func1007 should keep the late-story entrance branch"
}
if ($content -notmatch 'ucmp\(var_zhu, 0\)') {
    throw "Q03 func1007 should keep the var_zhu branch guard"
}
if ($content -notmatch '!\(ucmp\(var_zhu, 0\)\)') {
    throw "Q03 func3001 should expose the recovered cutscene trigger range"
}
if ($content -notmatch 'global_mvar < 100100 && global_mvar >= 90100') {
    throw "Q03 func3001 should expose the first recovered cutscene trigger range"
}
if ($content -notmatch 'global_mvar <= 101500 && global_mvar >= 100200') {
    throw "Q03 func3001 should expose the second recovered cutscene trigger range"
}
if ($content -match 'unresolved') {
    throw "Q03 structured output should be free of unresolved markers"
}
if ($content -match '/\* cond \*/') {
    throw "Q03 structured output should be free of placeholder branch conditions"
}

Write-Host "Q03 structured smoke passed."
Write-Host "Output: $q03Out"
