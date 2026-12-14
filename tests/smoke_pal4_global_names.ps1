param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\pal4_global_names_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$m13Func7001 = Join-Path $outDir "M13_func7001.structured.cs"
$m12Func7001 = Join-Path $outDir "M12_func7001.structured.cs"
$m13Func7002 = Join-Path $outDir "M13_func7002.structured.cs"
$m15Func3001 = Join-Path $outDir "M15_func3001.structured.cs"
$q07Func5001 = Join-Path $outDir "Q07_func5001.structured.cs"

$toolOutput0 = & python .\tools\decompile_csb.py .\datas\M13.csb --function-name func7001 --format pal4-structured --out $m13Func7001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M13 func7001 pal4-structured failed: $($toolOutput0 | Out-String)"
}

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\M12.csb --function-name func7001 --format pal4-structured --out $m12Func7001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M12 func7001 pal4-structured failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M13.csb --function-name func7002 --format pal4-structured --out $m13Func7002 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M13 func7002 pal4-structured failed: $($toolOutput2 | Out-String)"
}

$toolOutput3 = & python .\tools\decompile_csb.py .\datas\M15.csb --function-name func3001 --format pal4-structured --out $m15Func3001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M15 func3001 pal4-structured failed: $($toolOutput3 | Out-String)"
}

$toolOutput4 = & python .\tools\decompile_csb.py .\datas\Q07.csb --function-name func5001 --format pal4-structured --out $q07Func5001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q07 func5001 pal4-structured failed: $($toolOutput4 | Out-String)"
}

$content0 = Get-Content -Raw -LiteralPath $m13Func7001
if ($content0 -notmatch 'maze_var3 = giPlayerCurrentGetPosX\(\);') {
    throw "func7001 should recover direct global assignment from giPlayerCurrentGetPosX"
}
if ($content0 -notmatch 'maze_var4 = giPlayerCurrentGetPosY\(\);') {
    throw "func7001 should recover direct global assignment from giPlayerCurrentGetPosY"
}
if ($content0 -notmatch 'maze_var5 = giPlayerCurrentGetPosZ\(\);') {
    throw "func7001 should recover direct global assignment from giPlayerCurrentGetPosZ"
}
if ($content0 -match '/\* int \*/') {
    throw "func7001 should no longer retain int placeholders for maze_var3..maze_var5"
}

$content1 = Get-Content -Raw -LiteralPath $m12Func7001
if ($content1 -notmatch 'if \(maze_var1 == 0\)') {
    throw "func7001 global[-2] should be renamed to maze_var1"
}
if ($content1 -notmatch 'maze_var1 = 1;') {
    throw "func7001 should render named global assignment for maze_var1"
}

$content2 = Get-Content -Raw -LiteralPath $m13Func7002
if ($content2 -notmatch 'giPlayerCurrentSetPos\(maze_var3, maze_var4, maze_var5\);') {
    throw "func7002 should rename global[-4..-6] to maze_var3..maze_var5"
}

$content3 = Get-Content -Raw -LiteralPath $m15Func3001
if ($content3 -notmatch 'if \(var_mo == 0\)') {
    throw "func3001 global[-17] should be renamed to var_mo"
}
if ($content3 -notmatch 'var_mo = 1;') {
    throw "func3001 should render named global assignment for var_mo"
}

$content4 = Get-Content -Raw -LiteralPath $q07Func5001
if ($content4 -notmatch 'if \(var_shop025 != 0\)') {
    throw "func5001 global[-39] should be renamed to var_shop025"
}
if ($content4 -notmatch 'var_shop025 = 2;') {
    throw "func5001 should render named global assignment for var_shop025"
}

Write-Host "PAL4 global variable naming smoke passed."
Write-Host "Outputs: $m13Func7001 ; $m12Func7001 ; $m13Func7002 ; $m15Func3001 ; $q07Func5001"
