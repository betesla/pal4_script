# 本文档记录调用IDA获得的发现

## 2026-03-05 CSB 文件结构与加载链路

### 结论 1: VM 指令长度体系是 4/6/8/12
- 证据函数: `csbBytecodeRead` (`0x7FB7F0`)
- 关键行为: 先读 1 字节 opcode，按全局表 `dword_86C350[opcode]` 决定该条总长度，再继续读剩余字节。
- 读取步长集合: `4 / 6 / 8 / 12`，与 `CSB_VirtualMachine_Execute` 中 `currentInstruction` 的推进方式一致。

### 结论 2: `Script_GetByteCode` 通过脚本数据对象的 `this[76]` 索引 bytecode 条目
- 证据函数: `Script_GetByteCode` (`0x7F3770`)
- 代码语义: `return *(_DWORD *)(this[76] + 4 * a2);`
- 影响: 函数入口定位必须来自函数表/索引，不可扫描猜测。

### 结论 3: `Script_PrepareExecution` 从执行栈记录表恢复执行上下文
- 证据函数: `Script_PrepareExecution` (`0x7EE480`)
- 代码语义: 以 `this[14]` 为表基址，按 `this[15]-6` 选中 6 dword 组，写回 `this[9]/[8]/[7]/[20]/[22]/[4]` 等运行字段。

### 结论 4: `CSB_PrepareStackFrame` 使用 bytecode 条目中的关键偏移
- 证据函数: `CSB_PrepareStackFrame` (`0x7EE5E0`)
- 关键字段:
  - `+64`: 初始 `currentInstruction`
  - `+88/+92`: 局部变量清零索引表及数量
  - `+112`: 栈空间相关参数

### 结论 5: 顶层二进制读取顺序由 `ScriptSystem_InitializeObjectPools` 固定
- 证据函数: `ScriptSystem_InitializeObjectPools` (`0x7FA300`)
- 读取器簇:
  - `csbMethodInfoRead` (`0x7FB4A0`)
  - `csbSimpleDataTypeRead` (`0x7FB1A0`)
  - `csbComplexDataTypeRead` (`0x7FAE70`)
  - `csbAllocateAndRead` (`0x7FB1D0`)
  - `csbStringIdentifierLookup` (`0x7FB410`)

### 结论 6: `csbComplexDataTypeRead` 的核心结构字段已可定位
- 证据函数: `csbComplexDataTypeRead` (`0x7FAE70`)
- 已确认偏移(相对对象基址):
  - `+0x00`: 名字字符串
  - `+0x0C`: TypeInfo
  - `+0x20/+0x24/+0x28`: 参数 TypeInfo 数组(指针/size/cap)
  - `+0x38`: 单个 `u32` 字段
  - `+0x40/+0x44/+0x48`: bytecode 缓冲区(指针/size/cap)
  - `+0x4C/+0x50/+0x54`: 字符串ID数组(指针/size/cap)
  - `+0x58/+0x5C/+0x60`: 与字符串ID数组对应的 `int` 数组(指针/size/cap)
  - `+0x64/+0x68/+0x6C`: 尾部 `int` 数组(指针/size/cap)
  - `+0x70`: 栈额外槽位计数，`CSB_ScriptEngine_PrepareExecution` / `CSB_PrepareStackFrame` 会把它加入栈容量计算
  - `+0x78`: 字符串标识ID
  - `+0x58` 组大小受 `pair_count` 控制，`+0x64` 组大小受 `tail_count` 控制

### 结论 7: 样本文件头存在 `file_size - 4` 模式
- 样本: `datas/script.csb` / `datas/M01.csb` / `datas/Q01.csb`
- 现象:
  - `script.csb`: 头 4 字节 `0x0000027C`，文件大小 `0x280`
  - `M01.csb`: 头 4 字节 `0x0001D97E`，文件大小 `0x1D982`
  - `Q01.csb`: 头 4 字节 `0x00024580`，文件大小 `0x24584`

### 待确认项
- 文件头第 2 个 `u32` 的业务语义。
- `csbComplexDataTypeRead` 中 `+0x38` 的最终业务命名。

## 2026-03-05 深挖补充：TypeInfo/Complex 对齐问题

### 结论 8: `csbTypeInfoRead` 存在递归分支，且基础分支含 `basic_type == 5` 特殊路径
- 证据函数: `csbTypeInfoRead` (`0x7FB210`)
- 关键点:
  - 函数首字节是分支标记（复杂/基础）。
  - callee 列表包含自身 (`0x7FB210`)，确认存在递归读取。
  - 基础分支调用 `CSB_TypeInfo_CreateArrayType` 仅在 `v15 == 5` 的路径出现，说明数组类型与普通基础类型在流上处理不同。

### 结论 9: `dword_86C350` 并非只覆盖 `0x00..0x7A`，高 opcode 区间也存在长度定义
- 证据: 通过 `get_global_variable_value_by_name(\"dword_86C350\")` 抽取值，末尾仍有 `6/8/4` 等非零长度。
- 影响:
  - 仅按 `0x00..0x7A` 的长度表解析 `csbBytecodeRead` 会在某些块上失配。
  - 需要把长度表扩展为完整 256 项，或在 IDA 中按地址精确导出整表。

### 结论 10: 样本 `script.csb` 的第一个 `csbComplexDataTypeRead` 起始偏移可定位为 `0x2A`
- 样本片段中在 `0x82` 处出现 `07 00 00 00 4E 65 77 47 61 6D 65`（`\"NewGame\"`），说明前一 complex 记录在此前结束。
- 这用于约束 `TypeInfo` 子结构长度推导（当前关键阻塞点）。

### 当前阻塞点（需要继续用 IDA 低层确认）
- `csbTypeInfoRead` 基础分支中的 `csbStringIdentifierLookup` 是否“仅在 `basic_type==5` 时消费流”。
- `csbTypeInfoRead` 复杂分支里 4 个 `1-byte` 标志与递归读取的精确先后。
- `csbBytecodeRead` 对高 opcode（> `0x7A`）的真实长度定义（应直接按 `dword_86C350` 全表落地）。

## 2026-03-05 关键修正：读取流起点与头字段

### 结论 11: 解析流实际从文件偏移 `+4` 开始，不是从 `+0`
- 证据函数: `CSB_ReadToBuffer` (`0x600D50`)
- 关键行为:
  - 先 `ReadData(..., pScriptSize, 4)` 读取文件首 dword（payload size）。
  - 再分配 `pScriptSize` 字节并读取 payload 到缓冲区。
  - 后续解释器读取的是 payload 缓冲区（不含文件首 4 字节）。
- 影响:
  - 之前把文件前 8 字节当“双头”会导致全链路错位。
  - 正确做法: `offset 0` 是外层长度头；脚本结构从 `offset 4` 开始。

### 结论 12: `layout_probe` 在样本上已闭环到 EOF
- 验证命令（gcc 构建产物）:
  - `.test_tmp\\gcc_build\\pal4_runtime.exe probe datas\\script.csb`
  - `.test_tmp\\gcc_build\\pal4_runtime.exe probe datas\\M01.csb`
  - `.test_tmp\\gcc_build\\pal4_runtime.exe probe datas\\Q01.csb`
- 结果:
  - 三者 `layout_probe.ok == true`
  - `parse_end_offset == file_size`
  - `trailing_bytes == 0`

## 2026-03-06 全量样本修复

### 结论 13: 剩余失败样本的根因是 VM opcode 长度表不完整
- 现象:
  - `M08/M09/M10/M15/M17/Q06/Q14` 出现 `bytecode vm length underflow` 或后续字符串长度爆炸。
- 根因:
  - 解析器把 `>0x7A` opcode 默认按 4 字节处理。
  - 实际 `dword_86C350` 的 256 项长度表里，`0xF6=6`、`0xF7=8`（并含 0 长度保留项）。
- 修复:
  - 改为使用完整 256 项表驱动 `vm_opcode_len()`。
  - 同时保留 `len<=0` 判错，避免非法 opcode 被误消费。

### 结论 14: 全量 `datas/*.csb` 结构验证通过
- 执行脚本: `tests/validate_all_csb.ps1`
- 结果目录:
  - `tests/reports/csb_structure/20260306_001132/`
  - `SUMMARY.md` 显示 `failed_files: 0`。

## 2026-03-26 函数表索引链路补钉

### 结论 15: 函数定位必须走 `complex function 对象表`，不能扫描入口
- 证据函数:
  - `Script_GetByteCode` (`0x7F3770`)
  - `scriptGetBytecodeFromFunction` (`0x7EA552`)
  - `CSB_ScriptData_BindModuleToFunction` (`0x7F3B85`)
- 关键语义:
  - `Script_GetByteCode(this, id) = *(this[76] + 4 * id)`
  - `scriptGetBytecodeFromFunction` 先通过 `scriptGetDataByEncodedId` 选脚本对象，再直接用 `encoded_id` 低 16 位做函数索引。
  - `CSB_ScriptData_BindModuleToFunction` 同样直接把函数 id 传给 `Script_GetByteCode`，随后读取返回对象的 `+12/+32/+36` 等签名字段。
- 影响:
  - “找一个看起来像 opcode 的位置当函数入口”在语义上是错误路径。
  - 文件级解析必须先恢复函数对象表，再从对象内部取字节码起点。

### 结论 16: 文件里的 `complex_function_records` 顺序就是运行时函数表顺序
- 证据函数:
  - `ScriptSystem_InitializeObjectPools` (`0x7FA300`)
  - `csbComplexDataTypeRead` (`0x7FAE70`)
  - `CSB_PrepareStackFrame` (`0x7EE5E0`)
- 关键语义:
  - `ScriptSystem_InitializeObjectPools` 会循环 `section_complex_func_count` 次，逐个分配 124 字节函数对象并立刻调用 `csbComplexDataTypeRead` 填充。
  - `CSB_PrepareStackFrame` 把 `Script_GetByteCode` 返回对象当成 complex function 对象，读取其 `+64/+88/+92/+112` 字段。
  - 在序列化文件里，对应的真实入口就是该 complex function 记录内 `bytecode_vm_bytes` 长度字段之后的紧邻偏移。
- 落地规则:
- 跳过前两个固定 core complex records；
- 取接下来的 `section_complex_func_count` 条 complex records；
- 按读取顺序分配函数索引 `0..N-1`；
- `entry_offset = complex_record.bytecode_compact_offset`。

## 2026-03-26 最后闭环：TypeInfo 与完整长度表

### 结论 17: `csbTypeInfoRead` 基础分支始终消费一次 `csbStringIdentifierLookup`
- 证据函数: `csbTypeInfoRead` (`0x7FB210`)
- 关键语义:
  - basic 分支先读 `u32 basic_type`
  - 然后无条件调用 `csbStringIdentifierLookup`
  - 之后再读取 4 个 `u8`：`has_optional_wrapper`、`direct_const_flag`、`optional_const_flag`、`reference_flag`
- 补充:
  - 只有 `basic_type == 5` 时，这个字符串查找结果会传给 `CSB_TypeInfo_CreateArrayType`
  - 非数组基础类型同样会消费该字符串查找，但不会传给 `CSB_TypeInfo_CreateBasicType`

### 结论 18: `csbTypeInfoRead` complex/basic 两条路径共享同一组 4 字节 flag 语义
- 证据函数: `csbTypeInfoRead` (`0x7FB210`)
- complex 分支:
  - `is_complex_wrapper`
  - `has_optional_wrapper`
  - `direct_const_flag`
  - `optional_const_flag`
  - `reference_flag`
  - 递归读取内层 TypeInfo
- 应用顺序:
  - 若 `has_optional_wrapper != 0`，先把 `optional_const_flag` 作用到 optional 包装层，再设置 optional 标记
  - 然后对最终 TypeInfo 应用 `direct_const_flag`
  - 最后应用 `reference_flag`

### 结论 19: `dword_86C350` 的完整 256 项表已直接导出
- 证据方式:
  - IDA `py_eval` 从 `0x86C350` 读取 256 个 `dword`
  - 导出结果已保存为 `spec/vm_opcode_lengths.ida.json`
- 结果:
  - 运行时表与当前代码中的 `vm_opcode_len()` 一致
  - 已新增 `vm-opcode-lengths` CLI 和 `tests/validate_vm_opcode_lengths.ps1` 做逐项校验

### 结论 20: `csbComplexDataTypeRead` 的剩余字段已补齐到结构语义
- 证据函数:
  - `csbComplexDataTypeRead` (`0x7FAE70`)
  - `CSB_ScriptEngine_PrepareExecution` (`0x7ED750`)
  - `CSB_ScriptEngine_ExecuteFunction` (`0x7EDA50` / decompile anchor `0x7EDC45`)
  - `CSB_PrepareStackFrame` (`0x7EE5E0`)
- 已确认:
  - `+0x58/+0x5C/+0x60` 不是单个 `u32`，而是与 `pair_count` 对应的 `int` 数组 `ptr/size/cap`
  - `+0x64/+0x68/+0x6C` 是与 `tail_count` 对应的 `int` 数组 `ptr/size/cap`
  - `+0x70` 会在执行前被加入栈容量计算，可视为“额外栈槽/帧保留数量”
- 当前结论:
  - 进一步对 `script.csb` / `M01.csb` 实测后，`complex_function_records` 上的 `+0x38` 字段稳定为 `0..N-1`
  - 结合 `scriptRegisterFunctionWithValidation` 中 `*(func + 56) = -1 - this[268]` 与 `CSB_CompilerEngine_ProcessFunctionDeclaration` 对 `*(func + 56)` 的读取，可确认该槽位用于函数句柄/函数槽位索引
  - 对 CSB 文件里的 function records 而言，可将 `+0x38` 视为函数槽位索引字段

## 2026-03-26 编译链纠偏：源码语言不是 C#

### 结论 21: `launch.exe` 内包含的是 PAL4 自定义脚本编译链，不是 C# 编译器
- 证据函数:
  - `scriptRegisterFunction` (`0x7E651C`)
  - `scriptRegisterSystemFunction` (`0x7E91D0`)
  - `scriptRegisterFunctionWithValidation` (`0x7E9C68`)
  - `scriptExecute` (`0x7EB1A0`)
- 关键语义:
  - `scriptRegisterFunction` 以 `char *ArgList` 为源码输入，调用 `CSB_ScriptBuilder_CompileExpression`、`CSB_TokenParser_InitializeParser`、`CSB_NameResolver_CheckAllConflicts`，再创建脚本函数对象。
  - `scriptRegisterSystemFunction` 调用 `CSB_TokenParser_ParseCharacterLiteral`、`CSB_ScriptBuilder_GetSystemFunctionInfo`、`CSB_NameResolver_CheckGlobalConflict`。
  - `scriptRegisterFunctionWithValidation` 同样从 `CSB_TokenParser_ParseCharacterLiteral` 起步，把解析结果装入内部结构后完成函数注册。
  - `scriptExecute` 会走 `scriptFinalizePreprocessing`、`CSB_BuildContext_Constructor`，并调用 `ScriptBuilder_ExecuteString(...)` 直接执行源码字符串。
- 结论含义:
  - 这些名字和调用链清楚表明 `launch.exe` 里存在自有的 `CSB_TokenParser / CSB_ScriptBuilder / CSB_NameResolver` 编译前端。
  - 因此原始脚本语言应视为 PAL4 自定义脚本格式，而不是 C#。
  - 当前仓库里生成的 `.approx.cs` 只是为了产出“可编译的近似源码中间表示”，不是对原始语言类型的判断。

## 2026-03-26 编译链细化补充：`ExecuteString` / tokenizer / 模块编译

### 结论 22: `scriptExecute` 会把输入文本包装为内部函数体再编译执行
- 证据函数:
  - `scriptExecute` (`0x7EB1A0`)
  - `ScriptBuilder_ExecuteString` (`0x7F4FD0`)
- 关键语义:
  - `scriptExecute` 会把输入文本拼成 `void ExecuteString(){\n ... ;}` 的形式
  - 随后调用 `ScriptBuilder_ExecuteString(...)`
  - 最终再走 `CSB_ScriptEngine_ExecuteFunction`
- 影响:
  - 这说明运行时存在“源码字符串 -> 内部函数包装 -> 编译 -> 执行”的桥接层
  - 它不是 C# 源文件级编译模型，而是 PAL4 自定义脚本系统的即时编译入口

### 结论 23: `ScriptBuilder_ExecuteString` 后面直接接的是原生 parser / patching 链
- 证据函数:
  - `ScriptBuilder_ExecuteString` (`0x7F4FD0`)
  - `csbParseInit1`
  - `csbCompileFunctionCore`
  - `csbCodePatching`
  - `CSB_ScriptEngine_SetContext`
- 关键语义:
  - 源码先装入 `csbTextLineObject`
  - 然后顺序进入 parser、编译核心、patching、上下文设置
- 影响:
  - 已可确认 `launch.exe` 内部自带一条完整的“文本脚本 -> CSB/VM”编译执行链

### 结论 24: `CSB_TokenParser_*` 是手写 tokenizer，不是外部语言前端
- 证据函数:
  - `CSB_TokenParser_InitializeParser` (`0x7F9180`)
  - `CSB_TokenParser_NextToken` (`0x7F91B0`)
- 关键语义:
  - `InitializeParser` 把“源码指针 + 长度”写入解析器状态后，立即调用 `NextToken`
  - `NextToken` 依次尝试：
    - `ConsumeWhitespace`
    - `ParseNumericLiteral`
    - `ParseStringLiteral`
    - `ParseIdentifier`
    - `ParseOperator`
- 影响:
  - 这是一套引擎内建 tokenizer / parser 前端，不是 CLR / Roslyn / C# 编译器

### 结论 25: `ParseCharacterLiteral` 与函数注册链共用内部类型协议
- 证据函数:
  - `CSB_TokenParser_ParseCharacterLiteral` (`0x7F9640`)
  - `scriptRegisterSystemFunction`
  - `scriptRegisterFunctionWithValidation`
- 关键语义:
  - `ParseCharacterLiteral` 会把输入类别规约成内部码值 `2 / 4 / 6 / 10 / 12 / 14`
  - 非法输入返回引擎错误码 `-7`
  - 这些结果被函数注册链直接拿来生成脚本侧函数/参数元数据
- 影响:
  - 这进一步说明编译器和运行时共享同一套 PAL4 自定义脚本类型/参数协议

### 结论 26: 表达式编译、名字冲突检查、函数槽位系统都在引擎内部完成
- 证据函数:
  - `CSB_ScriptBuilder_CompileExpression` (`0x7F57B0`)
  - `csbParseStatementBlock` (`0x7FC4D0`)
  - `CSB_TypeChecker_CreateRuntimeTypeInfo` (`0x7F8C30`)
  - `CSB_NameResolver_CheckAllConflicts` (`0x7F62F0`)
  - `scriptRegisterFunctionWithValidation`
  - `CSB_CompilerEngine_ProcessFunctionDeclaration`
- 关键语义:
  - `CompileExpression` 会经过 statement block 解析与 runtime type info 构造
  - `NameResolver` 负责检查对象名、类型名、本地函数名冲突
  - 函数对象上的槽位值会被写入并在声明处理阶段回收使用
- 影响:
  - 说明 `launch.exe` 不只是“解释脚本”，而是包含较完整的 parser / type checker / symbol table / function slot 编译前端

### 结论 27: 模块级编译链支持声明、全局变量、类型、枚举等节点
- 证据函数:
  - `scriptExecuteModule` (`0x7E57E0`)
  - `CSB_ScriptData_CompileAndExecute` (`0x7F1EA0`)
  - `ScriptBuilder_BuildAndProcess` (`0x7F4F90`)
  - `ScriptBuilder_ProcessScriptNodes` (`0x7F5390`)
  - `ScriptBuilder_CompileAllModules` (`0x7F5500`)
- 关键语义:
  - `ProcessScriptNodes` 会按节点类型 `2 / 27 / 30 / 31` 分派到不同编译分支
  - 这些节点覆盖函数声明、全局变量、类型、枚举等模块级结构
- 影响:
  - 若目标是把 `.csb` 还原为“结构正确、可再次编译的近似源码”，就必须继续逆这条模块级 lowering 链，而不是停留在当前的 C# IR

### 注记: 入口地址仍需在 MCP 恢复后做一次统一复核
- 当前本轮记录和前一版草稿中，少数注册相关函数地址存在轻微偏移
- 这不影响“PAL4 自定义脚本编译器链已被证实”这一核心结论
- 但如果下轮要继续追具体函数边界，应先确认 MCP / IDA transport 正常，再统一校正地址锚点

## 2026-03-27 反编译推进补充：CALL_NATIVE 栈回收与 GI 签名证据

### 结论 28: `CALL_NATIVE` 的参数栈回收量来自 `Script_ExecuteFunction` 返回值
- 证据函数:
  - `CSB_VirtualMachine_Execute` 中 `case 0x61`
  - `Script_ExecuteFunction`
- 关键语义:
  - `case 0x61` 在调用 `Script_ExecuteFunction(v103, scriptContext, 0)` 后，会执行：
    `stackPointer = (double *)((char *)stackPointer + 4 * Script_ExecuteFunction(...))`
  - 说明 native 调用完成后，VM 会按 `Script_ExecuteFunction` 的返回值回收参数栈槽
  - 这意味着“当前 native 调用到底消费几个参数”在真实游戏里由 native 元数据决定，不是固定值
- 影响:
  - 运行时/反编译若把 `CALL_NATIVE` 一律当成“0 参数弹栈”，就会污染后续栈状态
  - 这也是之前 `run` 事件里的旧 `args` 容易混入残留值的根因之一

### 结论 29: `launch.exe` 二进制字符串中直接嵌有大量 GI 函数原型
- 证据来源:
  - `launch.exe` 二进制字符串扫描
  - 真实样本 `I:\Games\PAL4_game\pal4_geminicli\samples\script.cs`
- 已验证样例:
  - `void giPlayMovie( string &in )`
  - `void giArenaLoad( string &in, string &in, string &in, bool )`
  - `void giOpenMovieFlag( int )`
  - `void giFlashOutBlack( float, bool, bool )`
  - `void giWait( double )`
  - `void giTalk( string &in, string &in )`
- 影响:
  - 这批原型字符串可作为“真实签名证据表”，直接约束参数个数和类型
  - 对把 `.csb` 还原为 PAL4 原生脚本源码非常有价值
  - 当前仓库已据此生成 `spec/native_api_signatures.json`，供反编译工具使用

### 结论 30: `LOAD_LOCAL_BY_INDEX (0x76)` 是“把栈槽里的 local 索引原地替换成 local 当前值”
- 证据函数:
  - `CSB_VirtualMachine_Execute` 中 `case 0x76`
- 关键语义:
  - `v95 = (unsigned int *)stackPointer + imm16`
  - `context = stackBase - 4 * *v95`
  - `*v95 = context->vtable`
- 结论含义:
  - `0x76` 不会新压一个值，而是读取“当前栈里某个槽位上的整数 local 索引”，再把那个槽位原地改写为该 local 的当前值
  - 因此像 `PUSH_U32 3; LOAD_LOCAL_BY_INDEX 0; LOAD_LOCAL_BY_INDEX 1; LOAD_LOCAL_BY_INDEX 2` 这种模式，本质是在把预先压栈的 local 编号批量改写成真实参数值
- 影响:
  - 反编译 `CALL_NATIVE` 参数列表时，不能把这些前置 `PUSH_U32` 一律当成立即数参数
  - 需要结合 `0x76` 的原地替换语义，区分“local 槽位占位符”与“最终调用实参”

### 结论 31: `global[-1]` 可命名为 `global_mvar`
- 证据函数 / 数据:
  - `scriptInitializeGlobalVariables` (`0x45D150`)
  - `set_global_variable_from_string` (`0x5BBA50`)
  - `GameSystem_InitializeCoreSystems` (`0x5C2920`)
- 关键语义:
  - `scriptInitializeGlobalVariables` 会注册脚本侧声明字符串 `int global_mvar`
  - 该注册项直接绑定到 `dword_90DEC0`
  - 控制台命令 `setGlobalVar` 的实现 `set_global_variable_from_string` 也直接写 `dword_90DEC0`
  - `GameSystem_InitializeCoreSystems` 初始化外部变量集合时，第一个插入的就是 `&dword_90DEC0`
- 结论含义:
  - 当前反编译里经常出现、且被脚本大量拿来做剧情流程比较/赋值的 `global[-1]`
    应可稳定命名为 `global_mvar`
  - 相比之下，`giOpenMovieFlag` 对应的是另一条位标志初始化链，不应把 `global[-1]` 误命名为 `MovieFlag`

### 结论 32: 脚本内函数调用语法是普通 `FunctionName();`，不是特殊 `call_script(...)`
- 证据函数:
  - `CSB_CompilerEngine_ProcessDeclarationNode` (`0x7F7C20`)
  - `CSB_ScriptData_RegisterFunction` (`0x7F31F0`)
  - `csbCompileUnaryExpressionHandler` (`0x80C800`)
  - `CSB_CompilerEngine_ProcessFunctionDeclaration` (`0x7F8800`)
  - `csbResolveMethodOverload` (`0x802910`)
- 关键语义:
  - `ProcessDeclarationNode` 第一遍会把顶层函数声明注册进脚本数据对象的函数表。
  - `csbCompileUnaryExpressionHandler` 在“调用表达式 + 标识符”路径下，如果标识符不是对象名，会直接按函数名调用 `CSB_CompilerEngine_ProcessFunctionDeclaration(...)` 收集候选函数，再交给 `csbResolveMethodOverload(...)` 做名字/签名匹配。
  - 这条链说明源码侧的脚本函数互调走的是普通“标识符调用”语法，而不是字节码层 `CALL_SCRIPT` 的文本关键字映射。
- 真实运行证据:
  - 当前 `I:\Games\PAL4_game\gamedata\editData\script\Q01.cs` 中存在：
    - `func2001();`
    - 后续的 `void func2001() { ... }`
  - 最新 `I:\Games\PAL4_game\pal4Logfile.log` 已出现 `Q01 - N01` 场景执行与 `40001/40003/40007` 等对白语音加载记录，说明这份脚本至少已成功编译并进入 `func2001` 对应剧情体。
- 结论含义:
  - 对零参、同文件、目标已恢复的 `CALL_SCRIPT`，当前应优先还原成 `funcXXXX();`
  - 若编译器“不认”，优先怀疑以下问题，而不是去找另一套特殊写法：
    - 目标函数名恢复错了
    - 目标函数并非零参
    - 目标函数不在当前源码模块里
    - 该函数仍属于需要继续恢复签名/上下文的特殊调用

### 结论 33: 一批 `gi*` 函数的中文语义注释可以直接由注册 wrapper 绑定的底层回调名反推
- 证据函数:
  - `giArenaReadyRestore` (`0x45BDC0`)
  - `giPlayerUnHoldAct` (`0x464030`)
  - `giFlushTailYAngle` (`0x461B10`)
  - `giCurrentPlayerFaceToNpc` (`0x5DAEA0`)
  - `giGOMTouch` 的注册 wrapper（字符串 `void giGOMTouch( string &in )` 的 xref 所在函数）
  - `giEventVolumeVisible` 的注册 wrapper（字符串 `void giEventVolumeVisible( string &in, bool )` 的 xref 所在函数）
  - `giGameObjectSetResearch` 的注册 wrapper（字符串 `void giGameObjectSetResearch( string &in, bool )` 的 xref 所在函数）
  - `giTimeScript` / `giTimeScriptTerminate` 的注册 wrapper（对应字符串 xref）
- 关键语义:
  - 这些 `gi*` 导出函数本身多半不是最终业务逻辑，而是把脚本名、原型串和“真实回调函数指针”一起传给 `palRegisterScriptFunction(...)`。
  - 因此若回调名已经足够语义化，就可以把它直接当成脚本注释证据，而不是只靠 `gi` 名字猜。
- 已核对样例:
  - `giArenaReadyRestore -> Game_ConditionalMainLoopEntry`
  - `giPlayerUnHoldAct -> Player_ClearEffects`
  - `giFlushTailYAngle -> UpdateCameraPosition`
  - `giCurrentPlayerFaceToNpc -> CurrentPlayer_FaceToNpc`
  - `giNpcFaceToCurrentPlayer -> Npc_FaceToCurrentPlayer`
  - `giGOMTouch -> Dialog_CreateForPlayer`
  - `giEventVolumeVisible -> Object_ToggleScript`
  - `giGameObjectSetResearch -> Dialog_CreateAndSetProperty`
  - `giTimeScript -> scriptInitializeState`
  - `giTimeScriptTerminate -> scriptResetState`
- 结论含义:
  - 当前仓库新增的 `spec/native_api_semantics.json` 里，可以把这批注释标为“IDA 回调证据”来源。
  - 对回调名仍不够直观的函数，再结合真实脚本用法补中文摘要，但应与“纯名字猜测”区分开。

### 结论 34: `typeinfo_count > 0` 的脚本函数可以先恢复出“typed_typeinfo_hints + typed_call_preview”
- 证据来源:
  - `probe` 输出中的 `complex_records[].primary_type_summary / extra_type_summaries`
  - 调用点前的实际压栈字节码序列
- 当前样例:
  - `M01 / LL_001 -> primary=basic#69 ; extras=[basic#62]`
  - `M10 / func7006 -> primary=array<string> ; extras=[basic#62]`
  - `M15 / func7021 -> primary=basic#69 ; extras=[basic#62 x10]`
- 已验证调用点:
  - `Q02_Q02_init` 在 `CALL_SCRIPT(LL_001)` 前只有一个 `LOAD_GLOBAL global_mvar`，因此当前可保守恢复为：
    - `LL_001(/* basic#62 */ global_mvar)`
  - `M15 / func7022` 在 `CALL_SCRIPT(func7021)` 前压入 10 个立即数，当前可恢复为：
    - `func7021(/* basic#62 */ 1, /* basic#62 */ 0, /* basic#62 */ -1, ...)`
- 结论含义:
  - 在还没最终钉死 `basic#62 / basic#69` 的真实脚本类型名之前，优先把 typed 调用的“参数个数、原始类型摘要、实参值/表达式”恢复出来。
  - 这比只留 `typeinfo_count=...` 更接近真实源码，也能直接指导下一步的类型命名工作。

### 结论 35: `basic#62` 与 `basic#69` 已可分别命名为 `int` / `void`
- 证据函数:
  - `CSB_TypeInfo_CreateErrorMessage` (`0x7F4050`)
  - 其内部调用的类型名映射函数 `sub_7F90D0`
- 证据方式:
  - 通过 IDA 读取 `sub_7F90D0` 使用的 `dword_86C06C / off_86C068` 类型名表
  - 表中已可直接看到：
    - `60 -> bool`
    - `62 -> int`
    - `65 -> uint`
    - `68 -> float`
    - `69 -> void`
    - `81 -> bits`
    - `84 -> double`
- 当前影响:
  - `M01 / LL_001` 现可稳定显示为 `void` 返回、`int` 参数
  - `M15 / func7021` 现可稳定显示为 `void func7021(int, ... x10)`
  - `Q02_Q02_init` 中的 typed 调用预览现已变成：
    - `LL_001(/* int */ global_mvar);`

### 结论 36: `datas/Q01` 里的 `.gob / .npc / .cam` 都能在引擎里落到明确的加载与脚本相关使用链
- 证据文件:
  - `I:\PAL4\projects\pal4_script_parser\datas\Q01\GameObjs.gob`
  - `I:\PAL4\projects\pal4_script_parser\datas\Q01\npcInfo.npc`
  - `I:\PAL4\projects\pal4_script_parser\datas\Q01\MC001.cam`
- 证据函数:
  - `sub_5A77C0` (`0x5A786A` 所在函数) 会拼出 `...\\GameObjs.gob` 并调用 `DataStream_CreateContext(...)` 读入对象配置
  - `loadNpcInfo` (`0x523DC6`) 会拼出 `...\\npcInfo.npc` 并逐条读入 NPC 行为/缓存数据
  - `initializeCameraData` (`0x524AB0`) 会创建根名为 `ScriptCameraLocalDataCache` 的 XML 文档
- 关键细节:
  - `sub_5A77C0` 会逐对象调用 `Object_ProcessContextAndInitialize(...)`
  - `Object_InitializeAndProcess_Extended` (`0x59AD05`) 在对象初始化前后会显式走 `PKFileManager_AddAndProcessScript*` 与 `PKFileManager_CleanupAllScripts()`，说明对象装配阶段会联动脚本/资源处理链
  - `loadNpcInfo` 为每个 NPC 条目额外创建了两棵 XML 文档，根名分别来自：
    - `NPCINFO_Behavior`
    - `NPCINFO_BufferCache`
- 结论含义:
  - `datas/Q01` 里的这几类文件不是单纯静态场景数据，而是会被引擎解析成“对象参数 / NPC 行为缓存 / 脚本镜头缓存”等运行时结构
  - 其中 `.gob` 与脚本系统的耦合最强，适合作为“场景对象如何挂接脚本逻辑”的继续研究入口

### 结论 37: `GameObjs.gob` 中的 `PAL4-GameObject-*` 字段名可由对象配置处理函数直接证实
- 证据文件:
  - `I:\PAL4\projects\pal4_script_parser\datas\Q01\GameObjs.gob`
- 证据函数:
  - `Object_ProcessConfigAndInitialize` (`0x59A406`)
  - 其使用的字段名指针表位于 `0x8B9904..0x8B992C`
- 已核对字段:
  - `PAL4-GameObject-object-scale`
  - `PAL4-GameObject-object-research-num`
  - `PAL4-GameObject-object-auto-disappear`
  - `PAL4_GameObject-object-height-limit`
  - `PAL4-GameObject-object-store`
  - `PAL4-GameObject-object-clip`
  - `PAL4-GameObject-object-camera-collide`
  - `PAL4-GameObject-object-marker`
  - `PAL4-GameObject-object-validfor`
  - `PAL4-GameObject-object-hide`
  - `PAL4-GameObject-object-hint`
- 关键细节:
  - `Object_ProcessConfigAndInitialize` 会逐项读取上述 XML/配置键，并写入对象实例字段
  - 这说明 `GameObjs.gob` 内看到的字符串不是无用残留，而是对象系统真实消费的配置键
- 结论含义:
  - `GameObjs.gob` 已足够支持做结构化抽取，至少能稳定导出“对象名 -> 配置键/值”
  - 其中 `object-research-num`、`object-camera-collide`、`object-hide`、`object-hint` 这类字段与脚本/UI/交互系统的联系都具有高研究价值

### 结论 38: 事件体系统与脚本 API 的挂接已能由 IDA 明确补证
- 证据函数:
  - `PAL_RegisterPlayerRemoveItem` (`0x466B7D`) 这类脚本导出注册 wrapper
  - `sub_64EA10`：注册单例名 `palEventVolumnMgr`
- 关键细节:
  - `PAL_RegisterPlayerRemoveItem` 内部把脚本原型串 `void giEventVolumeVisible( string &in, bool )` 注册到真实回调 `Object_ToggleScript`
  - `sub_64EA10` 通过 `SCL_SingletonManager_Register(...)` 注册了 `palEventVolumnMgr`
- 结论含义:
  - 引擎内部确实存在专门的事件体管理器，且脚本层可以通过 `giEventVolumeVisible(...)` 控制事件体/触发区的启停
  - 虽然当前还没直接钉死 `.evf` 扩展名字符串的装载点，但 `datas/Q01/Q01.evf` 中的 `ev_Q01_Q01_* -> funcXXXX` 映射，与引擎侧的事件体管理与脚本 API 证据是一致的

### 结论 39: `StringBuffer_AssignWithCopy / Append` 的脚本语义已可由字符串注册链直接补证
- 证据函数:
  - `scriptEngineRegisterStringFunctions` (`0x7E1910`)
  - `StringBuffer_AssignWithCopy` (`0x7E1600`)
  - `StringBuffer_Append` (`0x7E1740`)
  - `StringBuffer_CreateConcat` (`0x7E1850`, 原先误记为 `StringBuffer_CreateFromRange`)
- 关键证据:
  - `scriptEngineRegisterStringFunctions` 里把：
    - `StringBuffer_AssignWithCopy`
    - `StringBuffer_Append`
    - `StringBuffer_CreateConcat`
    注册到脚本字符串系统
  - 其中 `AssignWithCopy` 与 `Append` 在注册点都对应同一条方法签名字符串：
    - `string &f(const string &in)`
  - `StringBuffer_CreateConcat` 在同一注册链上的签名不是 range/substr，而是：
    - `string@ f(const string &in, const string &in)`
  - `StringBuffer_AssignWithCopy` 的实现明确是“把另一个字符串缓冲区内容赋给当前缓冲区”
  - `StringBuffer_Append` 的实现明确是“把另一个字符串缓冲区内容追加到当前缓冲区末尾”
  - `StringBuffer_CreateConcat` 的函数体会调用 `StringBuffer_CopyAndAppend(...)`
  - 因此这个 helper 应理解为“创建一个由两个字符串拼接得到的新字符串”，而不是 range/substr
- 当前影响:
  - `func7002` 这类脚本里，原本无法阅读的 `StringBuffer_*` lowering，已经可以提升成源码级字符串表达式
  - 当前 near-source 已能恢复出：
    - `"酒仙翁：还少" + func7006(local_6) + "坛酒。"`
  - `func7006` 这类 non-void typed 字符串 helper，也开始具备进一步恢复 return / 拼接表达式的直接证据
- 结论含义:
  - 后续不应再把这批 `StringBuffer_*` native call 当成完全未知 helper
  - `0x7E1850` 已在 IDA 中改名为 `StringBuffer_CreateConcat`
  - 对 `-26` 这条 native call，不应再按“range/substr”方向理解；更合理的方向是字符串二元拼接/构造
  - 它们已经足够支撑对白/提示文案拼接与字符串返回值的进一步恢复

### 结论 40: `global[-2..-48]` 可继续按真实脚本声明名稳定命名
- 证据函数 / 数据:
  - 原版 1.1 的 CRT 初始化函数表 `0x89D330..0x89D3EC`
  - `0x7E0480` 按调用顺序追加变量描述符；`0x7E0670` 按该顺序调用 `RegisterGlobalProperty`
  - `scriptInitializeMazeVariables` (`0x45D290`) 到 `scriptInitializeMazeVar10` (`0x45DDD0`)
  - `scriptInitializeVarShu` (`0x45DF10`) 到 `scriptRegisterIntVarShop030` (`0x460C10`)
  - `show_variable` / `set_variable` / `set_maze_variable`
- 关键语义:
  - `scriptInitializeMazeVariables` 系列会注册：
    - `int maze_var1` ... `int maze_var10`
    - 绑定地址 `0x90DEC4` ... `0x90DEE8`
  - `scriptInitializeVar* / scriptInitializeNpc* / scriptRegisterIntVarShop*` 系列会注册：
    - `int var_shu` ... `int var_shop030`
    - 绑定地址 `0x90DEEC` ... `0x90DF7C`
  - 虚拟机按 `globalPropAddresses[-index-1]` 访问外部变量。`GameSystem_InitializeCoreSystems`（`0x5C2920`）用于重置变量的指针集合不是这个注册表，不能据其顺序推断字节码槽号。
  - `show_variable / set_variable / set_maze_variable` 也都直接访问这些地址
- 结论含义:
  - 这批负索引不是“匿名槽位”，而是引擎真实维护的脚本外部整型变量
  - 当前仓库已把映射整理到 [global_variable_names.json](/I:/PAL4/projects/pal4_script_parser/spec/global_variable_names.json)
  - 反编译输出现在可稳定显示：
    - `global[-1] -> global_mvar`
    - `global[-2..-11] -> maze_var1..maze_var10`
    - `global[-12..-48] -> var_shu .. var_shop030`（依实际注册顺序）
  - 独立 CSB 样例：`M10::func7002` 访问 `-3`（`maze_var2`），`Q02` 的任务状态写入 `-31`（`var_shop010`）；旧表分别误标为 `var_xia` 和 `var_shop035`。已经导出的脚本不会随变量表自动更新。

### 结论 41: `0x54` 的 VM 长度是 `4`，compact 长度必须按 `1` 处理
- 证据函数 / 数据:
  - `csbBytecodeWrite` (`0x7FB760`)
  - `csbBytecodeRead` (`0x7FB7F0`)
  - `dword_86C350` (`0x86C350`)
- 关键语义:
  - `csbBytecodeWrite / csbBytecodeRead` 都直接按 `dword_86C350[opcode]` 的 VM 长度读写字节码
  - 直接从 IDA 读取表项可得：
    - `dword_86C350[0x42] == 12`
    - `dword_86C350[0x54] == 4`
    - `dword_86C350[0x5A] == 6`
    - `dword_86C350[0x5C] == 8`
  - 因为 compact 存储只写 opcode 本身，再额外写 `vm_len - 4` 个字节，所以：
    - `0x42` compact 长度为 `9`
    - `0x54` compact 长度为 `1`
- 结论含义:
  - 之前把 `0x54` 误当成 9-byte `PUSH_DOUBLE_CONST` 会从该位置开始整体错位解释后续字节码
  - `M10 / func7002` 正是这条误判的代表样本：修正后即可恢复出 `giGOBMovment(..., false)`、`giGOBScale(..., true)` 以及后续对白分支
  - 当前仓库已改为只把 `0x42` 当作 8 字节 `double` 立即数读取；`0x54` 仍保持未命名状态，直到其真实语义被进一步证实

### 结论 42: 一批高频 `gi*` 的参数说明可以继续按 wrapper 回调和真实调用样本收紧，但未核实的控制位不要硬猜
- 证据函数:
  - `giCameraRunSingle` wrapper (`0x5DCFA0` 对应注册名 `Camera_RunSingleSequence`)
  - `giCameraSetMode` wrapper (`0x460D50` 对应注册名 `Camera_SetupModeAndPlayerState`)
  - `giPlayerSetDir` wrapper (`0x5DA240` 对应注册名 `Player_TurnToDirection`)
  - `giCurrentPlayerFaceToNpc` wrapper (`0x5DAEA0` 对应注册名 `CurrentPlayer_FaceToNpc`)
  - `giNpcFaceToCurrentPlayer` wrapper (`0x5E51A0` 对应注册名 `Npc_FaceToCurrentPlayer`)
  - `giScriptMusicPlay` wrapper (`0x464C90` 对应回调 `PAL_ScriptMusicPlay_Impl`)
  - `giConfigCombatParam` wrapper (`0x461DD0` 对应回调 `CombatSystem_SetProperties`)
  - `giWorldMapSetState` wrapper (`0x4650B0` 对应回调 `WorldMapUI_SetExternalButtonVisibility`)
  - `giScriptMusicStop` wrapper (`0x464DF0` 对应回调 `Music_SetPlaybackParameters`)
  - `giStartTradeSystem` wrapper（旧名 `PAL_RegisterNpcFollowObject`，实际注册到 `Trade_SetItemInfo`）
  - `giPlayerDoActionRepeat` wrapper (`0x5DB000` 对应回调 `PlayerAction_Handler_Repeat`)
  - `giNpcDoActionRepeat` wrapper（旧名 `PAL_RegisterCameraFollowTrack`，实际注册到 `Npc_ActionHandler_Repeat`）
- 关键语义:
  - `giCameraRunSingle` 的第 1 参会被用于查找镜头序列名；第 2 参虽然参与后续调用，但当前还不足以稳定命名
  - `giCameraSetMode` 会把第 1 参直接传给相机模式切换逻辑；第 2 参会进入玩家状态/相机联动流程，因此当前注释保守写成“玩家状态同步标志”
  - `giPlayerSetDir` 的第 1 参是玩家编号，第 2 参是方向角度；第 3 参仍不宜过度命名
  - `giCurrentPlayerFaceToNpc / giNpcFaceToCurrentPlayer` 的第 1 参都会先查找 NPC 名；第 2 参暂不宜硬写成某个具体控制位
  - `giScriptMusicPlay` 最终会进入 `PAL_MusicPlayer_PlayTrack(...)`，因此第 1 参可稳定视为音乐资源名；其余播放参数目前仍保持保守
  - `giConfigCombatParam` 最终会进入 `CombatSystem_SetProperties(...)`，其中第 1 参是明确的布尔主开关；后面几项仍像战斗属性槽或枚举位，暂不展开猜测
  - `giWorldMapSetState` 会把第 1 参当作地点名查找世界地图按钮，并把第 2 参直接落到按钮可见性状态
  - `giScriptMusicStop` 最终会进入 `music_SetPlaybackParameters(...)`；第 1 参是 `0/1/2` 这类模式编号，第 2 参是传给音频系统的浮点过渡参数
  - `giStartTradeSystem` 最终会进入 `ui_SetTradeItemInfo(tradeSystem, shopId, extraInfo)`，因此两参都是真实字符串：商店编号与附加业务信息
  - `giPlayerDoActionRepeat / giNpcDoActionRepeat` 与非 repeat 版本一致，都会把“对象 + 动作名”直接交给动作处理器，只是 handler 变成重复执行路径
  - `giBGMConfigSetMusic` 的注册 wrapper 虽然旧名混乱，但实际回调是 `Music_SetBuffer`，当前足以稳定把第 1 参视为背景音乐资源名
  - `giAddProperty / giDelProperty` 分别进入 `Game_ObtainItemAndShowHint / Game_RemoveItemAndShowHint`；前两参是物品编号与数量变化，最后一个布尔位决定是否弹获得/失去提示并播放提示音
  - `giPlayerBlendOut` 进入 `Player_BlendOut`；当前已可稳定命名第 1 参为玩家编号、第 2 参为渐隐时长，最后一个布尔位仍先保守留空
  - `giAddPlayerFavor` 的注册回调是 `Player_SetArrayValue`；结合脚本样本 `giAddPlayerFavor(0, 1, 20)`，当前可稳定视为“角色 A、角色 B、好感度变化值”
  - `giPlayerCurrentWalkTo` 进入 `Player_CurrentPlayerWalkTo`；当前已可稳定命名前三参为目标 `X/Y/Z` 坐标，最后一个布尔位仍保持保守
  - `giPlayerInTeam / giPlayerOutTeam` 分别进入 `Player_AddToParty / Player_RemoveFromParty`；第二个布尔位不会决定“是否加入/移出”，而是是否弹出入队/离队提示并播放提示音
  - `giPlayerSetEmotion` 的注册回调是 `Player_SetMaterialTexture`；当前足以稳定把第 1 参视为玩家编号、第 2 参视为表情或材质状态名
  - `giNpcBlendOut / giNpcBlendIn` 分别进入 `Npc_BlendOut / Npc_BlendIn`；当前足以稳定命名前两参为 `NPC 名称` 与 `渐隐/淡入时长`
  - `giShowHint` 的回调是 `Hint_ShowText`；当前足以稳定把第 1 参视为提示文本，后两个浮点参数仍保持保守
  - `giGOBMovment` 的注册 callback 是 `Dialog_Create_4`，虽然旧名不直观，但函数体明确把：
    - 第 1 参用于查找游戏对象名
    - 第 2 参作为移动时长
    - 第 3/4/5 参作为目标 `X/Y/Z` 坐标
    当前已足够用于补参数说明
- 2026-03-29：继续补核“参数注释补齐”用到的高频歧义 API:
  - `giPlayerDoAction (0x5E0100)` / `giNpcDoAction (0x5E3340)`:
    - 第 1 / 2 参分别是对象标识与动作名
    - 第 3 参会直接写入脚本 handler 状态槽
    - 第 4 参进入 `StringBuffer_Constructor(...)`
    - 当前继续把后两参保守命名为“动作附加整型参数 / 附加布尔控制标志”
  - `giPlayerRunTo (0x5E1FE0)` / `giNpcRunTo (0x5E2A90)` / `giPlayerCurrentWalkTo (0x5E2280)`:
    - 坐标参数会先转成目标位置，再直接喂给移动路径/导航对象
    - 最后一个布尔位仍然只看到它进入脚本 handler 构造，未发现更稳定语义，因此继续保守
  - `giShowHint (0x5D5D80)`:
    - 第 1 参文本会先转成 CEGUI 字符串
    - 第 2 / 3 参会打包后直接传给 `ceguiWindow_Initialize_2(...)`
    - 当前足以把它们写成“提示窗口浮点参数1/2”，但还不足以断言成精确 UI 坐标
  - `giEffectPlayWithPlayer (0x5D5B10)` / `giEffectPlayWithNPC (0x5D5BD0)`:
    - 第 1 参是特效资源名
    - 中间整型参数原样下传给 `EffectSystem_CreateEffectObject(...)`
    - 最后一参分别用于定位玩家编号 / NPC 名称
    - 当前保守写成“特效附加整型参数”
  - `giFlashOutWhite (0x5E5630)` / `giFlashInWhite (0x5E5700)`:
    - 第 1 参为时长
    - 后续布尔位直接参与过渡/handler 构造，但尚不足以精确命名，因此保持“附加布尔控制标志”
  - `giScriptMusicPlay -> PAL_ScriptMusicPlay_Impl (0x5D5810)`:
    - 第 1 参直接下传为音乐资源名
    - 第 2 参是整型播放模式位
    - 后两个浮点参数原样进入 `PAL_MusicPlayer_PlayTrack(...)`
  - `giConfigCombatParam (0x5D42C0)`:
    - 第 1 参是明确的布尔主开关
    - 第 4 参只在 `0/1/2` 之间切换一项战斗属性槽
    - 目前仍不适合把后 3 个整型写成更具体业务名，继续保守标为战斗整型参数
- 脚本样本交叉验证:
  - `giTimeScript(180.0, "func9001")` 反复出现在 `M01/M02/M03/...`，已足够支撑：
    - 第 1 参 = 触发延时秒数
    - 第 2 参 = 回调函数名
  - `giGOMTouch("Jeffect001")` 与 wrapper `Dialog_CreateForPlayer` 一致，可稳定补为：
    - 第 1 参 = 游戏对象名
  - `giRandTalkPush("...")` 在脚本中始终压入一条文本候选，已足够支撑：
    - 第 1 参 = 候选对白文本
  - `giPlayerSetLeader(0)`、`giPlayMovie("1L.bik")`、`giOpenMovieFlag(1)`、`giBGMConfigSetMusic("P02.mp3")` 这类调用在整批结构化结果中都以稳定字面量反复出现，足够支撑对应的高层参数说明
- 结论含义:
  - 参数说明可以继续补，但策略必须是“只写已经证实的那几参”
  - 对布尔控制位、模式位、枚举位，如果当前只有名字像但证据不够，宁可留空，也不要把推测写死进注释

### 结论 43: 原始 `launch.exe` 已可通过 x86 注入桥接，在真实进程内稳定访问脚本系统单例与模式位
- 证据函数 / 数据:
  - `g_IsCSBMode` (`0x8C27FC`)
  - `palScriptExeGetInstance` (`0x600110`)
  - `scriptInitialize` (`0x670000`)
  - `PKFileManager_CleanupAllScripts` (`0x6700E0`)
- 关键语义:
  - `launch.exe` 为 `32-bit`，镜像基址仍为 `0x400000`
  - 通过外部 `x86 host` 启动原始 `launch.exe` 后，再注入 `x86 DLL`，已经能在真实游戏进程里完成：
    - 解析模块基址
    - 读取并强制写回 `g_IsCSBMode = 0`
    - 直接调用 `palScriptExeGetInstance()`
    - 直接调用 `scriptInitialize()`
    - 直接调用 `PKFileManager_CleanupAllScripts()`
  - `2026-03-29` 的实测 probe 结果显示：
    - `module_base = 0x400000`
    - `g_is_csb_mode_after = 0`
    - `pal_script_exe_get_instance_ok = true`
    - `pal_script_exe_ptr = 0x1ED23218`
    - `script_initialize_ok = true`
    - `cleanup_scripts_ok = true`
- 当前产物:
  - 桥接源码:
    - [pal4_real_compile_bridge.cpp](/I:/PAL4/projects/pal4_script_parser/native/real_compile_bridge/pal4_real_compile_bridge.cpp)
    - [pal4_real_compile_host.cpp](/I:/PAL4/projects/pal4_script_parser/native/real_compile_bridge/pal4_real_compile_host.cpp)
  - 包装脚本:
    - [build_real_compile_bridge.ps1](/I:/PAL4/projects/pal4_script_parser/tools/build_real_compile_bridge.ps1)
    - [real_compile_verify.py](/I:/PAL4/projects/pal4_script_parser/tools/real_compile_verify.py)
  - 实测结果:
    - [probe_result.json](/I:/PAL4/projects/pal4_script_parser/.test_tmp/real_compile_bridge/probe_result.json)
- 结论含义:
  - “利用原始 exe 做真实回编验证”已经不再停留在设计阶段
- 当前还没有直接调用 compile-module 命令，但最难的前置条件已经验证通过：
    - 可注入
    - 可定位
    - 可改模式
    - 可调用脚本系统入口

### 结论 44: `palScriptExe` 内部嵌有一个轻量 script context wrapper，真实引擎对象要靠 `scriptObjectInitialize(...)` 填进去
- 证据函数 / 数据:
  - `palScriptExeConstructor` (`0x6001D0`)
  - `scriptContextInitialize` (`0x7DE700`)
  - `scriptObjectInitialize` (`0x7DE7D0`)
- 关键语义:
  - `palScriptExeConstructor` 会调用 `scriptContextInitialize(this + 21)`，也就是 `palScriptExe + 0x54`
  - `scriptContextInitialize` 只负责设置 wrapper vtable 并清零一批字段；此时 `context + 4` 和 `context + 8` 仍是空的
  - `scriptObjectInitialize(this, 0, 0)` 才会真正创建脚本引擎对象，并把它写到 `*(this + 4)`
- 结论含义:
  - 之前 `scriptHandleExecutionException` 一调用就抛异常，根因不是解释器本身坏了，而是 wrapper 里的真实 engine 指针根本没初始化
  - 当前 bridge 已按这个结论改成先 `scriptObjectInitialize(...)`，再继续往下走 compile 路径

### 结论 45: 游戏自身初始化脚本系统时，也会调用 `scriptObjectInitialize(context, 0, 0)`，桥接路径与真实初始化方式一致
- 证据函数:
  - `Game_InitializeSystems` (`0x5B5EB0`)
  - `palScriptExeGetInstance` (`0x600110`)
  - `scriptObjectInitialize` (`0x7DE7D0`)
- 关键语义:
  - `Game_InitializeSystems` 会先拿 `palScriptExe` 单例
  - 然后对其嵌入的 context 调用 `scriptObjectInitialize(..., 0, 0)`
- 结论含义:
  - bridge 当前的初始化方式不是“自造流程”，而是对齐了游戏自己那条真实脚本系统拉起链
  - 这提高了后续 `compile_cs_entry / compile_cs_module` 的可信度

### 结论 46: `scriptCompileModuleAddSource(...)` 的参数语义已能由下游文本对象构造链稳定补证
- 证据函数:
  - `scriptCompileModuleAddSource` (`0x7E5770`)
  - `ScriptData_AddModuleSource` (`0x7F1E10`)
  - `ScriptBuildContext_AddScriptModule` (`0x7F4E80`)
  - `csbTextAssignWithLines` (`0x7FBF80`)
- 关键语义:
  - `scriptCompileModuleAddSource` 会一路下传到 `ScriptBuildContext_AddScriptModule`
  - 其中：
    - 第 1 个字符串参数是模块/脚本文本标签
    - 第 2 个指针参数是源码字节缓冲区
    - 第 3 个整型参数是源码长度
    - 后续整型字段里至少有“基准行号偏移”和构建上下文索引
  - `csbTextAssignWithLines` 证明了这条路径确实是“把文本源码封装成内部 `csbText` 对象并附带行号信息”
- 结论含义:
  - `compile_cs_module` 当前虽然还没完全打通，但 `AddSource` 那半段不是盲猜
  - 后续主要风险已经收敛到“模块执行 / CompileAndExecute 调用约定”，不是源码装载入口本身

### 结论 47: `compile_cs_entry` 的真实成功判据应当看“函数是否已注册到引擎”，不能再单看 `scriptHandleExecutionException` 的返回值
- 证据函数:
  - `scriptGetFunctionCount` (`0x7E59C0`)
  - `scriptFindFunctionByName` (`0x7E59F0`)
  - `CS_CreateScriptInterpreter` / `scriptHandleExecutionException`
- 最新实测:
  - 对最小脚本 `void NewGame(){ return; }`
  - 当前桥接结果已达到：
    - `function_count_full_path = 1`
    - `find_function_index = 0`
    - `compile_success = true`
  - 同时 `handle_execution_result` 仍然可能是 `1`
- 结论含义:
  - `handle_execution_result == 1` 不足以判定失败
  - 当前更可靠的标准是：解释器路径走通后，真实 engine 里是否已经能查到目标脚本路径与函数名
  - 这条纠偏已经落实到当前 bridge 的 `compile_success` 计算逻辑里

### 结论 48: `compile_cs_module` 当前的主要阻塞点，已经收敛到 `scriptExecuteModule` 这条模块执行路径的调用约定
- 证据函数:
  - `scriptCompileModuleAddSource` (`0x7E5770`)
  - `scriptExecuteModule` (`0x7E57E0`)
- 当前现象:
  - `compile_cs_module` 桥接分支已存在
  - `AddSource` 调用包装已接入
  - 但第一次真实调用 `scriptExecuteModule` 时，bridge 侧仍会出现超时或无响应
- 当前判断:
  - 更可能的问题不是“模块没加进去”，而是：
    - `scriptExecuteModule` 的 `__userpurge` / `st0` 调用约定还没完全包对
    - 或者该层入口本身就不如更底层的 `CSB_ScriptData_CompileAndExecute` 稳定
- 结论含义:
  - 下一步最值得继续打的，不是再扩 probe，而是专门把模块执行调用约定调通
  - 如果 `scriptExecuteModule` 继续不稳，可以改走 `scriptGetOrCreateScriptData -> CSB_ScriptData_CompileAndExecute`
