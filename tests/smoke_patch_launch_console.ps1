param(
    [string]$GameExe = "I:\Games\PAL4_game\launch.exe"
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

if (-not (Test-Path -LiteralPath $GameExe)) {
    throw "launch.exe not found: $GameExe"
}

$outDir = Join-Path $repoRoot ".test_tmp\launch_console_patch"
$outExe = Join-Path $outDir "launch.console_visible.exe"

Get-Process launch -ErrorAction SilentlyContinue | Stop-Process -Force
Get-Process -ErrorAction SilentlyContinue |
    Where-Object {
        $_.Path -and ([System.StringComparer]::OrdinalIgnoreCase.Equals($_.Path, $outExe))
    } |
    Stop-Process -Force
if (Test-Path -LiteralPath $outExe) {
    Remove-Item -LiteralPath $outExe -Force
}

python .\tools\patch_launch_console.py --game-exe $GameExe --check-only --expect original
if ($LASTEXITCODE -ne 0) {
    throw "original launch.exe did not match expected pristine patch state"
}

python .\tools\patch_launch_console.py --game-exe $GameExe --output-exe $outExe --force
if ($LASTEXITCODE -ne 0) {
    throw "patch_launch_console.py failed"
}

if (-not (Test-Path -LiteralPath $outExe)) {
    throw "patched output not found: $outExe"
}

python .\tools\patch_launch_console.py --game-exe $outExe --check-only --expect patched
if ($LASTEXITCODE -ne 0) {
    throw "patched output did not verify as patched"
}

Write-Host "launch console patch smoke passed."
Write-Host "Input:  $GameExe"
Write-Host "Output: $outExe"
