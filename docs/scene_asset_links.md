# Scene Asset Links

## Purpose

`datas/Q01` 这类场景资源目录里，不只有模型和贴图路径，还混有事件体挂点、对象配置键、NPC 行为缓存、镜头本地缓存等脚本相关信息。

当前仓库提供：

- `tools/extract_scene_asset_links.py`
- `tests/smoke_scene_asset_extract.ps1`
- [scene_script_binding.md](/I:/PAL4/projects/pal4_script_parser/docs/scene_script_binding.md)
- [evf_format.md](/I:/PAL4/projects/pal4_script_parser/docs/evf_format.md)
- [gob_format.md](/I:/PAL4/projects/pal4_script_parser/docs/gob_format.md)

用于先把“稳定可抽的脚本相关索引”导出来，而不要求我们先完全吃透 `evf/gob/npc/cam` 的全部二进制布局。

2026-04-03 起，这个抽取工具已经不再只是“整段 ASCII 扫描”：

- `.evf`
  - 对已命名 `ev_*` record，会按真实长度前缀顺序读取：
  - 现在已进一步升级为直接扫描并校验全部合法 record 起点，因此 `wall* / camWall*` 这类非 `ev_*` 记录也会进入结果
  - 当前 `Q01.evf` 已能稳定导出全部 `13` 条 record
  - 2026-04-03 晚些时候又进一步改成按头部 `count` 线性解析，不再依赖扫描式起点猜测
  - 当前同一套逻辑也已在外部样本 `M01\\1\\1.evf / M03\\1\\1.evf / M07\\4\\4.evf` 上验证
    - `type0 / field1 / string1 / field2 / field3`
    - `scene_name_1 / scene_name_2`
    - `script_function`
    - `property_count`
    - 第一块 `0x50` 属性记录的几何预览
    - post-record clump 的 `reported_length / effective_span / overrun`
- `.gob`
  - 会从 `gamedata\\...` 资源路径锚点反推回记录起点
  - 再顺序读取：
    - `type_id`
    - `instance_token`
    - `resource_key`
    - `variant_key`
    - `callback_name`
- `.cam`
  - 已从之前的“可能夹杂脏尾巴的 ASCII 碎片”收紧成已知缓存键白名单输出

## Current Coverage

对 `datas/Q01`，当前工具会导出四类摘要：

- `Q01.evf`
  - 全部合法 record 名
  - 关联脚本函数名
  - 记录分类
  - `geometry_builder`
  - 对 `type0 = 0` 的 `geometry_flags`
  - 场景名 / 属性块数量
  - 第一块几何记录的中心 / extent / max / min 预览
  - post-record clump 的跨度信息
  - 以及稳定可见的 chunk 结构事实：
    - `child_types`
    - `atomic_child_types`
    - `visible plugin headers`
  - 同一区块附近出现的标签名，如 `wall01`、`camWall`
- `GameObjs.gob`
  - 对象名
  - `type_id`
  - `type_label`
  - 资源路径
  - `resource_key / variant_key`
  - `callback_name`
  - 解释后的 tail 摘要：
    - `active_flag`
    - `atomic_mode`
    - `interaction_flag`
    - `distance_value`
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

这份抽取工具当前是“二进制前缀解析 + 保守辅助摘取”的混合版本，适合回答：

- 哪些事件体直接挂了 `funcXXXX`
- 哪些对象块带脚本相关配置键
- 哪些 NPC / camera 缓存键真实存在

但它现在已经有一部分字段升级成“按真实二进制前缀读”：

- `.evf` 的命名事件前缀
- `.gob` 的对象记录前缀

它还不等于完整格式文档。当前不应过度声称的内容包括：

- 每个区块所有数值字段的精确语义
- `.evf / .gob` 全部 header / record 布局
- 任意标签名和脚本逻辑之间的一一对应关系

这些仍应继续以 IDA 和更多样本闭环。

当前其中一部分已经不是“单纯摘要”了：

- `active_flag`
  - 已由对象渲染/更新链直接坐实
- `interaction_flag`
  - 已由 `handle_player_interaction(...)` 的虚函数检查链坐实
- `distance_value`
  - 已由对象距离判断链坐实为 `float` 距离阈值
- `atomic_mode`
  - 已坐实会进入 `Atomic_Register4 -> Collision_CheckAllObjects3`
  - 当前最稳口径是“per-atomic collision mode”
- `callback_name`
  - 已由对象方法直接消费
  - 在已验证路径里会被当作脚本入口名传给 `CS_CreateScriptInterpreter(...)`
  - 当前语义上已经可视作 `script_entry_name`

## IDA Cross-Checks

当前和这份抽取直接对上的引擎证据已记录在 [ida_foundings.md](/I:/PAL4/projects/pal4_script_parser/docs/ida_foundings.md)：

- `GameObjs.gob` 由对象装配链读取
- `Object_ProcessConfigAndInitialize` 直接消费 `PAL4-GameObject-object-*` 配置键
- `npcInfo.npc` 落成 `NPCINFO_Behavior / NPCINFO_BufferCache`
- `.cam` 初始化为 `ScriptCameraLocalDataCache`
- 事件体管理器 `palEventVolumnMgr` 与 `giEventVolumeVisible(...) -> Object_ToggleScript`
