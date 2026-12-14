param()

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$outDir = Join-Path $repoRoot ".test_tmp\integer_value_flow_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

function Export-Function($module, $functionName) {
    $source = Join-Path $repoRoot "datas\$module.csb"
    $tool = Join-Path $repoRoot "tools\decompile_csb.py"
    $target = Join-Path $outDir "${module}_$functionName.cs"
    $result = & python $tool $source --function-name $functionName --format pal4-structured --out $target 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "Decompilation failed for ${module}/${functionName}: $($result | Out-String)"
    }
    return Get-Content -Raw -Encoding UTF8 -LiteralPath $target
}

$wine = Export-Function M10 func7002
if ($wine -notmatch 'maze_var2 = \(property_3253_count \+ maze_var2\);') {
    throw "M10/func7002 must add the removed inventory stack to the wine total."
}
if ($wine -notmatch '(?s)(\w+) = \(99 - maze_var2\);.*?func7006\(\1\)') {
    throw "M10/func7002 must pass the difference, not the wine total, to the formatter."
}

$digits = Export-Function M10 func7006
if ($digits -notmatch '(?m)^\s*local_\d+ = \(arg0 / 10\);' -or $digits -notmatch '(?m)^\s*local_\d+ = \(arg0 % 10\);') {
    throw "M10/func7006 must retain both integer operations even though its jump tables are not reconstructed."
}

$loop = Export-Function M17 func7003
if ($loop -notmatch '(?s)while \(local_2 < 99\.0\)\s*\{[^}]*local_2 = \(10 \+ local_2\);') {
    throw "M17/func7003 must update the current loop counter, not its initial value."
}

Write-Host "PAL4 integer value flow smoke passed."
