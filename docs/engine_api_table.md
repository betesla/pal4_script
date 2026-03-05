# PAL4 Script Engine API Table Notes

基于 `cs_csb.c` 与 IDA 结果，脚本调用原生 API 的关键点如下：

- `opcode 0x61` 进入 `Script_ExecuteFunction`。
- 当函数 ID 为负数时，索引计算为 `index = -1 - func_id`。
- `scriptData[69]`（偏移 `+276`）保存函数地址表：`addr = table_addr[index]`。
- `scriptData[66]`（偏移 `+264`）保存附加元数据表（参数/类型信息）。
- `opcode 0x62` 通过 `scriptData[82]`（偏移 `+328`）做另一套外部分发表。

在本项目中：

- `spec/native_api_map.json` 记录脚本负函数 ID 到可读 API 名称的映射。
- `spec/gi_functions.json` 记录 IDA 中导出的 `gi*` 引擎函数列表（候选 API 全集）。
- `python -m pal4script dump-api-map` 可输出两张表的统计与样例。
