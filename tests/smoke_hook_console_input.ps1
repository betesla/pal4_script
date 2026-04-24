$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$gameExe = "I:\Games\PAL4_game\launch.exe"
if (!(Test-Path -LiteralPath $gameExe)) {
    throw "launch.exe not found: $gameExe"
}

& (Join-Path $PSScriptRoot "ensure_real_compile_bridge.ps1")

$outPath = Join-Path $repoRoot ".test_tmp\\real_compile_bridge\\hook_console_input_verify.json"
python .\tools\verify_launch_console_input_hook.py --skip-build --game-exe $gameExe --text foo --out $outPath
if ($LASTEXITCODE -ne 0) {
    throw "verify_launch_console_input_hook.py failed"
}

$json = Get-Content $outPath -Raw | ConvertFrom-Json
if ($json.status -ne "ok") {
    throw "hook console verify status is not ok"
}
if ($json.console_active -ne 1) {
    throw "console_active is not 1"
}
if ($json.after_text_buffer -notlike "foo_*") {
    throw "after_text_buffer does not show typed text"
}
if ($json.after_submit_buffer -notlike "_*") {
    throw "after_submit_buffer did not reset to prompt"
}
if ($json.after_output -notmatch "Unknown command: foo") {
    throw "after_output does not contain expected unknown command message"
}

Write-Output "OK hook console input smoke passed"
