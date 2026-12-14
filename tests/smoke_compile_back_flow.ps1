param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\compile_back_flow_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$func7002 = Join-Path $outDir "func7002_M10.structured.cs"
$m10InitNear = Join-Path $outDir "M10_1_init.near.cs"
$q09Func5003 = Join-Path $outDir "func5003_Q09.structured.cs"

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name func7002 --format pal4-structured --out $func7002 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/func7002 pal4-structured failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name M10_1_init --format pal4-near-source --out $m10InitNear 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/M10_1_init pal4-near-source failed: $($toolOutput2 | Out-String)"
}

$toolOutput3 = & python .\tools\decompile_csb.py .\datas\Q09.csb --function-name func5003 --format pal4-structured --out $q09Func5003 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q09/func5003 pal4-structured failed: $($toolOutput3 | Out-String)"
}

$content1 = Get-Content -Raw -LiteralPath $func7002
if ($content1 -match '/\* bool \*/') {
    throw "M10/func7002 should no longer retain the giGOBMovment bool placeholder"
}
if ($content1 -notmatch 'giGOBMovment\("surface01", 1\.5, 2\.089600086, \(40\.236199999999997 \+ \(40\.0 \* 1\.0\)\), -0\.787800014, false\);') {
    throw "M10/func7002 should recover the full giGOBMovment call after the 0x54 compact-length fix"
}
if ($content1 -notmatch 'giGOBScale\("surface01", \(0\.98 \+ \(0\.14 \* 1\.0\)\), 1\.5, true\);') {
    throw "M10/func7002 should recover the paired giGOBScale call after the 0x54 compact-length fix"
}
if ($content1 -notmatch 'if \(maze_var2 < 99\)') {
    throw "M10/func7002 should recover the maze_var2 branch after the 0x54 compact-length fix"
}

$content2 = Get-Content -Raw -LiteralPath $m10InitNear
if ($content2 -notmatch 'ui_timer_save_data = giUiTimerGetSaveData\(\);') {
    throw "M10/M10_1_init near-source should recover the semanticized native return-value assignment"
}
if ($content2 -notmatch 'giStartUiTimer\(ui_timer_save_data, "func2004"\);') {
    throw "M10/M10_1_init near-source should reuse the semanticized local in giStartUiTimer"
}

$content3 = Get-Content -Raw -LiteralPath $q09Func5003
if ($content3 -notmatch 'giWait\(2\.0\);') {
    throw "Q09/func5003 should still preserve the recovered double-literal waits"
}

Write-Host "Compile-back flow smoke passed."
Write-Host "Outputs: $func7002 ; $m10InitNear ; $q09Func5003"
