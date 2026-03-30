param(
    [string]$ExePath = ".\pal4_runtime_gcc.exe",
    [switch]$Rebuild
)

$ErrorActionPreference = "Stop"

function Resolve-AbsolutePathOrThrow {
    param([string]$PathValue, [string]$Description)
    $resolved = Resolve-Path -LiteralPath $PathValue -ErrorAction SilentlyContinue
    if (-not $resolved) {
        throw "$Description not found: $PathValue"
    }
    return $resolved.Path
}

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

if ($Rebuild) {
    $buildScript = Join-Path $repoRoot "build_gcc.ps1"
    if (-not (Test-Path -LiteralPath $buildScript)) {
        throw "build script not found: $buildScript"
    }
    & $buildScript
    if ($LASTEXITCODE -ne 0) {
        throw "build_gcc.ps1 failed with exit code $LASTEXITCODE"
    }
}

$exeAbs = Resolve-AbsolutePathOrThrow -PathValue $ExePath -Description "runtime executable"
$m01Abs = Resolve-AbsolutePathOrThrow -PathValue ".\datas\M01.csb" -Description "M01.csb"

$runA = & $exeAbs run $m01Abs --function-name M01_1_init --max-steps 200 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "run failed for M01_1_init"
}
$jsonA = ($runA | Out-String | ConvertFrom-Json -ErrorAction Stop)

$runB = & $exeAbs run $m01Abs --function-name func2004 --max-steps 200 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "run failed for func2004"
}
$jsonB = ($runB | Out-String | ConvertFrom-Json -ErrorAction Stop)

if ([int64]$jsonA.target_entry_offset -eq [int64]$jsonB.target_entry_offset) {
    throw "target entry offsets unexpectedly match"
}

if ([int64]$jsonA.final_pc -eq [int64]$jsonB.final_pc -and
    [int64]$jsonA.host_api_call_count -eq [int64]$jsonB.host_api_call_count -and
    [int64]$jsonA.instruction_count -eq [int64]$jsonB.instruction_count) {
    throw "targeted runs still look identical across distinct functions"
}

Write-Host "Run target selection looks active."
Write-Host "M01_1_init: final_pc=$($jsonA.final_pc), host_api_calls=$($jsonA.host_api_call_count), instruction_count=$($jsonA.instruction_count)"
Write-Host "func2004: final_pc=$($jsonB.final_pc), host_api_calls=$($jsonB.host_api_call_count), instruction_count=$($jsonB.instruction_count)"
