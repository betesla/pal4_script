$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$gameExe = "I:\Games\PAL4_game\launch.exe"
if (!(Test-Path $gameExe)) {
    throw "launch.exe not found: $gameExe"
}

$sourcePath = Join-Path $repoRoot "spec\\real_compile_smoke.cs"
if (!(Test-Path $sourcePath)) {
    throw "compile smoke source not found: $sourcePath"
}

& (Join-Path $PSScriptRoot "ensure_real_compile_bridge.ps1")

$outPath = Join-Path $repoRoot ".test_tmp\\real_compile_bridge\\smoke_compile_module_result.json"
python .\tools\real_compile_verify.py --skip-build --command compile-cs-module --game-exe $gameExe --file-path $sourcePath --module-name "PAL4-CompileSmoke" --script-name "NewGame" --out $outPath

$json = Get-Content $outPath -Raw | ConvertFrom-Json
if ($json.status -ne "ok") {
    throw "compile-cs-module status is not ok"
}
if (-not $json.compile_success) {
    throw "compile-cs-module did not report compile_success"
}
if (-not $json.add_source_ok) {
    throw "scriptCompileModuleAddSource did not succeed"
}
if (-not $json.execute_module_ok) {
    throw "scriptExecuteModule did not succeed"
}
if (-not $json.function_count_module_name_ok) {
    throw "module function count lookup did not succeed"
}
if ($json.function_count_module_name -lt 1) {
    throw "compiled module did not register any function"
}
if (-not $json.find_function_ok) {
    throw "module function lookup did not succeed"
}
if ($json.find_function_index -lt 0) {
    throw "NewGame function was not found after compile-cs-module"
}

Write-Output "OK real compile bridge compile-cs-module smoke passed"
