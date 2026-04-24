param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\native_api_param_comments_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$m10InitNear = Join-Path $outDir "M10_1_init.near.cs"
$m10Func2004 = Join-Path $outDir "func2004_M10.structured.cs"
$m02Structured = Join-Path $outDir "M02.structured.cs"
$m01Structured = Join-Path $outDir "M01.structured.cs"
$m03Structured = Join-Path $outDir "M03.structured.cs"
$m06Structured = Join-Path $outDir "M06.structured.cs"
$q02Structured = Join-Path $outDir "Q02.structured.cs"
$worldMapStructured = Join-Path $outDir "worldMap.structured.cs"
$musicStructured = Join-Path $outDir "Music.structured.cs"

$toolOutput1 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name M10_1_init --format pal4-near-source --out $m10InitNear 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/M10_1_init pal4-near-source failed: $($toolOutput1 | Out-String)"
}

$toolOutput2 = & python .\tools\decompile_csb.py .\datas\M10.csb --function-name func2004 --format pal4-structured --out $m10Func2004 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M10/func2004 pal4-structured failed: $($toolOutput2 | Out-String)"
}

$toolOutput3 = & python .\tools\decompile_csb.py .\datas\M02.csb --format pal4-structured --out $m02Structured 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M02 pal4-structured failed: $($toolOutput3 | Out-String)"
}

$toolOutput4 = & python .\tools\decompile_csb.py .\datas\M01.csb --format pal4-structured --out $m01Structured 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M01 pal4-structured failed: $($toolOutput4 | Out-String)"
}

$toolOutput5 = & python .\tools\decompile_csb.py .\datas\M03.csb --format pal4-structured --out $m03Structured 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M03 pal4-structured failed: $($toolOutput5 | Out-String)"
}

$toolOutput6 = & python .\tools\decompile_csb.py .\datas\M06.csb --format pal4-structured --out $m06Structured 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py M06 pal4-structured failed: $($toolOutput6 | Out-String)"
}

$toolOutput7 = & python .\tools\decompile_csb.py .\datas\Q02.csb --format pal4-structured --out $q02Structured 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Q02 pal4-structured failed: $($toolOutput7 | Out-String)"
}

$toolOutput8 = & python .\tools\decompile_csb.py .\datas\worldMap.csb --format pal4-structured --out $worldMapStructured 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py worldMap pal4-structured failed: $($toolOutput8 | Out-String)"
}

$toolOutput9 = & python .\tools\decompile_csb.py .\datas\Music.csb --format pal4-structured --out $musicStructured 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "decompile_csb.py Music pal4-structured failed: $($toolOutput9 | Out-String)"
}

$content1 = Get-Content -Raw -LiteralPath $m10InitNear
if ($content1 -notmatch 'giSetObjectVisible\("calCtrl", true\); // 设置场景对象是否可见；参数：第1参=场景对象名，第2参=是否可见') {
    throw "M10/M10_1_init should include parameter meanings for giSetObjectVisible"
}
if ($content1 -notmatch 'giStartUiTimer\(ui_timer_save_data, "func2004"\); // 启动一个 UI 计时器；参数：第1参=计时器保存数据，第2参=回调函数名') {
    throw "M10/M10_1_init should include parameter meanings for giStartUiTimer"
}

$content2 = Get-Content -Raw -LiteralPath $m10Func2004
if ($content2 -notmatch 'giTalk\("酒仙翁：不是让你们动作快一点吗？！", "42536"\); // 显示对白；参数：第1参=对白文本，第2参=语音或文本编号') {
    throw "M10/func2004 should include parameter meanings for giTalk"
}
if ($content2 -notmatch 'giWait\(1\.0\); // 等待指定时长；参数：第1参=等待秒数') {
    throw "M10/func2004 should include parameter meanings for giWait"
}
if ($content2 -notmatch 'giFlashOutBlack\(1\.5, true, true\); // 执行黑场淡出；参数：第1参=持续时长，第2参=附加布尔控制标志1，第3参=附加布尔控制标志2') {
    throw "M10/func2004 should include parameter meanings for giFlashOutBlack"
}

$content3 = Get-Content -Raw -LiteralPath $m02Structured
if ($content3 -notmatch 'giPlayerWalkTo\(leader_player_id, -64\.5487, -114\.688, 298\.378, true\); // 让指定玩家步行到指定位置；参数：第1参=玩家编号，第2参=目标 X 坐标，第3参=目标 Y 坐标，第4参=目标 Z 坐标，第5参=移动控制标志') {
    throw "M02 should include parameter meanings for giPlayerWalkTo"
}

$content4 = Get-Content -Raw -LiteralPath $m01Structured
if ($content4 -notmatch 'giTimeScript\(180\.0, "func9001"\); // 启动一个定时脚本回调；参数：第1参=触发延时秒数，第2参=回调函数名') {
    throw "M01 should include parameter meanings for giTimeScript"
}
if ($content4 -notmatch 'giSetNpcVisible\("4001", false\); // 设置 NPC 是否可见；参数：第1参=NPC 名称或编号，第2参=是否可见') {
    throw "M01 should include parameter meanings for giSetNpcVisible"
}
if ($content4 -notmatch 'giPlayerUnHoldAct\(0\); // 清除角色当前保持或挂起的动作效果；参数：第1参=玩家编号') {
    throw "M01 should include parameter meanings for giPlayerUnHoldAct"
}
if ($content4 -notmatch 'giPlayerRunTo\(0, -498\.0, 39\.0, 2097\.0, false\); // 让指定玩家跑向指定位置；参数：第1参=玩家编号，第2参=目标 X 坐标，第3参=目标 Y 坐标，第4参=目标 Z 坐标') {
    throw "M01 should include parameter meanings for giPlayerRunTo"
}
if ($content4 -notmatch 'giPlayerRunTo\(0, -498\.0, 39\.0, 2097\.0, false\); // 让指定玩家跑向指定位置；参数：第1参=玩家编号，第2参=目标 X 坐标，第3参=目标 Y 坐标，第4参=目标 Z 坐标，第5参=附加布尔控制标志') {
    throw "M01 should include full parameter meanings for giPlayerRunTo"
}
if ($content4 -notmatch 'giNpcEndAction\("MN004", true\); // 结束指定 NPC 的当前动作；参数：第1参=NPC 名称或编号') {
    throw "M01 should include parameter meanings for giNpcEndAction"
}
if ($content4 -notmatch 'giNpcEndAction\("MN004", true\); // 结束指定 NPC 的当前动作；参数：第1参=NPC 名称或编号，第2参=附加布尔控制标志') {
    throw "M01 should include full parameter meanings for giNpcEndAction"
}
if ($content4 -notmatch 'giRandTalkPush\("Cool-J：啥事儿，有事儿尽管说，说了也没啥，啥事儿这么难？"\); // 向随机对白池压入一条候选对白；参数：第1参=候选对白文本') {
    throw "M01 should include parameter meanings for giRandTalkPush"
}
if ($content4 -notmatch 'giScriptMusicStop\(1, 2\.5\); // 停止脚本控制的音乐；参数：第1参=播放参数模式编号，第2参=过渡时长或音量参数') {
    throw "M01 should include parameter meanings for giScriptMusicStop"
}
if ($content4 -notmatch 'giPlayerSetLeader\(0\); // 设置当前队伍领队；参数：第1参=领队玩家编号') {
    throw "M01 should include parameter meanings for giPlayerSetLeader"
}
if ($content4 -notmatch 'giPlayerInTeam\(1, false\); // 将角色加入当前队伍；参数：第1参=玩家编号，第2参=是否显示入队提示') {
    throw "M01 should include parameter meanings for giPlayerInTeam"
}
if ($content4 -notmatch 'giAddProperty\(3101, 1, false\); // 添加一项属性或物品条目；参数：第1参=物品或属性编号，第2参=数量变化值，第3参=是否显示获得提示') {
    throw "M01 should include parameter meanings for giAddProperty"
}
if ($content4 -notmatch 'giAddPlayerFavor\(0, 1, 20\); // 调整角色之间的好感度或亲密度；参数：第1参=角色编号 A，第2参=角色编号 B，第3参=好感度变化值') {
    throw "M01 should include parameter meanings for giAddPlayerFavor"
}
if ($content4 -notmatch 'giPlayMovie\("1L\.bik"\); // 播放一段过场视频；参数：第1参=视频资源名') {
    throw "M01 should include parameter meanings for giPlayMovie"
}
if ($content4 -notmatch 'giOpenMovieFlag\(1\); // 设置过场动画相关标志位；参数：第1参=过场动画标志值') {
    throw "M01 should include parameter meanings for giOpenMovieFlag"
}

$content5 = Get-Content -Raw -LiteralPath $m03Structured
if ($content5 -notmatch 'giPlayerEndMove\(1\); // 结束指定玩家当前移动；参数：第1参=玩家编号') {
    throw "M03 should include parameter meanings for giPlayerEndMove"
}
if ($content5 -notmatch 'giNpcSetPos\("MN001", -652\.651, -53\.575, -1334\.6\); // 设置指定 NPC 位置；参数：第1参=NPC 名称或编号，第2参=目标 X 坐标，第3参=目标 Y 坐标，第4参=目标 Z 坐标') {
    throw "M03 should include parameter meanings for giNpcSetPos"
}
if ($content5 -notmatch 'giEffectPlayWithCurrentPlayer\("H_121", 1\); // 在当前玩家身上播放特效；参数：第1参=特效资源名') {
    throw "M03 should include parameter meanings for giEffectPlayWithCurrentPlayer"
}
if ($content5 -notmatch 'giEffectPlayWithCurrentPlayer\("H_121", 1\); // 在当前玩家身上播放特效；参数：第1参=特效资源名，第2参=特效附加整型参数') {
    throw "M03 should include full parameter meanings for giEffectPlayWithCurrentPlayer"
}
if ($content5 -notmatch 'giPlayerSetEmotion\(1, "103_hm"\); // 设置指定玩家的表情状态；参数：第1参=玩家编号，第2参=表情状态名') {
    throw "M03 should include parameter meanings for giPlayerSetEmotion"
}
if ($content5 -notmatch 'giEventVolumeVisible\("ev_M03_1_13", false\); // 启用或禁用指定事件触发体；参数：第1参=事件触发体名，第2参=是否启用') {
    throw "M03 should include parameter meanings for giEventVolumeVisible"
}
if ($content5 -notmatch 'giNpcEndMove\("MN007"\); // 结束指定 NPC 的当前移动；参数：第1参=NPC 名称或编号') {
    throw "M03 should include parameter meanings for giNpcEndMove"
}
if ($content5 -notmatch 'giNpcBlendIn\("MN001", 2\.0, true\); // 让指定 NPC 执行淡入或显现效果；参数：第1参=NPC 名称或编号，第2参=淡入时长') {
    throw "M03 should include parameter meanings for giNpcBlendIn"
}
if ($content5 -notmatch 'giPlayerOutTeam\(1, false\); // 将角色移出当前队伍；参数：第1参=玩家编号，第2参=是否显示离队提示') {
    throw "M03 should include parameter meanings for giPlayerOutTeam"
}

$content6 = Get-Content -Raw -LiteralPath $m06Structured
if ($content6 -notmatch 'giGOMTouch\("Jeffect001"\); // 触发与指定游戏对象的接触或交互对话；参数：第1参=游戏对象名') {
    throw "M06 should include parameter meanings for giGOMTouch"
}
if ($content6 -notmatch 'giOBJBlendOut\("light01_f", 1\.0, false\); // 让指定场景对象执行淡出或渐隐效果；参数：第1参=场景对象名，第2参=渐隐时长') {
    throw "M06 should include parameter meanings for giOBJBlendOut"
}
if ($content6 -notmatch 'giOBJBlendOut\("light01_f", 1\.0, false\); // 让指定场景对象执行淡出或渐隐效果；参数：第1参=场景对象名，第2参=渐隐时长，第3参=附加布尔控制标志') {
    throw "M06 should include full parameter meanings for giOBJBlendOut"
}
if ($content6 -notmatch 'giPlayerCurrentWalkTo\(182\.469, 1\.6, -107\.992, true\); // 让当前玩家步行到指定位置；参数：第1参=目标 X 坐标，第2参=目标 Y 坐标，第3参=目标 Z 坐标') {
    throw "M06 should include parameter meanings for giPlayerCurrentWalkTo"
}
if ($content6 -notmatch 'giPlayerCurrentWalkTo\(182\.469, 1\.6, -107\.992, true\); // 让当前玩家步行到指定位置；参数：第1参=目标 X 坐标，第2参=目标 Y 坐标，第3参=目标 Z 坐标，第4参=附加布尔控制标志') {
    throw "M06 should include full parameter meanings for giPlayerCurrentWalkTo"
}
if ($content6 -notmatch 'giGOBMovment\("fog", 2\.0, 210\.053, 82\.6001, -67\.1512, false\); // 让指定游戏对象执行一段移动或位移动画；参数：第1参=游戏对象名，第2参=移动时长，第3参=目标 X 坐标，第4参=目标 Y 坐标，第5参=目标 Z 坐标') {
    throw "M06 should include parameter meanings for giGOBMovment"
}
if ($content6 -notmatch 'giGOBMovment\("fog", 2\.0, 210\.053, 82\.6001, -67\.1512, false\); // 让指定游戏对象执行一段移动或位移动画；参数：第1参=游戏对象名，第2参=移动时长，第3参=目标 X 坐标，第4参=目标 Y 坐标，第5参=目标 Z 坐标，第6参=附加布尔控制标志') {
    throw "M06 should include full parameter meanings for giGOBMovment"
}

$content7 = Get-Content -Raw -LiteralPath $q02Structured
if ($content7 -notmatch 'giStartTradeSystem\("shop010", ""\); // 打开交易系统或交易界面；参数：第1参=商店编号，第2参=交易附加信息或业务脚本名') {
    throw "Q02 should include parameter meanings for giStartTradeSystem"
}

$content8 = Get-Content -Raw -LiteralPath $worldMapStructured
if ($content8 -notmatch 'giWorldMapSetState\("M11", 1\); // 设置世界地图状态；参数：第1参=世界地图地点名，第2参=按钮可见性状态值') {
    throw "worldMap should include parameter meanings for giWorldMapSetState"
}

$content9 = Get-Content -Raw -LiteralPath $musicStructured
if ($content9 -notmatch 'giBGMConfigSetMusic\("P02\.mp3"\); // 写入背景音乐播放器的目标曲名；参数：第1参=背景音乐资源名') {
    throw "Music should include precise semantics for giBGMConfigSetMusic"
}

$coverageOutput = & python .\tools\report_native_api_semantics_coverage.py 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "report_native_api_semantics_coverage.py failed: $($coverageOutput | Out-String)"
}
$coverageText = $coverageOutput | Out-String
if ($coverageText -notmatch 'completed_param_notes_missing_total=0') {
    throw "native API coverage should report zero missing completed parameter notes"
}

Write-Host "Native API parameter-comment smoke passed."
Write-Host "Outputs: $m10InitNear ; $m10Func2004 ; $m02Structured ; $m01Structured ; $m03Structured ; $m06Structured ; $q02Structured ; $worldMapStructured ; $musicStructured"
