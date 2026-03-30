param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\q02_structured_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$q02Out = Join-Path $outDir "Q02.structured.cs"

$toolOutput = & python .\tools\decompile_csb.py .\datas\Q02.csb --format pal4-structured --out $q02Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q02 pal4-structured failed: $($toolOutput | Out-String)"
}

$content = Get-Content -Raw -LiteralPath $q02Out

if ($content -notmatch 'void func1014\(\)\s*\{\s*\}') {
    throw "func1014 should now be recognized as an empty compiled function"
}
if ($content -notmatch 'void func1017\(\)') {
    throw "Q02 should still contain func1017 for entrance routing"
}
if ($content -notmatch 'func4100\(\);') {
    throw "Q02 func1017 should keep the scripted fallback path"
}
if ($content -notmatch 'var_shop032 = 1;') {
    throw "Q02 should render named global assignment for var_shop032"
}
if ($content -notmatch 'var_shop035 = 3;') {
    throw "Q02 should render named global assignment for var_shop035 reward state"
}
if ($content -notmatch 'var_shop035 = 1;') {
    throw "Q02 should render named global assignment for var_shop035 quest accept state"
}
if ($content -notmatch 'var_shop005 = 2;') {
    throw "Q02 should render named global assignment for var_shop005 reward state"
}
if ($content -notmatch 'var_shop005 = 1;') {
    throw "Q02 should render named global assignment for var_shop005 quest accept state"
}
if ($content -match 'unresolved') {
    throw "Q02 structured output should be free of unresolved markers"
}
if ($content -match '/\* cond \*/') {
    throw "Q02 structured output should be free of placeholder branch conditions"
}

Write-Host "Q02 structured smoke passed."
Write-Host "Output: $q02Out"
