# launch.exe 控制台补丁说明

本文记录当前已验证的 `launch.exe` 内部控制台补丁方案。

## 目标

当前 PAL4 `launch.exe` 内部存在 `palConsole` 调试控制台和一批开发命令，但在已分析的 build 中：

- `palConsole` 会被多处状态进入逻辑反复清零
- 暂未找到公开的命令行开关或稳定热键入口

本补丁的目标不是“恢复全部原始控制台交互逻辑”，而是先实现：

- 控制台默认 active
- 已知状态切换不再把它关掉

## 已验证前提

针对当前 IDA 打开的样本：

- 文件：`I:\Games\PAL4_game\launch.exe`
- image base：`0x400000`
- MD5：`19164b74d74c916bd3d9cd3eb71319bb`

脚本不会盲改任意版本，而是逐点校验原始字节；若目标文件和当前样本不一致，会在对应地址报错并停止。

## 补丁思路

分两类：

1. 在 `CreatePalConsoleInstance` 尾部跳到一段 `.text` code cave helper，显式写 `palConsole->active = 1`
2. 把已确认的“进入某些状态时清零 active”的 6 字节写入直接改成写 `1`
3. 把长度不足以直接改成立即数写入的 2 字节清零指令改成 `NOP`

对于 6 字节的 `mov dword ptr [eax], 0`，直接改成 `mov dword ptr [eax], 1`。

对于 2 字节的 `mov [eax], ebx/esi`，长度不够直接改成立即数写入，所以改为 `NOP NOP`，配合构造期默认置 1 保持 active。

## 当前补丁点

| VA | 原始字节 | 新字节 | 说明 |
| --- | --- | --- | --- |
| `0x418F5A` | `8B 4C 24 04 64 89 0D 00 00 00 00 83 C4 10 C3` | `E9 75 37 31 00 90 90 90 90 90 90 90 90 90 90` | 跳到 code cave helper |
| `0x72C6D4` | `00 CC CC ...` | `C7 00 01 00 00 00 8B 4C 24 04 64 89 0D 00 00 00 00 83 C4 10 C3 90 90 90` | helper：写 `active=1` 后执行原 epilogue |
| `0x58AC76` | `C7 00 00 00 00 00` | `C7 00 01 00 00 00` | `script_InitializeUIAndConsole` |
| `0x58ADDE` | `C7 00 00 00 00 00` | `C7 00 01 00 00 00` | `script_GameSceneManager` |
| `0x58AE2D` | `C7 00 00 00 00 00` | `C7 00 01 00 00 00` | `script_GameSceneManager` 第二处 |
| `0x58FD53` | `C7 00 00 00 00 00` | `C7 00 01 00 00 00` | `UI_ConfigAndEventProcessor` |
| `0x58FE70` | `C7 00 00 00 00 00` | `C7 00 01 00 00 00` | `UIFrame_InitializeFromConfig` |
| `0x58FF56` | `C7 00 00 00 00 00` | `C7 00 01 00 00 00` | `UI_SetupAndProcessEvents` |
| `0x5901AC` | `89 18` | `90 90` | `PALSmithEntry` 不再清零 |
| `0x59035E` | `89 30` | `90 90` | `PALSystemEntry` 不再清零 |
| `0x590583` | `C7 00 00 00 00 00` | `C7 00 01 00 00 00` | `PALTradeEntry` |
| `0x590625` | `89 18` | `90 90` | `UI_Console_Music_Initialization` 不再清零 |
| `0x5BCB3C` | `89 18` | `90 90` | `start_puzzle` 不再清零 |
| `0x5BCDA0` | `89 18` | `90 90` | `start_jigsaw` 不再清零 |

## 当前结论

这个补丁方案已经能静态保证：

- `palConsole` 默认 active
- 已知几条主状态 / UI / 小游戏切换路径不会再立即把它关掉

但它还没有证明一件事：

- 控制台输入是否已经完全恢复

当前运行时实验表明：

- 在正确工作目录下，手工把 `palConsole->active` 改成 `1` 后，游戏能稳定继续运行
- 对 patched copy 直接启动后，运行时实测 `palConsole->active` 已能稳定读到 `1`
- 但通过脚本注入的 `PostMessage` / `SendKeys` 尚未让输入缓冲发生变化

另外，曾尝试过把 `PalConsole_Constructor` 末尾的 `mov [esi], ebx` 直接改成 2 字节的“自增”写法来省补丁位宽，但运行时验证表明该字段在那一刻并不保证是零初始化的堆内存，因此这种做法会把垃圾值加一，不能稳定得到 `1`。当前工具已经改成跳板 + code cave helper 的稳定方案。

这更像是：

- “显示层 / 模式位”已经可控，而且 patched copy 启动时就会默认置 active
- “真正的键盘输入路径”可能仍走 DirectInput 或更深层逻辑，后续还要继续补

## 第二阶段：运行时输入 hook

在当前仓库里，已经额外做了一条运行时验证路线：

- 不再继续盲猜原版隐藏热键
- 直接通过现有 x86 注入桥，把 `GetRenderSystem()+48/+52/+56` 的键盘分发槽改到 DLL helper
- 在 `console active` 时：
  - key down / key up 被吞掉，不再继续走原始 game-state handler
  - `WM_CHAR` 会写入 `palConsole` 输入缓冲
  - 回车会按已注册命令表分发

新增产物：

- [verify_launch_console_input_hook.py](/I:/PAL4/projects/pal4_script_parser/tools/verify_launch_console_input_hook.py)
- [smoke_hook_console_input.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_hook_console_input.ps1)

桥接命令：

- `hook_console_input`

当前实测已验证：

- 控制台输入缓冲可从 `_` 变成 `foo_`
- 提交后缓冲会回到 `_`
- 未知命令会写出 `Unknown command: foo`

示例：

```powershell
python .\tools\verify_launch_console_input_hook.py --skip-build --game-exe I:\Games\PAL4_game\launch.exe --text foo
```

这条路线的定位是：

- 用于验证“console 本体和命令表都还活着”
- 用于给后续纯静态补丁提供行为参照
- 目前仍属于运行时 hook，不是最终的纯文件 patch

## 工具

新增工具：

- [patch_launch_console.py](/I:/PAL4/projects/pal4_script_parser/tools/patch_launch_console.py)

默认行为：

- 不改原始 `launch.exe`
- 复制一份到 `.test_tmp/launch_console_patch/launch.console_visible.exe`
- 再对副本打补丁

示例：

```powershell
python .\tools\patch_launch_console.py --game-exe I:\Games\PAL4_game\launch.exe
```

只校验状态：

```powershell
python .\tools\patch_launch_console.py --game-exe I:\Games\PAL4_game\launch.exe --check-only --expect original
```

## 后续建议

如果下轮继续深挖，优先级建议是：

1. 用真实输入链确认 patched build 是否已经能接收命令
2. 如果还不行，继续找 `palConsole` 的实际按键处理 / 文本提交函数
3. 再决定是否补第二阶段“输入恢复补丁”
