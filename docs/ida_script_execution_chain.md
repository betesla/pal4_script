
# IDA 关键函数执行链（CSB 脚本）

更新时间：2026-03-04  
来源：IDA Pro（当前数据库：`launch.exe`）  
用途：给脚本解析/执行器提供“可直接对照”的原生执行链基线。

## 1. 执行主链（调用关系）

1. `Script_ExecuteController` (`0x7EE200`, size `0x10B`)
2. `CSB_VirtualMachine_Execute` (`0x7EE7B0`, size `0xF2B`)
3. `Script_ExecuteFunction` (`0x7F9910`, size `0x604`)  // opcode `0x61` 核心分发
4. `Script_LoadResourceByID` (`0x7F3DE0`, size `0x1C`)  // opcode `0x6D` 资源加载

辅助关键函数：

- `Script_PrepareExecution` (`0x7EE480`, size `0x92`)
- `CSB_PrepareStackFrame` (`0x7EE5E0`, size `0x1C8`)
- `Script_GetByteCode` (`0x7F3770`, size `0x15`)
- `scriptGetDataByEncodedId` (`0x7EAC90`, size `0x27`)
- `CSB_HandleRuntimeError` (`0x7EF8F0`, size `0x69`)

## 2. 关键函数摘要（可直接引用）

## `Script_ExecuteController` (`0x7EE200`)

- 管理完整执行/步进执行。
- 先校验脚本状态，再设置执行状态，循环调用 `CSB_VirtualMachine_Execute`。
- 执行后统一处理异常标志与返回码映射。

## `CSB_VirtualMachine_Execute` (`0x7EE7B0`)

- 字节码主解释器，`switch(opcode)` 执行 `0x00..0x7A`。
- 已确认在此处直接调用：
  - `Script_GetByteCode`
  - `Script_ExecuteFunction`（opcode `0x61`）
  - `scriptGetDataByEncodedId`（外部分发路径）
  - `Script_LoadResourceByID`（opcode `0x6D`）
  - `CSB_PrepareStackFrame`
  - `CSB_HandleRuntimeError`

## `Script_ExecuteFunction` (`0x7F9910`)

- 原生函数调用总入口（含对象有效性、参数打包、调用约定分支、返回值回写）。
- 被 `CSB_VirtualMachine_Execute` 调用（xrefs 已确认）。
- 与脚本层 `0x61` 的行为一致性，最终应以该函数语义为准。

## `Script_LoadResourceByID` (`0x7F3DE0`)

- 反编译核心逻辑：
  - 通过资源描述表取资源类型/分配信息；
  - 直接调用 `CSB_AllocateResource(...)` 返回资源指针。
- 对应 VM opcode `0x6D` 路径。

## `Script_PrepareExecution` (`0x7EE480`)

- 脚本执行前准备：更新执行上下文字段、必要时扩容/迁移栈缓冲。
- 与 `CSB_PrepareStackFrame` 配合完成栈帧和局部变量初始化。

## `CSB_PrepareStackFrame` (`0x7EE5E0`)

- 负责栈帧建立、栈空间检查、必要时扩容、局部变量清零。
- 若容量不足会进入 `CSB_HandleRuntimeError(..., "stack overflow")`。

## `Script_GetByteCode` (`0x7F3770`)

- 按索引从字节码表 `this[76]` 读取入口地址。

## `scriptGetDataByEncodedId` (`0x7EAC90`)

- 通过 `encoded_id` 的位域（`(id >> 16) & 0x3FF`）取脚本数据对象。
- 越界返回 `0`。

## `CSB_HandleRuntimeError` (`0x7EF8F0`)

- 记录错误消息、定位当前指令偏移、更新错误状态并触发异常处理。

## 3. 对实现最关键的 opcode 对照结论（来自 VM 反编译）

以下是“已确认和当前模拟器最容易偏差”的部分：

1. `0x61`：调用 `Script_ExecuteFunction`（不是简单外部 API 直调）。
2. `0x62`：通过 `scriptGetDataByEncodedId` + `Script_GetByteCode` + `CSB_PrepareStackFrame` 进入外部脚本字节码。
3. `0x6D`：`Script_LoadResourceByID`，并可触发回调 `Script_ExecuteFunction`。
4. `0x6E`：资源释放路径（非“系统调用”）。
5. `0x73`：空指针检查相关分支（非“事件监听”语义）。
6. `0x74/0x75`：字节/短整型解引用加载。
7. `0x76/0x77`：栈/基址相关读写操作，且属于 6-byte 指令族（按 VM 反编译路径）。
8. `0x7A`：不是“脚本退出”，是带参数的入栈型操作分支（继续执行）。

## 4. 对当前项目的落地建议（后续实现顺序）

1. 先按本文件修正 opcode 长度与语义（优先 `0x6E~0x77`, `0x7A`）。
2. 把 `0x61/0x62/0x6D` 的栈和返回值语义对齐到上述函数。
3. 每修一批 opcode，固定用 `samples/script.csb::NewGame` 与 `samples/script/Q14.csb` 做回归。
4. 若行为仍偏差，优先继续以 `CSB_VirtualMachine_Execute` 单函数为基准逐段对齐。

