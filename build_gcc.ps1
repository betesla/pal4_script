$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$srcDir = Join-Path $root "src\src"
$sources = @(
    (Join-Path $srcDir "main.cpp"),
    (Join-Path $srcDir "csb_format.cpp")
)
$outDir = Join-Path $root ".test_tmp\gcc_build"
$outExe = Join-Path $outDir "pal4_runtime.exe"
$rootExe = Join-Path $root "pal4_runtime_gcc.exe"

foreach ($src in $sources) {
    if (-not (Test-Path $src)) {
        throw "source file not found: $src"
    }
}

if (-not (Get-Command g++ -ErrorAction SilentlyContinue)) {
    throw "g++ not found in PATH"
}

New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$args = @(
    "-std=c++17",
    "-O2",
    "-pipe",
    "-Wall",
    "-Wextra",
    "-pedantic",
    "-I", (Join-Path $root "src\include"),
    "-o", $outExe
)
$args += $sources

Write-Host "Compiling with g++..."
& g++ @args
if ($LASTEXITCODE -ne 0) {
    throw "g++ build failed with exit code $LASTEXITCODE"
}

Copy-Item -Force $outExe $rootExe
Write-Host "Built:"
Write-Host "  $outExe"
Write-Host "Copied:"
Write-Host "  $rootExe"
