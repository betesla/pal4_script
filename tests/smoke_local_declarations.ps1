param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\local_declarations_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$func7005 = Join-Path $outDir "func7005_M10.structured.cs"
$func7001 = Join-Path $outDir "func7001_M17.structured.cs"
$func7006 = Join-Path $outDir "func7006_M10.structured.cs"
$m10InitNear = Join-Path $outDir "M10_1_init.near.cs"

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name func7005 --format pal4-structured --out $func7005 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/func7005 pal4-structured failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M17.csb --function-name func7001 --format pal4-structured --out $func7001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M17/func7001 pal4-structured failed: $($toolOutput2 | Out-String)"
}

$toolOutput3 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name func7006 --format pal4-structured --out $func7006 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/func7006 pal4-structured failed: $($toolOutput3 | Out-String)"
}

$toolOutput4 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name M10_1_init --format pal4-near-source --out $m10InitNear 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/M10_1_init pal4-near-source failed: $($toolOutput4 | Out-String)"
}

$content1 = Get-Content -Raw -LiteralPath $func7005
if ($content1 -notmatch 'string local_1 = "";') {
    throw "M10/func7005 should declare local_1 as string"
}
if ($content1 -notmatch 'int local_3 = 0;') {
    throw "M10/func7005 should declare local_3 as int"
}
if ($content1 -notmatch 'string local_5 = "";') {
    throw "M10/func7005 should declare local_5 as string"
}

$content2 = Get-Content -Raw -LiteralPath $func7001
if ($content2 -notmatch 'bool yellow_ball01_visible = false;') {
    throw "M17/func7001 should declare yellow_ball01_visible as bool"
}
if ($content2 -notmatch 'bool mark03_visible = false;') {
    throw "M17/func7001 should declare mark03_visible as bool"
}

$content3 = Get-Content -Raw -LiteralPath $func7006
if ($content3 -notmatch 'string local_3 = "";') {
    throw "M10/func7006 should declare local_3 as string"
}
if ($content3 -notmatch 'string local_4 = "";') {
    throw "M10/func7006 should declare local_4 as string"
}
if ($content3 -notmatch 'int local_5 = 0;') {
    throw "M10/func7006 should declare local_5 as int"
}

$content4 = Get-Content -Raw -LiteralPath $m10InitNear
if ($content4 -notmatch 'int ui_timer_save_data = 0;') {
    throw "M10/M10_1_init near-source should declare ui_timer_save_data as int"
}

Write-Host "Local declaration smoke passed."
Write-Host "Outputs: $func7005 ; $func7001 ; $func7006 ; $m10InitNear"
