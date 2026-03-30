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

$cases = @("M01_3_init", "LL_001")
foreach ($name in $cases) {
    $raw = & $exeAbs run $m01Abs --function-name $name --max-steps 120 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "run failed for $name"
    }
    $json = ($raw | Out-String | ConvertFrom-Json -ErrorAction Stop)
    if ([int]$json.result_code -eq 2) {
        throw "$name still raises exception: $($json.exception)"
    }
    if ([int]$json.host_api_call_count -le 0) {
        throw "$name still fails to progress into host api region"
    }
    Write-Host ("{0}: PASS (result_code={1}, instruction_count={2}, host_api_calls={3}, last_opcode={4})" -f $name, $json.result_code, $json.instruction_count, $json.host_api_call_count, $json.last_opcode_name)
}
