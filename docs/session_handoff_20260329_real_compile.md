# 会话交接摘要（2026-03-29，real compile）

## 1. 当前目标

当前主目标已经从“结构化反编译”推进到“真实回编验证”：

- 继续以 [pal4-structured](/I:/PAL4/projects/pal4_script_parser/.test_tmp/all_decompiled/pal4-structured) 作为 compile-back 候选源码基线
- 利用原始 [launch.exe](I:/Games/PAL4_game/launch.exe) 的真实编译链做批量验证
- 不要求手工进游戏跑剧情，不依赖 UI 点击

这意味着后续的裁判标准不再是“我们自己的反编译器觉得像不像”，而是：

- 原始 `launch.exe` 是否接受源码
- 编译后能否在真实脚本系统里查到函数
- 最终能否进一步扩展到模块级批量编译与产物对比

## 2. 已经完成的部分

本轮已经把“原始 exe 是否可被安全利用”这件事从设想推进到实证。

当前仓库里已经有一套可运行的 `x86 host + x86 DLL` 桥接：

- [pal4_real_compile_bridge.cpp](/I:/PAL4/projects/pal4_script_parser/native/real_compile_bridge/pal4_real_compile_bridge.cpp)
- [pal4_real_compile_host.cpp](/I:/PAL4/projects/pal4_script_parser/native/real_compile_bridge/pal4_real_compile_host.cpp)
- [build_real_compile_bridge.ps1](/I:/PAL4/projects/pal4_script_parser/tools/build_real_compile_bridge.ps1)
- [real_compile_verify.py](/I:/PAL4/projects/pal4_script_parser/tools/real_compile_verify.py)

当前 bridge 已实现 3 个命令：

- `probe`
- `compile_cs_entry`
- `compile_cs_module`

其中：

- `probe` 已稳定跑通
- `compile_cs_entry` 已实测跑通最小脚本
- `compile_cs_module` 已实测跑通最小模块
- 已新增批量包装脚本，可直接对目录做真实模块级验证

## 3. 已证实的真实桥接能力

### 3.1 probe 已稳定通过

已在真实 [launch.exe](I:/Games/PAL4_game/launch.exe) 上验证：

- 注入成功
- 解析模块基址成功
- `g_IsCSBMode` 可读写，且可强制设为 `0`
- `palScriptExeGetInstance()` 可直接调用
- `scriptInitialize()` 可直接调用
- `PKFileManager_CleanupAllScripts()` 可直接调用

代表结果：

- [probe_result.json](/I:/PAL4/projects/pal4_script_parser/.test_tmp/real_compile_bridge/probe_result.json)
- [smoke_probe_result.json](/I:/PAL4/projects/pal4_script_parser/.test_tmp/real_compile_bridge/smoke_probe_result.json)

### 3.2 compile-cs-entry 已能判定“真实编译成功”

最小输入：

- [compile_smoke.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/real_compile_bridge/compile_smoke.cs)

当前最新实测结果：

- [compile_smoke_result_latest.json](/I:/PAL4/projects/pal4_script_parser/.test_tmp/real_compile_bridge/compile_smoke_result_latest.json)

这次不是只看 `scriptHandleExecutionException()` 的返回值，而是增加了真实脚本系统级校验：

- `scriptGetFunctionCount(engine, script_full_path)`
- `scriptFindFunctionByName(engine, script_full_path, script_name)`

最新成功样本显示：

- `compile_success = true`
- `function_count_full_path = 1`
- `find_function_index = 0`

也就是说，最小脚本 `void NewGame(){ return; }` 已经在原始脚本系统里真正注册成了可查到的函数。

## 4. 本轮新增的关键 IDA 结论

### 4.1 `palScriptExe` 内嵌了脚本上下文包装层

- `palScriptExeConstructor = 0x6001D0`
- 会调用 `scriptContextInitialize(this + 0x54)`

这说明：

- `palScriptExe + 0x54` 是一个内嵌的 script context wrapper
- 但它本身还不是完整的脚本引擎对象

### 4.2 真实脚本引擎对象由 `scriptObjectInitialize` 填入

- `scriptObjectInitialize = 0x7DE7D0`

关键行为：

- 分配/初始化真实脚本引擎对象
- 把该对象写到 `script_context + 4`
- 注册 string / math / 全局系统函数

这一步非常关键，因为之前 `scriptHandleExecutionException` 抛 SEH，根因就是 wrapper 里的关键字段还是空的。

同时要注意：

- 有些进程里 `scriptInitialize()` 之后，`script_context + 4` 已经被填好
- 当前 bridge 已改成“已有 engine 就复用；只有为空时才再跑 `scriptObjectInitialize(...)`”
- 这是为了避免重复初始化带来的偶发 SEH

### 4.3 游戏自身也走同一条初始化链

`Game_InitializeSystems` 会调用：

- `palScriptExeGetInstance()`
- `scriptObjectInitialize(context, 0, 0)`

这说明我们桥里的初始化路径不是“外部瞎拼出来的”，而是对齐了游戏自己的真实初始化方式。

### 4.4 `compile_cs_entry` 的成功标准已经纠偏

当前结论是：

- `handle_execution_result == 1` 不能再直接当成“编译失败”
- 更可靠的标准应是：
  - 是否成功创建解释器
  - 是否成功初始化脚本对象
  - 是否能通过 `scriptGetFunctionCount` / `scriptFindFunctionByName` 找到目标函数

这条纠偏已经落实到桥接代码里。

## 5. 当前仍未完成的部分

### 5.1 真实回编验证还没扩到“真正的大批量 PAL4 源集”

现在已经能证明：

- 原始 exe 可注入
- 脚本系统可初始化
- 最小脚本可真实编译并注册函数
- 最小模块可真实编译并注册函数
- 目录级批量包装器已经具备

但还没有完成：

- 批量遍历真实的重建源码集
- 把 37 份脚本逐份喂给真实编译链
- 收集整批成功/失败报告

### 5.2 目前最关键的真实失败样本已经出现

这轮已经跑出了两组非常有价值的真实样本：

- 真实目录 `I:\Games\PAL4_game\gamedata\editData\script`
  - `script.cs`: pass
  - `Q01.cs`: pass
  - `Music.cs`: fail
- 当前 `pal4-structured` 复制样本
  - `script`: pass
  - `Music`: pass
  - `Q01`: fail

其中最关键的是结构化 `Q01`：

- `execute_module_ok = false`
- `execute_module_seh = 0xC0000005`
- 但 `function_count_module_name = 31`

这说明：

- `Q01` 不是“一上来就完全编不进去”
- 更像是“模块编译和部分函数注册已经发生，但执行/后处理阶段还有崩点”

下轮继续时，应该优先围绕这类“大模块部分成功后在 execute 阶段崩”的现象去缩问题，而不是回到最小样本。

## 6. 当前推荐的下一步

后续最优先顺序：

1. 继续保留 `compile_cs_entry / compile_cs_module` 这两条 smoke 基线
2. 把真实重建源码目录喂给新的批量包装器
3. 再根据整批失败样本去细化命名映射、脚本路径映射和回编兼容性问题

如果后续更大脚本在 `scriptExecuteModule` 上出现不稳定，再改走：

1. `scriptGetOrCreateScriptData`
2. `CSB_ScriptData_CompileAndExecute`

## 7. 本轮建议优先阅读的文件

- [real_compile_verification.md](/I:/PAL4/projects/pal4_script_parser/docs/real_compile_verification.md)
- [ida_foundings.md](/I:/PAL4/projects/pal4_script_parser/docs/ida_foundings.md)
- [pal4_real_compile_bridge.cpp](/I:/PAL4/projects/pal4_script_parser/native/real_compile_bridge/pal4_real_compile_bridge.cpp)
- [real_compile_verify.py](/I:/PAL4/projects/pal4_script_parser/tools/real_compile_verify.py)
- [real_compile_batch_verify.py](/I:/PAL4/projects/pal4_script_parser/tools/real_compile_batch_verify.py)
- [smoke_real_compile_bridge_compile_entry.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_real_compile_bridge_compile_entry.ps1)
- [smoke_real_compile_bridge_compile_module.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_real_compile_bridge_compile_module.ps1)
- [smoke_real_compile_batch_verify.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_real_compile_batch_verify.ps1)
