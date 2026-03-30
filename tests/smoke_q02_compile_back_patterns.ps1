$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\q02_compile_back_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$q02Func5003 = Join-Path $outDir "func5003_Q02.structured.cs"
$q02Full = Join-Path $outDir "Q02.structured.cs"
$toolOutput = & python .\tools\decompile_csb.py .\datas\Q02.csb --function-name func5003 --format pal4-structured --out $q02Func5003 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q02/func5003 pal4-structured failed: $($toolOutput | Out-String)"
}
$toolOutputFull = & python .\tools\decompile_csb.py .\datas\Q02.csb --format pal4-structured --out $q02Full 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q02 pal4-structured failed: $($toolOutputFull | Out-String)"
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

$fullContent = Get-Content -Raw -LiteralPath $q02Full
if ($fullContent -match 'random_1_4 = giGetRandnum\(1, 4\);\s*if \(giGetRandnum\(1, 4\) != 2\)') {
    throw "Q02 compile-back output should no longer duplicate giGetRandnum(...) immediately after caching it"
}
if ($fullContent -notmatch 'if \(random_1_4 != 2\)') {
    throw "Q02 compile-back output should reuse the cached giGetRandnum result in the following condition"
}
if ($fullContent -match 'quest_dialog_result = giGetQuestDialogResult\(\);\s*if \(giGetQuestDialogResult\(\) == 1\)') {
    throw "Q02 compile-back output should no longer duplicate giGetQuestDialogResult() immediately after caching it"
}
if ($fullContent -notmatch 'if \(quest_dialog_result == 1\)') {
    throw "Q02 compile-back output should reuse the cached giGetQuestDialogResult() in the following condition"
}
if ($fullContent -match 'select_dialog_last_select = giSelectDialogGetLastSelect\(\);\s*if \(giSelectDialogGetLastSelect\(\) != 0\)') {
    throw "Q02 compile-back output should no longer duplicate giSelectDialogGetLastSelect() immediately after caching it"
}
if ($fullContent -notmatch 'if \(select_dialog_last_select != 0\)') {
    throw "Q02 compile-back output should reuse the cached giSelectDialogGetLastSelect() in the following condition"
}

Write-Host "Q02 compile-back pattern smoke passed."
Write-Host "Outputs: $q02Func5003 ; $q02Full"
