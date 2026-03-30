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

$outDir = Join-Path $repoRoot ".test_tmp\pal4_cfg_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$m01Init = Join-Path $outDir "M01_1_init.cfg.md"
$func2001 = Join-Path $outDir "func2001.cfg.md"

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\M01.csb --function-name M01_1_init --format pal4-cfg --out $m01Init 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M01_1_init pal4-cfg failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M01.csb --function-name func2001 --format pal4-cfg --out $func2001 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py func2001 pal4-cfg failed: $($toolOutput2 | Out-String)"
}

$content1 = Get-Content -Raw -LiteralPath $m01Init
if ($content1 -notmatch 'block_count=10') {
    throw "M01_1_init block count mismatch"
}
if ($content1 -notmatch 'if_else branch=0x000001FA') {
    throw "M01_1_init if-else candidate missing"
}
if ($content1 -notmatch 'cond_target=\(global_mvar != 10300') {
    throw "M01_1_init condition recovery missing"
}
if ($content1 -notmatch 'cond_target=\(global_mvar < 11100') {
    throw "M01_1_init negative-branch condition recovery missing"
}
if ($content1 -notmatch '进洞抓山猪') {
    throw "M01_1_init CFG story label missing"
}

$content2 = Get-Content -Raw -LiteralPath $func2001
if ($content2 -notmatch 'block_count=3') {
    throw "func2001 block count mismatch"
}
if ($content2 -notmatch 'if branch=0x000013DE') {
    throw "func2001 if candidate missing"
}
if ($content2 -notmatch 'cond_target=\(global_mvar != 10300') {
    throw "func2001 condition recovery missing"
}

Write-Host "PAL4 CFG smoke passed."
Write-Host "Outputs: $m01Init ; $func2001"
