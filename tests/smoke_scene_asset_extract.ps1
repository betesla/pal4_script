param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\scene_asset_extract_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$toolOutput = & python .\tools\extract_scene_asset_links.py .\datas\Q01 --output-dir $outDir 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "extract_scene_asset_links.py failed: $($toolOutput | Out-String)"
}

$jsonPath = Join-Path $outDir "Q01.scene_links.json"
$mdPath = Join-Path $outDir "Q01.scene_links.md"

if (!(Test-Path $jsonPath)) {
    throw "scene links json missing: $jsonPath"
}
if (!(Test-Path $mdPath)) {
    throw "scene links markdown missing: $mdPath"
}

$json = Get-Content -Raw -LiteralPath $jsonPath | ConvertFrom-Json

if ($json.evf.event_records.Count -lt 7) {
    throw "expected at least 7 event records, got $($json.evf.event_records.Count)"
}

$ev1 = $json.evf.event_records | Where-Object { $_.event_name -eq 'ev_Q01_Q01_1' } | Select-Object -First 1
if ($null -eq $ev1) {
    throw "ev_Q01_Q01_1 missing from event extract"
}
if ($ev1.script_function -ne 'func1001') {
    throw "ev_Q01_Q01_1 should map to func1001"
}

$ev12 = $json.evf.event_records | Where-Object { $_.event_name -eq 'ev_Q01_Q01_12' } | Select-Object -First 1
if ($null -eq $ev12) {
    throw "ev_Q01_Q01_12 missing from event extract"
}
if ($ev12.script_function -ne 'func2013') {
    throw "ev_Q01_Q01_12 should map to func2013"
}

$worldHook = $json.gob.game_objects | Where-Object { $_.script_functions -contains 'func1012' } | Select-Object -First 1
if ($null -eq $worldHook) {
    throw "func1012 object hook missing from gob extract"
}
if ($worldHook.resource_path -ne 'gamedata\PALWorld\Q01\Q01\') {
    throw "func1012 object should point at gamedata\\PALWorld\\Q01\\Q01\\"
}
if ($worldHook.config_keys -notcontains 'PAL4-GameObject-object-research-num') {
    throw "func1012 object should expose research-num config key"
}

$effectObj = $json.gob.game_objects | Where-Object { $_.object_name -eq 'Jeffect001' } | Select-Object -First 1
if ($null -eq $effectObj) {
    throw "Jeffect001 object missing from gob extract"
}
if ($effectObj.config_keys -notcontains 'PAL4_GameObject-effect-name') {
    throw "Jeffect001 should expose effect-name config key"
}

$npc = $json.npc.npcs | Where-Object { $_.npc_id -eq 'MN001' } | Select-Object -First 1
if ($null -eq $npc) {
    throw "MN001 missing from npc extract"
}
if ($npc.behavior_keys -notcontains 'NPCINFO_Behavior') {
    throw "MN001 should expose NPCINFO_Behavior"
}

if ($json.cam.camera_keys -notcontains 'ScriptCameraLocalDataCache') {
    throw "camera extract should include ScriptCameraLocalDataCache"
}

Write-Host "Scene asset extract smoke passed."
Write-Host "Outputs: $jsonPath ; $mdPath"
