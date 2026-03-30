param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\local_semantics_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$m10InitNear = Join-Path $outDir "M10_1_init.near.cs"
$m17Func7001 = Join-Path $outDir "func7001_M17.structured.cs"
$m08Func7001 = Join-Path $outDir "func7001_M08.structured.cs"
$m10Func2004 = Join-Path $outDir "func2004_M10.structured.cs"
$m01Func4030 = Join-Path $outDir "func4030_M01.structured.cs"
$m02Structured = Join-Path $outDir "M02.structured.cs"
$q04Structured = Join-Path $outDir "Q04.structured.cs"

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name M10_1_init --format pal4-near-source --out $m10InitNear 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/M10_1_init pal4-near-source failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M17.csb --function-name func7001 --format pal4-structured --out $m17Func7001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M17/func7001 pal4-structured failed: $($toolOutput2 | Out-String)"
}

$toolOutput3 = & python .\tools\decompile_csb.py .\datas\M08.csb --function-name func7001 --format pal4-structured --out $m08Func7001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M08/func7001 pal4-structured failed: $($toolOutput3 | Out-String)"
}

$toolOutput4 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name func2004 --format pal4-structured --out $m10Func2004 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/func2004 pal4-structured failed: $($toolOutput4 | Out-String)"
}

$toolOutput5 = & python .\tools\decompile_csb.py .\datas\M01.csb --function-name func4030 --format pal4-structured --out $m01Func4030 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M01/func4030 pal4-structured failed: $($toolOutput5 | Out-String)"
}

$toolOutput6 = & python .\tools\decompile_csb.py .\datas\M02.csb --format pal4-structured --out $m02Structured 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M02 pal4-structured failed: $($toolOutput6 | Out-String)"
}

$toolOutput7 = & python .\tools\decompile_csb.py .\datas\Q04.csb --format pal4-structured --out $q04Structured 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q04 pal4-structured failed: $($toolOutput7 | Out-String)"
}

$content1 = Get-Content -Raw -LiteralPath $m10InitNear
if ($content1 -notmatch 'int ui_timer_save_data = 0;') {
    throw "M10/M10_1_init should semanticize the UI timer local declaration"
}
if ($content1 -notmatch 'ui_timer_save_data = giUiTimerGetSaveData\(\);') {
    throw "M10/M10_1_init should semanticize the UI timer getter assignment"
}
if ($content1 -notmatch 'giStartUiTimer\(ui_timer_save_data, "func2004"\);') {
    throw "M10/M10_1_init should reuse the semanticized UI timer local"
}
if ($content1 -match '\blocal_2\b') {
    throw "M10/M10_1_init should no longer expose local_2 after semanticization"
}

$content2 = Get-Content -Raw -LiteralPath $m17Func7001
if ($content2 -notmatch 'bool yellow_ball01_visible = false;') {
    throw "M17/func7001 should semanticize yellowBall01 visibility"
}
if ($content2 -notmatch 'bool mark03_visible = false;') {
    throw "M17/func7001 should semanticize mark03 visibility"
}
if ($content2 -notmatch 'yellow_ball01_visible = giGetVisibleObject\("yellowBall01"\);') {
    throw "M17/func7001 should semanticize yellowBall01 getter assignment"
}
if ($content2 -notmatch 'mark03_visible = giGetVisibleObject\("mark03"\);') {
    throw "M17/func7001 should semanticize mark03 getter assignment"
}
if ($content2 -match '\blocal_2\b' -or $content2 -match '\blocal_13\b') {
    throw "M17/func7001 should no longer expose the original local visibility slots"
}

$content3 = Get-Content -Raw -LiteralPath $m08Func7001
if ($content3 -notmatch 'bool has_property_3121 = false;') {
    throw "M08/func7001 should semanticize giCheckPackProperty into has_property_3121"
}
if ($content3 -notmatch 'has_property_3121 = giCheckPackProperty\(3121, 1\);') {
    throw "M08/func7001 should reuse the semanticized pack-property name"
}

$content4 = Get-Content -Raw -LiteralPath $m10Func2004
if ($content4 -notmatch 'int property_3253_count = 0;') {
    throw "M10/func2004 should semanticize giGetPropertyNumb into property_3253_count"
}
if ($content4 -notmatch 'property_3253_count = giGetPropertyNumb\(3253\);') {
    throw "M10/func2004 should assign giGetPropertyNumb into property_3253_count"
}
if ($content4 -notmatch 'giDelProperty\(3253, property_3253_count, false\);') {
    throw "M10/func2004 should reuse property_3253_count in giDelProperty"
}

$content5 = Get-Content -Raw -LiteralPath $m01Func4030
if ($content5 -notmatch 'int random_1_5 = 0;') {
    throw "M01/func4030 should semanticize giGetRandnum(1, 5) into random_1_5"
}
if ($content5 -notmatch 'random_1_5 = giGetRandnum\(1, 5\);') {
    throw "M01/func4030 should assign giGetRandnum(1, 5) into random_1_5"
}

$content6 = Get-Content -Raw -LiteralPath $m02Structured
if ($content6 -notmatch 'int select_dialog_last_select = 0;') {
    throw "M02 should semanticize giSelectDialogGetLastSelect into select_dialog_last_select"
}
if ($content6 -notmatch 'int leader_player_id = 0;') {
    throw "M02 should semanticize giPlayerGetLeader into leader_player_id"
}
if ($content6 -notmatch 'leader_player_id = giPlayerGetLeader\(\);') {
    throw "M02 should assign giPlayerGetLeader into leader_player_id"
}

$content7 = Get-Content -Raw -LiteralPath $q04Structured
if ($content7 -notmatch 'bool has_equipment_3577_in_inventory = false;') {
    throw "Q04 should semanticize giCheckEquipInInventory into has_equipment_3577_in_inventory"
}
if ($content7 -notmatch 'has_equipment_3577_in_inventory = giCheckEquipInInventory\(3577\);') {
    throw "Q04 should assign giCheckEquipInInventory into has_equipment_3577_in_inventory"
}

Write-Host "Local semantic alias smoke passed."
Write-Host "Outputs: $m10InitNear ; $m17Func7001 ; $m08Func7001 ; $m10Func2004 ; $m01Func4030 ; $m02Structured ; $q04Structured"
