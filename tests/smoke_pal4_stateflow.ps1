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

$outDir = Join-Path $repoRoot ".test_tmp\pal4_stateflow_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$scriptOut = Join-Path $outDir "script.stateflow.md"
$m01Out = Join-Path $outDir "M01.stateflow.md"

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\script.csb --format pal4-stateflow --out $scriptOut 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py script pal4-stateflow failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M01.csb --format pal4-stateflow --out $m01Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M01 pal4-stateflow failed: $($toolOutput2 | Out-String)"
}

$scriptContent = Get-Content -Raw -LiteralPath $scriptOut
if ($scriptContent -notmatch '\[global_mvar\]') {
    throw "script stateflow global_mvar section missing"
}
if ($scriptContent -notmatch 'NewGame @0x0000012D: global_mvar = 10100;') {
    throw "script stateflow assignment missing"
}

$m01Content = Get-Content -Raw -LiteralPath $m01Out
if ($m01Content -notmatch 'M01_1_init @0x000000EA: global_mvar != 10300') {
    throw "M01 stateflow first condition missing"
}
if ($m01Content -notmatch '序章 / 1-2-1\.沉溪猎猪 / 进洞抓山猪') {
    throw "M01 stateflow story label missing"
}
if ($m01Content -notmatch 'func2001 @0x00001DE0: global_mvar = 10400;') {
    throw "M01 stateflow func2001 assignment missing"
}
if ($m01Content -notmatch 'func2005 @0x00011B33: global_mvar = 11400;') {
    throw "M01 stateflow func2005 assignment missing"
}

Write-Host "PAL4 stateflow smoke passed."
Write-Host "Outputs: $scriptOut ; $m01Out"
