# IDA 黑盒对拍采集说明

此文档对应脚本：
- [ida_trace_capture.py](/I:/PAL4/projects/pal4_script_parser/tools/ida_trace_capture.py)

目标：在 IDA 调试中导出与 `pal4script trace-replay` 对齐的执行快照 JSON，用于 `trace-diff`。

## 1. 配置

在脚本顶部 `CONFIG` 修改：
- `mode`: `single` 或 `pair`（推荐 `single`）
- `bp_step`: `single` 模式使用的断点地址
- `bp_before`: 单条 opcode 执行前断点地址
- `bp_after`: 单条 opcode 执行后断点地址
- `ctx_expr`: VM 上下文指针表达式（可空）
- `ctx_off_pc/sp/bp`: VM 上下文字段偏移（可空，空时回退 CPU 寄存器）
- `stack_top_count`: 栈顶采样项数
- `auto_continue`: 是否命中断点后自动继续（建议 `True`）
- `out_json`: 输出路径

## 2. 在 IDA 运行

1. 附加/启动游戏进程并停在目标模块。  
2. `File -> Script file...` 运行 `tools/ida_trace_capture.py`。  
3. 推荐先用 `mode=single`，只需要一个断点就可采集。  
4. 继续运行程序，脚本会自动记录每步。  
   默认会自动继续，不需要每个 opcode 手动点 Continue。  
5. 到达你要的片段后，在 IDA Python 控制台执行：
   - `export_trace()`  
   - 或 `export_trace(r"I:\PAL4\projects\pal4_script_parser\.test_tmp\ida_capture_trace.json")`

可选控制：
- `reset_trace_capture()`
- `unhook_trace_capture()`
- `start_trace_capture()`

## 3. 对拍命令

先生成本地 replay：

```bash
python -m pal4script trace-replay samples/script.csb --function-name NewGame --max-steps 2000 --out .test_tmp/replay_trace.json
```

再与 IDA 采集对比：

```bash
python -m pal4script trace-diff .test_tmp/ida_capture_trace.json .test_tmp/replay_trace.json --fail-on-diff --out .test_tmp/trace_diff.json
```

## 4. 当前注意事项

- `single` 模式更稳：先确保 `bp_step` 确实在 VM 每步都会命中。  
- 若导出文件为空，先看导出 JSON 的 `meta.hit_step/hit_before/hit_after`：  
  - 全是 0：断点地址不对或没执行到脚本 VM。  
  - `hit_before>0` 且 `hit_after=0`：`pair` 的 `bp_after` 不在每步路径。  
- 采集质量检查：`meta.opcode_mismatch`  
  - 0：`[ctx_pc]` 与 `[EBX]` 读到的 opcode 一致。  
  - 非 0：上下文寄存器/断点点位可能不稳定，需要先修正采集点。  
- 如果你已确认 `ScriptContext` 指针表达式与字段偏移，优先使用 `ctx_expr + ctx_off_*`，比 CPU 寄存器更准确。  
- 如遇线程切换影响，可在脚本里按 `tid` 过滤（当前模板未启用过滤）。  
