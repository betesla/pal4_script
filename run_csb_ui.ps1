param(
    [int]$Port = 8765,
    [switch]$Rebuild,
    [switch]$OpenBrowser
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$server = Join-Path $root "tools\csb_ui_server.py"
$build = Join-Path $root "build_gcc.ps1"

if (-not (Test-Path -LiteralPath $server)) {
    throw "viewer server not found: $server"
}

if ($Rebuild) {
    if (-not (Test-Path -LiteralPath $build)) {
        throw "build script not found: $build"
    }
    & $build
    if ($LASTEXITCODE -ne 0) {
        throw "build_gcc.ps1 failed with exit code $LASTEXITCODE"
    }
}

$args = @($server, "--host", "127.0.0.1", "--port", $Port)
if ($OpenBrowser) {
    $args += "--open-browser"
}

Write-Host "Starting CSB viewer on http://127.0.0.1:$Port"
python @args
