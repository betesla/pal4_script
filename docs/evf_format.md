# EVF Format Research

## Scope

这份文档只记录当前对 PAL4 `.evf` 文件的高置信结论。

它不追求一次性写成“完全格式说明书”，而是把已经由：

- 原始文件字节
- IDA loader / parser 函数
- 当前仓库抽取结果

三方闭环过的内容单独固定下来，方便后续继续补全。

## Current Role

当前最稳的语义结论是：

- `.evf` 负责“事件体 / 触发区 -> 脚本函数”的绑定
- `.cs / .csb` 提供这些 `funcXXXX` 的实现

代表样本见：

- [Q01.scene_links.md](/I:/PAL4/projects/pal4_script_parser/.test_tmp/scene_asset_extract/Q01.scene_links.md)

其中已直接抽到：

- `ev_Q01_Q01_1 -> func1001`
- `ev_Q01_Q01_5 -> func1006`
- `ev_Q01_Q01_4 -> func2006`
- `ev_Q01_Q01_6 -> func1004`
- `ev_Q01_Q01_12 -> func2013`

## Loader Chain

`.evf` 的原始 loader 目前已坐实为：

- `InitializeGameWorldAndLoadScene` (`0x5193E0`)
  - 直接调用 `sub_64EEB0` (`0x64EEB0`)

`sub_64EEB0` 的关键行为：

1. 拼接路径
2. 追加扩展名 `".evf"`
3. `DataStream_CreateContext(2, 1, path)` 打开文件
4. 读首个 `u32` 作为 record 数
5. 每条 record 分配 `0xAC` 字节对象
6. 交给 `EffectSystem_ReadFromStream` (`0x64E460`) 解析

当前高置信路径模式是：

```text
<scene_root>\<scene_name>\<scene_name>.evf
```

这与实际样本：

- `datas\Q01\Q01.evf`

一致。

## File Header

`Q01.evf` 头 4 字节：

- `0x0000000D`
- 即 `13`

这与 loader 中“先读一个 `u32` 作为 record 数”的逻辑一致。

## Record Layout

### Top-level record

`sub_64EEB0` 每条 record 的高层结构是：

1. `EffectSystem_ReadFromStream(record, stream, flag)`
2. 其中 `record` 固定大小为 `0xAC`

### What `EffectSystem_ReadFromStream` reads

`EffectSystem_ReadFromStream` (`0x64E460`) 的顺序已经明确：

1. `DataStream_ReadString(...)`
2. `u32`
3. `EffectSystem_ReadDataFromStream(...)`
4. `u32 property_count`
5. `property_count * 0x50` 字节属性块
6. 结尾两个 `u32`
7. 可选 RenderWare `Clump` chunk

### What `EffectSystem_ReadDataFromStream` reads

`EffectSystem_ReadDataFromStream` (`0x64BC70`) 又进一步把中间那段拆成：

1. `u32`
2. `string`
3. `u32`
4. `u32`
5. `string`
6. `string`
7. `string`

## Q01 First Record

按真实 loader 顺序，`Q01.evf` 第一条 record 现在已可拆成：

1. `string = "ev_Q01_Q01_1"`
2. `u32 = 0`
3. `u32 = 1`
4. `string = ""`
5. `u32 = 0`
6. `u32 = 0`
7. `string = "Q01"`
8. `string = "Q01"`
9. `string = "func1001"`
10. `u32 property_count = 8`
11. 后跟 `8 * 0x50` 字节属性块
12. 再后是两个尾部 `u32`

第二条 `ev_Q01_Q01_5 -> func1006` 已验证复用同样布局。

## All 13 Records In `Q01.evf`

`Q01.evf` 文件头声明的 `13` 条 record，现在已经可以按同一套前缀规则全部切出来，而不再只靠 `ev_*` 字符串锚点。

当前 `13` 条依次是：

1. `ev_Q01_Q01_1 -> func1001`
2. `ev_Q01_Q01_5 -> func1006`
3. `ev_Q01_Q01_4 -> func2006`
4. `ev_Q01_Q01_7 -> func1007`
5. `ev_Q01_Q01_8 -> func2007`
6. `ev_Q01_Q01_6 -> func1004`
7. `wall01 -> ""`
8. `camWall -> ""`
9. `camWall02 -> ""`
10. `ev_Q01_Q01_12 -> func2013`
11. `wall02 -> ""`
12. `wall03 -> ""`
13. `wall04 -> ""`

这说明此前缺的 6 条并不是“无名噪声记录”，而是：

- `wall*`
- `camWall*`

这两类明确命名的 record。

现在这套切分已经不再只是 `Q01` 特例。用同一套“头部 `count` + 线性跳下一条”的逻辑，外部样本也已验证：

- `M01\\1\\1.evf`
  - 头部 `count = 4`
  - 实际切出 `4` 条
- `M03\\1\\1.evf`
  - 头部 `count = 13`
  - 实际切出 `13` 条
- `M07\\4\\4.evf`
  - 头部 `count = 4`
  - 实际切出 `4` 条

这意味着 `.evf` 的 record 流已经可以按真实顺序稳定线性解析，而不必继续回退到“扫字符串猜起点”。

## `field1` Classification

`Q01.evf` 这 `13` 条 record 的 `field1` 当前只出现了三种值：

- `1`
  - 全部是 `ev_* -> funcXXXX`
- `0`
  - 全部是 `wall*`
- `4`
  - 全部是 `camWall*`

这不是纯经验分组，因为 `EffectSystem_SetTypeAndColor` (`0x64C0B0`) 会直接把这个值作为：

- handler 查找 key
- 默认颜色选择 key

也就是说，`field1` 至少是引擎内部真实在用的“子类型 / 类别编号”。

当前最稳的口径是：

- `field1 = 1`
  - 脚本事件体
- `field1 = 0`
  - 墙 / 体积边界类记录
- `field1 = 4`
  - 镜头墙类记录

其中“墙 / 镜头墙”这两个中文名字，仍是依据 `wall* / camWall*` 记录名做的保守翻译；它们是高概率解释，不是引擎内原始枚举名。

补一个横向样本：

- `M03\\1\\1.evf` 里一批 `leaping_area*` record 当前表现为：
  - `type0 = 1`
  - `field1 = 2`
  - `func = ""`

这说明：

- `.evf` 的第一字符串本质上是“record 名 / 体积名”
- 非脚本 record 并不只有 `wall* / camWall*`
- `field1` 也并不只出现 `0 / 1 / 4`

所以当前最准确的说法应是：

- 在 `Q01` 上，`field1=0/1/4` 已经能清晰分成三类
- 但放到全游戏，`field1` 还存在更多子类型，`2` 已至少由 `leaping_area*` 这组样本坐实

## Global `type0 / field1` Table

目前又额外对外部 `119` 个 `.evf` 样本、共 `444` 条 record 做了一轮组合汇总。当前最稳定的几组如下：

- `(type0=0, field1=1)`
  - 最常见
  - 主体是普通脚本事件体
  - 代表：
    - `ev_Q14_BN01_0 -> func1002`
- `(type0=0, field1=0)`
  - 主体是 `wall*`
  - 也夹杂少量“名字仍是 `ev_*`、但没有脚本函数”的非脚本占位 record
- `(type0=0, field1=4)`
  - 主体是 `camWall*`
  - 也见到少量非脚本特殊区
- `(type0=1, field1=1)`
  - 一批非 `ev_*` 的脚本事件区
  - 代表：
    - `invalidArea*`
    - `cameraChange*`
- `(type0=1, field1=2)`
  - `jump* / leaping_area*`
  - 当前可视作“跳跃/跃迁区域”这类非脚本记录
- `(type0=1, field1=3)`
  - `ignwall*`
  - 当前可视作“忽略墙 / 特殊墙”类非脚本记录
- `(type0=1, field1=4)`
  - `camWall*` 的另一种 builder 变体
- `(type0=2, field1=5)`
  - 一批脚本事件区
  - 代表：
    - `ctrl01`
    - `wineIsAll`
    - `A / B / D / F / H`
  - 当前高概率是“特殊控制/配对区域”类脚本触发记录

因此，当前全局口径可以先收成：

- `type0`
  - 几何构建器模式
- `field1`
  - 事件/体积子类型编号
- `record_name`
  - 再把这些子类型映射到更接近业务的名字，如：
    - `wall*`
    - `camWall*`
    - `jump*`
    - `ignwall*`
    - `invalidArea*`
    - `ctrl*`

## `field1` Handler Registration Table

目前又沿着 `Game_RegisterGameObjects -> sub_64EA10 -> sub_64F140` 这条链，把 `field1` 的 handler 注册表补了一层。

当前可较高置信对上的项是：

- `field1 = 0`
  - key 来自 `CS_TextScriptInterpreter_ValidateScript() -> 0`
  - creator:
    - `Create_Object_5A9370_Extended`
  - 对应对象：
    - `off_849340`
  - 当前口径：
    - 被动体积/墙体 handler
- `field1 = 1`
  - key 来自 `csb_BinaryScriptInterpreter_ValidateBytecode() -> 1`
  - creator:
    - `Create_Object_8493C0`
  - 核心 enter 行为：
    - `scriptExecuteAndHandleErrorsExtended3`
  - 当前口径：
    - 普通脚本触发 handler
- `field1 = 2`
  - key 来自 `getScriptVersion() -> 2`
  - creator:
    - `Create_Object_849368`
  - enter/leave 行为：
    - `ActorControl_SetProperty_32_To_0`
    - `ActorControl_SetProperty_32_To_1`
  - 当前口径：
    - `jump / leaping_area` 一类 actor-control toggle handler
- `field1 = 3`
  - key 来自 `Return_Three_Function() -> 3`
  - creator:
    - `Create_Object_849354`
  - enter/leave 行为：
    - `MovementAdapter_SetFlag_16_To_1`
    - `MovementAdapter_SetFlag_16_To_0`
  - 当前口径：
    - `ignwall` 一类 movement-adapter toggle handler
- `field1 = 4`
  - key 来自 `_RTC_NumErrors_0() -> 4`
  - 注册目标实际立即数是：
    - `0x5A92F0 = Create_Object_5A9370`
  - 它创建的是：
    - `off_849318`
  - 当前口径：
    - `passive_camera_region_handler`
  - 这说明 `field1 = 4` 不再需要视作“和 field1=0 共享同一 creator 的歧义项”
  - 它和 `field1 = 0` 的关系更准确地说是：
    - 两者都属于被动区域 handler 家族
    - 但对应的是不同的小对象 / vtable
- `field1 = 5`
  - key 来自 `_RTC_NumErrors_1() -> 5`
  - creator:
    - `Create_Object_8493D4`
  - 核心 enter 行为：
    - `scriptExecuteAndHandleErrorsExtended4`
  - 当前口径：
    - 特殊脚本控制区 handler
    - 与 `(type0=2, field1=5)` 的 `ctrl* / wineIsAll / A/B/...` 这批样本吻合

这张表的意义在于：

- `field1` 不只是“分类编号”
- 它已经可以直接视为：
  - “进入/离开某类区域时要挂哪条 handler 小对象”

## Post-record Clump Span

`.evf` 每条 record 在：

- `property_count * 0x50`
- 两个尾部 `u32`

之后，都会紧跟一个 `type = 0x10` 的 RenderWare clump-like 区块。

当前最重要的新发现是：

- 这个 post-record clump 区块不能直接按 header 里的 `reported_length` 线性跳过
- 实际“到下一条 record 的有效跨度”稳定等于：

```text
reported_length - 0x20
```

目前已在这些样本上复核：

- `Q01.evf`
- `M01\\1\\1.evf`
- `M03\\1\\1.evf`
- `M07\\4\\4.evf`

全部都稳定出现：

- `post_clump_reported_overrun = 0x20`

这条规律现在已经正式用于线性 record 解析。

## Why The Clump Span Overruns

这轮把字节级现象又往前推了一步。当前更准确的说法不再是“只有一个 `+0x20`”，而是：

- 当前工具里的：
  - `post_clump_reported_overrun = 0x20`
  - 只是一个“`reported_length - (next_record_start - chunk_header_start)`”的混合指标
- 如果按 RenderWare chunk 的标准“header + payload”总长度去看：
  - 顶层 `0x10` clump 到真实下一条 record 的总超出量其实稳定是：
    - `0x2C`

### Stable byte-level shape

目前已在这些样本上复核：

- `Q01.evf`
- `M01\\1\\1.evf`
- `M03\\1\\1.evf`
- `M07\\4\\4.evf`
- `Q06\\Q06Q\\Q06Q.evf`
- `M14\\1\\1.evf`

都稳定呈现同一结构：

1. 顶层 `type 0x10`
2. 可见子块顺序：
   - `0x01`
   - `0x0E`
   - `0x1A`
   - `0x14`
3. `0x14` 下面可见子块顺序：
   - `0x01`
   - `0x03`
4. 最后这个 `0x03` 的可见 payload 里，又稳定只剩一串连续的 12-byte plugin header：
   - `0x2101`
   - `0x2102`
   - `0x2103`
   - `0x2104`
   - `0x0003`

### Stable size facts

当前跨样本稳定成立的字节事实是：

- 顶层 `0x10`
  - `reported_length - visible_payload_length = 0x2C`
- 最后那个 `0x14`
  - `reported_total = 0x90`
  - `visible_total = 0x70`
  - 差值：
    - `0x20`
- `0x14` 下面最后那个 `0x03`
  - `reported_total = 0x68`
  - `visible_total = 0x48`
  - 差值：
    - `0x20`

这说明目前最硬的事实是：

- 真正稳定“少了 `0x20`”的是最后那个 atomic-extension `0x03`
- 它会把上层 `0x14` 一起带偏 `0x20`
- 而顶层 `0x10` 相比“真实下一条 record”又还额外多出 `0x0C`

### Current best explanation

截至当前，最接近事实的解释是：

- `0x14 -> 0x03` 这条末级 extension/plugin 块被整体截短了 `0x20`
- 顶层 `0x10` 则像是还额外把一个“不存在的 12-byte 子 chunk header”也算进去了

第二条目前仍是推断，不应说成已完全坐实；但它和当前所有样本的字节形状都一致。

无论根因最终是哪一种，线性解析层面的事实已经足够稳定：

- 下一条 record 的真实起点 = `clump_header_offset + reported_length - 0x20`
- 若按“完整 chunk 总长”看，顶层 `0x10` 到真实下一条 record 的差值应记为：
  - `0x2C`

## High-confidence field meaning

当前高置信推断：

- 第 1 个字符串：
  - record 名
- 最后一个字符串：
  - 目标脚本函数名
  - 若为空，则这条 record 不是脚本事件回调记录
- 两次出现的 `"Q01"`：
  - 场景 / 区域标识
- `property_count * 0x50`：
  - 事件体的几何 / 属性子记录

## `string1 / field2 / field3` Current Status

虽然这三个字段的业务名还没完全钉死，但它们的分布已经有了很强的统计结论。

目前对外部 `282` 个 `.evf` 文件、共 `1410` 条 record 的统计显示：

- `string1`
  - 当前全部为 `""`
- `field2`
  - 当前全部为 `0`
- `field3`
  - 当前全部为 `0`

也就是说，现阶段最稳的表述不是“它们已经有明确业务语义”，而是：

- 这 3 个字段目前在全样本里表现为稳定保留位 / 预留槽

因此当前工具继续保留原始输出：

- `string1`
- `field2`
- `field3`

但在解释层面，应暂时把它们视作：

- `reserved_string`
- `reserved_u32_0`
- `reserved_u32_1`

这是保守命名，不代表它们在引擎里永远没有用途；只是截至当前样本与证据，它们还没有显出变化或直接使用痕迹。

## 0x50 property block

对 `Q01.evf` 第一条 record 的第一个 `0x50` 属性块，按 `20 * 4-byte` 读成 float 后，前 12 个值呈现出明显模式：

- `[-596.8438, 61.5844, -617.2190]`
- `[3.0, 3.0, 3.0]`
- `[-593.8438, 64.5844, -614.2190]`
- `[-599.8438, 58.5844, -620.2190]`

这里第 3 组正好是第 1 组 `+ (3,3,3)`，第 4 组正好是第 1 组 `- (3,3,3)`。

因此当前高置信推断：

- 前 3 个 float 很像中心点
- 接下来的 3 个 float 很像半尺寸 / extent
- 再后 6 个 float 很像 `max` / `min` 角点

还不能 100% 断言这就是 AABB，但它已经非常像事件体体积数据。

## Geometry Consumption

2026-04-03 又补上了一条更硬的闭环：

- `EffectSystem_GenerateGeometry` (`0x64C1F0`)
- `EffectSystem_GenerateGeometry2` (`0x64C960`)
- `EffectSystem_GenerateGeometry3` (`0x64D080`)
- `EffectSystem_CheckIntersection` (`0x64E1B0`)

都直接把属性块数组里每个 `0x50` 记录的前 `3` 个 `float` 当作点坐标来用。

更具体地说：

- 生成顶点缓冲时，会把 `record[0..2]` 拷到渲染顶点位置
- 生成三角面与平面方程时，也只从这些点坐标取值
- 射线/点击检测时，仍然回到同一批 `0x50` 记录的前 `3` 个 `float` 取三角形顶点

这说明：

- “前 3 个 float = 几何点坐标” 已是高置信事实
- 前 12 个 float 里“中心 / extent / max / min”这一模式很可能是导出时冗余存下来的几何辅助数据，而不是单纯给 geometry builder 现算

同时，`EffectSystem_ResetProperties` (`0x64BC10`) 会把：

- `dword[3..5]` 置成 `3.0`
- `dword[16] / dword[17] / dword[19]` 清零

这也和 `Q01` 样本里稳定出现的 `3.0, 3.0, 3.0` 与后半零值吻合。

另一个重要纠偏是：

- 事件体显示颜色来自 `EffectSystem_SetTypeAndColor` (`0x64C0B0`)
- 它按 `type0` 设置 `this+136..139` 的 RGBA

也就是说，当前没有证据支持“`0x50` 属性块尾部那 8 个 dword 主要负责颜色”；颜色更像是事件类型级属性，不是单块几何色。

## `0x50` Tail Evidence Boundary

对属性块尾部剩余 `8` 个 dword，这轮又补了一次专门的“只追 direct reader / writer”的 IDA 复核。当前最重要的结论反而是边界收紧了：

- `EffectSystem_ReadFromStream` (`0x64E460`)
  - 只按整块 `0x50` 读取与复制
  - 没有给尾 8 个 dword 单独命名或解释
- `EffectSystem_CopyBufferRange` (`0x64E940`)
  - 只做整块 `0x50` 拷贝
- `EffectSystem_FillBufferRange` (`0x64E980`)
  - 只做整块 `0x50` 拷贝
- `sub_64E9B0` (`0x64E9B0`)
  - 也只做整块 `0x50` 拷贝

而在当前已经吃透的 `.evf` loader / geometry 主链里：

- `EffectSystem_GenerateGeometry` (`0x64C1F0`)
- `EffectSystem_GenerateGeometry2` (`0x64C960`)
- `EffectSystem_GenerateGeometry3` (`0x64D080`)

都只直接读取：

- `+0x00`
- `+0x04`
- `+0x08`

也就是几何点坐标本身。

当前能直接坐实的尾字段写入只有：

- `EffectSystem_ResetProperties` (`0x64BC10`)
  - `+0x40 = 0`
  - `+0x44 = 0`
  - `+0x4C = 0`
- `EffectSystem_ClearProperties` (`0x64BC30`)
  - `+0x40 = 0`
  - `+0x44 = 0`
  - `+0x4C = 0`

因此截至这轮核实，最保守也最准确的说法是：

- `+0x40 / +0x44 / +0x4C`
  - 在已验证代码里属于 reset / clear-only 槽
- `+0x30 / +0x34 / +0x38 / +0x3C / +0x48`
  - 仍未发现 direct reader / writer
- 当前不应把尾 8 个 dword 继续硬命名成某种颜色、状态或几何控制字段

换句话说，这组尾字段现在的证据等级仍然只够写成：

- `property_tail_reserved_or_bookkeeping`

而不够写成更激进的业务名。

## `type0` Selects The Geometry Builder

`EffectSystem_ReadFromStream` 在读完整条 record 后，会按最开头那个 `u32`（这里记为 `type0`）分派到不同几何构建器：

- `type0 = 0`
  - `EffectSystem_GenerateGeometry`
- `type0 = 1`
  - `EffectSystem_GenerateGeometry2`
- `type0 = 2`
  - `EffectSystem_GenerateGeometry3`

所以：

- `type0` 不是脚本回调类型
- 它是事件体几何生成模式编号

当前仓库工具输出里的 `geometry_builder` 就是这条直接映射。

## Q01 Named-record Common Prefix

对 `Q01.evf` 中当前能稳定锚到名字的 `7` 条 `ev_*` record，前缀字段现已全部一致：

- `type0 = 0`
- `field1 = 1`
- `string1 = ""`
- `field2 = 0`
- `field3 = 0`
- `scene1 = "Q01"`
- `scene2 = "Q01"`
- 尾部 `u32 = [1, 0]`

区别主要集中在：

- `script_func`
- `property_count`
- 属性块内容本身

其中 `property_count` 在 `Q01` 当前见到：

- `8`
- `4`
- `6`
- `10`
- `46`

尤其：

- `camWall` 有 `46` 个属性块
- `camWall02` 有 `10` 个属性块

这也支持了它们不是普通单触发点，而是更大范围的几何记录。

## Important correction

下面这条链：

- `GameManager_ProcessEventConfig` (`0x4395E0`)
- `Script_LoadAndProcessGameEvents` (`0x42D4E0`)

当前更像是在处理一套 `behAIAtomic-* / beh-vtm-*` 行为事件 XML：

- `behAIAtomic-classID`
- `behAIAtomic-proportion`
- `beh-vtm-waitMode`
- `beh-vtm-waitTime`
- `beh-vtm-expectTime`
- `beh-vtm-atomic`

它不应直接等同于 `.evf` 原始文件 loader。

## Tail `u32[0..1]` For `type0 = 0`

这轮又补上一条直接证据：

- `EffectSystem_ReadFromStream` 在 `type0 = 0` 时，会调用：
  - `EffectSystem_GenerateGeometry(this, tail0, tail1)`

而 `EffectSystem_GenerateGeometry` 的控制流已经可以直接对应到这两个参数：

- `tail0`
  - 为真时，把主三角面集合再复制一份反向 winding
  - 当前可直接解释为：
    - `double_sided`
- `tail1`
  - 为真时，在首尾之间额外补两组三角面，把带状几何闭合起来
  - 当前可直接解释为：
    - `closed_loop`

因此，对 `type0 = 0` 这类 record：

- `tail_u32[0]`
  - `double_sided`
- `tail_u32[1]`
  - `closed_loop`

在当前全样本统计里，`type0 = 0` 主要出现两种组合：

- `(1, 0)`
  - 双面、不开环
- `(1, 1)`
  - 双面、闭环

例如：

- `Q01 / camWall`
  - `(1, 0)`
- `Q14W / camWall01`
  - `(1, 1)`

需要注意的是：

- 这条命名当前只对 `type0 = 0` 有直接代码级证据
- 对 `type0 = 1 / 2`，末尾两个 `u32` 目前还不能直接沿用这层命名

## Open questions

还没完全钉死的部分：

- 第一条 record 里那几个 `u32/u32/empty-string/u32/u32` 的精确语义
- `0x50` 属性块后半 `8` 个 float / int 的业务含义
- 结尾两个 `u32` 的意义
- 可选 RenderWare chunk 在事件体系统里扮演什么角色

## References

- [scene_asset_links.md](/I:/PAL4/projects/pal4_script_parser/docs/scene_asset_links.md)
- [PROGRESS.md](/I:/PAL4/projects/pal4_script_parser/PROGRESS.md)
