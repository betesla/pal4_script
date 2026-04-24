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

if ($json.evf.event_records.Count -ne 13) {
    throw "expected exactly 13 event records, got $($json.evf.event_records.Count)"
}

$ev1 = $json.evf.event_records | Where-Object { $_.event_name -eq 'ev_Q01_Q01_1' } | Select-Object -First 1
if ($null -eq $ev1) {
    throw "ev_Q01_Q01_1 missing from event extract"
}
if ($ev1.script_function -ne 'func1001') {
    throw "ev_Q01_Q01_1 should map to func1001"
}
if ($ev1.scene_name_1 -ne 'Q01' -or $ev1.scene_name_2 -ne 'Q01') {
    throw "ev_Q01_Q01_1 should preserve both scene names as Q01"
}
if ($ev1.geometry_builder -ne 'generate_geometry') {
    throw "ev_Q01_Q01_1 should expose generate_geometry builder"
}
if ($ev1.handler_label -ne 'script_trigger_handler') {
    throw "ev_Q01_Q01_1 should expose script_trigger_handler"
}
if ($ev1.property_count -ne 8) {
    throw "ev_Q01_Q01_1 should expose property_count=8"
}
if ($ev1.first_property_extent.Count -ne 3 -or $ev1.first_property_extent[0] -ne 3.0) {
    throw "ev_Q01_Q01_1 should expose first property extent"
}
if ($ev1.tail_u32.Count -ne 2 -or $ev1.tail_u32[0] -ne 1 -or $ev1.tail_u32[1] -ne 0) {
    throw "ev_Q01_Q01_1 should expose trailing evf flags"
}
if ($ev1.post_clump_chunk_type -ne 16) {
    throw "ev_Q01_Q01_1 should expose post-clump chunk type 0x10"
}
if ($ev1.post_clump_reported_overrun -ne 32) {
    throw "ev_Q01_Q01_1 should expose the current +0x20 clump overrun pattern"
}
if ($ev1.post_clump_total_chunk_overrun -ne 44) {
    throw "ev_Q01_Q01_1 should expose the full chunk-end overrun of 0x2C"
}
if (($ev1.post_clump_child_types -join ',') -ne '1,14,26,20') {
    throw "ev_Q01_Q01_1 should expose the visible child chunk chain 0x01/0x0E/0x1A/0x14"
}
if (($ev1.post_clump_atomic_child_types -join ',') -ne '1,3') {
    throw "ev_Q01_Q01_1 should expose the visible atomic child chunk chain 0x01/0x03"
}
if ($ev1.post_clump_atomic_visible_total -ne 112 -or $ev1.post_clump_extension_visible_total -ne 72) {
    throw "ev_Q01_Q01_1 should expose the visible atomic/extension totals 0x70/0x48"
}
if (($ev1.post_clump_extension_visible_plugin_headers -join ',') -ne '8449,8450,8451,8452,3') {
    throw "ev_Q01_Q01_1 should expose the visible extension plugin headers 0x2101/0x2102/0x2103/0x2104/0x0003"
}
if ($ev1.geometry_double_sided -ne $true -or $ev1.geometry_closed_loop -ne $false) {
    throw "ev_Q01_Q01_1 should expose open two-sided geometry flags"
}

$ev12 = $json.evf.event_records | Where-Object { $_.event_name -eq 'ev_Q01_Q01_12' } | Select-Object -First 1
if ($null -eq $ev12) {
    throw "ev_Q01_Q01_12 missing from event extract"
}
if ($ev12.script_function -ne 'func2013') {
    throw "ev_Q01_Q01_12 should map to func2013"
}

$wall01 = $json.evf.event_records | Where-Object { $_.event_name -eq 'wall01' } | Select-Object -First 1
if ($null -eq $wall01) {
    throw "wall01 missing from evf extract"
}
if ($wall01.record_kind -ne 'wall_or_volume') {
    throw "wall01 should classify as wall_or_volume"
}
if ($wall01.handler_label -ne 'passive_region_handler') {
    throw "wall01 should expose passive_region_handler"
}
if ($wall01.field1 -ne 0 -or $wall01.script_function -ne '') {
    throw "wall01 should preserve field1=0 and empty callback"
}

$camWall = $json.evf.event_records | Where-Object { $_.event_name -eq 'camWall' } | Select-Object -First 1
if ($null -eq $camWall) {
    throw "camWall missing from evf extract"
}
if ($camWall.record_kind -ne 'camera_wall') {
    throw "camWall should classify as camera_wall"
}
if ($camWall.geometry_builder -ne 'generate_geometry') {
    throw "camWall should preserve generate_geometry builder in Q01"
}
if ($camWall.handler_label -ne 'passive_camera_region_handler') {
    throw "camWall should expose passive_camera_region_handler"
}
if ($camWall.field1 -ne 4 -or $camWall.property_count -ne 46) {
    throw "camWall should preserve field1=4 and property_count=46"
}
if ($camWall.post_clump_reported_overrun -ne 32) {
    throw "camWall should preserve the same +0x20 clump overrun pattern"
}
if ($camWall.post_clump_total_chunk_overrun -ne 44) {
    throw "camWall should preserve the same full chunk-end overrun pattern"
}
if ($camWall.geometry_double_sided -ne $true -or $camWall.geometry_closed_loop -ne $false) {
    throw "camWall should expose open two-sided geometry flags"
}

$worldHook = $json.gob.game_objects | Where-Object { $_.script_functions -contains 'func1012' } | Select-Object -First 1
if ($null -eq $worldHook) {
    throw "func1012 object hook missing from gob extract"
}
if ($worldHook.resource_path -ne 'gamedata\PALWorld\Q01\Q01\') {
    throw "func1012 object should point at gamedata\\PALWorld\\Q01\\Q01\\"
}
if ($worldHook.type_id -ne 0) {
    throw "func1012 object should preserve gob type_id=0"
}
if ($worldHook.type_label -ne 'soGOBNormal') {
    throw "func1012 object should classify as soGOBNormal"
}
if ($worldHook.instance_token -ne '1' -or $worldHook.resource_key -ne 'A' -or $worldHook.variant_key -ne 't03') {
    throw "func1012 object should expose exact gob prefix tokens"
}
if ($worldHook.object_instance_name -ne '1' -or $worldHook.clump_stem -ne 'A' -or $worldHook.variant_or_texture_stem -ne 't03') {
    throw "func1012 object should expose refined gob prefix aliases"
}
if ($worldHook.callback_name -ne 'func1012') {
    throw "func1012 object should expose callback_name"
}
if ($worldHook.tail_active_flag -ne 1 -or $worldHook.tail_atomic_mode -ne 0 -or $worldHook.tail_interaction_flag -ne 1) {
    throw "func1012 object should expose interpreted gob tail flags"
}
if ([Math]::Abs($worldHook.tail_distance_value - 107.0) -gt 0.001) {
    throw "func1012 object should expose tail distance value 107.0"
}
if ($worldHook.config_keys -notcontains 'PAL4-GameObject-object-research-num') {
    throw "func1012 object should expose research-num config key"
}

$effectObj = $json.gob.game_objects | Where-Object { $_.object_name -eq 'Jeffect001' } | Select-Object -First 1
if ($null -eq $effectObj) {
    throw "Jeffect001 object missing from gob extract"
}
if ($effectObj.type_id -ne 8) {
    throw "Jeffect001 should preserve gob type_id=8"
}
if ($effectObj.type_label -ne 'soGOBEffect') {
    throw "Jeffect001 should classify as soGOBEffect"
}
if ($effectObj.config_keys -notcontains 'PAL4_GameObject-effect-name') {
    throw "Jeffect001 should expose effect-name config key"
}

$soundObj = $json.gob.game_objects | Where-Object { $_.object_name -eq 'sound001' } | Select-Object -First 1
if ($null -eq $soundObj) {
    throw "sound001 missing from gob extract"
}
if ($soundObj.type_id -ne 3) {
    throw "sound001 should preserve gob type_id=3"
}
if ($soundObj.type_label -ne 'soGOBSound') {
    throw "sound001 should classify as soGOBSound"
}
if ([Math]::Abs($soundObj.tail_distance_value - 600.0) -gt 0.001) {
    throw "sound001 should expose tail distance value 600.0"
}

$itemObj = $json.gob.game_objects | Where-Object { $_.object_name -eq 'item001' } | Select-Object -First 1
if ($null -eq $itemObj) {
    throw "item001 missing from gob extract"
}
if ($itemObj.type_id -ne 7) {
    throw "item001 should preserve gob type_id=7"
}
if ($itemObj.type_label -ne 'soGOBGetItem') {
    throw "item001 should classify as soGOBGetItem"
}
if ($itemObj.clump_stem -ne 'DHA' -or $itemObj.variant_or_texture_stem -ne 'DHA1') {
    throw "item001 should expose DHA model stem and DHA1 variant stem"
}
if ($itemObj.tail_atomic_mode -ne 1 -or $itemObj.tail_interaction_flag -ne 1) {
    throw "item001 should preserve collision/interaction-oriented gob tail flags"
}
if ([Math]::Abs($itemObj.tail_distance_value - 100.0) -gt 0.001) {
    throw "item001 should expose tail distance value 100.0"
}

$tipObj = $json.gob.game_objects | Where-Object { $_.object_name -eq 'tip01' } | Select-Object -First 1
if ($null -eq $tipObj) {
    throw "tip01 missing from gob extract"
}
if ($tipObj.type_id -ne 6 -or $tipObj.type_label -ne 'soGOBAction') {
    throw "tip01 should classify as soGOBAction"
}
if ($tipObj.clump_stem -ne 'OM01' -or $tipObj.variant_or_texture_stem -ne 'jg2') {
    throw "tip01 should expose OM01 model stem and jg2 variant stem"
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
$invalidCamKeys = $json.cam.camera_keys | Where-Object {
    $_ -notmatch '^(ScriptCameraLocalDataCache|SCLD_Extend(?:_(?:eye|lookat)_(?:x|y|z))?)$'
}
if ($invalidCamKeys.Count -ne 0) {
    throw "camera extract still contains noisy keys: $($invalidCamKeys -join ', ')"
}

Write-Host "Scene asset extract smoke passed."
Write-Host "Outputs: $jsonPath ; $mdPath"
