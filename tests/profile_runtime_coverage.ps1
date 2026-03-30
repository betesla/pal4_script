param(
    [string]$ExePath = ".\pal4_runtime_gcc.exe",
    [string]$CsbPath = ".\datas\M01.csb",
    [int]$MaxSteps = 5000,
    [string]$OutDir = ".\.test_tmp\runtime_coverage",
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
$csbAbs = Resolve-AbsolutePathOrThrow -PathValue $CsbPath -Description "csb file"

$funcsRaw = & $exeAbs list-functions $csbAbs 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "list-functions failed for $csbAbs"
}
$funcs = (($funcsRaw | Out-String | ConvertFrom-Json -ErrorAction Stop).functions)

$runId = "{0}_{1}" -f [IO.Path]::GetFileNameWithoutExtension($csbAbs), (Get-Date -Format "yyyyMMdd_HHmmss")
$runDir = Join-Path $OutDir $runId
New-Item -ItemType Directory -Force -Path $runDir | Out-Null

$results = @()
foreach ($fn in $funcs) {
    Write-Host ("[run] " + $fn.name)
    $raw = & $exeAbs run $csbAbs --function-name $fn.name --max-steps $MaxSteps 2>&1
    $exitCode = $LASTEXITCODE

    if ($exitCode -eq 0) {
        $json = ($raw | Out-String | ConvertFrom-Json -ErrorAction Stop)
        $results += [pscustomobject]@{
            function_name = $fn.name
            function_id = $fn.function_id
            target_entry = $json.target_entry_offset
            result_code = $json.result_code
            final_state = $json.final_state
            instruction_count = $json.instruction_count
            final_pc = $json.final_pc
            last_opcode_offset = $json.last_opcode_offset
            last_opcode_name = $json.last_opcode_name
            host_api_call_count = $json.host_api_call_count
            dispatch_resolve_count = $json.dispatch_resolve_count
            exception = $json.exception
            exit_code = $exitCode
        }
    } else {
        $results += [pscustomobject]@{
            function_name = $fn.name
            function_id = $fn.function_id
            target_entry = $fn.entry_offset
            result_code = -999
            final_state = -1
            instruction_count = 0
            final_pc = 0
            last_opcode_offset = 0
            last_opcode_name = ""
            host_api_call_count = 0
            dispatch_resolve_count = 0
            exception = (($raw | Out-String).Trim())
            exit_code = $exitCode
        }
    }
}

$summaryJson = Join-Path $runDir "summary.json"
$summaryMd = Join-Path $runDir "SUMMARY.md"
$results | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $summaryJson -Encoding UTF8

$completed = @($results | Where-Object { $_.result_code -eq 0 }).Count
$paused = @($results | Where-Object { $_.result_code -eq 3 }).Count
$exceptions = @($results | Where-Object { $_.result_code -eq 2 }).Count
$failed = @($results | Where-Object { $_.exit_code -ne 0 }).Count

$lines = @()
$lines += "# Runtime Coverage Summary"
$lines += ""
$lines += "- csb: $csbAbs"
$lines += "- max_steps: $MaxSteps"
$lines += "- total_functions: $($results.Count)"
$lines += "- completed: $completed"
$lines += "- paused: $paused"
$lines += "- exceptions: $exceptions"
$lines += "- process_failures: $failed"
$lines += ""
$lines += "| function | id | entry | result | state | instructions | final_pc | last_opcode | host_api_calls | dispatch_resolves | exception |"
$lines += "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|"
foreach ($row in $results) {
    $exception = [string]$row.exception
    $exception = $exception.Replace("|", "/")
    $lastOpcode = if ($row.last_opcode_name) { "$($row.last_opcode_name)@$($row.last_opcode_offset)" } else { "" }
    $lines += "| $($row.function_name) | $($row.function_id) | $($row.target_entry) | $($row.result_code) | $($row.final_state) | $($row.instruction_count) | $($row.final_pc) | $lastOpcode | $($row.host_api_call_count) | $($row.dispatch_resolve_count) | $exception |"
}
$lines -join "`r`n" | Set-Content -LiteralPath $summaryMd -Encoding UTF8

Write-Host ""
Write-Host "Runtime coverage summary written:"
Write-Host "  $summaryMd"
Write-Host "  $summaryJson"
