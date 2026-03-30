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

$outDir = Join-Path $repoRoot ".test_tmp\pal4_outline_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$outFile = Join-Path $outDir "script.pal4.md"

$toolOutput = & python .\tools\decompile_csb.py .\datas\script.csb --function-name NewGame --format pal4-outline --trace-max-steps 500 --out $outFile 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py --format pal4-outline failed: $($toolOutput | Out-String)"
}

if (-not (Test-Path -LiteralPath $outFile)) {
    throw "pal4 outline was not written: $outFile"
}

$content = Get-Content -Raw -LiteralPath $outFile
if ($content -notmatch '# PAL4 Outline for script\.csb') {
    throw "outline header missing"
}
if ($content -notmatch 'void NewGame\(\)') {
    throw "function header missing"
}
if ($content -notmatch 'giPlayMovie\("1A\.bik"\);') {
    throw "reconstructed giPlayMovie call missing"
}
if ($content -notmatch 'giArenaLoad\("Q01", "N01", "", true\);') {
    throw "reconstructed giArenaLoad call missing"
}
if ($content -notmatch 'string_evidence: "1A\.bik"') {
    throw "string evidence missing"
}
if ($content -notmatch 'stack_snapshot: ') {
    throw "stack snapshot annotation missing"
}
if ($content -notmatch 'signature: void giPlayMovie\( string &in \)') {
    throw "signature annotation missing"
}

Write-Host "PAL4 outline smoke passed."
Write-Host "Output: $outFile"
