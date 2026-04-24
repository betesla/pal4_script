$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\bool_condition_rewrites_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$m02Out = Join-Path $outDir "M02.structured.cs"
$q03Out = Join-Path $outDir "Q03.structured.cs"
$q09Out = Join-Path $outDir "Q09.structured.cs"

$m02Run = & python .\tools\decompile_csb.py .\datas\M02.csb --format pal4-structured --out $m02Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M02 failed: $($m02Run | Out-String)"
}
$q03Run = & python .\tools\decompile_csb.py .\datas\Q03.csb --format pal4-structured --out $q03Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q03 failed: $($q03Run | Out-String)"
}
$q09Run = & python .\tools\decompile_csb.py .\datas\Q09.csb --format pal4-structured --out $q09Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q09 failed: $($q09Run | Out-String)"
}

$m02Content = Get-Content -Raw -LiteralPath $m02Out
if ($m02Content -match 'bool\(ucmp\(') {
    throw "M02 structured output should no longer emit bool(ucmp(...))"
}
if ($m02Content -match '!\(ucmp\(') {
    throw "M02 structured output should no longer emit !(ucmp(...)) directly"
}
if ($m02Content -notmatch 'if \((global_mvar == 160400 \|\| global_mvar < 90100|global_mvar < 90100 \|\| global_mvar == 160400)') {
    throw "M02 structured output should rewrite !(bool(ucmp(...))) into an explicit equality condition"
}

$q03Content = Get-Content -Raw -LiteralPath $q03Out
if ($q03Content -match 'cmp\(bool\(') {
    throw "Q03 structured output should no longer emit cmp(bool(...), bool(...))"
}
if ($q03Content -match 'bool\(giCheckPackProperty') {
    throw "Q03 structured output should no longer emit bool(giCheckPackProperty(...))"
}
if ($q03Content -match '== bool\(1\)') {
    throw "Q03 structured output should no longer compare against bool(1)"
}

$q09Content = Get-Content -Raw -LiteralPath $q09Out
if ($q09Content -match '!= bool\(1\)') {
    throw "Q09 structured output should no longer compare directly against bool(1)"
}
if ($q09Content -notmatch 'if \(!giCheckPackProperty\(3255, 1\)\)') {
    throw "Q09 structured output should lower != bool(1) to a negated direct condition"
}

if ($q03Content -match '-2e-06') {
    throw "Q03 structured output should no longer emit scientific-notation float literals"
}

Write-Host "Bool condition rewrite smoke passed."
Write-Host "Outputs: $m02Out ; $q03Out ; $q09Out"
