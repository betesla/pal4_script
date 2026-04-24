param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\worldmap_structured_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$worldMapOut = Join-Path $outDir "worldMap.structured.cs"

$toolOutput = & python .\tools\decompile_csb.py .\datas\worldMap.csb --format pal4-structured --out $worldMapOut 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py worldMap pal4-structured failed: $($toolOutput | Out-String)"
}

$content = Get-Content -Raw -LiteralPath $worldMapOut
$lines = Get-Content -LiteralPath $worldMapOut

if ($content -notmatch '(?m)^void init\(\)') {
    throw "worldMap structured output should still expose the init() entry"
}
if ($content -match 'if \(global_mvar < 70500 \|\| global_mvar >= 161100') {
    throw "worldMap should not keep the misleading top-level guard that swallows the <70500 no-op path"
}
if ($content -notmatch 'if \(global_mvar >= 70500\)') {
    throw "worldMap should make the early <70500 no-op path explicit by guarding the stage ladder with global_mvar >= 70500"
}
if ($content -notmatch 'else if \(') {
    throw "worldMap structured output should flatten implied nested if/else ladders into else if chains"
}
if ($content -notmatch 'giWorldMapSetState\("Q01",') {
    throw "worldMap structured output should still contain giWorldMapSetState calls after flattening"
}
if ($content -match 'unresolved') {
    throw "worldMap structured output should not introduce unresolved markers"
}

for ($i = 0; $i -lt $lines.Length; $i++) {
    $trimmed = $lines[$i].TrimStart()
    if (-not ($trimmed.StartsWith('else if') -or $trimmed -eq 'else')) {
        continue
    }
    $j = $i - 1
    while ($j -ge 0 -and [string]::IsNullOrWhiteSpace($lines[$j])) {
        $j--
    }
    if ($j -lt 0) {
        throw "worldMap should not start an else/else-if without a preceding block close"
    }
    if ($lines[$j].Trim() -ne '}') {
        throw "worldMap should not emit statements between a block close and its following else/else-if"
    }
}

Write-Host "worldMap structured smoke passed."
Write-Host "Output: $worldMapOut"
