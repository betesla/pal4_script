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

$scriptProbe = .\pal4_runtime_gcc.exe probe .\datas\script.csb | ConvertFrom-Json
if ($scriptProbe.runtime_strings.Count -lt 4) {
    throw "script.csb runtime string table too small"
}
if ($scriptProbe.runtime_strings[0] -ne "1A.bik") {
    throw "script.csb runtime string[0] mismatch"
}
if ($scriptProbe.runtime_strings[1] -ne "Pal4A.bik") {
    throw "script.csb runtime string[1] mismatch"
}

$m01Probe = .\pal4_runtime_gcc.exe probe .\datas\M01.csb | ConvertFrom-Json
if ($m01Probe.runtime_strings.Count -lt 100) {
    throw "M01.csb runtime string table too small"
}
if ($m01Probe.runtime_strings[48] -ne "MC001") {
    throw "M01.csb runtime string[48] mismatch"
}
if ($m01Probe.runtime_strings[49] -ne "003") {
    throw "M01.csb runtime string[49] mismatch"
}
if ($m01Probe.runtime_strings[50] -ne "J13") {
    throw "M01.csb runtime string[50] mismatch"
}
if ($m01Probe.runtime_strings[51] -ne "101C") {
    throw "M01.csb runtime string[51] mismatch"
}
if ($m01Probe.runtime_strings[52] -ne "40029") {
    throw "M01.csb runtime string[52] mismatch"
}
if (($m01Probe.runtime_strings[53] -notmatch "云天河") -and ($m01Probe.runtime_strings[53] -notmatch "^hex:")) {
    throw "M01.csb runtime string[53] dialogue mismatch"
}

Write-Host "Runtime string table validation passed."
