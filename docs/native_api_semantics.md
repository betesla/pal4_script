# GI 语义注释

## 目的

为 `pal4-near-source` 与 `pal4-structured` 输出里的 `gi*` 调用追加中文语义注释，降低阅读门槛。

示例：

```cs
giArenaLoad("Q01", "N01", "", true); // 加载或切换到指定场景与区域
if (!(giIsNightTime())) // 判断当前是否为夜晚
{
    giBGMConfigSetMusic("P02.mp3"); // 设置当前区域的背景音乐
}
```

## 数据来源

语义数据文件：

- [native_api_semantics.json](/I:/PAL4/projects/pal4_script_parser/spec/native_api_semantics.json)

每条记录包含：

- `api_name`
- `summary`
- `param_notes`
- `source`
- `confidence`

其中 `source` 主要分三类：

- `signature+name`
  适合函数名与签名已经足够清楚的 API
- `signature+script-usage`
  适合结合真实脚本调用上下文后才能稳定落中文语义的 API
- `ida-callback:*`
  适合通过 IDA 里 GI 注册 wrapper 绑定的真实回调名来补证据的 API

实际记录里也会出现组合来源，例如：

- `name+signature+ida-callback:*`
- `ida-callback:*+script-usage`

这表示我们不是只靠某一条线索，而是把函数名、签名、真实 wrapper 回调和脚本实参一起交叉核实后，才落最终中文说明。

## 当前流程

1. 从 [native_api_signatures.json](/I:/PAL4/projects/pal4_script_parser/spec/native_api_signatures.json) 读取真实 GI 签名。
2. 从 [native_api_semantics.json](/I:/PAL4/projects/pal4_script_parser/spec/native_api_semantics.json) 读取中文语义摘要。
3. 对原始 `param_notes` 仍未写满的 API，按签名与 API 命名模式做一层保守的自动补全。
4. 在反编译输出阶段：
   - 普通调用行会追加行尾注释
   - 条件表达式中的 `gi*` 调用也会追加行尾注释
   - 如果该 API 已补 `param_notes`，注释中会继续追加“参数：第N参=...”说明

示例：

```cs
giSetObjectVisible("calCtrl", true); // 设置场景对象是否可见；参数：第1参=场景对象名，第2参=是否可见
giTalk("云天河：要打架？", "42538"); // 显示对白；参数：第1参=对白文本，第2参=语音或文本编号
```

## 覆盖率检查

使用：

```powershell
python .\tools\report_native_api_semantics_coverage.py
```

它会输出：

- 有签名的 `gi*` 总数
- 已补语义的数量
- 原始 JSON 中已经写满参数说明的数量
- 经过加载期自动补全后，参数说明已完整覆盖的数量
- 当前结构化输出里仍缺语义注释的高频 `gi*`

## 补全原则

- 名字和签名已经足够清楚时，可以直接补 `summary`
- 名字不够清楚时，优先去 IDA 看 `gi*` wrapper 最终注册给 `palRegisterScriptFunction` 的真实回调
- 若仍无法精确定义，先写“足够安全的外层语义”，并把 `confidence` 降为 `medium`
- 原始 `param_notes` 仍坚持“只写已核实参数”的原则；未核实的尾参不会在 JSON 里硬写死
- 运行期的自动补全层只负责把剩余尾参补成保守的泛化说明，例如“附加布尔控制标志”“附加整型参数”，避免输出里出现半截参数注释
- 不要把猜测性的中文语义标成高置信度
