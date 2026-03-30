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

$cases = @(
    @{ File = ".\datas\script.csb"; Function = "NewGame"; MaxSteps = 300; MinInstructions = 80 },
    @{ File = ".\datas\M01.csb"; Function = "M01_3_init"; MaxSteps = 2000; MinInstructions = 300 },
    @{ File = ".\datas\M01.csb"; Function = "func2005"; MaxSteps = 50000; MinInstructions = 5000 }
)

foreach ($case in $cases) {
    $fileAbs = Resolve-AbsolutePathOrThrow -PathValue $case.File -Description "csb file"
    $raw = & $exeAbs run $fileAbs --function-name $case.Function --max-steps $case.MaxSteps 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "run failed for $($case.Function)"
    }

    $json = ($raw | Out-String | ConvertFrom-Json -ErrorAction Stop)
    if ([int]$json.result_code -ne 0 -or [int]$json.final_state -ne 4) {
        throw "run did not complete for $($case.Function): result_code=$($json.result_code) final_state=$($json.final_state)"
    }
    if ([int]$json.instruction_count -lt [int]$case.MinInstructions) {
        throw "run was too shallow for $($case.Function): instruction_count=$($json.instruction_count)"
    }
    if ([int]$json.host_api_call_count -le 0) {
        throw "run did not reach host api for $($case.Function)"
    }

    Write-Host "$($case.Function): PASS (instruction_count=$($json.instruction_count), host_api_calls=$($json.host_api_call_count), final_pc=$($json.final_pc))"
}
