# Tests

## CSB 结构批量验证

脚本：`tests/validate_all_csb.ps1`

用途：
- 遍历 `datas/*.csb`
- 调用 `probe` 做结构校验
- 为每个 `csb` 生成可查看报告（`json` + `md`）
- 生成总汇总报告（`SUMMARY.md`）

单文件 `md` 报告包含：
- 顶层校验结果
- 分块表（每块 `start/end/size/count`）
- 函数名列表（`method_names`）
- 字符串标识列表（`string_identifiers`，优先来自同名 `.info`）
- 原始 CSB 字符串查找列表（`string_identifiers_from_csb`）
- `.info` 字符串表明细（`info_string_table.entries`：`index/tag/value`）
- complex 记录明细（偏移、名称、字节码长度、pair/tail 计数）
- blob 长度列表

默认校验条件：
- `header_size_check == true`
- `layout_probe.ok == true`
- `layout_probe.parse_end_offset == file_size`
- `layout_probe.trailing_bytes == 0`
- `function_table_source == "complex_function_records"`
- `function_count == layout_probe.section_complex_func_count`
- 若 `function_count > 0`，则 `first_entry == layout_probe.complex_records[2].bytecode_compact_offset`
- 若 `function_count > 0`，则第 `i` 个 `complex_function_record` 必须满足 `field_38_value == i`
- `SUMMARY.md` / `summary.json` / `LATEST_RUN.txt` 必须成功落盘
- `LATEST_RUN.txt` 必须回指本次运行目录

## 用法

在仓库根目录执行：

```powershell
.\build_gcc.ps1
.\tests\validate_all_csb.ps1
```

如需先自动重编译（GCC）：

```powershell
.\tests\validate_all_csb.ps1 -Rebuild
```

可选参数：
- `-ExePath`：指定运行时可执行文件，默认 `.\pal4_runtime_gcc.exe`
- `-DataDir`：指定 csb 目录，默认 `.\datas`
- `-OutDir`：指定报告输出目录，默认 `.\tests\reports\csb_structure`

建议把这组命令作为结构解析重构后的最小回归门：
- `.\build_gcc.ps1`
- `.\tests\validate_all_csb.ps1`
- 或直接用 `.\tests\validate_all_csb.ps1 -Rebuild`

## VM Opcode 长度表验证

脚本：`tests/validate_vm_opcode_lengths.ps1`

用途：
- 调用 `pal4_runtime_gcc.exe vm-opcode-lengths`
- 对比仓库中从 IDA 导出的基准表 `spec/vm_opcode_lengths.ida.json`
- 锁定 `dword_86C350` 的完整 256 项长度表，不只校验 `0x00..0x7A`

用法：

```powershell
.\tests\validate_vm_opcode_lengths.ps1
```

如需先自动重编译（GCC）：

```powershell
.\tests\validate_vm_opcode_lengths.ps1 -Rebuild
```

## Runtime 字符串表验证

脚本：`tests/validate_runtime_string_table.ps1`

用途：
- 校验 `parse_csb_string_table()` 现在按结构读取 `blob_records`
- 防止 `M01.csb` 这类大脚本重新退化成只得到一个尾部字符串
- 锁定代表性索引，例如 `M01` 的 `48..53`

用法：

```powershell
.\tests\validate_runtime_string_table.ps1
```

如需先自动重编译（GCC）：

```powershell
.\tests\validate_runtime_string_table.ps1 -Rebuild
```

## Disasm 命名验证

脚本：`tests/validate_disasm_names.ps1`

用途：
- 对代表性样本执行 `disasm`
- 防止 `0x00..0x7A` 这段已整理 opcode 在反汇编输出中重新退化成 `OP_0xXX`

用法：

```powershell
.\tests\validate_disasm_names.ps1
```

如需先自动重编译（GCC）：

```powershell
.\tests\validate_disasm_names.ps1 -Rebuild
```

## Run 目标函数验证

脚本：`tests/validate_run_target_selection.ps1`

用途：
- 校验 `run --function-name ...` 会真正从目标函数入口启动
- 防止不同函数名仍然跑到同一个 boot entry

用法：

```powershell
.\tests\validate_run_target_selection.ps1
```

如需先自动重编译（GCC）：

```powershell
.\tests\validate_run_target_selection.ps1 -Rebuild
```

## 运行时执行冒烟验证

脚本：`tests/validate_runtime_execution_smoke.ps1`

用途：
- 对代表性函数做真实 `run`
- 确认脚本执行不再只停留在 boot entry，且复杂函数能在合理步数预算内跑到完成态

用法：

```powershell
.\tests\validate_runtime_execution_smoke.ps1
```

如需先自动重编译（GCC）：

```powershell
.\tests\validate_runtime_execution_smoke.ps1 -Rebuild
```

## 嵌套脚本调用推进验证

脚本：`tests/validate_nested_script_progress.ps1`

用途：
- 检查含 `CALL_SCRIPT` 的函数不再在前几步就因调用返回/状态切换问题直接异常
- 当前以 `M01_3_init` 和 `LL_001` 为代表样本

用法：

```powershell
.\tests\validate_nested_script_progress.ps1
```

如需先自动重编译（GCC）：

```powershell
.\tests\validate_nested_script_progress.ps1 -Rebuild
```

## 运行覆盖率画像

脚本：`tests/profile_runtime_coverage.ps1`

用途：
- 对某个 `.csb` 的全部函数执行 `run --function-name`
- 汇总哪些函数完成、暂停、异常或进程失败
- 帮助定位下一阶段该优先补的 host API / 上下文问题

用法：

```powershell
.\tests\profile_runtime_coverage.ps1 -CsbPath .\datas\M01.csb -MaxSteps 5000
```

如需先自动重编译（GCC）：

```powershell
.\tests\profile_runtime_coverage.ps1 -CsbPath .\datas\M01.csb -MaxSteps 5000 -Rebuild
```

## 近似源码反编译 Smoke

脚本：`tests/smoke_approx_decompile.ps1`

用途：
- 调用 `tools/decompile_csb.py`
- 生成可编译的近似 C# 源文件
- 用 `dotnet build` 做最小编译验证

用法：

```powershell
.\tests\smoke_approx_decompile.ps1
```

如需先自动重编译运行时：

```powershell
.\tests\smoke_approx_decompile.ps1 -Rebuild
```

## PAL4 Outline 反编译 Smoke

脚本：`tests/smoke_pal4_outline.ps1`

用途：
- 调用 `tools/decompile_csb.py --format pal4-outline`
- 生成保守的 PAL4 段落式反编译研究产物
- 校验 section、真实签名注记、源码级重建调用、字符串证据和 `stack_snapshot` 注记是否落盘

用法：

```powershell
.\tests\smoke_pal4_outline.ps1
```

如需先自动重编译运行时：

```powershell
.\tests\smoke_pal4_outline.ps1 -Rebuild
```

## PAL4 Near-Source 反编译 Smoke

脚本：`tests/smoke_pal4_near_source.ps1`

用途：
- 调用 `tools/decompile_csb.py --format pal4-near-source`
- 生成更接近真实 PAL4 脚本源码的近似输出
- 校验已恢复出的高层调用行和未解注释是否稳定落盘

用法：

```powershell
.\tests\smoke_pal4_near_source.ps1
```

如需先自动重编译运行时：

```powershell
.\tests\smoke_pal4_near_source.ps1 -Rebuild
```

## M01 Near-Source Smoke

脚本：`tests/smoke_m01_near_source.ps1`

用途：
- 对 `M01.csb / func2001` 生成 `pal4-near-source`
- 锁定镜头名、动作名、立绘名、对白文本和对白编号的恢复结果

用法：

```powershell
.\tests\smoke_m01_near_source.ps1
```

如需先自动重编译运行时：

```powershell
.\tests\smoke_m01_near_source.ps1 -Rebuild
```

## PAL4 CFG Smoke

脚本：`tests/smoke_pal4_cfg.ps1`

用途：
- 调用 `tools/decompile_csb.py --format pal4-cfg`
- 校验基本块划分和控制流候选识别
- 当前锁定 `M01_1_init` 的 diamond / if-else 模式和 `func2001` 的入口 if 模式

用法：

```powershell
.\tests\smoke_pal4_cfg.ps1
```

如需先自动重编译运行时：

```powershell
.\tests\smoke_pal4_cfg.ps1 -Rebuild
```

## PAL4 Structured Smoke

脚本：`tests/smoke_pal4_structured.ps1`

用途：
- 调用 `tools/decompile_csb.py --format pal4-structured`
- 校验简单 `if / if-else` 候选已真正折叠成结构化脚本块
- 当前锁定 `M01_1_init` 与 `func2001`

用法：

```powershell
.\tests\smoke_pal4_structured.ps1
```

如需先自动重编译运行时：

```powershell
.\tests\smoke_pal4_structured.ps1 -Rebuild
```

## PAL4 Stateflow Smoke

脚本：`tests/smoke_pal4_stateflow.ps1`

用途：
- 调用 `tools/decompile_csb.py --format pal4-stateflow`
- 汇总 `global_mvar` 的条件判断与赋值点
- 锁定 `script.csb` 与 `M01.csb` 上的一组关键状态值

用法：

```powershell
.\tests\smoke_pal4_stateflow.ps1
```

如需先自动重编译运行时：

```powershell
.\tests\smoke_pal4_stateflow.ps1 -Rebuild
```

## 批量反编译全部脚本

脚本：`tools/decompile_all_csb.py`

用途：
- 遍历 `datas/*.csb`
- 批量生成统一格式的反编译结果
- 默认输出当前最适合整体浏览的 `pal4-near-source`
- 同时生成 `SUMMARY.md` 和 `SUMMARY.json`

用法：

```powershell
python .\tools\decompile_all_csb.py
```

如需切换格式：

```powershell
python .\tools\decompile_all_csb.py --format pal4-structured
python .\tools\decompile_all_csb.py --format pal4-stateflow
```

## UI Smoke Test

脚本：`tests/smoke_csb_ui.ps1`

用途：
- 启动本地 `CSB` 结构查看器服务
- 校验 `/api/status`、`/api/files`、`/api/probe`、`/api/functions`、`/api/disasm`
- 作为 UI 变更后的最小后端冒烟验证

用法：

```powershell
.\tests\smoke_csb_ui.ps1
```

## 输出

- 最新运行目录指针：`tests/reports/csb_structure/LATEST_RUN.txt`
- 每次运行目录：`tests/reports/csb_structure/<yyyyMMdd_HHmmss>/`
- 汇总：`SUMMARY.md`、`summary.json`
- 单文件报告：`per_file/<name>.md`、`per_file/<name>.json`、`per_file/<name>.raw.txt`
- 脚本结束前会额外校验上述汇总产物和 `LATEST_RUN.txt` 指针是否一致
