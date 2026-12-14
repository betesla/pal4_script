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

$outDir = Join-Path $repoRoot ".test_tmp\pal4_structured_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$m01Init = Join-Path $outDir "M01_1_init.structured.cs"
$func2001 = Join-Path $outDir "func2001.structured.cs"
$func9001 = Join-Path $outDir "func9001.structured.cs"
$func2004 = Join-Path $outDir "func2004.structured.cs"
$func1083 = Join-Path $outDir "func1083.structured.cs"
$q01Init = Join-Path $outDir "Q01_N01_init.structured.cs"
$func7022 = Join-Path $outDir "func7022.structured.cs"
$q01Music = Join-Path $outDir "Q01_MUSIC.structured.cs"
$func7021 = Join-Path $outDir "func7021.structured.cs"
$func7006 = Join-Path $outDir "func7006.structured.cs"

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\M01.csb --function-name M01_1_init --format pal4-structured --out $m01Init 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M01_1_init pal4-structured failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M01.csb --function-name func2001 --format pal4-structured --out $func2001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py func2001 pal4-structured failed: $($toolOutput2 | Out-String)"
}

$toolOutput3 = & python .\tools\decompile_csb.py .\datas\M01.csb --function-name func9001 --format pal4-structured --out $func9001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py func9001 pal4-structured failed: $($toolOutput3 | Out-String)"
}

$toolOutput4 = & python .\tools\decompile_csb.py .\datas\M01.csb --function-name func2004 --format pal4-structured --out $func2004 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py func2004 pal4-structured failed: $($toolOutput4 | Out-String)"
}

$toolOutput5 = & python .\tools\decompile_csb.py .\datas\Q06.csb --function-name func1083 --format pal4-structured --out $func1083 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py func1083 pal4-structured failed: $($toolOutput5 | Out-String)"
}

$toolOutput6 = & python .\tools\decompile_csb.py .\datas\Q01.csb --function-name Q01_N01_init --format pal4-structured --out $q01Init 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q01_N01_init pal4-structured failed: $($toolOutput6 | Out-String)"
}

$toolOutput7 = & python .\tools\decompile_csb.py .\datas\M15.csb --function-name func7022 --format pal4-structured --out $func7022 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py func7022 pal4-structured failed: $($toolOutput7 | Out-String)"
}

$toolOutput8 = & python .\tools\decompile_csb.py .\datas\Music.csb --function-name Q01_MUSIC --format pal4-structured --out $q01Music 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q01_MUSIC pal4-structured failed: $($toolOutput8 | Out-String)"
}

$toolOutput9 = & python .\tools\decompile_csb.py .\datas\M15.csb --function-name func7021 --format pal4-structured --out $func7021 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py func7021 pal4-structured failed: $($toolOutput9 | Out-String)"
}

$toolOutput10 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name func7006 --format pal4-structured --out $func7006 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py func7006 pal4-structured failed: $($toolOutput10 | Out-String)"
}

$content1 = Get-Content -Raw -LiteralPath $m01Init
if ($content1 -notmatch 'if \(global_mvar == 10300') {
    throw "M01_1_init first structured if missing"
}
if ($content1 -notmatch 'if \(global_mvar != 11100') {
    throw "M01_1_init structured if-else condition missing"
}
if ($content1 -notmatch '10300') {
    throw "M01_1_init structured story code annotation missing"
}
if ($content1 -notmatch 'else') {
    throw "M01_1_init else block missing"
}

$content2 = Get-Content -Raw -LiteralPath $func2001
if ($content2 -notmatch 'if \(global_mvar == 10300') {
    throw "func2001 structured entry if missing"
}
if ($content2 -notmatch 'giTalk\(') {
    throw "func2001 structured dialogue body missing"
}

$content3 = Get-Content -Raw -LiteralPath $func9001
if ($content3 -notmatch 'while \(local_3 <= 99\)') {
    throw "func9001 structured loop missing"
}
if ($content3 -notmatch 'if \(local_3 >= 10\)') {
    throw "func9001 nested if missing"
}

$content4 = Get-Content -Raw -LiteralPath $func2004
if ($content4 -notmatch 'while \(!giCheckMagicMastered\(\)\)' -and $content4 -notmatch 'while \(!\(giCheckMagicMastered\(\)\)\)') {
    throw "func2004 call-driven loop missing"
}
if ($content4 -notmatch 'giTalk\(.*"40168"\);') {
    throw "func2004 loop body missing"
}

$content5 = Get-Content -Raw -LiteralPath $func1083
if ($content5 -notmatch 'switch \(local_2\)') {
    throw "func1083 switch missing"
}
if ($content5 -notmatch 'case 1:') {
    throw "func1083 case 1 missing"
}
if ($content5 -notmatch 'case 3:') {
    throw "func1083 case 3 missing"
}
if ($content5 -notmatch 'default:') {
    throw "func1083 default missing"
}

$content6 = Get-Content -Raw -LiteralPath $q01Init
if ($content6 -notmatch 'func2001\(\);') {
    throw "Q01_N01_init zero-arg script call should lower to direct function call"
}

$content7 = Get-Content -Raw -LiteralPath $func7022
if ($content7 -notmatch 'func7021\(1, 0, -1, -1, -1, -1, -1, -1, -1, -1\);') {
    throw "func7022 typed direct call missing"
}

$content8 = Get-Content -Raw -LiteralPath $q01Music
if ($content8 -notmatch 'if \(!giIsNightTime\(\)\)' -and $content8 -notmatch 'if \(!\(giIsNightTime\(\)\)\)') {
    throw "Q01_MUSIC semantic condition comment missing"
}
if ($content8 -notmatch 'giBGMConfigSetMusic\("P02\.mp3"\);') {
    throw "Q01_MUSIC semantic call comment missing"
}

$content9 = Get-Content -Raw -LiteralPath $func7021
if ($content9 -notmatch 'void func7021\(int arg0, int arg1, int arg2, int arg3, int arg4, int arg5, int arg6, int arg7, int arg8, int arg9\)') {
    throw "func7021 typed signature missing"
}
if ($content9 -notmatch 'typed_typeinfo_hints: primary=void; extras=\[int, int') {
    throw "func7021 typed typeinfo hints missing"
}
if ($content9 -notmatch 'prototype_hint: void func7021\(int, int, int, int, int, int, int, int, int, int\)') {
    throw "func7021 prototype hint missing"
}
if ($content9 -notmatch 'if \(arg0 >= 0\)') {
    throw "func7021 first typed parameter alias missing"
}
if ($content9 -notmatch 'if \(arg1 >= 0\)') {
    throw "func7021 second typed parameter alias missing"
}

$content10 = Get-Content -Raw -LiteralPath $func7006
if ($content10 -notmatch 'string func7006\(int arg0\)') {
    throw "func7006 typed parameter signature missing"
}
if ($content10 -notmatch '(?s)(local_\d+) = \(arg0 % 10\);.*?if \(\1 > 9\)') {
    throw "func7006 modulo-derived condition missing"
}
if ($content10 -notmatch '(?s)(local_\d+) = \(arg0 / 10\);.*?if \(\1 != 1\)') {
    throw "func7006 division-derived condition missing"
}
if ($content10 -notmatch 'return local_4;') {
    throw "func7006 zero-tens return recovery missing"
}
if ($content10 -notmatch 'return .* \+ local_4;') {
    throw "func7006 ten-prefix return recovery missing"
}
if ($content10 -notmatch 'return local_3 \+ .* \+ local_4;') {
    throw "func7006 multi-digit return recovery missing"
}
if ($content10 -match '\b0\s*=') {
    throw "func7006 structured output still contains invalid zero-assignment alias artifacts"
}
if ($content10 -match '\blocal_7\s*=') {
    throw "func7006 structured output still contains dead local_7 lowering assignments"
}

Write-Host "PAL4 structured smoke passed."
Write-Host "Outputs: $m01Init ; $func2001 ; $func9001 ; $func2004 ; $func1083 ; $q01Init ; $func7022 ; $q01Music ; $func7021 ; $func7006"
