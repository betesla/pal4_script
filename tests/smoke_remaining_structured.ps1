param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\remaining_structured_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$m09Out = Join-Path $outDir "func1001_M09.structured.cs"
$m10Out = Join-Path $outDir "func7005_M10.structured.cs"
$m17Out = Join-Path $outDir "func7001_M17.structured.cs"

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\M09.csb --function-name func1001 --format pal4-structured --out $m09Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M09/func1001 pal4-structured failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name func7005 --format pal4-structured --out $m10Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/func7005 pal4-structured failed: $($toolOutput2 | Out-String)"
}

$toolOutput3 = & python .\tools\decompile_csb.py .\datas\M17.csb --function-name func7001 --format pal4-structured --out $m17Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M17/func7001 pal4-structured failed: $($toolOutput3 | Out-String)"
}

$m09Content = Get-Content -Raw -LiteralPath $m09Out
if ($m09Content -match '/\* cond \*/') {
    throw "M09/func1001 should no longer retain placeholder conditions"
}
if ($m09Content -notmatch 'if \(global_mvar < 90100') {
    throw "M09/func1001 should recover the default-branch gate as global_mvar < 90100"
}

$m10Content = Get-Content -Raw -LiteralPath $m10Out
if ($m10Content -match '/\* cond \*/') {
    throw "M10/func7005 should no longer retain placeholder conditions"
}
if ($m10Content -notmatch 'if \(local_3 < 100\)') {
    throw "M10/func7005 should canonicalize the non-empty branch as local_3 < 100"
}
if ($m10Content -notmatch 'if \(!\(giGetVisibleObject\(local_5\)\)\)') {
    throw "M10/func7005 should preserve the object visibility reset guard"
}

$m17Content = Get-Content -Raw -LiteralPath $m17Out
if ($m17Content -match '/\* cond \*/') {
    throw "M17/func7001 should no longer retain placeholder conditions"
}
if ($m17Content -notmatch 'giSetObjectVisible\("mark02", true\);') {
    throw "M17/func7001 should still expose the mark02 visibility branch"
}
if ($m17Content -notmatch 'giSetObjectVisible\("mark03", true\);') {
    throw "M17/func7001 should still expose the mark03 visibility branch"
}
if ($m17Content -notmatch 'if \(!\(local_12\) && !\(local_7\) && local_5 && local_6\)') {
    throw "M17/func7001 should factor the middle path gate into its own nested if"
}
if ($m17Content -notmatch 'if \(!\(local_13\) && local_10 && local_8 && local_9\)') {
    throw "M17/func7001 should simplify the innermost mark03 gate under the known outer path"
}

Write-Host "Remaining structured smoke passed."
Write-Host "Outputs: $m09Out ; $m10Out ; $m17Out"
