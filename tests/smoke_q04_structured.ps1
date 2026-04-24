param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\q04_structured_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$q04Out = Join-Path $outDir "Q04.structured.cs"

$toolOutput = & python .\tools\decompile_csb.py .\datas\Q04.csb --format pal4-structured --out $q04Out 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q04 pal4-structured failed: $($toolOutput | Out-String)"
}

$content = Get-Content -Raw -LiteralPath $q04Out
$lines = Get-Content -LiteralPath $q04Out
$maxLineLength = ($lines | Measure-Object -Property Length -Maximum).Maximum

if ($content -notmatch 'void Q04_Q04C_init\(\)') {
    throw "Q04 should still contain Q04_Q04C_init as the main inn initialization entry"
}
if ($content -notmatch 'global_mvar < 50300 \|\| global_mvar > 51200 \|\| npc_a != 0') {
    throw "Q04_Q04C_init should keep the simplified outer story-state gate"
}
if ($content -match 'global_imm_') {
    throw "Q04 structured output should no longer expose hidden global_imm pseudo-variables in emitted source"
}
if ($content -match 'if \([^\r\n]*unknown') {
    throw "Q04 structured output should not regress into unknown-filled if headers"
}
if ($content -match '/\* cond \*/') {
    throw "Q04 structured output should fully recover the remaining placeholder conditions"
}
if ($maxLineLength -gt 2000) {
    throw "Q04 structured output should stay readable and avoid pathological branch-condition expansion"
}
if ($content -match 'unresolved') {
    throw "Q04 structured output should be free of unresolved markers"
}

Write-Host "Q04 structured smoke passed."
Write-Host "Output: $q04Out"
