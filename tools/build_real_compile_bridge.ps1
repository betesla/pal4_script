param(
    [string]$OutDir = ".test_tmp\\real_compile_bridge\\bin"
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$bridgeDir = Join-Path $repoRoot "native\\real_compile_bridge"
$outDir = if ([System.IO.Path]::IsPathRooted($OutDir)) {
    $OutDir
} else {
    Join-Path $repoRoot $OutDir
}
$outDir = [System.IO.Path]::GetFullPath($outDir)
$objDir = Join-Path $outDir "obj"
$dllSource = Join-Path $bridgeDir "pal4_real_compile_bridge.cpp"
$hostSource = Join-Path $bridgeDir "pal4_real_compile_host.cpp"
$dllOut = Join-Path $outDir "pal4_real_compile_bridge.dll"
$dllLib = Join-Path $outDir "pal4_real_compile_bridge.lib"
$dllObj = Join-Path $objDir "pal4_real_compile_bridge.obj"
$hostOut = Join-Path $outDir "pal4_real_compile_host.exe"
$hostObj = Join-Path $objDir "pal4_real_compile_host.obj"

New-Item -ItemType Directory -Force -Path $outDir | Out-Null
New-Item -ItemType Directory -Force -Path $objDir | Out-Null

$vsDevCmd = "C:\\Program Files (x86)\\Microsoft Visual Studio\\2022\\BuildTools\\Common7\\Tools\\VsDevCmd.bat"
if (!(Test-Path $vsDevCmd)) {
    throw "VsDevCmd.bat not found: $vsDevCmd"
}

$compileCommands = @(
    "cl /nologo /std:c++17 /EHsc /MD /utf-8 /DUNICODE /D_UNICODE /Fo`"$dllObj`" /LD `"$dllSource`" /link /OUT:`"$dllOut`" /IMPLIB:`"$dllLib`"",
    "cl /nologo /std:c++17 /EHsc /MD /utf-8 /DUNICODE /D_UNICODE /Fo`"$hostObj`" `"$hostSource`" /link /OUT:`"$hostOut`" user32.lib"
)

foreach ($command in $compileCommands) {
    $cmd = "`"$vsDevCmd`" -arch=x86 -host_arch=x64 >nul && $command"
    cmd.exe /d /s /c $cmd
    if ($LASTEXITCODE -ne 0) {
        throw "Build failed: $command"
    }
}

Write-Output "DLL=$dllOut"
Write-Output "HOST=$hostOut"
