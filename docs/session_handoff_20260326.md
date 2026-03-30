# 会话交接摘要（2026-03-26）

## 1. 用户目标

当前明确目标不是把 `.csb` 反编译成 C#，而是：

- 还原成 **PAL4 游戏自己定义的脚本格式**
- 目标层级是：
  - 结构正确
  - 尽量接近原脚本组织
  - 最终最好能再次编译回 `csb`
- 当前期望的落地形态可以表述为：
  - **“结构正确、可再次编译的近似源码”**
  - 这是当前判断下的**中高概率可达目标**

仓库里当前生成的 `.approx.cs` 只是**中间表示**，用于快速验证“已掌握信息足以生成可编译近似源码”，**不是**在声称原始源码语言就是 C#。

这意味着下次继续时需要牢牢记住：

- `C# DSL / .approx.cs` 只是一层 IR / 脚手架
- 最终目标输出格式仍然应该是 **PAL4 原生脚本语法**

## 2. 本轮最重要的纠偏结论

- `launch.exe` 中确实包含 `源码 -> csb` 的编译代码。
- 该源码语言是 **PAL4 自定义脚本格式**，不是 C#。
- 关键证据已写入：
  - [ida_foundings.md](/I:/PAL4/projects/pal4_script_parser/docs/ida_foundings.md)

已确认参与编译前端的函数族：

- `CSB_TokenParser_*`
- `CSB_ScriptBuilder_*`
- `CSB_NameResolver_*`
- `scriptRegisterFunction`
- `scriptRegisterSystemFunction`
- `scriptRegisterFunctionWithValidation`
- `scriptExecute` 中的 `ScriptBuilder_ExecuteString(...)`

### 2.1 本轮新增的高价值编译链证据

本轮又把“它到底是不是 C#”这件事继续钉死了一层，关键语义如下：

- `scriptExecute (0x7EB1A0)` 会把输入文本包装成 `void ExecuteString(){\n ... ;}`，再交给 `ScriptBuilder_ExecuteString (0x7F4FD0)` 编译并执行
- 这个包装说明运行时桥接使用的是“函数体包裹后即时编译执行”的内部约定，不是 C# 源文件 / CLR 编译模型
- `ScriptBuilder_ExecuteString (0x7F4FD0)` 会把源码装入 `csbTextLineObject`，随后走：
  - `csbParseInit1`
  - `csbCompileFunctionCore`
  - `csbCodePatching`
  - `CSB_ScriptEngine_SetContext`
- `CSB_TokenParser_InitializeParser` / `CSB_TokenParser_NextToken` 会顺序尝试：
  - 空白消费
  - 数字字面量
  - 字符串字面量
  - 标识符
  - 运算符
- 这表明 `launch.exe` 内部是手写 tokenizer / parser / name resolver / type checker 链，而不是外接 C# 编译器
- `scriptExecuteModule -> CSB_ScriptData_CompileAndExecute -> ScriptBuilder_BuildAndProcess -> ScriptBuilder_ProcessScriptNodes / ScriptBuilder_CompileAllModules`
  这条链进一步说明它支持模块级脚本编译，不只是临时 `ExecuteString`

### 2.2 关于地址锚点的一条注意

- 本轮子代理给出的更细粒度地址与前一版草稿里的少数入口地址存在轻微偏移
- 当前更应相信“调用关系和语义链路”这个结论本身
- 下次若继续深挖具体函数边界，先确认 MCP / IDA transport 恢复正常，再把这些地址重新统一落锚

### 2.3 MCP 状态注记

- 最近一次尝试直接走 MCP 资源握手时，出现了 transport / content-type 异常
- 当前仓库中的结论主要来自已经落盘的 IDA 结果、已有文档和本轮子代理补充
- 如果下次要继续新增 IDA 证据，第一步先验证 MCP 连接是否恢复正常

## 3. 结构层当前状态

`csb` 二进制结构已经基本闭环，关键事实见：

- [csb_format.md](/I:/PAL4/projects/pal4_script_parser/docs/csb_format.md)
- [ida_foundings.md](/I:/PAL4/projects/pal4_script_parser/docs/ida_foundings.md)

已经稳定确认的内容：

- 文件头与 payload 起点
- 顶层读取顺序
- `TypeInfo` 布局
- `ComplexDataType` 关键字段
- 函数表索引链路
- `complex_function_records` 对应函数表
- `field_38_value == function slot`
- `dword_86C350` 完整 256 项长度表

结论：

- **结构读取本身不是当前主要瓶颈**

## 4. VM / 运行时当前状态

运行时近几轮已推进到“很多函数可以真实执行到完成态”的阶段。

关键提升：

- 严格函数入口定位，去除启发式扫描
- `run --function-name` 真正切到目标函数
- 嵌套脚本调用返回链路已接通
- `disasm` 按真实 compact bytecode 边界停止，不再把尾部数据误解成伪指令
- native API 名字映射已可用

代表性结果：

- `script.csb / NewGame`：完成
- `M01.csb / M01_3_init`：完成
- `M01.csb / LL_001`：完成
- `M01.csb / func2005`：完成

运行覆盖率基线见：

- [runtime coverage SUMMARY](/I:/PAL4/projects/pal4_script_parser/.test_tmp/runtime_coverage/M01_20260326_135758/SUMMARY.md)

当前 `M01.csb` 基线：

- 总函数：42
- 完成：37
- 暂停：3
- 异常：2

仍异常的公共热点：

- `func1004`
- `func2001`

共同失败位置：

- `NULL_CHECK@10494`

仍暂停但不是异常的代表函数：

- `func2002`
- `func2004`
- `func2005` 之前暂停，现已可完成

## 5. 当前工具链

### 结构 / VM 验证

- [validate_all_csb.ps1](/I:/PAL4/projects/pal4_script_parser/tests/validate_all_csb.ps1)
- [validate_vm_opcode_lengths.ps1](/I:/PAL4/projects/pal4_script_parser/tests/validate_vm_opcode_lengths.ps1)
- [validate_disasm_names.ps1](/I:/PAL4/projects/pal4_script_parser/tests/validate_disasm_names.ps1)
- [validate_run_target_selection.ps1](/I:/PAL4/projects/pal4_script_parser/tests/validate_run_target_selection.ps1)
- [validate_runtime_execution_smoke.ps1](/I:/PAL4/projects/pal4_script_parser/tests/validate_runtime_execution_smoke.ps1)
- [validate_nested_script_progress.ps1](/I:/PAL4/projects/pal4_script_parser/tests/validate_nested_script_progress.ps1)
- [profile_runtime_coverage.ps1](/I:/PAL4/projects/pal4_script_parser/tests/profile_runtime_coverage.ps1)

### UI

- [run_csb_ui.ps1](/I:/PAL4/projects/pal4_script_parser/run_csb_ui.ps1)
- [csb_ui_server.py](/I:/PAL4/projects/pal4_script_parser/tools/csb_ui_server.py)

### 近似源码中间表示

- [decompile_csb.py](/I:/PAL4/projects/pal4_script_parser/tools/decompile_csb.py)
- [smoke_approx_decompile.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_approx_decompile.ps1)

## 6. 关于 `decompile_csb.py` 的定位

当前它输出：

- 可编译的 C# DSL 风格近似源码
- 文件位置例如：
  - [.test_tmp/decompiled/script.approx.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/decompiled/script.approx.cs)

它的用途是：

- 验证“当前掌握的信息足以产出结构正确、可编译的近似源码中间表示”
- 为后续切换到 PAL4 原生脚本语法输出器做跳板

不要把它误解为最终目标格式。

## 7. 当前最值得做的下一步

如果下次继续，优先顺序建议是：

1. 继续攻公共异常热点 `NULL_CHECK@10494`
   - 因为它同时阻塞 `func1004` / `func2001`
   - 性价比最高

2. 针对暂停函数分析 host API 返回值对控制流的影响
   - 重点关注 `giWait` / `giTalk` / `giCheckMagicMastered` / `giOpenSystemUi`

3. 逆 `launch.exe` 编译链，提炼“PAL4 原生脚本语法 -> VM lowering 规则”
   - 目标是替换当前 C# DSL 输出器
   - 改成 PAL4 原生脚本语法输出器

4. 如果是为了“近似源码可再编译”目标服务，优先研究这些编译前端部件
   - `CSB_TokenParser_*`
   - `CSB_ScriptBuilder_*`
   - `CSB_NameResolver_*`
   - `ScriptBuilder_ProcessScriptNodes`
   - `ScriptBuilder_CompileAllModules`

## 8. 下次开会话建议先读

建议按这个顺序恢复上下文：

1. [session_handoff_20260326.md](/I:/PAL4/projects/pal4_script_parser/docs/session_handoff_20260326.md)
2. [PROGRESS.md](/I:/PAL4/projects/pal4_script_parser/PROGRESS.md)
3. [csb_format.md](/I:/PAL4/projects/pal4_script_parser/docs/csb_format.md)
4. [ida_foundings.md](/I:/PAL4/projects/pal4_script_parser/docs/ida_foundings.md)
5. [runtime coverage SUMMARY](/I:/PAL4/projects/pal4_script_parser/.test_tmp/runtime_coverage/M01_20260326_135758/SUMMARY.md)

如果准备继续逆向编译链，再补读：

6. `launch.exe` 相关 IDA 记录中关于 `scriptExecute` / `ScriptBuilder_ExecuteString` / `CSB_TokenParser_*` 的条目

## 9. 一组常用命令

```powershell
.\build_gcc.ps1
.\tests\validate_all_csb.ps1
.\tests\validate_vm_opcode_lengths.ps1
.\tests\validate_disasm_names.ps1
.\tests\validate_run_target_selection.ps1
.\tests\validate_runtime_execution_smoke.ps1
.\tests\validate_nested_script_progress.ps1
.\tests\profile_runtime_coverage.ps1 -CsbPath .\datas\M01.csb -MaxSteps 5000
python .\tools\decompile_csb.py .\datas\script.csb --function-name NewGame --trace-max-steps 500
```
