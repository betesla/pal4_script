$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$buildScript = Join-Path $repoRoot "tools\\build_real_compile_bridge.ps1"
$bridgeSource = Join-Path $repoRoot "native\\real_compile_bridge\\pal4_real_compile_bridge.cpp"
$hostSource = Join-Path $repoRoot "native\\real_compile_bridge\\pal4_real_compile_host.cpp"
$binDir = Join-Path $repoRoot ".test_tmp\\real_compile_bridge\\bin"
$dllBin = Join-Path $binDir "pal4_real_compile_bridge.dll"
$hostBin = Join-Path $binDir "pal4_real_compile_host.exe"

$needsBuild = -not ((Test-Path $dllBin) -and (Test-Path $hostBin))
if (-not $needsBuild) {
    $latestInput = @($buildScript, $bridgeSource, $hostSource) |
        ForEach-Object { Get-Item $_ } |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1
    $oldestOutput = @($dllBin, $hostBin) |
        ForEach-Object { Get-Item $_ } |
        Sort-Object LastWriteTimeUtc |
        Select-Object -First 1
    $needsBuild = $latestInput.LastWriteTimeUtc -gt $oldestOutput.LastWriteTimeUtc
}

if ($needsBuild) {
    & powershell -ExecutionPolicy Bypass -File $buildScript -OutDir ".test_tmp\\real_compile_bridge\\bin"
    if ($LASTEXITCODE -ne 0) {
        throw "build_real_compile_bridge.ps1 failed"
    }
}
