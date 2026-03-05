# PAL4 Script Research Toolkit

用于研究 PAL4 原始脚本格式，并生成可直接用于自研引擎 API 对接的报告。

## 目标

- 解析 `.csb` 和配套 `.info`。
- 输出静态 API 引用清单（字节码扫描）。
- 输出动态 API 调用轨迹（执行时记录）。
- 生成统一 JSON 报告（静态 + 动态）。
- 提供自动测试，保障回归。

## 单一入口

```bash
python -m pal4script --help
```

子命令：

- `inspect <csb_path>`
- `scan-api <csb_path>`
- `list-functions <csb_path>`
- `run-trace <csb_path> [--max-steps N]`
- `run-trace <csb_path> --function-name <name> [--max-steps N]`
- `run-trace <csb_path> --function-name <name> --human`
- `decompile <csb_path> [--function-name <name>] [--format text|json]`
- `decompile-cs <csb_path> [--function-name <name>] [--class-name Name] [--out script.cs]`
- `dump-api-map [--native-map path] [--gi-map path] [--out map.json]`
- `report <csb_path> [--max-steps N] [--out report.json]`
- `trace-replay <csb_path> [--function-name name|--entry-offset 0x..] [--max-steps N] [--stack-top N] [--out trace.json]`
- `trace-diff <left.json> <right.json> [--max-diffs N] [--fail-on-diff] [--out diff.json]`
- `gui`

## 示例

```bash
python -m pal4script inspect samples/worldMap.csb
python -m pal4script scan-api samples/Q01.csb
python -m pal4script list-functions samples/Q01.csb
python -m pal4script run-trace samples/worldMap.csb --max-steps 1000
python -m pal4script run-trace samples/Q01.csb --function-name Q01_N01_init --max-steps 20000
python -m pal4script run-trace samples/script.csb --function-name NewGame --human
python -m pal4script decompile samples/script.csb --function-name NewGame
python -m pal4script decompile-cs samples/script.csb --function-name NewGame --out script_NewGame.cs
python -m pal4script dump-api-map
python -m pal4script decompile samples/Q01.csb --format json --out q01_decompile.json
python -m pal4script report samples/worldMap.csb --out worldmap_report.json
python -m pal4script trace-replay samples/script.csb --function-name NewGame --max-steps 2000 --out replay_trace.json
python -m pal4script trace-diff ida_capture_trace.json replay_trace.json --fail-on-diff --out trace_diff.json
python -m pal4script gui
```

## JSON 报告结构

- `meta`: 文件信息、sha256、生成时间
- `parse`: 解析摘要
- `api_static`: 静态调用点与聚合统计
- `api_dynamic`: 动态事件与聚合统计
- `warnings`: 风险提示

## 自动测试

```bash
python run_tests.py
```

## C++ 运行时（首版可运行）

```bash
cmake -S runtime_cpp -B .test_tmp/cpp_build -DCMAKE_BUILD_TYPE=Release
cmake --build .test_tmp/cpp_build --config Release
.test_tmp/cpp_build/pal4_runtime.exe run samples/script/script.csb --function-name NewGame --trace .test_tmp/newgame_trace.json
.test_tmp/cpp_build/pal4_runtime.exe disasm samples/script/script.csb --function-name NewGame --out .test_tmp/newgame_disasm.txt
```

更多说明见：[runtime_cpp/README.md](/I:/PAL4/projects/pal4_script_parser/runtime_cpp/README.md)

引擎 API 查表说明见：[docs/engine_api_table.md](/I:/PAL4/projects/pal4_script_parser/docs/engine_api_table.md)
IDA 执行链关键函数整理见：[docs/ida_script_execution_chain.md](/I:/PAL4/projects/pal4_script_parser/docs/ida_script_execution_chain.md)
Opcode 全量核查结果见：[docs/opcode_validation.md](/I:/PAL4/projects/pal4_script_parser/docs/opcode_validation.md)
IDA 黑盒采集脚本说明见：[docs/ida_trace_capture.md](/I:/PAL4/projects/pal4_script_parser/docs/ida_trace_capture.md)

覆盖：

- 样本解析回归
- `.info` 绑定
- opcode 规范一致性
- `csb.cpp` switch(0x00..0x7A) 与 parser/vm 的 123 opcode 覆盖一致性
- 静态 API 扫描 schema
- 动态 API 轨迹 schema
- 合并报告 schema
- VM 执行回归
- CLI 命令回归
