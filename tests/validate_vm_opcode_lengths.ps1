param(
    [string]$ExePath = ".\pal4_runtime_gcc.exe",
    [string]$SpecPath = ".\spec\vm_opcode_lengths.ida.json",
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
$specAbs = Resolve-AbsolutePathOrThrow -PathValue $SpecPath -Description "vm opcode spec"

$expected = Get-Content -LiteralPath $specAbs -Raw | ConvertFrom-Json -ErrorAction Stop
$actualRaw = & $exeAbs vm-opcode-lengths 2>&1
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0) {
    throw "vm-opcode-lengths failed with exit code $exitCode"
}

$actual = ($actualRaw | Out-String | ConvertFrom-Json -ErrorAction Stop)
if ([int]$expected.count -ne 256 -or [int]$actual.count -ne 256) {
    throw "unexpected table length: expected=$($expected.count) actual=$($actual.count)"
}

for ($i = 0; $i -lt 256; ++$i) {
    if ([int]$expected.lengths[$i] -ne [int]$actual.lengths[$i]) {
        throw "vm opcode length mismatch at opcode 0x{0:X2}: expected={1} actual={2}" -f $i, $expected.lengths[$i], $actual.lengths[$i]
    }
}

Write-Host "VM opcode length table matches IDA export."
Write-Host "Spec: $specAbs"
Write-Host "Executable: $exeAbs"
