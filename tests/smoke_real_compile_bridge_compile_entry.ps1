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

$outPath = Join-Path $repoRoot ".test_tmp\\real_compile_bridge\\smoke_compile_entry_result.json"
python .\tools\real_compile_verify.py --skip-build --command compile-cs-entry --game-exe $gameExe --file-path $sourcePath --script-path "PAL4-CompileSmoke" --script-full-path "PAL4-CompileSmoke[NewGame]" --script-name "NewGame" --out $outPath

$json = Get-Content $outPath -Raw | ConvertFrom-Json
if ($json.status -ne "ok") {
    throw "compile-cs-entry status is not ok"
}
if (-not $json.compile_success) {
    throw "compile-cs-entry did not report compile_success"
}
if (-not $json.script_object_initialize_ok) {
    throw "scriptObjectInitialize did not succeed"
}
if (-not $json.create_interpreter_ok) {
    throw "CS_CreateScriptInterpreter path did not succeed"
}
if (-not $json.function_count_full_path_ok) {
    throw "function count lookup did not succeed"
}
if ($json.function_count_full_path -lt 1) {
    throw "compiled script did not register any function for the full path"
}
if (-not $json.find_function_ok) {
    throw "function lookup did not succeed"
}
if ($json.find_function_index -lt 0) {
    throw "NewGame function was not found after compile-cs-entry"
}

Write-Output "OK real compile bridge compile-cs-entry smoke passed"
