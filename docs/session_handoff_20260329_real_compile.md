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
- [real_compile_session.py](/I:/PAL4/projects/pal4_script_parser/tools/real_compile_session.py)

当前 bridge 已实现 3 个命令：

- `probe`
- `compile_cs_entry`
- `compile_cs_module`

并且 batch 主线现在不再是“每编一份脚本就重开一次 `launch.exe`”，而是：

- 启动一次真实进程
- 注入一次 DLL
- 后续通过同一组 request/response 文件在进程内连续发多条 compile 请求
- 每次请求结束后仍调用引擎自己的 `cleanup_scripts`
- 只有整批结束后才真正杀进程

如果整批 `37` 份在单次会话里容易超时，当前 batch 包装器已经支持按排序后的源文件列表切块：

- `--offset N`
- `--limit K`

推荐直接按 `5` 份一组推进，例如：

- `--offset 0 --limit 5`
- `--offset 5 --limit 5`
- `--offset 10 --limit 5`

并且 host / bridge 现在都会在 batch 模式下设置安静错误模式，尽量把 `abnormal program termination` 这类桌面阻塞对话框压成可收集的失败结果，而不是把整批会话挂住。

其中：

- `probe` 已稳定跑通
- `compile_cs_entry` 已实测跑通最小脚本
- `compile_cs_module` 已实测跑通最小模块
- 已新增批量包装脚本，可直接对目录做真实模块级验证
- 当前批量包装脚本已切到 session 复用模式，不再为每个文件重开游戏进程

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

这轮已经先后跑出了两阶段真实样本，口径需要区分：

1. 较早的一次性样本：
   - 真实目录 `I:\Games\PAL4_game\gamedata\editData\script`
     - `script.cs`: pass
     - `Q01.cs`: pass
     - `Music.cs`: fail
   - 当前 `pal4-structured` 复制样本
     - `script`: pass
     - `Music`: pass
     - `Q01`: fail

2. 更新后的 5 次采样 compare：
   - 结果见 [structured_vs_live_attempt5/summary.json](/I:/PAL4/projects/pal4_script_parser/.test_tmp/real_compile_compare/structured_vs_live_attempt5/summary.json)
   - 当前结论：
     - candidate `script / Q01 / Music` 全部 `5/5` 成功，稳定
     - baseline `Q01` 也是 `5/5` 成功，稳定
     - baseline `Music` 是 `0/5` 成功，稳定失败
     - baseline `script` 是 `4/5` 成功，存在轻微非确定性

所以目前最可靠的 compare 结论已经从：

- `Q01 = regression`

修正为：

- `Q01` 当前在 repeated sampling 下并不是稳定 regression
- `Music` 是稳定 improvement
- live baseline 自身在 `script.cs` 上有轻微 wobble

另外，这轮已经把当前 `37` 份 `pal4-structured` 全量候选也丢进真实编译链做了 `attempt-count=2` 批量验证：

- 结果见 [structured_all_attempt2_run/summary.json](/I:/PAL4/projects/pal4_script_parser/.test_tmp/real_compile_batch/structured_all_attempt2_run/summary.json)
- 当前总览：
  - `37` 份里 `10` 份 compile_success
  - `27` 份 compile_failed
  - `19` 份 compile_unstable
- 当前稳定通过：
  - `M12`
  - `M15`
  - `M16`
  - `Music`
  - `Q05`
  - `Q08`
  - `script`
  - `worldMap`
- 当前不稳定但曾通过：
  - `M18`
  - `Q12`
- 当前稳定失败：
  - `M09`
  - `M13`
  - `M19`
  - `M20`
  - `Q02`
  - `Q03`
  - `Q04`
  - `Q09`
  - `Q10`
  - `Q14`

这说明主线优先级已经可以重新排：

- 第一优先级：稳定失败模块
- 第二优先级：不稳定模块
- 第三优先级：稳定通过模块只做抽样复核

另外，本轮新增了真正的 candidate vs baseline 对比工具：

- [real_compile_compare.py](/I:/PAL4/projects/pal4_script_parser/tools/real_compile_compare.py)
- 代表结果：
  - [structured_vs_live/summary.json](/I:/PAL4/projects/pal4_script_parser/.test_tmp/real_compile_compare/structured_vs_live/summary.json)

当前 repeated-sample 对比结论是：

- `script`: matched pass，但 baseline unstable
- `Music`: improvement
- `Q01`: matched pass

也就是说，当前最该继续扩大的不是 `Q01` 单点 bisect，而是 repeated-sample compare 的覆盖面。

本轮还把 `Q01` 再向函数级缩了一层，但这个结论现在必须降级为“待复核的旧线索”：

- staged diagnose 结果表明：
  - live `Q01` 在 `ResetAndCleanupAll -> BuildAndProcess -> FinalizePreprocessing -> ResetAndCleanup` 这条拆开的链上是通过的
  - structured `Q01` 在同一条 staged 链上失败点落在 `BuildAndProcess`
- 之后通过“保留部分真实函数体，其余替成 `return;` stub”的方式做二分，曾一度把 structured `Q01` 的失败范围缩到：
  - `func2005`
  - `func2006`
  - `func2007`
  - `func2008`

但后续对“字节完全相同”的 `Q01` 变体反复跑 real compile，已经观察到 pass/fail 翻转。
所以 `func2005..func2008` 目前不能再当作稳定根因，只能视为旧线索。

并且已经排除了几条常见假设：

- 不是 UTF-8 BOM
- 不是行尾注释本身
- `func2006` 里那条显眼的富文本 `giTalk(...)` 字符串，简化后仍然会失败

这轮又多钉死了一层：

- bridge 已在 `execute_module` SEH 时自动回退到：
  - `scriptGetOrCreateScriptData`
  - `CSB_ScriptData_CompileAndExecute`
- 但 `Q01` 在这条更底层路径上仍然是同样的 `0xC0000005`

所以当前最值得继续打的点已经改成：

- 先把 repeated-sample compare 扩到更多结构化样本
- 只有在某个模块能稳定复现 regression 时，再回到 source-shape 最小化

## 6. 当前推荐的下一步

后续最优先顺序：

1. 继续保留 `compile_cs_entry / compile_cs_module` 这两条 smoke 基线
2. 先优先处理当前“稳定失败”的结构化模块
3. 再处理 `compile_unstable` 的模块
4. 只对能稳定复现的 regression 再做 source-shape 最小化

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
