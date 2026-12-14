param(
    [switch]$Rebuild
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

if ($Rebuild) {
    & .\build_gcc.ps1
    if ($LASTEXITCODE -ne 0) {
        throw "build_gcc.ps1 failed with exit code $LASTEXITCODE"
    }
}

$outDir = Join-Path $repoRoot ".test_tmp\pal4_near_source_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$outFile = Join-Path $outDir "script.near.cs"
$m10File = Join-Path $outDir "func7002.near.cs"

$toolOutput = & python .\tools\decompile_csb.py .\datas\script.csb --function-name NewGame --format pal4-near-source --trace-max-steps 500 --out $outFile 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py --format pal4-near-source failed: $($toolOutput | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name func7002 --format pal4-near-source --out $m10File 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10 func7002 pal4-near-source failed: $($toolOutput2 | Out-String)"
}

if (-not (Test-Path -LiteralPath $outFile)) {
    throw "near-source output was not written: $outFile"
}

$content = Get-Content -Raw -Encoding UTF8 -LiteralPath $outFile
if ($content -notmatch 'void NewGame\(\)') {
    throw "function header missing"
}
$flashCall = 'giFlashOutBlack\(0\.1(?:00000001)?, true, true\);'
if ($content -notmatch $flashCall) {
    throw "flash call missing"
}
if ($content -notmatch "$flashCall //") {
    throw "flash semantic comment missing"
}
if ($content -notmatch 'giPlayMovie\("1A\.bik"\);') {
    throw "first movie call missing"
}
if ($content -notmatch 'giPlayMovie\("Pal4A\.bik"\);') {
    throw "second movie call missing"
}
if ($content -notmatch 'giArenaLoad\("Q01", "N01", "", true\);') {
    throw "near-source arena load missing"
}
if ($content -notmatch 'giArenaLoad\("Q01", "N01", "", true\); //') {
    throw "near-source arena load semantic comment missing"
}
if ($content -notmatch 'global_mvar = 10100;') {
    throw "global_mvar assignment missing"
}

$m10Content = Get-Content -Raw -Encoding UTF8 -LiteralPath $m10File
if ($m10Content -notmatch 'giGOBMovment\("surface01", 1\.5, 2\.089600086, \(40\.236199999999997 \+ \(40\.0 \* 1\.0\)\), -0\.787800014, false\);') {
    throw "func7002 near-source should preserve the recovered giGOBMovment call after the 0x54 compact-length fix"
}
if ($m10Content -notmatch '(?s)(\w+) = \(99 - maze_var2\);.*?local_9 = func7006\(\1\);') {
    throw "func7002 near-source formatter should consume the number of jars still missing"
}
if ($m10Content -notmatch 'local_7 = "酒仙翁：还少" \+ local_9 \+ "坛酒。";') {
    throw "func7002 near-source string concatenation recovery missing"
}
if ($m10Content -notmatch 'giTalk\("酒仙翁：还少" \+ local_9 \+ "坛酒。", ""\);') {
    throw "func7002 near-source dialogue call recovery missing"
}

Write-Host "PAL4 near-source smoke passed."
Write-Host "Outputs: $outFile ; $m10File"
