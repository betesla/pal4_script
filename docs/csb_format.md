# CSB 文件结构（基于 `ref/csb.cpp` 与 IDA）

## 1. 范围与原则
- 本文只记录已被反编译代码和样本验证支撑的结构事实。
- 未确认字段使用“待确认”标记，不做猜测命名。
- 关键执行链路以 `Script_PrepareExecution` / `Script_GetByteCode` / `CSB_PrepareStackFrame` 为准。

## 2. 文件头
- `u32 file_size_minus_4`:
  - 样本满足 `file_size == file_size_minus_4 + 4`。
  - 例: `datas/script.csb` 头为 `0x27C`，文件大小 `0x280`。
- `u32 header_word_1`:
  - 注意：该字段属于 payload 的首 dword（不是外层文件头字段）。
  - `CSB_ReadToBuffer` 会先消费文件首 dword（size），再把后续 payload 交给解释器读取。
  - 在 `script.csb / M01.csb / Q01.csb` 中 payload 首 dword 为 `0`。

## 3. 指令编码格式
- VM 字节码不是紧凑 `1/3/5/9`，而是 `4/6/8/12` 四档。
- 来源:
  - `csbBytecodeRead (0x7FB7F0)` 读取时按 `dword_86C350[opcode]` 决定长度。
  - `CSB_VirtualMachine_Execute` 中 `currentInstruction` 步进与该表一致。
- 典型长度:
  - 4 字节: 无立即数指令
  - 6 字节: `opcode + u16`
  - 8 字节: `opcode + u32`
  - 12 字节: `opcode + u32 + u32`
- 注意:
  - `dword_86C350` 高位 opcode 区间也有定义，不应假设只到 `0x7A`。

## 4. 顶层读取顺序
- 顶层解析函数: `ScriptSystem_InitializeObjectPools (0x7FA300)`。
- 读取流起点:
  - 来自 `CSB_ReadToBuffer` 产出的 payload 缓冲区起始（即文件偏移 `+4`）。
- 读取流程（按源码顺序）:
  1. 读取 N，循环 N 次 `csbMethodInfoRead`
  2. 读取 N，循环 N 次 `csbStringIdentifierLookup`
  3. 读取 N，循环 N 次 `csbSimpleDataTypeRead`
  4. 读取引用池计数并分配
  5. 读取两个固定 `csbComplexDataTypeRead`（偏移 `+44` 与 `+168` 对象）
  6. 读取 N，循环 N 次 `csbComplexDataTypeRead`
  7. 读取 N，循环 N 次 `csbAllocateAndRead`（长度前缀块）
  8. 读取 N，循环 N 次“模块实例 + `csbComplexDataTypeRead`”，每项后再读 4 字节

## 5. 关键子结构

### 5.1 `csbStringRead`
- 布局: `u32 len` + `len` 字节内容。

### 5.2 `csbTypeInfoRead`
- 流布局已确认如下：
  - 首字节：`is_complex_wrapper`
  - 若为 complex 分支：
    - 连续读取 4 个 `u8`：
      - `has_optional_wrapper`
      - `direct_const_flag`
      - `optional_const_flag`
      - `reference_flag`
    - 然后递归读取一个内层 TypeInfo，再对结果做 `CreateAndInitialize`
  - 若为 basic 分支：
    - 读取 `u32 basic_type`
    - 始终读取一次 `csbStringIdentifierLookup`
    - 再连续读取 4 个 `u8`：
      - `has_optional_wrapper`
      - `direct_const_flag`
      - `optional_const_flag`
      - `reference_flag`
- 语义细节：
  - `basic_type == 5` 时走 `CSB_TypeInfo_CreateArrayType`，此时前面的 `csbStringIdentifierLookup` 结果会作为数组相关类型参数参与构建。
  - 其他 `basic_type` 走 `CSB_TypeInfo_CreateBasicType`，但字符串查找这一步仍然发生，只是不会进入 basic type 构造参数。
  - `has_optional_wrapper != 0` 时，会额外把 `optional_const_flag` 应用到 optional 包装层，并设置 optional 标志。
  - `direct_const_flag` / `reference_flag` 在两条路径上都会应用到最终 TypeInfo。

### 5.3 `csbMethodInfoRead`
- 读入函数名、id、参数列表、返回类型和若干元信息。
- 与 `Script_GetByteCode` / 函数索引表联动。

### 5.4 `csbComplexDataTypeRead`（核心）
- 相对对象基址的关键字段:
  - `+0x00`: 名字字符串
  - `+0x0C`: TypeInfo
  - `+0x20/+0x24/+0x28`: 参数 TypeInfo 数组(指针/size/cap)
  - `+0x38`: `u32`（仍待更高层业务语义命名）
  - `+0x40/+0x44/+0x48`: bytecode 缓冲区(指针/size/cap)
  - `+0x4C/+0x50/+0x54`: 字符串ID数组(指针/size/cap)
  - `+0x58/+0x5C/+0x60`: 与字符串ID数组一一对应的 `int` 数组(指针/size/cap)
  - `+0x64/+0x68/+0x6C`: 末尾 `tail_count` 整数数组(指针/size/cap)
  - `+0x70`: 额外栈槽/帧保留数量，运行前会参与栈容量计算
  - `+0x78`: 字符串标识ID
  - 其中 `+0x58` 组与 `pair_count` 对应，`+0x64` 组与 `tail_count` 对应

## 6. 与执行链路的映射
- `Script_GetByteCode(this, id)`:
  - `return *(this[76] + 4 * id)`，即从脚本对象函数表取 bytecode 条目。
- `scriptGetBytecodeFromFunction(this, encoded_id)`:
  - 先经 `scriptGetDataByEncodedId` 选脚本对象，再用 `encoded_id` 低 16 位作为函数表索引。
  - `if (v2 && (unsigned __int16)a2 < (int)v2[77]) return Script_GetByteCode(v2, a2);`
- `CSB_ScriptData_BindModuleToFunction`:
  - 同样直接把 `a3` 传给 `Script_GetByteCode`，并把返回对象的 `+12/+32/+36` 当作函数签名/参数信息读取。
  - 这说明函数定位依据是“函数表索引 -> complex function 对象”，不是扫描 opcode 找入口。
- `Script_PrepareExecution`:
  - 用 `this[14]` 的记录组恢复 `this[9]/[8]/[7]/[20]/[22]/[4]` 等执行状态。
- `CSB_PrepareStackFrame`:
  - 使用 bytecode 条目 `+64/+88/+92/+112` 完成初始 PC、局部清零和栈空间处理。

## 7. 函数表与入口定位
- 文件中的 `section_complex_func_count` 个 `csbComplexDataTypeRead` 记录，对应运行时函数表 `this[76]` 的条目顺序。
- 每个 complex function 记录的真实入口，不是“记录名后第一个像 opcode 的位置”，而是：
  - 读取完 `bytecode_vm_bytes` 这个 `u32` 长度字段后，紧随其后的字节流起点。
  - 该偏移在结构报告中记为 `complex_records[].bytecode_compact_offset`。
- 因此当前实现应按以下严格规则建函数表：
  - 跳过前两个固定 core complex records；
  - 取接下来的 `section_complex_func_count` 个 complex records；
  - 每条 function record 的 `field_38_value` 就是其函数槽位索引；当前样本上该值与读取顺序一致，均为 `0..N-1`；
  - 每个条目的入口偏移就是对应 record 的 `bytecode_compact_offset`。
- 这条链路已经替代所有 `scan_start` / “plausible opcode” 式启发式入口猜测。

## 8. 约束实现建议
- 禁止扫描猜测函数入口；必须按 `Script_GetByteCode` 与索引链路解析。
- 解析器应先验证头字段，再按固定读取顺序消费，最终偏移需严格落在文件末尾。
- 待确认字段先保留原始值和偏移，不构造补丁语义。

## 9. 当前已验证与未闭环
- 已验证:
  - `CSB_ReadToBuffer` 外层长度头 + payload 分离模型（流从文件 `+4` 开始）；
  - 顶层读取顺序（`ScriptSystem_InitializeObjectPools`）；
  - 头字段 `size-4` 模式；
  - `Script_GetByteCode` 的函数索引链路；
  - `Script_PrepareExecution` / `CSB_PrepareStackFrame` 的执行字段用法。
  - 函数表条目来源于 `complex_function_records` 顺序，入口偏移来源于各记录内部的 `bytecode_compact_offset`，不再使用扫描猜测。
  - 对 function records 而言，`+0x38` 字段即函数槽位索引，当前样本上稳定等于 `0..N-1`。
  - `csbTypeInfoRead` 的两个分支都遵循固定的 `1 + 4` 个 flag/header 字段读取顺序，且 basic 分支始终消费一次 `csbStringIdentifierLookup`。
  - `dword_86C350` 的完整 256 项表已从 IDA `0x86C350` 导出到 `spec/vm_opcode_lengths.ida.json`，并可通过 `vm-opcode-lengths` CLI 逐项校验。
  - `csbComplexDataTypeRead` 中 `+0x58/+0x5C/+0x60` 已确认是 `pair_values` 数组，`+0x70` 已确认参与执行前栈容量计算。
- 闭环状态（当前样本）:
  - 37 个 `datas/*.csb` 已可按固定链路消费到 EOF（`trailing_bytes=0`）。
- 未闭环（剩余精修）:
  - `csbComplexDataTypeRead` 的字段级事实已闭环；如要继续推进，剩余工作将更多转向更高层业务命名而非结构还原。

## 10. `.info` 与 `string_identifier_lookups`（报告口径）
- 运行时 `csbStringIdentifierLookup` 是“从流读字符串再查池”的查找动作；其结果并非直接可读的最终字符串表。
- 结构报告中的 `layout_probe.string_identifiers` 现改为优先来自同名 `.info` 文件解析结果（`index/tag/value`）。
- 同时保留 `layout_probe.string_identifiers_from_csb` 作为 CSB 内部流读取对照项。
- `runtime_strings` 由 `parse_csb_string_table` 做尾部可打印 token 扫描得到，只用于观察和调试，不纳入结构正确性的事实口径。

## 11. 当前代码落点
- `src/include/pal4/csb_format.h`
  - 负责 `probe` 命令依赖的格式读取能力：`probe_csb_layout`、`parse_info_string_table`、`parse_csb_string_table`、`parse_function_table`。
- `src/src/main.cpp`
  - 负责 CLI 和运行时行为，`probe` 只在这里做 JSON 拼装与输出。
- 这样拆分的目的：
  - 后续继续按 `ref/csb.cpp` / IDA 校准结构读取时，不需要再同时修改执行器主线。
  - 结构回归仍统一通过 `.\tests\validate_all_csb.ps1` 观察。
