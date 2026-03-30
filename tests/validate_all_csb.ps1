param(
    [string]$ExePath = ".\pal4_runtime_gcc.exe",
    [string]$DataDir = ".\datas",
    [string]$OutDir = ".\tests\reports\csb_structure",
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
    Write-Host "Rebuilding runtime with GCC..."
    & $buildScript
    if ($LASTEXITCODE -ne 0) {
        throw "build_gcc.ps1 failed with exit code $LASTEXITCODE"
    }
}

$exeAbs = Resolve-AbsolutePathOrThrow -PathValue $ExePath -Description "runtime executable"
$dataAbs = Resolve-AbsolutePathOrThrow -PathValue $DataDir -Description "data directory"

$csbFiles = Get-ChildItem -LiteralPath $dataAbs -Filter *.csb -File | Sort-Object Name
if ($csbFiles.Count -eq 0) {
    throw "no .csb files found under: $dataAbs"
}

$runId = Get-Date -Format "yyyyMMdd_HHmmss"
$runDir = Join-Path $OutDir $runId
$perFileDir = Join-Path $runDir "per_file"
New-Item -ItemType Directory -Force -Path $perFileDir | Out-Null

$results = @()
$failCount = 0

foreach ($file in $csbFiles) {
    $rawOutputFile = Join-Path $perFileDir ($file.BaseName + ".raw.txt")
    $jsonFile = Join-Path $perFileDir ($file.BaseName + ".json")
    $mdFile = Join-Path $perFileDir ($file.BaseName + ".md")

    Write-Host ("[probe] " + $file.Name)

    $probeRaw = & $exeAbs probe $file.FullName 2>&1
    $exitCode = $LASTEXITCODE
    ($probeRaw | Out-String) | Set-Content -LiteralPath $rawOutputFile -Encoding UTF8

    $parseError = ""
    $probeObj = $null
    if ($exitCode -eq 0) {
        try {
            $probeObj = ($probeRaw | Out-String | ConvertFrom-Json -ErrorAction Stop)
        } catch {
            $parseError = $_.Exception.Message
        }
    }

    $valid = $false
    $reason = ""

    if ($exitCode -ne 0) {
        $reason = "probe_exit_code_$exitCode"
    } elseif (-not $probeObj) {
        $reason = "probe_json_parse_failed: $parseError"
    } else {
        $layout = $probeObj.layout_probe
        $check1 = [bool]$probeObj.header_size_check
        $check2 = [bool]$layout.ok
        $check3 = ([int64]$layout.parse_end_offset -eq [int64]$probeObj.file_size)
        $check4 = ([int64]$layout.trailing_bytes -eq 0)
        $check5 = ($probeObj.function_table_source -eq "complex_function_records")
        $check6 = ([int64]$probeObj.function_count -eq [int64]$layout.section_complex_func_count)
        $check7 = $true
        $check8 = (
            ([int64]$layout.total_typeinfo_basic_branch_count + [int64]$layout.total_typeinfo_complex_branch_count) -eq
            [int64]$layout.total_typeinfo_count
        )
        $check9 = ([int64]$layout.total_typeinfo_basic_string_lookup_count -eq [int64]$layout.total_typeinfo_basic_branch_count)
        $check10 = $true
        if ([int64]$probeObj.function_count -gt 0) {
            if ([int64]$layout.complex_records.Count -lt 3) {
                $check7 = $false
            } else {
                $firstComplexFunction = $layout.complex_records[2]
                $check7 = (
                    ($probeObj.first_function -eq $firstComplexFunction.name) -and
                    ([int64]$probeObj.first_entry -eq [int64]$firstComplexFunction.bytecode_compact_offset)
                )
            }
            for ($i = 0; $i -lt [int]$layout.section_complex_func_count; ++$i) {
                $record = $layout.complex_records[2 + $i]
                if ([int64]$record.field_38_value -ne [int64]$i) {
                    $check10 = $false
                    break
                }
            }
        }
        $valid = ($check1 -and $check2 -and $check3 -and $check4 -and $check5 -and $check6 -and $check7 -and $check8 -and $check9 -and $check10)
        if (-not $valid) {
            $reason = "header_size_check=$check1, layout_ok=$check2, parse_end_match=$check3, trailing_zero=$check4, function_table_source=$check5, function_count_match=$check6, first_function_match=$check7, typeinfo_branch_sum=$check8, typeinfo_string_lookup_match=$check9, function_slot_match=$check10, layout_error=$($layout.error)"
        }
    }

    if (-not $valid) {
        $failCount++
    }

    if ($probeObj) {
        $probeObj | ConvertTo-Json -Depth 32 | Set-Content -LiteralPath $jsonFile -Encoding UTF8
        $report = @()
        $report += "# $($file.Name)"
        $report += ""
        $report += "- status: " + ($(if ($valid) { "PASS" } else { "FAIL" }))
        $report += "- file_size: $($probeObj.file_size)"
        $report += "- header_size_minus_4: $($probeObj.header_size_minus_4)"
        $report += "- header_size_check: $($probeObj.header_size_check)"
        $report += "- function_table_source: $($probeObj.function_table_source)"
        $report += "- function_count: $($probeObj.function_count)"
        $report += "- layout_ok: $($probeObj.layout_probe.ok)"
        $report += "- total_typeinfo_count: $($probeObj.layout_probe.total_typeinfo_count)"
        $report += "- total_typeinfo_complex_branch_count: $($probeObj.layout_probe.total_typeinfo_complex_branch_count)"
        $report += "- total_typeinfo_basic_branch_count: $($probeObj.layout_probe.total_typeinfo_basic_branch_count)"
        $report += "- total_typeinfo_array_basic_count: $($probeObj.layout_probe.total_typeinfo_array_basic_count)"
        $report += "- total_typeinfo_optional_wrapper_count: $($probeObj.layout_probe.total_typeinfo_optional_wrapper_count)"
        $report += "- total_typeinfo_reference_flag_count: $($probeObj.layout_probe.total_typeinfo_reference_flag_count)"
        $report += "- total_typeinfo_basic_string_lookup_count: $($probeObj.layout_probe.total_typeinfo_basic_string_lookup_count)"
        $report += "- parse_end_offset: $($probeObj.layout_probe.parse_end_offset)"
        $report += "- trailing_bytes: $($probeObj.layout_probe.trailing_bytes)"
        $report += "- layout_error: $($probeObj.layout_probe.error)"
        if ($probeObj.function_count -gt 0) {
            $report += "- first_function: $($probeObj.first_function)"
            $report += "- first_entry: $($probeObj.first_entry)"
        }
        if (-not $valid) {
            $report += "- fail_reason: $reason"
        }
        $report += ""
        $report += "## Blocks"
        $report += ""
        $report += "| name | start | end | size | count |"
        $report += "|---|---:|---:|---:|---:|"
        foreach ($b in $probeObj.layout_probe.blocks) {
            $size = [int64]$b.end - [int64]$b.start
            $report += "| $($b.name) | $($b.start) | $($b.end) | $size | $($b.count) |"
        }
        $report += ""
        $report += "## Method Names"
        $report += ""
        if ($probeObj.layout_probe.method_names.Count -eq 0) {
            $report += "- (none)"
        } else {
            foreach ($name in $probeObj.layout_probe.method_names) {
                $report += "- $name"
            }
        }
        $report += ""
        $report += "## String Identifiers"
        $report += ""
        if ($probeObj.layout_probe.string_identifiers.Count -eq 0) {
            $report += "- (none)"
        } else {
            foreach ($sid in $probeObj.layout_probe.string_identifiers) {
                $report += "- $sid"
            }
        }
        $report += ""
        $report += "## String Identifiers (Raw CSB)"
        $report += ""
        if ($probeObj.layout_probe.string_identifiers_from_csb.Count -eq 0) {
            $report += "- (none)"
        } else {
            foreach ($sid in $probeObj.layout_probe.string_identifiers_from_csb) {
                $report += "- $sid"
            }
        }
        $report += ""
        $report += "## Info String Table"
        $report += ""
        $report += "- info_ok: $($probeObj.layout_probe.info_string_table.ok)"
        $report += "- info_error: $($probeObj.layout_probe.info_string_table.error)"
        $report += "- declared_count: $($probeObj.layout_probe.info_string_table.declared_count)"
        $report += "- parsed_count: $($probeObj.layout_probe.info_string_table.parsed_count)"
        $report += ""
        $report += "| index | tag | value |"
        $report += "|---:|---:|---|"
        foreach ($entry in $probeObj.layout_probe.info_string_table.entries) {
            $report += "| $($entry.index) | $($entry.tag) | $($entry.value) |"
        }
        $report += ""
        $report += "## Complex Records"
        $report += ""
        $report += "| offset | name | bytecode_compact_offset | field_38_value | typeinfo_count | bytecode_vm_bytes | pair_count | tail_count |"
        $report += "|---:|---|---:|---:|---:|---:|---:|---:|"
        foreach ($cr in $probeObj.layout_probe.complex_records) {
            $report += "| $($cr.offset) | $($cr.name) | $($cr.bytecode_compact_offset) | $($cr.field_38_value) | $($cr.typeinfo_count) | $($cr.bytecode_vm_bytes) | $($cr.pair_count) | $($cr.tail_count) |"
        }
        $report += ""
        $report += "## Blob Sizes"
        $report += ""
        if ($probeObj.layout_probe.blob_sizes.Count -eq 0) {
            $report += "- (none)"
        } else {
            $report += ($probeObj.layout_probe.blob_sizes -join ", ")
        }
        $report += ""
        $report += "## Full Probe JSON"
        $report += ""
        $report += '```json'
        $report += ($probeObj | ConvertTo-Json -Depth 32)
        $report += '```'
        ($report -join "`r`n") | Set-Content -LiteralPath $mdFile -Encoding UTF8
    } else {
        $fallback = @()
        $fallback += "# $($file.Name)"
        $fallback += ""
        $fallback += "- status: FAIL"
        $fallback += "- fail_reason: $reason"
        $fallback += "- raw_output: $([System.IO.Path]::GetFileName($rawOutputFile))"
        ($fallback -join "`r`n") | Set-Content -LiteralPath $mdFile -Encoding UTF8
    }

    $results += [pscustomobject]@{
        file_name = $file.Name
        status = $(if ($valid) { "PASS" } else { "FAIL" })
        reason = $reason
        raw = (Resolve-Path -LiteralPath $rawOutputFile).Path
        json = if (Test-Path -LiteralPath $jsonFile) { (Resolve-Path -LiteralPath $jsonFile).Path } else { "" }
        report = (Resolve-Path -LiteralPath $mdFile).Path
    }
}

$summaryFile = Join-Path $runDir "SUMMARY.md"
$summaryJson = Join-Path $runDir "summary.json"

$summaryLines = @()
$summaryLines += "# CSB Structure Validation Summary"
$summaryLines += ""
$summaryLines += "- run_id: $runId"
$summaryLines += "- executable: $exeAbs"
$summaryLines += "- data_dir: $dataAbs"
$summaryLines += "- total_files: $($results.Count)"
$summaryLines += "- failed_files: $failCount"
$summaryLines += ""
$summaryLines += "| file | status | reason | report | json |"
$summaryLines += "|---|---|---|---|---|"
foreach ($r in $results) {
    $reason = $r.reason.Replace("|", "/")
    $summaryLines += "| $($r.file_name) | $($r.status) | $reason | $($r.report) | $($r.json) |"
}
($summaryLines -join "`r`n") | Set-Content -LiteralPath $summaryFile -Encoding UTF8

$results | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $summaryJson -Encoding UTF8

$latestFile = Join-Path $OutDir "LATEST_RUN.txt"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$resolvedRunDir = (Resolve-Path -LiteralPath $runDir).Path
$resolvedRunDir | Set-Content -LiteralPath $latestFile -Encoding UTF8

if (-not (Test-Path -LiteralPath $summaryFile)) {
    throw "summary markdown not written: $summaryFile"
}
if (-not (Test-Path -LiteralPath $summaryJson)) {
    throw "summary json not written: $summaryJson"
}
if (-not (Test-Path -LiteralPath $latestFile)) {
    throw "latest pointer not written: $latestFile"
}

$latestRun = (Get-Content -LiteralPath $latestFile -Raw).Trim()
if ($latestRun -ne $resolvedRunDir) {
    throw "latest pointer mismatch: expected '$resolvedRunDir' got '$latestRun'"
}

Write-Host ""
Write-Host "Validation completed."
Write-Host "Summary: $summaryFile"
Write-Host "Latest pointer: $latestFile"
Write-Host "Failed files: $failCount"

if ($failCount -gt 0) {
    exit 1
}

exit 0
