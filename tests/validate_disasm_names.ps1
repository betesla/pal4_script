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
    @{ File = "datas\script.csb"; Function = "NewGame"; MaxInstructions = 160 },
    @{ File = "datas\M01.csb"; Function = "M01_1_init"; MaxInstructions = 220 }
)

foreach ($case in $cases) {
    $fileAbs = Resolve-AbsolutePathOrThrow -PathValue $case.File -Description "csb file"
    $output = & $exeAbs disasm $fileAbs --function-name $case.Function --max-instructions $case.MaxInstructions 2>&1
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        throw "disasm failed for $($case.File) with exit code $exitCode"
    }

    $text = $output | Out-String
    if ($case.File -eq "datas\script.csb" -and $text -match "OP_0x") {
        throw "script.csb disasm still contains unnamed opcode labels"
    }
    $matches = [regex]::Matches($text, "OP_0x([0-9A-F]{2})")
    foreach ($match in $matches) {
        $opcode = [Convert]::ToInt32($match.Groups[1].Value, 16)
        if ($opcode -le 0x7A) {
            throw "unnamed opcode label remains in documented range for $($case.File): $($match.Value)"
        }
    }
}

Write-Host "Disasm opcode labels look complete for documented 0x00..0x7A range."
Write-Host "Executable: $exeAbs"
