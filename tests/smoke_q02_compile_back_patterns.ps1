$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\q02_compile_back_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$q02Func5003 = Join-Path $outDir "func5003_Q02.structured.cs"
$toolOutput = & python .\tools\decompile_csb.py .\datas\Q02.csb --function-name func5003 --format pal4-structured --out $q02Func5003 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q02/func5003 pal4-structured failed: $($toolOutput | Out-String)"
}

$content = Get-Content -Raw -LiteralPath $q02Func5003
if ($content -match 'bool\(giCheckPackProperty\(3020, 5\)\)') {
    throw "Q02/func5003 should no longer emit bool(giCheckPackProperty(...)) in compile-back output"
}
if ($content -match 'local_3\s*=\s*giCheckPackProperty\(3020, 5\);') {
    throw "Q02/func5003 should no longer cache giCheckPackProperty(...) into a local before the condition"
}
if ($content -notmatch 'if \(giCheckPackProperty\(3020, 5\)\)') {
    throw "Q02/func5003 should now lower the reward gate to a direct giCheckPackProperty(...) condition"
}

Write-Host "Q02 compile-back pattern smoke passed."
Write-Host "Output: $q02Func5003"
