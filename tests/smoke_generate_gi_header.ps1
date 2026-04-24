$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\generate_gi_header_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$outPath = Join-Path $outDir "pal4_script_api.h"

python .\tools\generate_gi_header.py --out $outPath

if (!(Test-Path $outPath)) {
    throw "expected generated header at $outPath"
}

$content = Get-Content -Raw -LiteralPath $outPath
if ($content -notmatch '#ifndef PAL4_SCRIPT_API_H') {
    throw "missing include guard in generated header"
}
if ($content -notmatch 'typedef const char\* string;') {
    throw "missing string typedef in generated header"
}
if ($content -notmatch 'extern int global_mvar;') {
    throw "missing global_mvar declaration in generated header"
}
if ($content -notmatch 'extern int npc_a;') {
    throw "missing npc_a declaration in generated header"
}
if ($content -notmatch 'extern int maze_var10;') {
    throw "missing maze_var10 declaration in generated header"
}
if ($content -notmatch 'void giTalk\(string text, string voice_id\);') {
    throw "missing readable giTalk parameter names in generated header"
}
if ($content -notmatch 'void giSetObjectVisible\(string object_name, bool visible\);') {
    throw "missing named bool parameter for giSetObjectVisible"
}
if ($content -notmatch 'void giCameraCtrlYPR\(float yaw, float pitch, float roll, bool keep_look_at\);') {
    throw "missing readable giCameraCtrlYPR parameter names"
}
if ($content -notmatch 'void giArenaLoad\(string module_name, string scene_name, string area_name, bool immediate\);') {
    throw "missing readable giArenaLoad parameter names"
}
if ($content -notmatch 'void giBGMConfigSetMusic\(string music_name\);') {
    throw "missing readable giBGMConfigSetMusic parameter name"
}
if ($content -notmatch 'float giCameraGetYaw\(void\);') {
    throw "missing zero-argument float-return declaration"
}
if ($content -notmatch 'void giFlashOutBlack\(float duration, bool hold_black_screen, bool wait_until_done\);') {
    throw "missing readable giFlashOutBlack parameter names"
}
if ($content -notmatch 'int giCameraRunSingle\(string sequence_name, bool wait_until_done\);') {
    throw "missing readable giCameraRunSingle wait flag name"
}
if ($content -notmatch 'void giPlayerWalkTo\(int player_id, float target_x, float target_y, float target_z, bool wait_until_done\);') {
    throw "missing readable giPlayerWalkTo wait flag name"
}
if ($content -notmatch 'void giCameraSetMode\(int mode_index, bool sync_player_state\);') {
    throw "missing readable giCameraSetMode bool parameter name"
}
if ($content -notmatch '// source: signature\+ida-callback:Music_SetBuffer\+ida-callchain:SetBackgroundMusic; confidence: high') {
    throw "missing source/confidence annotation for giBGMConfigSetMusic"
}

Write-Output "OK generate_gi_header smoke passed"
