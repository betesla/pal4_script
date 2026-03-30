param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\q09_structured_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$q09Out = Join-Path $outDir "Q09.structured.cs"

$toolOutput = & python .\tools\decompile_csb.py .\datas\Q09.csb --format pal4-structured --out $q09Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q09 pal4-structured failed: $($toolOutput | Out-String)"
}

$content = Get-Content -Raw -LiteralPath $q09Out

if ($content -notmatch 'void func5003\(\)') {
    throw "Q09 should still contain func5003 for the 即墨 trader interaction flow"
}
if (([regex]::Matches($content, 'giWait\(2\.0\);')).Count -lt 3) {
    throw "Q09 func5003 should recover the repeated giWait(2.0) double literals"
}
if ($content -match 'unresolved') {
    throw "Q09 structured output should be free of unresolved markers"
}
if ($content -match '/\* cond \*/') {
    throw "Q09 structured output should be free of placeholder branch conditions"
}
if ($content -match 'unknown') {
    throw "Q09 structured output should be free of unknown placeholders after double-literal recovery"
}

Write-Host "Q09 structured smoke passed."
Write-Host "Output: $q09Out"
