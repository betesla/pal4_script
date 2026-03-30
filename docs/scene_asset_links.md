# Scene Asset Links

## Purpose

`datas/Q01` 这类场景资源目录里，不只有模型和贴图路径，还混有事件体挂点、对象配置键、NPC 行为缓存、镜头本地缓存等脚本相关信息。

当前仓库提供：

- `tools/extract_scene_asset_links.py`
- `tests/smoke_scene_asset_extract.ps1`

用于先把“稳定可抽的脚本相关索引”导出来，而不要求我们先完全吃透 `evf/gob/npc/cam` 的全部二进制布局。

## Current Coverage

对 `datas/Q01`，当前工具会导出四类摘要：

- `Q01.evf`
  - 事件体名
  - 关联脚本函数名
  - 同一区块附近出现的标签名，如 `wall01`、`camWall`
- `GameObjs.gob`
  - 对象名
  - 资源路径
  - 对象区块中出现的脚本函数名
  - 被对象系统真实消费的 `PAL4-GameObject-*` 配置键
- `npcInfo.npc`
  - NPC ID
  - `NPCINFO_*` 行为/缓存键
  - 默认动作名
- `MC001.cam`
  - `ScriptCameraLocalDataCache`
  - `SCLD_*` 镜头缓存键

## Usage

```powershell
python .\tools\extract_scene_asset_links.py .\datas\Q01 --output-dir .\.test_tmp\scene_asset_extract
```

输出文件：

- `.test_tmp\scene_asset_extract\Q01.scene_links.json`
- `.test_tmp\scene_asset_extract\Q01.scene_links.md`

## Evidence Boundary

这份抽取工具当前是“字符串分段 + 已知键模式”的保守版本，适合回答：

- 哪些事件体直接挂了 `funcXXXX`
- 哪些对象块带脚本相关配置键
- 哪些 NPC / camera 缓存键真实存在

它还不等于完整格式文档。当前不应过度声称的内容包括：

- 每个区块所有数值字段的精确语义
- `.evf / .gob` 全部 header / record 布局
- 任意标签名和脚本逻辑之间的一一对应关系

这些仍应继续以 IDA 和更多样本闭环。

## IDA Cross-Checks

当前和这份抽取直接对上的引擎证据已记录在 [ida_foundings.md](/I:/PAL4/projects/pal4_script_parser/docs/ida_foundings.md)：

- `GameObjs.gob` 由对象装配链读取
- `Object_ProcessConfigAndInitialize` 直接消费 `PAL4-GameObject-object-*` 配置键
- `npcInfo.npc` 落成 `NPCINFO_Behavior / NPCINFO_BufferCache`
- `.cam` 初始化为 `ScriptCameraLocalDataCache`
- 事件体管理器 `palEventVolumnMgr` 与 `giEventVolumeVisible(...) -> Object_ToggleScript`
