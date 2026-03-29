$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$buildScript = Join-Path $repoRoot "tools\\build_real_compile_bridge.ps1"
$outDir = Join-Path $repoRoot ".test_tmp\\real_compile_bridge\\smoke_bin"

powershell -ExecutionPolicy Bypass -File $buildScript -OutDir $outDir | Out-Null

$dllPath = Join-Path $outDir "pal4_real_compile_bridge.dll"
$hostPath = Join-Path $outDir "pal4_real_compile_host.exe"

if (!(Test-Path $dllPath)) {
    throw "missing bridge dll: $dllPath"
}
if (!(Test-Path $hostPath)) {
    throw "missing bridge host: $hostPath"
}

Write-Output "OK real compile bridge build smoke passed"
