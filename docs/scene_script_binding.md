# Scene Script Binding

## Purpose

这份文档专门回答一个更直接的问题：

- 场景里的物体是怎么挂脚本的
- 场景里的“事件”又是什么

它不是替代：

- [evf_format.md](/I:/PAL4/projects/pal4_script_parser/docs/evf_format.md)
- [gob_format.md](/I:/PAL4/projects/pal4_script_parser/docs/gob_format.md)

而是把两者在引擎里的分工关系收成一张更容易使用的图。

## High-level Model

当前最稳的结论是：

- `.gob`
  - 负责“场景对象”
  - 即：
    - 模型/资源路径
    - 对象类别
    - 对象配置
    - 对象交互/动画/拾取/音效等行为参数
    - 以及对象级脚本回调
- `.evf`
  - 负责“事件体 / 触发体 / 墙体 / 镜头墙 / 特殊区域”
  - 即：
    - 区域名字
    - 区域类型
    - 区域几何
    - 以及区域级脚本回调

因此：

- 物体挂脚本
  - 主要看 `.gob`
- 进入某个体积区触发脚本
  - 主要看 `.evf`

## Load Order In Engine

当前已确认的关键装载链：

1. `InitializeGameWorldAndLoadScene` (`0x5193E0`)
2. 加载场景对象：
   - `DialogManager_LoadDialogsFromConfig_Extended_2` (`0x5A77C0`)
   - 目标文件：
     - `GameObjs.gob`
3. 加载事件体：
   - `sub_64EEB0` (`0x64EEB0`)
   - 目标文件：
     - `<scene>\<scene>.evf`

这说明：

- `.gob` 和 `.evf` 都是场景加载主链的一部分
- 不是临时脚本层自己再去读的旁路资源

## Object-level Script Binding (`.gob`)

`.gob` 单条记录当前已经能稳定拆成：

1. `object_instance_name`
2. `resource_path`
3. `clump_stem`
4. `variant_or_texture_stem`
5. `vec3_a`
6. `vec3_b`
7. `callback_name`
8. 4 个 `tail_u32`
9. 后续 XML/config tree

其中最关键的是第 7 项：

- `callback_name`

在 `Q01/GameObjs.gob` 里，已经直接看到：

- world-root record 1
  - `callback_name = func1012`
- world-root record 2
  - `callback_name = func1013`

因此：

- `.gob` 里确实可以直接把对象挂到脚本函数
- 这不是抽取误判

而且这条结论现在已经有了直接 consumer 证据，不再只靠 `Q01` 样本里“看起来像 `funcXXXX`”：

- `Object_ProcessContextAndInitialize` (`0x59A5C0`)
  - 把 `.gob buffer5` 写入对象 `this+0x178`
  - 也就是后续对象方法里的 `this[94] / this[95]`
- `scriptExecuteAndHandleErrorsExtended2` (`0x5A4490`)
  - 先把 `this[94]` 拼成 `[funcXXXX]`
  - 再调用 `CS_CreateScriptInterpreter(...)`
- `scriptExecuteAndProcessGameEventsExtended` (`0x5A5580`)
  - 也走同一套入口构造与解释器创建链

因此从语义上说：

- `callback_name`
  - 现在已经可以视作对象脚本入口名

仓库工具暂时仍保留字段名 `callback_name`，只是为了兼容现有输出格式。

## Object Type Decides Behavior Family

`.gob` 头部的 `type_id` 会直接决定对象走哪条 factory / vtable 家族。

当前已较稳的映射：

- `0 -> soGOBNormal`
- `3 -> soGOBSound`
- `5 -> soGOBLocalFloat`
- `6 -> soGOBAction`
- `7 -> soGOBGetItem`
- `8 -> soGOBEffect`

这意味着：

- 同样是“挂了 funcXXXX 的对象”，不同 `type_id` 的运行时行为完全可能不同
- 不能只看有没有脚本函数名，还要看对象类

## Object Tail Fields

`.gob` 尾部 4 个 `u32` 目前已可较高置信解释为：

- `tail_u32[0]`
  - `active_flag`
  - 初始可见 / 激活位
- `tail_u32[1]`
  - `atomic_mode`
  - 当前最稳口径：
    - `per-atomic collision mode`
- `tail_u32[2]`
  - `interaction_flag`
  - 主交互许可位
- `tail_u32[3]`
  - `distance_value`
  - 按 `float` 存储的距离阈值

这也说明：

- `.gob` 并不是“只指定脚本函数名”
- 它同时还定义：
  - 这个对象是否激活
  - 是否参与交互
  - 是否参与碰撞/线测
  - 交互/触发的距离尺度

## Event-level Script Binding (`.evf`)

`.evf` 单条 record 当前已经能稳定拆出：

1. `record_name`
2. `type0`
3. `field1`
4. `string1`
5. `field2`
6. `field3`
7. `scene_name_1`
8. `scene_name_2`
9. `script_function`
10. `property_count`
11. `property_count * 0x50` 几何块
12. 尾部 2 个 `u32`
13. post-record clump

其中最关键的是第 9 项：

- `script_function`

当它非空时：

- 这条 record 是脚本事件体

例如 `Q01.evf`：

- `ev_Q01_Q01_1 -> func1001`
- `ev_Q01_Q01_5 -> func1006`
- `ev_Q01_Q01_4 -> func2006`
- `ev_Q01_Q01_6 -> func1004`
- `ev_Q01_Q01_12 -> func2013`

而当它为空时：

- 这条 record 仍然是有效区域/体积记录
- 只是它不直接回调脚本函数

例如：

- `wall01`
- `camWall`
- `leaping_area0`
- `ignwall01`

## What “事件” Means Here

在 PAL4 这套资源里，“事件”不是一个单独统一概念，而是至少分成两层：

1. 对象级事件
   - 由 `.gob` 对象记录驱动
   - 例如对象交互、拾取、动画、音效、对象脚本回调
2. 区域级事件
   - 由 `.evf` 区域记录驱动
   - 例如进入触发区、镜头墙、跳跃区、特殊控制区

所以如果问“脚本中的事件是什么”，当前更准确的说法是：

- 一部分事件是对象自己挂的
- 一部分事件是进入某个几何区域时触发的

## Current Record Families Seen In `.evf`

当前已经观察到这些全局高频 record 家族：

- 普通脚本事件体：
  - `(type0=0, field1=1)`
- 墙体/边界：
  - `(type0=0, field1=0)`
- 镜头墙：
  - `(type0=0, field1=4)`
  - `(type0=1, field1=4)`
- 跳跃/跃迁区域：
  - `(type0=1, field1=2)`
  - 代表：
    - `jump*`
    - `leaping_area*`
- 忽略墙：
  - `(type0=1, field1=3)`
  - 代表：
    - `ignwall*`
- 特殊脚本控制区：
  - `(type0=2, field1=5)`
  - 代表：
    - `ctrl*`
    - `wineIsAll`
    - `A/B/...`

因此，“事件”并不等于只有 `ev_*`。

## `field1` Is A Handler Class Key

除了体积名字和几何外，`.evf` 里另一个很重要的量是：

- `field1`

当前已经能较高置信把它理解成：

- 事件体管理器为这条 record 选择哪种 handler 小对象

目前最稳的映射包括：

- `1`
  - 普通脚本触发 handler
- `2`
  - `jump / leaping_area` 一类 actor-control toggle handler
- `3`
  - `ignwall` 一类 movement-adapter toggle handler
- `5`
  - 特殊脚本控制区 handler

而：

- `0`
- `4`

当前更准确的口径是：两者都属于被动区域 handler 家族，但不是同一个 creator：

- `0`
  - 更多对应 `wall*`
  - `passive_region_handler`
- `4`
  - 更多对应 `camWall*`
  - `passive_camera_region_handler`

## Practical Rule Of Thumb

如果现在要判断某个场景逻辑应该去哪里找：

- 找“某个物件点一下为什么执行 funcXXXX”
  - 先看 `.gob`
- 找“走进某个区域为什么触发 funcXXXX”
  - 先看 `.evf`
- 找“为什么这个体积不回调脚本，但会挡路/改镜头/允许跳跃”
  - 也看 `.evf`
- 找“为什么这个对象能拾取/能播音效/能播放动作”
  - 优先看 `.gob` 的 `type_id + config_keys + tail fields`

## Current Boundary

当前已经比较稳的部分：

- `.gob` 和 `.evf` 的分工
- 两者在引擎主装载链里的位置
- `.gob` 的对象级脚本回调字段
- `.gob` 前缀字段里：
  - `buffer3 -> clump_stem`
  - `buffer4 -> variant_or_texture_stem`
- `.evf` 的区域级脚本回调字段
- `.gob` 主要类型族
- `.evf` 主要 record 家族
- `PalMovementAdapter` 下“默认 3 条 clump 通道 + 1 条自定义 atomic 通道”的碰撞/触发结构
- `Atomic_Register4` 节点里的 `callback` 实际是“进入/离开状态处理器”
- `Clump_SetProperties(mode, flag5, flag6, callback)` 这组参数在静态对象 / NPC / 事件对象上的常见组合
- `.gob` 静态对象通常 `callback = 0`，而 enter/leave 状态处理主要属于运行时对象路径
- `flag5 / flag6` 当前也已可收敛成：
  - `hard_block_flag`
  - `proximity_trigger_flag`

仍在继续深化的部分：

- `.evf` 若干少见 `type0/field1` 组合的精确业务语义
- `Atomic_Register4` 节点里剩余状态位/回调位的精确名字

这里也补一条当前已钉住、无需再回退的点：

- `.gob buffer5`
  - 已有直接 consumer
  - 当前不再是主要未解项
  - 只是仍未看到“非脚本 secondary binding”反例
