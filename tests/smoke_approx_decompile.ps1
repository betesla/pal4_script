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

$outDir = Join-Path $repoRoot ".test_tmp\approx_decompile_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$outFile = Join-Path $outDir "script.approx.cs"

$toolOutput = & python .\tools\decompile_csb.py .\datas\script.csb --function-name NewGame --trace-max-steps 500 --out $outFile 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py failed: $($toolOutput | Out-String)"
}

if (-not (Test-Path -LiteralPath $outFile)) {
    throw "approx source was not written: $outFile"
}

$content = Get-Content -Raw -LiteralPath $outFile
if ($content -notmatch "public static class Decompiled_script") {
    throw "generated class name missing"
}
if ($content -notmatch 'BeginFunction\("NewGame"') {
    throw "function header missing"
}
if ($content -notmatch 'CallNative\(-19, "StringBuffer_CreateWithCString"') {
    throw "native call reconstruction missing"
}

$csproj = Join-Path $outDir "ApproxSmoke.csproj"
@"
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net9.0</TargetFramework>
    <ImplicitUsings>disable</ImplicitUsings>
    <Nullable>enable</Nullable>
    <OutputType>Library</OutputType>
  </PropertyGroup>
</Project>
"@ | Set-Content -LiteralPath $csproj -Encoding UTF8

$buildOutput = & dotnet build $csproj -nologo 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "dotnet build failed: $($buildOutput | Out-String)"
}

Write-Host "Approx decompile smoke passed."
Write-Host "Output: $outFile"
