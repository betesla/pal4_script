param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\fp_value_flow_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$m08Out = Join-Path $outDir "M08.structured.cs"
$m10Out = Join-Path $outDir "M10_func7002.structured.cs"

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\M08.csb --function-name func7003 --format pal4-structured --out $m08Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M08/func7003 pal4-structured failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name func7002 --format pal4-structured --out $m10Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/func7002 pal4-structured failed: $($toolOutput2 | Out-String)"
}

$m08Content = Get-Content -Raw -LiteralPath $m08Out
if ($m08Content -match 'giCameraCtrlYPR\(0\.0,\s*/\* float \*/,\s*0\.0,\s*true\)') {
    throw "M08/func7003 should no longer leave giCameraCtrlYPR pitch as an unresolved float placeholder"
}
if ($m08Content -notmatch 'giCameraCtrlYPR\(0\.0,\s*\(camera_pitch - 7\.0\),\s*0\.0,\s*true\)') {
    throw "M08/func7003 should recover the camera pitch adjustment expression"
}

$m10Content = Get-Content -Raw -LiteralPath $m10Out
if ($m10Content -match '1065353216') {
    throw "M10/func7002 should not regress to raw float bit-pattern literals after 0x54 value-flow recovery"
}
if ($m10Content -match '/\* float \*/') {
    throw "M10/func7002 should not contain unresolved float placeholders"
}
if ($m10Content -notmatch 'giGOBMovment\("surface01", 1\.5, 2\.089600086,') {
    throw "M10/func7002 should still recover giGOBMovment after float value-flow changes"
}
if ($m10Content -notmatch 'giGOBScale\("surface01",') {
    throw "M10/func7002 should still recover giGOBScale after float value-flow changes"
}

Write-Host "Float value-flow smoke passed."
Write-Host "Outputs: $m08Out ; $m10Out"
