# runtime_cpp

用于执行 PAL4 `.csb` 脚本并输出跟踪信息的最小化 C++ 运行时。

## 当前结构

- `src/include/pal4/csb_format.h`
  - 负责 `csb` 格式层的公共声明，供 CLI / 执行器复用。
- `src/src/csb_format.cpp`
  - 负责 `csb` 二进制读取、结构探测、`.info` 字符串表解析、函数记录提取。
  - 当前函数表提取严格按 `complex_function_records` 顺序和记录内真实字节码偏移构建，不再做入口扫描。
- `src/src/main.cpp`
  - 负责 CLI、反汇编、执行器逻辑，以及 `probe` 命令的 JSON 输出组装。

## 构建（GCC 直编）

当前脚本会显式编译：
- `src/src/main.cpp`
- `src/src/csb_format.cpp`

```powershell
.\build_gcc.ps1
```

产物：
- `.test_tmp\gcc_build\pal4_runtime.exe`
- 根目录快捷副本：`pal4_runtime_gcc.exe`

## 使用方法

```powershell
.\pal4_runtime_gcc.exe list-functions datas\script.csb
.\pal4_runtime_gcc.exe run datas\script.csb --function-name NewGame --max-steps 3000 --trace .test_tmp\newgame_trace.json
.\pal4_runtime_gcc.exe disasm datas\script.csb --function-name NewGame --max-instructions 300 --out .test_tmp\newgame_disasm.txt
.\pal4_runtime_gcc.exe probe datas\script.csb
```

## 回归验证

```powershell
.\build_gcc.ps1
.\tests\validate_all_csb.ps1
```

也可以直接把“重编译 + 全量结构校验”合成一次执行：

```powershell
.\tests\validate_all_csb.ps1 -Rebuild
```

当前验证脚本除了检查 `probe` 结果本身，还会确认 `SUMMARY.md`、`summary.json` 和 `LATEST_RUN.txt` 都成功落盘且指向本次运行目录。

如需单独核对运行时内置的 256 项 VM opcode 长度表是否仍与 IDA 导出一致，可执行：

```powershell
.\tests\validate_vm_opcode_lengths.ps1 -Rebuild
```

如需检查当前 `disasm` 是否已经补齐常见 opcode 名称，可执行：

```powershell
.\tests\validate_disasm_names.ps1 -Rebuild
```

如需确认 `run --function-name ...` 会真正切到目标函数，而不是始终跑 boot entry，可执行：

```powershell
.\tests\validate_run_target_selection.ps1 -Rebuild
```

如需验证当前运行时已经能跑通代表性长函数，可执行：

```powershell
.\tests\validate_runtime_execution_smoke.ps1 -Rebuild
```

如需确认嵌套脚本调用已经能继续向前推进，而不是在 `CALL_SCRIPT` 后立刻异常，可执行：

```powershell
.\tests\validate_nested_script_progress.ps1 -Rebuild
```

如需看某个 `.csb` 里哪些函数已经能完整跑通、哪些还会暂停或异常，可执行：

```powershell
.\tests\profile_runtime_coverage.ps1 -CsbPath .\datas\M01.csb -MaxSteps 5000
```

如需生成“结构正确、可再次编译的近似源码”雏形，可执行：

```powershell
python .\tools\decompile_csb.py .\datas\script.csb --function-name NewGame --trace-max-steps 500
```

默认输出到：

```text
.\.test_tmp\decompiled\<name>.approx.cs
```

## 本地 UI

仓库现在带了一个本地结构查看器，可以直接浏览 `datas/*.csb` 的 `probe` 结果、函数表和复杂记录。

启动方式：

```powershell
.\run_csb_ui.ps1 -Rebuild -OpenBrowser
```

默认地址：

```text
http://127.0.0.1:8765
```

查看器后端会调用现有运行时命令：
- `probe`
- `list-functions`
- `disasm`
