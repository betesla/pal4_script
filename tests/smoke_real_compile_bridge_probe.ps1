$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$gameExe = "I:\Games\PAL4_game\launch.exe"
if (!(Test-Path $gameExe)) {
    throw "launch.exe not found: $gameExe"
}

& (Join-Path $PSScriptRoot "ensure_real_compile_bridge.ps1")

$outPath = Join-Path $repoRoot ".test_tmp\\real_compile_bridge\\smoke_probe_result.json"
python .\tools\real_compile_verify.py --skip-build --game-exe $gameExe --force-cs-mode --call-script-initialize --cleanup-scripts --out $outPath

$json = Get-Content $outPath -Raw | ConvertFrom-Json
if ($json.status -ne "ok") {
    throw "probe status is not ok"
}
if ($json.g_is_csb_mode_after -ne 0) {
    throw "g_IsCSBMode was not forced to 0"
}
if (-not $json.pal_script_exe_get_instance_ok) {
    throw "palScriptExeGetInstance did not succeed"
}
if (-not $json.script_initialize_ok) {
    throw "scriptInitialize did not succeed"
}
if (-not $json.cleanup_scripts_ok) {
    throw "PKFileManager_CleanupAllScripts did not succeed"
}

Write-Output "OK real compile bridge probe smoke passed"
