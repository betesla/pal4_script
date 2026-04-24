# GOB Format Research

## Scope

这份文档只记录当前对 PAL4 `.gob` 文件的高置信结论。

重点不是“猜字段名”，而是把已经由：

- 原始 `.gob` 字节
- IDA loader / object init 链
- 当前仓库抽取结果

三方闭环过的内容固定下来。

## Current Role

当前最稳的语义结论是：

- `.gob` 是场景对象装配表
- 它不只是模型路径表
- 每条对象记录里同时包含：
  - 对象资源
  - 对象配置
  - 行为/任务配置
  - 并且可以直接挂对象相关脚本函数

## Loader Chain

`.gob` 的原始 loader 已坐实为：

- `DialogManager_LoadDialogsFromConfig_Extended_2` (`0x5A77C0`)

关键行为：

1. 拼出 `...\\GameObjs.gob`
2. `DataStream_CreateContext(2, 1, path)` 打开文件
3. 先读对象数
4. 再读 `count * 4` 的对象类型/工厂索引表
5. 然后逐对象调用 `Object_ProcessContextAndInitialize(...)`

## File Header

`Q01/GameObjs.gob` 头 4 字节：

- `0x00000030`
- 即 `48`

这和 loader 中“先读对象数”的逻辑一致。

紧随其后是 `48` 个 `u32`：

- 当前高置信理解为对象类型 / 工厂索引表
- `Q01` 前几项可以直接读到：
  - `0`
  - `0`
  - `8`
  - `8`
  - `8`
  - ...

## Record Prefix Layout

`Object_ProcessContextAndInitialize` (`0x59A5C0`) 已把 `.gob` 单条记录前半结构坐实为：

1. `DataStream_ReadDataIntoBuffer(...)`
2. `DataStream_ReadDataIntoBuffer(...)`
3. `DataStream_ReadDataIntoBuffer(...)`
4. `DataStream_ReadDataIntoBuffer(...)`
5. `DataStream_ReadData(..., 0x0C)` -> `vec3 A`
6. `DataStream_ReadData(..., 0x0C)` -> `vec3 B`
7. `DataStream_ReadDataIntoBuffer(...)`
8. 4 个 `u32`
9. 若 `context_type == 1 or 2`，后面还有 XML/config tree

## `DataStream_ReadDataIntoBuffer`

`DataStream_ReadDataIntoBuffer` (`0x662B30`) 的格式已经完全明确：

1. 先读 `u32 length`
2. 再读 `length` 字节 payload
3. 把最后一个字节强制写成 `0`

这说明 `.gob` 记录里前 4 个 buffer 和第 5 个 buffer 都是 length-prefixed 字符串 / 缓冲区。

## Q01 First Record

`Q01/GameObjs.gob` 第一条记录起始于：

- `0x00C4`

目前已经能稳定对齐出：

1. `buffer1.len = 2`
   - 内容：`"1\0"`
2. `buffer2.len = 27`
   - 内容：`"gamedata\\PALWorld\\Q01\\Q01\\\0"`
3. `buffer3.len = 2`
   - 内容：`"A\0"`
4. `buffer4.len = 4`
   - 内容：`"t03\0"`
5. `vec3 A`
   - `(-2662.8845, -226.6401, 721.7838)`
6. `vec3 B`
   - `(1.8658, 316.0015, 354.4389)`
7. `buffer5.len = 9`
   - 内容：`"func1012\0"`
8. 后续 4 个 `u32`
9. 再后面进入 XML/config 区

这已经足够说明：

- `func1012` 并不是抽取误抓
- 它确实落在对象记录字段里

第二条未命名对象记录同样带：

- `func1013`

## What The 4 Tail `u32` Already Mean

`.gob` 记录尾部这 4 个 `u32`，现在已经不再是完全黑盒。

`Object_ProcessContextAndInitialize` (`0x59A5C0`) 读取后会把它们放到：

- `this[97]`
- `this[98]`
- `this[99]`
- `this[103]`

其中第一项已经可以直接钉住：

- 读取完后，虚函数 `+156` 会立刻以 `this[97]` 为实参调用
- 对 base object / type0 这条类链，对应的正是：
  - `Object_SetProperty_97_AndHandleDialog` (`0x59A8A0`)

而这条函数的行为很明确：

- `this[97] = a2`
- 当 `a2 == 0` 时：
  - 触发 dialog 内容更新
  - 若挂着 effect，则调用 `EffectSystem_RemoveEffect19(...)`

因此当前高置信解释是：

- `tail_u32[0]`
  - 对应对象的初始“可见 / 激活 / 是否保持效果显示”开关

这也和 `Q01` 观测吻合：

- 世界根对象 `func1012 / func1013`
  - `tail_u32[0] = 1`
- 很多 `effect* / Jeffect*`
  - `tail_u32[0] = 0`

这非常像“对象一开始是否启用/显示”的初始化位。

`Object_HandleEvent` (`0x59A130`) / `Object_HandleEvent_Extended` (`0x59A150`) 也直接印证了这点：

- `this[97] != 0`
  - 正常渲染 / 更新并渲染 clump
- `this[97] == 0`
  - 只有在备用位 `this[113]` 置位时才继续渲染

因此把 `tail_u32[0]` 解释为“初始可见/激活位”已经可以视为高置信结论。

## Tail `u32[1..3]` Feed The Object Property Bank

剩下三项虽然还没完全命名，但它们的落点也已经变清楚了。

`GameManager_GetPropertyByIndex3` (`0x4408D0`) / `GameManager_SetPropertyByIndex3` (`0x4408F0`) 显示：

- 对象有一段从 `this[98]` 开始的、按索引访问的小属性银行
- 当前索引范围是 `0..5`
- 对应：
  - `index 0 -> this[98]`
  - `index 1 -> this[99]`
  - `index 2 -> this[100]`
  - `index 3 -> this[101]`
  - `index 4 -> this[102]`
  - `index 5 -> this[103]`

结合 `.gob` loader 与 XML config loader，可得：

- `tail_u32[1] -> this[98] -> property bank index 0`
- `tail_u32[2] -> this[99] -> property bank index 1`
- `tail_u32[3] -> this[103] -> property bank index 5`

而中间：

- `this[100..102]`

则会在 `Object_ProcessConfigAndInitialize` 里由 `PAL4-GameObject-object-*` 这些 XML 配置键继续覆盖/补入。

也就是说，`.gob` 尾部四个 `u32` 的真实地位更接近：

- “对象启动时的基础属性槽初值”

而不是完全独立的四个一次性标志位。

## `tail_u32[2]` Is The Main Interaction Gate

`tail_u32[2] -> this[99]` 这条链目前也已经能比之前说得更具体。

关键证据：

- `Object_CheckProperties_99_102` (`0x59A880`) 直接返回：
  - `this[99] && this[102] != 0`
- `handle_player_interaction` (`0x425430`) 会通过虚函数 `+132` 调这条检查，再决定该对象是否进入交互候选

而 `this[102]` 已由 `Object_ProcessConfigAndInitialize` 钉住是：

- `PAL4-GameObject-object-research-num`

因此当前高置信解释是：

- `tail_u32[2]`
  - 主交互许可位 / 是否允许这类对象参与“可交互对象”筛选

这也和 `Q01` 样本分布一致：

- `item*`
  - 多为 `1`
- `effect* / sound* / entrance* / tip*`
  - 多为 `0`

## `tail_u32[3]` Is A Distance Threshold

`tail_u32[3] -> this[103]` 目前已经能较高置信解释成距离阈值。

证据链：

- base ctor `Object_Constructor_599F30` 会把 `this[103]` 默认设成：
  - `20.0f`
- `Object_GetProperty_103` (`0x59A9A0`) 直接把 `this[103]` 当 `float/double` 取出
- `Object_ProcessAndCheckConditions` (`0x59A7C0`) 会把“玩家到对象的平方距离”与这条值比较
- 声音对象的更新逻辑（`0x5A6110` 一带）也会通过虚函数 `+144` 取同一个值来做距离门限判断

再看 `Q01` 样本：

- `sound001`
  - `tail_u32[3] = 0x44160000 = 600.0f`
- `item001`
  - `tail_u32[3] = 0x42C80000 = 100.0f`
- `func1012` 世界根对象
  - `tail_u32[3] = 0x42D60000 = 107.0f`

因此当前最稳的表述是：

- `tail_u32[3]`
  - 对象激活 / 交互 / 播放的距离阈值
  - 很可能按 `float` 直接存储
  - 且在若干逻辑里是按“平方距离阈值”去比较

## `tail_u32[1]` Is Used By Atomic Registration

最后一项 `tail_u32[1] -> this[98]` 也已有确定落点：

- `Object_ProcessMovementAndAdapter_2` (`0x59DB70`)
- `Object_ProcessMovementAndAdapter_4` (`0x5A6560`)

都会把 `this[98]` 作为第 3 参传给：

- `Clump_SetProperties(...)`

而 `Clump_SetProperties` 最终会把这项值塞进每个 atomic 的注册记录里（`Atomic_Register4`）。

因此当前可以明确说：

- `tail_u32[1]`
  - 不是直接脚本逻辑位
  - 而是 clump / atomic 注册模式相关的参数

这条链现在又可以再往前推半步，因为 `Atomic_Register4` 的消费者已经找到了：

- `Collision_CheckAllObjects3` (`0x5FF680`)

它会把 `Atomic_Register4` 塞进去的节点当成：

- `node[2]`
  - atomic 指针
- `node[3]`
  - `tail_atomic_mode / this[98]`
- `node[4]`
  - 运行时进入状态位
- `node[5]`
  - `a4`，对 `.gob` 静态对象通常是 `1`
- `node[6]`
  - `a5`，对 `.gob` 静态对象通常是 `0`
- `node[7]`
  - 回调对象指针

其中最重要的事实是：

- `node[3]` 会直接作为 `Collision_CheckLineSegmentIntersection(..., node[3])` 的最后一个参数
- `node[5]` 会作为 `GameWorld_ProcessCollision_2(...)` 的硬门位
- `node[6]` 会作为“是否启用近距进入/离开检测”的开关

这说明 `tail_u32[1]` 的语义已经不只是“atomic 适配模式”这么宽泛，而是更接近：

- 每个 atomic 的碰撞/线段检测模式位
- 或者更保守地说：
  - `per-atomic collision mode`

从 `Q01` 分布看，这也很合理：

- `item001..item008`
  - `tail_atomic_mode = 1`
- 大多数 `effect* / sound* / entrance* / tip* / world-root`
  - `tail_atomic_mode = 0`

也就是说，当前最稳的口径是：

- `tail_u32[1]`
  - 控制该对象 clump 的 atomic 是否以“可碰撞/可线测”的模式注册

## PalMovementAdapter Side Architecture

这轮还补上了 `PalMovementAdapter` 这条管理链的内部结构，它能解释为什么 `Atomic_Register4` 不是孤立逻辑。

`PalMovementAdapter` (`ID 1017`) 底下当前已确认有两个核心子对象：

- `sub0`
  - ctor: `object_constructor_with_init` (`0x428F10`)
  - 负责 4 条链表
- `sub1`
  - ctor: `Object_ConstructorWithInit_4` (`0x429140`)
  - 负责另一批动态对象/查询辅助集合

其中 `sub0` 的 4 条链表当前已能对上：

1. `list +8`
   - 由 `Atomic_Register`
   - 来源：`Clump_LoadAndSetup`
2. `list +20`
   - 由 `Atomic_Register2`
   - 来源：`Clump_LoadAndSetup2`
   - 消费：`Collision_CheckAllObjects`
3. `list +32`
   - 由 `Atomic_Register3`
   - 来源：`Clump_LoadAndSetup3`
   - 消费：`Collision_CheckAllObjects2`
4. `list +44`
   - 由 `Atomic_Register4`
   - 来源：`Clump_SetProperties`
   - 消费：`Collision_CheckAllObjects3`

更重要的是：

- `Atomic_Register / 2 / 3`
  - 都会写入同一套默认节点：
    - `mode = 1`
    - `state = 0`
    - `flag5 = 1`
    - `flag6 = 0`
    - `callback = 0`
- 只有 `Atomic_Register4`
  - 才会把调用者传入的：
    - `mode`
    - `flag5`
    - `flag6`
    - `callback`
  - 原样写进节点

这说明：

- 默认 clump 通道是“统一硬碰撞风格”的注册
- `.gob` / 脚本 / NPC / item 这类对象，则通过 `Atomic_Register4` 走更细粒度的 per-atomic 模式

因此把 `tail_atomic_mode` 解释为：

- `per-atomic collision mode`

现在已经不只是“调用链猜测”，而是放进了整个 `PalMovementAdapter` 的 4-list 架构里。

## A Note On Non-GOB Dynamic Registrations

顺着 `Clump_SetProperties` 再往外看，还能观察到：

- NPC / item / player 等运行时对象常用：
  - `Clump_SetProperties(..., 1, 0, 0, callback_obj)`
- 某些脚本/事件系统对象会用：
  - `Clump_SetProperties(..., mode, 1, 1, callback_obj)`

而 `Collision_CheckAllObjects3` 会把：

- `node[5]`
  - 当作“是否启用硬阻挡型 atomic collision test”开关
- `node[6]`
  - 当作“是否启用近距进入/离开监视”开关
- `node[7]`
  - 当作进入/离开回调目标

所以当前还能看出另一层结构：

- `.gob` 静态对象注册
  - 更偏“静态碰撞/交互”
- 脚本/NPC/运行时对象注册
  - 还会额外挂上进入/离开状态回调

这也解释了为什么 `.gob` 里的 world/item/object 和脚本系统里的临时对象，虽然都走 `Clump_SetProperties`，但行为层次并不完全相同。

## `node[7]` Really Is A State Callback Object

顺着 `Collision_CheckAllObjects3` 再往下，现在已经能把 `node[7]` 的角色说得更具体。

在这条函数里：

- 进入命中/进入近距区间时：
  - 调 `node[7]->vfunc(+4)`
  - 然后把 `node[4] = 1`
- 退出区间时：
  - 调 `node[7]->vfunc(+12)`
  - 然后把 `node[4] = 0`

也就是说，当前高置信结构是：

- `node[4]`
  - 当前 inside/entered 状态位
- `node[7]`
  - 区间进入/离开状态回调对象

而且这条回调并不是空壳。

代表样本是 `item` 对象内部那个 callback 子对象（`+0x6D4` 一带）：

- 它的 `slot1` / `slot3` 会分别走到两条完全不同的对象状态处理逻辑
- 一条会把对象从某些可见/可交互集合里移除
- 另一条会重新把对象加回集合并恢复动画/状态

因此：

- `node[7]` 不是“单纯脚本回调”
- 更像：
  - `enter/leave state transition handler`

只是不同对象类挂进去的 handler 子对象不同，具体进入/离开时做什么也会不同。

另一个很重要的边界是：

- 这条 `callback` 机制主要服务于：
  - NPC
  - runtime item / script object
  - 脚本/事件系统动态创建的对象
- 而不是 `.gob` 静态对象的常规路径

## Common `Clump_SetProperties(...)` Parameter Patterns

这轮还顺手把几条高频注册模式对出来了，它们非常有助于理解“同样都是 clump，为什么行为不一样”。

### 1. Static `.gob` objects

来自：

- `Object_ProcessMovementAndAdapter_2`
- `Object_ProcessMovementAndAdapter_4`

典型形态：

```text
Clump_SetProperties(adapter, clump, this[98], 1, 0, 0)
```

可读成：

- `mode = tail_atomic_mode`
- `flag5 = hard_block_flag`
- `flag6 = proximity_trigger_flag`
- `callback = 0`

也就是说：

- 静态 `.gob` 对象默认会进入自定义 atomic 碰撞链
- 但通常没有 enter/leave callback 对象
- 同时会启用：
  - `hard_block_flag = 1`
  - `proximity_trigger_flag = 0`

当前已确认的静态类型里，这点是一致的：

- `soGOBNormal`
- `soGOBSound`
- `soGOBLocalFloat`
- `soGOBAction`
- `soGOBGetItem`
- `soGOBEffect`

这些类走 `Object_ProcessMovementAndAdapter_*` 时，最终都会把：

- `callback = 0`

传给 `Clump_SetProperties(...)`。

### 2. NPC / runtime item objects

来自：

- `scriptNpcSystemCallback`
- `scriptItemSystemCallback`
- `scriptOnAdd3`

典型形态：

```text
Clump_SetProperties(adapter, clump, 1, 0, 0, callback_obj_or_0)
```

可读成：

- `mode = 1`
- `flag5 = hard_block_flag`
- `flag6 = proximity_trigger_flag`
- `callback = npc/item callback object`

这类对象更像：

- 可被线测/命中
- 但不走静态硬阻挡逻辑
- 也默认不启用近距进入/离开监视
- 是否触发状态切换则取决于 callback 对象

### 3. Script/event-driven objects

来自：

- `scriptDialogueSystemCallback`
- `scriptOnUpdate`

典型形态：

```text
Clump_SetProperties(adapter, clump, mode, 1, 1, callback_obj)
```

可读成：

- `mode = object-provided`
- `flag5 = hard_block_flag`
- `flag6 = proximity_trigger_flag`
- `callback = object state handler`

也就是说这类对象：

- 同时参与更强的碰撞/占位检测
- 还启用了近距/进入离开状态处理

从整体上看，`Clump_SetProperties` 这 4 个参数的组合已经可以视为：

- `mode`
  - atomic 线测/碰撞模式
- `flag5`
  - `hard_block_flag`
  - 控制是否启用 `GameWorld_ProcessCollision_2(...)` 这条硬阻挡型 atomic collision test
- `flag6`
  - `proximity_trigger_flag`
  - 控制是否启用近距进入/离开状态监视
- `callback`
  - 状态切换处理器

## Exact `Atomic_Register4` Node Layout

这轮又把 `Clump_SetProperties -> Atomic_Register4 -> Collision_CheckAllObjects3` 的参数/节点布局压到了逐槽位级别。

`Clump_SetProperties(adapter, clump, mode, flag5, flag6, callback)` 会先把临时参数打包成：

- `temp[0] = adapter`
- `temp[1] = mode`
- `temp[2] = flag5`
- `temp[3] = flag6`
- `temp[4] = callback`

随后 `Atomic_Register4` (`0x5FFBC0`) 为每个 atomic 创建 `0x20` 字节链表节点，并把 `Memory + 2` 开始的 6 个 dword 固定写成：

- `node[2] = atomic_ptr`
- `node[3] = mode`
- `node[4] = entered_state`
- `node[5] = hard_block_flag`
- `node[6] = proximity_trigger_flag`
- `node[7] = callback`

`Collision_CheckAllObjects3` (`0x5FF680`) 对这些槽位的直接用法也已经明确：

- `node[3]`
  - 直接作为 `Collision_CheckLineSegmentIntersection(..., mode)` 的最后一个参数
- `node[5]`
  - 为真时先走 `GameWorld_ProcessCollision_2(...)`
  - 命中后立即把速度向量清零并返回
  - 这是把它命名为 `hard_block_flag` 的直接依据
- `node[6]`
  - 为真时额外构造一条纵向检测线段
  - 其长度直接来自 `a3[3] * 2.5`
  - 命中时走 enter，未命中且此前 inside 时走 leave
  - 这是把它命名为 `proximity_trigger_flag` 的直接依据
- `node[4]`
  - 纯运行时 inside/entered 状态位
  - enter 后置 `1`
  - leave 后清 `0`
- `node[7]`
  - enter 时调用虚表 `+4`
  - leave 时调用虚表 `+12`
  - 属于 enter/leave 状态处理器，不只是“有个回调指针”

## Prefix Fields Across Q01

2026-04-03 又把 `Q01/GameObjs.gob` 的 `48` 条记录前缀做了一次顺序核对。当前样本上，这 `7` 段前缀的角色已经比之前清楚很多：

1. `buffer1`
   - 对象实例名 / 对象实例 token
   - 典型值：
     - `Jeffect001`
     - `effect001`
     - `sound001`
     - `tip01`
     - `title01`
   - 世界根样本里则是 `"1"` / `"2"` 这类编号 token
2. `buffer2`
   - 资源目录
   - 例如：
     - `gamedata\\PALObject\\ZZA\\`
     - `gamedata\\PALObject\\MC\\`
     - `gamedata\\PALWorld\\Q01\\Q01\\`
3. `buffer3`
   - `clump_stem`
   - 即模型主文件 stem
   - 例如：
     - `ZZA`
     - `MC`
     - `OM01`
     - `OT03`
   - 当前文件系统证据已直接对上：
      - `palobject\\MC\\MC.dff`
      - `palobject\\DHA\\DHA.dff`
      - `palobject\\OT01\\OT01.dff`
      - `PALWorld\\q01\\Q01\\A.dff`
4. `buffer4`
   - `variant_or_texture_stem`
   - 即该对象额外使用的变体/贴图/动作 stem
   - 例如：
     - `ZZA1`
     - `MC1`
     - `jg2`
     - `rk`
     - `t03`
   - 当前文件系统证据也已直接对上：
      - `palobject\\MC\\MC1.png`
      - `palobject\\DHA\\DHA1.png`
      - `palobject\\OT01\\rk.png`
      - `PALWorld\\q01\\Q01\\t03.dds`
5. `vec3 A`
6. `vec3 B`
   - 这两组 `vec3` 在 `Object_ProcessContextAndInitialize` 里会被后续虚函数继续消费
7. `buffer5`
   - 独立字符串槽
   - `Q01` 世界根对象里明确就是：
     - `func1012`
     - `func1013`
   - 大多数普通场景对象这里为空串
   - 当前又补到直接 consumer：
     - `Object_ProcessContextAndInitialize` (`0x59A5C0`)
       - 先把它写入对象 `this+0x178`
       - 也就是后续代码里的 `this[94] / this[95]`
     - `scriptExecuteAndHandleErrorsExtended2` (`0x5A4490`)
       - 把它拼成 `[funcXXXX]`
       - 再传给 `CS_CreateScriptInterpreter(...)`
     - `scriptExecuteAndProcessGameEventsExtended` (`0x5A5580`)
       - 也走同一套脚本入口构造链
   - 因而当前最低风险口径已经可以收紧为：
     - `script_entry_name`
   - 仓库工具里暂时仍保留输出字段名：
     - `callback_name`
   - 这是为了兼容现有结果格式，不代表语义上仍不确定
8. 4 个尾部 `u32`
   - 当前仍未完全命名
   - 但其模式在不同对象类之间非常稳定，例如：
     - 多数特效 / 普通物件尾部末项是 `0x42700000`
     - 声音对象尾部末项常见 `0x44160000`

## XML/config tree

`Object_ProcessConfigAndInitialize` (`0x59A360`) 已明确消费 `.gob` 记录后半 XML 树中的：

- `PAL4-GameObject-object-scale`
- `PAL4-GameObject-object-research-num`
- `PAL4-GameObject-object-auto-disappear`
- `PAL4-GameObject-object-store`
- `PAL4-GameObject-object-clip`
- `PAL4-GameObject-object-camera-collide`
- `PAL4-GameObject-object-marker`
- `PAL4-GameObject-object-validfor`
- `PAL4-GameObject-object-hide`
- `PAL4-GameObject-object-hint`

因此 `.gob` 不是“只读前半记录”的格式，后半 XML/config 区同样是核心部分。

## Type Id Evidence From Q01

`Q01/GameObjs.gob` 头部 `48` 个 type/factory id 现在已经能和具体对象类别对上不少：

- `type 0`
  - 当前样本是 `gamedata\\PALWorld\\Q01\\Q01\\` 这两条世界根对象
  - `buffer5` 直接是 `func1012 / func1013`
  - 在 `Game_RegisterGameObjects` 里，这个 id 注册到 `Create_Object_5A4340_Extended`
  - 其 vtable 明确落到：
    - `Object_ProcessConfig_SogobNormal`
    - `Object_ProcessConfig_SogobNormal_Extended`
  - 因而当前已可把 `type 0` 正式收敛为：
    - `soGOBNormal`
  - `Q01` 那两条 world-root style 记录，本质上就是这类对象，只是资源路径指向 `PALWorld\\Q01\\Q01\\`
- `type 3`
  - 当前样本全是 `sound001..sound013`
  - 这类对象会挂 `PAL4-GameObject-sound` 子节点
  - 证据链包括 `Object_InitializeAndProcess_Extended_16` 对 `off_8B993C[0]` 的创建
  - 其 vtable 也已直接落到：
    - `Object_ProcessConfig_SogobSound_Extended_6`
    - `Object_ProcessConfig_SogobSound_Extended_7`
  - 因而当前可正式记为：
    - `soGOBSound`
- `type 5`
  - `Q01` 当前只见 `item101`
  - 这条 id 在 `Game_RegisterGameObjects` 里注册到 `Create_Object_59FC60`
  - 它对应的是 `Object_ProcessConfig_SogobLocalFloat_Extended_2` 这支类
  - 因此它不是此前一度怀疑的 marker 类
  - 当前可正式记为：
    - `soGOBLocalFloat`
- `type 6`
  - 当前样本是 `entrance* / tip* / title*`
  - 这条 id 在 `Game_RegisterGameObjects` 里注册到 `Create_Object_59AA60`
  - 它会直接读 `soGOBAction` 配置模板
  - 代表字段包括：
    - `PAL4_GameObject-action-default-play`
    - `PAL4_GameObject-action-play-times`
    - `PAL4_GameObject-action-holding-end`
  - 因而当前已可正式记为：
    - `soGOBAction`
- `type 7`
  - 当前样本全是 `item001..item008`
  - 这类对象会挂 `PAL4_GameObject-getItem` 子节点
  - 证据链包括：
    - `Object_InitializeAndProcess_Extended_7`
    - `Object_ProcessConfig_SogobGetItem_2`
  - 当前可正式记为：
    - `soGOBGetItem`
- `type 8`
  - 当前样本是 `Jeffect* / effect*`
  - 这类对象会挂 `PAL4_GameObject-effect` 子节点
  - 证据链包括：
    - `Object_InitializeAndProcess_Extended_3`
    - `Object_GetConfigValue_Extended_2`
  - 其 vtable 也已直接落到：
    - `Object_ProcessConfig_SogobEffect`
    - `Object_ProcessConfig_SogobEffect_Extended`
  - 当前可正式记为：
    - `soGOBEffect`

因此，`.gob` 头部这组 type id 已经不是纯“没意义的工厂号”：

- 至少在 `Q01` 上，它已经能稳定区分：
  - `soGOBNormal`
  - `soGOBSound`
  - `soGOBLocalFloat`
  - `soGOBAction`
  - `soGOBGetItem`
  - `soGOBEffect`

## Registration Chain

`Game_RegisterGameObjects` (`0x5B705B`) 现在已经把这批 id 的注册点直接给出来了。对当前最相关的几条：

- `0 -> Create_Object_5A4340_Extended`
- `3 -> Create_Object_5A5FA0_Extended`
- `5 -> Create_Object_59FC60`
- `6 -> Create_Object_59AA60`
- `7 -> Create_Object_59E750_Extended`
- `8 -> Create_Object_59C4C0`

也就是说，`.gob` 文件头的 type id 不是“运行时重新映射”的黑盒值，而是直接参与对象 factory 选择。

## Script / task evidence inside `.gob`

当前已直接观察到 `.gob` 内出现：

- `func1012`
- `func1013`
- `PAL4_GOMTask_*`
- `PAL4_GameObject-machine-*`
- `PAL4_GameObject-getItem-*`

这说明 `.gob` 里同时承载了：

- 对象直接脚本回调
- 对象任务/机械行为配置
- 对象交互/拾取逻辑配置

## Direct `buffer5` Consumers

当前对 `buffer5` 的语义已经不需要只靠样本分布去猜，因为直接 consumer 已经找到：

- `Object_ProcessContextAndInitialize` (`0x59A5C0`)
  - `0x59A684`
    - 读入 `buffer5`
  - `0x59A69E / 0x59A6A4`
    - `StringBufferInit(a1 + 94, ...)`
    - 即写入对象 `this[94] / this[95]`
- `scriptExecuteAndHandleErrorsExtended2` (`0x5A4490`)
  - `0x5A452D`
    - `StringBufferAppend(..., this[94], this[95])`
  - `0x5A45CB`
    - `CS_CreateScriptInterpreter(..., String2[0], (char *)this[94], ...)`
- `scriptExecuteAndProcessGameEventsExtended` (`0x5A5580`)
  - `0x5A561D`
    - `StringBufferAppend(..., this[94], this[95])`
  - `0x5A5688`
    - `CS_CreateScriptInterpreter(..., String2[0], (char *)this[94], ...)`

而且这两条函数本身就在对象类虚表链上。

因此当前最保守、同时也最准确的结论是：

- `buffer5`
  - 在已验证路径里直接充当对象脚本入口名 / 脚本函数名
- 目前还没有直接证据显示它在非空时承担“二级资源绑定”之类的其它主语义

## High-confidence interpretation

当前最稳的整体口径是：

- `.gob` = 对象类型索引表 + 记录流 + XML配置 + 可选对象脚本 / 任务配置

而不是：

- 单纯的“对象名 -> 模型路径”

## Open questions

当前仍未完全钉死的点：

- 4 个尾部 `u32` 的具体语义
- 对象类型索引表里的 `0 / 8 / 7 / 6 ...` 各自对应哪个具体类
- `buffer1` 在编号对象（如 `"1" / "2"`）上的更精确命名边界

对于 `buffer5`，当前更准确的边界应改成：

- 已有直接证据支持它承担脚本入口名语义
- 仍未见到“非脚本 secondary binding” 的直接 consumer
- 所以现阶段不再把它列为主要未解项，只保留对未来反例样本的开放性

## References

- [scene_asset_links.md](/I:/PAL4/projects/pal4_script_parser/docs/scene_asset_links.md)
- [PROGRESS.md](/I:/PAL4/projects/pal4_script_parser/PROGRESS.md)
