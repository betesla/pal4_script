# 反编译研究笔记

## 整数表达式还原：交酒与循环回写

语句、条件与局部别名三条恢复路径都使用同一组整数运算映射；语句重建保留整数类型及操作数顺序。间接写入 `0x05` 和 `0x06` 分别只弹地址、弹地址和值（原版 VM `0x7EE7B0`）。回写循环变量时用当前值，不能把进入循环前的初值代入。

- `M10::func7002`：`0xE415..0xE41E` 对 `maze_var2` 加上实际扣除的酒量；`0xE5E7..0xE5F2` 恢复 `99 - maze_var2`，传给提示数字的转换函数。
- `M17::func7003`：`0xD975..0xD981` 通过局部变量地址将循环计数加 `10`。不应把它省略或重建成每轮都赋值为 `10`。
- 这不是对整段游戏脚本的等价保证：`M10::func7006` 的两张中文数字索引跳表，以及 `M17::func7003` 的浮点轨迹还原，是独立问题。CS MOD 1.3.1 使用的 [`pal4_descripts` 固定版本](https://github.com/betesla/pal4_descripts/commit/bf926a84d64efc3f24298687d0d27b90b0bc62cc)另按原版字节码修正了酒关提示和跳表，本反编译器尚不会自动还原跳表。`Q06::func7004` 旧扫描中的部分 `INT_ADD` 实为 `0x69` 单精度立即数的字节；原版 VM 取用该四字节操作数，不应将它们统计为真实整数加法。

回归：`tests/smoke_integer_value_flow.ps1`。

## 1. 当前目标边界

- 最终目标仍然是把 `.csb` 还原为 **PAL4 原生脚本格式**
- 现阶段仓库里有两类反编译产物：
  - `csharp-ir`：可编译的 C# DSL 中间表示
  - `pal4-outline`：更贴近 PAL4 段落组织的保守研究稿

其中：

- `csharp-ir` 适合做结构化 IR 和回归测试
- `pal4-outline` 适合做“源码层阅读”和下一步 lowering 研究

## 2. 已核对的语法证据

本轮直接核对了外部真实研究样本：

- `I:\Games\PAL4_game\gamedata\editData\script\script.cs`
- `I:\Games\PAL4_game\gamedata\editData\script\worldMap.cs`
- `I:\Games\PAL4_game\gamedata\editData\script\music.cs`
- `I:\Games\PAL4_game\pal4_geminicli\syntax_results\case_01_minimal.script.cs`
- `I:\Games\PAL4_game\pal4_geminicli\syntax_results\case_02_types.script.cs`
- `I:\Games\PAL4_game\pal4_geminicli\syntax_results\case_03_if_else.script.cs`
- `I:\Games\PAL4_game\pal4_geminicli\syntax_results\case_04_while.script.cs`
- `I:\Games\PAL4_game\pal4_geminicli\syntax_results\case_05_for.script.cs`
- `I:\Games\PAL4_game\pal4_geminicli\syntax_results\case_06_switch.script.cs`
- `I:\Games\PAL4_game\pal4_geminicli\syntax_results\case_07_return.script.cs`

这些样本支持当前高置信结论：

- 顶层入口可以组织为函数体形式；当前按用户最新实测，近源码输出优先写成 `void FunctionName() { ... }`
- 已见到的语法元素包括：
  - `bool / int / float / string`
  - `if / else`
  - `while`
  - `for`
  - `switch / case / break`
  - `return`

## 3. 关于 runtime trace 的一个关键纠偏

`pal4_runtime_gcc.exe run ...` 返回的事件里，原来的 `args` 字段不能理解为“源码实参”。

更准确的解释是：

- 它是 **调用点附近的运行时栈快照**
- 其中可能混入前一个调用残留的字符串或数值
- 因此不能直接把它拼回源码函数参数

仓库当前已把这个语义显式暴露为：

- `events[].stack_snapshot`

并继续保留：

- `events[].args`

这样旧工具不破坏，新工具也可以明确使用更准确的字段名。

## 4. `pal4-outline` 的定位

命令：

```powershell
python .\tools\decompile_csb.py .\datas\script.csb --function-name NewGame --format pal4-outline --trace-max-steps 500
```

输出特点：

- 用 PAL4 函数体形态组织函数
- 标出 native call / script call / branch / `INIT_SCRIPT`
- 对安全可见的字符串只输出 **string evidence**
- 同时保留 `stack_snapshot`

注意：

- `string_evidence` 只是“这次调用附近可靠看到的字符串字面量线索”
- 它仍然不是最终源码级参数恢复
- 特别是非 `StringBuffer_CreateWithCString` 的调用，不能把 `str_idx:*` 直接当成当前调用参数

## 5. 新增证据：`launch.exe` 内嵌了大量 GI 函数签名字符串

本轮新增了一个更强的证据源：

- `launch.exe` 二进制字符串里可直接抽到大量脚本 API 原型

例如已验证可抽出：

- `void giPlayMovie( string &in )`
- `void giArenaLoad( string &in, string &in, string &in, bool )`
- `void giOpenMovieFlag( int )`
- `void giFlashOutBlack( float, bool, bool )`

仓库里已新增：

- `tools/extract_native_signatures.py`
- `spec/native_api_signatures.json`

这使得反编译器不再只能依赖“调用前栈快照”，而可以结合真实签名恢复：

- 参数个数
- 参数类型
- 一部分源码级调用行

## 6. 新增事实：很多 `.csb` 的运行时字符串池来自 `blob_records`

本轮又确认了一条对大脚本非常关键的事实：

- `script.csb` 这类小样本把字符串放在尾部 blob 里时，旧的尾扫方式还能误打误撞取到
- 但像 `M01.csb` 这样的正式剧情脚本，`PUSH_STR_IDX16` 访问的是 **`blob_records` 区里的字符串池**
- 如果只做“扫文件尾部找可打印 token”，就会把 `M01` 错判成只有一个字符串 `"item"`

修复后：

- `M01.csb` 的运行时字符串表恢复到 `814` 项
- 代表性索引：
  - `48 -> "MC001"`
  - `49 -> "003"`
  - `50 -> "J13"`
  - `51 -> "101C"`
  - `52 -> "40029"`
  - `53 -> "云天河：（这地方好暗，以前都没进来过——）"`

这条能力已用 [validate_runtime_string_table.ps1](/I:/PAL4/projects/pal4_script_parser/tests/validate_runtime_string_table.ps1) 锁定。

## 7. 新增 `pal4-near-source`

命令：

```powershell
python .\tools\decompile_csb.py .\datas\script.csb --function-name NewGame --format pal4-near-source --trace-max-steps 500
```

这个格式会比 `pal4-outline` 更进一步：

- 折叠 `StringBuffer_CreateWithCString`、`RESTORE_LOCAL`、`FREE_RESOURCE` 等 lowering 辅助步骤
- 直接输出已经恢复出的高层源码行
- 对暂时还原不了名字的动作，保留少量 `// unresolved: ...` 注释

## 8. 当前 `pal4-outline` / `pal4-near-source` 已能恢复出的内容

以 `datas/script.csb / NewGame` 为例，当前已能产出这类源码级调用：

```cs
giFlashOutBlack(0.1, true, true);
giPlayMovie("1A.bik");
giPlayMovie("Pal4A.bik");
giOpenMovieFlag(0);
giNewGame();
giScriptMusicResume();
giArenaLoad("", "Q01", "N01", true);
```

这些行的来源是：

- VM 指令序列
- `StringBuffer_CreateWithCString -> RESTORE_LOCAL -> LOAD_LOCAL_BY_INDEX` 的 lowering 链
- `launch.exe` 抽出的 GI 签名

其中 `giArenaLoad("", "Q01", "N01", true)` 是按当前 VM 栈顺序恢复出来的结果；
它比旧的 trace-only 注释更接近源码，但仍建议继续和编译链 / 更多样本做交叉验证。

当前 `pal4-near-source` 里，这段函数已经可以缩成：

```cs
void NewGame()
{
    giFlashOutBlack(0.1, true, true);
    giScriptMusicPause();
    giPlayMovie("1A.bik");
    giPlayMovie("Pal4A.bik");
    giOpenMovieFlag(0);
    global_mvar = 0x00002774;
    giNewGame();
    giScriptMusicResume();
    giArenaLoad("", "Q01", "N01", true);
}
```

补充一条当前输出约束：

- `giTalk` 现阶段按 **原始字符串构造顺序** 输出
- 用户要求“数字文本放后面，按照原始字符串顺序来”
- 因此当前近似源码保持 `giTalk("云天河：……", "40029")` 这种顺序，不额外做交换

另一个当前已命名的全局变量是：

- `global[-1]` -> `global_mvar`

其依据是：

- `scriptInitializeGlobalVariables` 注册了脚本声明 `int global_mvar`
- 该声明绑定到 `dword_90DEC0`
- `setGlobalVar` 控制台命令也直接写 `dword_90DEC0`
- `GameSystem_InitializeCoreSystems` 把 `&dword_90DEC0` 作为外部变量集合的第一项插入

## 9. 新增 `pal4-stateflow`

命令：

```powershell
python .\tools\decompile_csb.py .\datas\M01.csb --format pal4-stateflow
```

当前它会汇总：

- `global_mvar` 被哪些函数比较
- 比较时出现了哪些常量
- `global_mvar` 被哪些函数赋成了哪些值

如果仓库里存在 [Pal4db.json](/I:/PAL4/projects/pal4_script_parser/db/Pal4db.json)，当前还会自动把剧情码标签接进来：

- `10300 -> 序章 / 1-2-1.沉溪猎猪 / 进洞抓山猪 / 晚起祭父`
- `11100 -> 序章 / 1-3-1.红衣少女 / 进密室查看`
- 其余能在 `Mission / Story / StoryDesc` 三张表里对上的值，也会自动出现在控制流和状态流输出里

例如 `M01.csb` 里当前已见：

- 条件值：`10300 / 10602 / 11100 / 90100 / 20000 / 10601 / 160700 / 10400 / 10600`
- 赋值点：
  - `func2001 -> 0x28A0`
  - `func2002 -> 0x2968`
  - `func2003 -> 0x2969`
  - `func2004 -> 0x2B5C`
  - `func2005 -> 0x2C88`

## 10. 下一步建议

- 继续从 `StringBuffer_CreateWithCString -> local slot -> native call` 这条链恢复真正的字符串参数 lowering
- 继续把 `launch.exe` 中的签名字符串、真实 `.cs` 样本和 VM lowering 三者对齐
- 控制流恢复先走 CFG / postdominator / natural loop，细节见 [control_flow_recovery.md](/I:/PAL4/projects/pal4_script_parser/docs/control_flow_recovery.md)
- 利用 `pal4-stateflow` 把 `global_mvar` 的常量进一步整理成剧情阶段/状态标签
- 再往后才是把 `pal4-outline` 提升成“结构正确、可再次编译”的近似源码输出

## 11. Non-Void Typed 现状

`typeinfo_count > 0` 的 non-void 脚本函数，目前仍是反编译主线里最值得继续攻的一块。

当前最典型样本是：

- `M10 / func7006`
  - `primary=array<string>`
  - `extras=[int]`

本轮新增的恢复点：

- `func7006` 现在已经能显示为 `void func7006(int arg0)` 加 `prototype_hint: array<string> func7006(int)`
- 结构化输出新增了一层“稳定局部别名”替换，只对 typed 函数启用
- 因此一批原本只能看到 `local_1 / local_2` 的条件，已经能压回参数派生表达式：
  - `local_1 -> (arg0 / 10)`
  - `local_2 -> (arg0 % 10)`

当前已恢复出的条件样式：

```c
if ((arg0 / 10) > 9)
if ((arg0 % 10) > 9)
if ((arg0 / 10) != 0)
if ((arg0 / 10) != 1)
```

## 12. 条件 Feeder 合流恢复

本轮又确认了一类此前会落成 `if (/* cond */)` 的结构模式：

- 一个前置 `if/else` 不直接执行业务语句
- 它的两个分支块只负责把 `0 / 1 / 比较结果` 压到同一个 join block
- 真正的 `JUMP_IF_FALSE / JUMP_IF_TRUE` 出现在 join block

这会让旧版结构化输出出现两类噪音：

- 空壳 `if/else`
- join block 上的 `if (/* cond */)`

当前 `decompile_csb.py` 已新增两步处理：

1. 对 join block 做“前驱路径条件 + 传入布尔值”的合流恢复
2. 对只承担布尔 feeder 角色、且本身无语句的前置 `if/else` 自动跳过

代表样本是 `Q02 / func1017`，当前已可恢复为：

```c
if ((var_shop032 != 0) || ((var_shop032 == 0) && (!(global_mvar < 90100))))
{
    giArenaLoad("Q02", "N10", "N10b", true);
    ...
}
else
{
    func4100();
}
```

虽然这个条件还没有继续化简成更漂亮的 `|| / >=` 组合，但它已经不再是占位分支；也就是说，这类问题的主矛盾已经从“条件完全丢失”变成“布尔表达式还可继续压缩”。

截至当前全量 `pal4-structured` 批处理：

- 字面 `unresolved` 已降到 `0`
- 剩余主要结构债务是 `/* cond */` 占位，共 `10` 处
- 集中在：
  - `Q03`
  - `Q04`
  - `M08`
  - `M13`

这说明：

- 我们已经确认 `func7006` 的部分控制流是在消费参数 `arg0` 的十位和个位
- 调用者侧的字符串拼接已经能继续传播到 `giTalk(...)` 这类对白调用点；例如 `func7002` 现已能恢复：
  - `giTalk("酒仙翁：还少" + func7006(local_6) + "坛酒。", "");`
- 目前又补出了一条更硬的返回值证据：
  - `0x6F` 会把局部值保存回寄存器/返回通路，再清零局部
  - 因此 `func7006` 这类 non-void typed 函数已经开始能吐出显式 `return ...;`
- 同时，`StringBuffer_CreateConcat`（IDA 中已从旧误名 `StringBuffer_CreateFromRange` 改正）已根据注册签名和实现纠偏为“二元字符串创建/拼接”，不再按 range/substr 理解
- 基于当前唯一样本 `func7006(primary=array<string>)` 的真实使用方式，源码输出层现在会把它规范化显示为 `string func7006(int arg0)`
- 结构化输出层已进一步切换成对 non-void typed 函数做“按 block 局部符号态”重建，因此 `func7006` 的三条主返回路径现在已经能恢复成：
  - `return local_4;`
  - `return "十" + local_4;`
  - `return local_3 + "十" + local_4;`
- 这些返回块里原先残留的 `local_7 = ...;` lowering 临时赋值，也已经在 `return` 前被清理掉

所以它当前已经进入“return 通路开始出现，但 callee 侧控制流和字符串拼接细节仍未完全结构化”的阶段。

## 13. 条件表达式的“区间分段”压缩

`Q03 / func1007` 和 `func3001` 继续暴露了另一类问题：

- CFG / feeder 合流已经把条件“算对了”
- 但直接把整条入口路径条件回灌进源码，会得到很长的布尔式

这一轮新增的处理原则是：

- 只在条件由“单个数值变量比较 + 少量布尔原子”组成时触发
- 不做启发式猜测
- 直接按所有比较常量把整数域切分成有限分段，再逐段精确求值

也就是说，它不是靠手工硬写代数恒等式，而是：

1. 收集诸如 `global_mvar < 90100`、`global_mvar >= 100200` 这样的阈值
2. 用这些阈值把整数轴切成：
   - 常量点
   - 常量之间的开区间
   - 两端的无穷区间
3. 在每个分段上对表达式做精确求值
4. 再把值恒定为 `true` 的分段重新拼回更短的源码条件

在“局部条件渲染”时，还会额外利用当前外层路径条件：

- 路径上已经不可能出现的点，不再阻止区间合并
- 因此像 `global_mvar != 21800` 这类外层约束，不会再把内层条件拆成：
  - `< 21800`
  - `>= 21801`

最后又补了一条稳定布尔吸收：

- `A || (!A && B) -> A || B`
- `A && (!A || B) -> A && B`

所以 `Q03` 的两个代表性恢复，现在已经能稳定落成：

```c
if (global_mvar < 100200 && global_mvar >= 100100 || global_mvar < 90100 || global_mvar >= 101501 || ucmp(var_zhu, 0))
```

以及：

```c
if (!(ucmp(var_zhu, 0)) && (global_mvar < 100100 && global_mvar >= 90100 || global_mvar <= 101500 && global_mvar >= 100200))
```

这条能力已经由 [smoke_q03_structured.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_q03_structured.ps1) 锁定。

## 14. `Q04` 的条件爆炸、缓存与保守回退

`Q04_Q04C_init` 暴露的是另一类问题：

- `Q03` 所需的“路径局部化 + feeder 合流”本身是对的
- 但一旦某些 join 候选条件里混入 `unknown`
- 再继续沿着前驱路径做条件合成，就会得到指数级膨胀的 `if (...)`

也就是说，问题已经不再是“CFG 不对”，而是：

- 某些 block 的条件信息质量不足
- 这时继续把它们当成精确布尔条件去推导，会把输出变得比占位条件还差

这一轮的处理原则改成：

1. 对整条条件恢复链加缓存
2. 只对“可控”的条件继续做 feeder/path-local 推导
3. 对不可靠条件，宁可保守回退成 `/* cond */`，也不输出病态长公式

具体做法有两层：

- 给这些纯函数加上 `lru_cache`
  - `parse_bool_expr`
  - `simplify_bool_expr`
  - `render_bool_expr`
  - `simplify_condition_text_basic`
  - `simplify_condition_text`
  - `simplify_condition_under_path`
  - `synthesize_numeric_partition_condition`
- 新增 tractability gate
  - 含 `unknown`
  - 文本过长
  - `&& / ||` 数量过多
  - 这几类条件不再继续参加 join 条件派生

这样做之后：

- `Q04_Q04C_init` 的单函数结构化耗时已经回落到亚秒级
- `Q04` 整文件也回到了稳定可运行状态
- 旧的“超长 if header”不再出现

当前 `Q04` 的状态更接近我们真正想要的保守输出：

```c
if (global_mvar < 50300 || global_mvar > 51200 || npc_a != 0)
{
    if (/* cond */)
    {
    }
    else
    {
        ...
    }
}
```

它还没有彻底恢复出所有细分条件，但已经满足两个重要目标：

- 可读
- 不再因为局部未知条件把整函数拖进超时或病态展开

这条边界已经由 [smoke_q04_structured.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_q04_structured.ps1) 锁定。测试会检查：

- `Q04_Q04C_init` 入口仍存在
- 外层剧情门槛条件仍被保留
- 不出现 `if (unknown...)`
- 不出现异常超长行
- 不出现 `unresolved`

随后又补上了一条更保守、也更工程化的恢复策略，专门针对 `Q04` 这种“中间大 join 文本太复杂，但下游小 join 仍然可恢复”的情况：

- 位置在 `condition_or_known(...)`
- 仅当 `3` 个及以上前驱项的 OR 条件都已知，但合并后的文本超过 tractability 门槛时
- 不再直接返回 `False`
- 而是返回 `known=True, text=None`

这样做的意图不是把“大 OR”强行渲染出来，而是保留“这条路径确实可达”这个事实，让后面的局部 join 继续恢复更小、更可读的条件。

这条规则被收敛在：

```py
DERIVED_CONDITION_COMPLEX_OR_FALLBACK_MIN_TERMS = 3
```

也就是说：

- 只放宽真正的“大汇合点”
- 不放宽普通 2 路小 join
- 避免把整段控制流都推成过度结构化

应用之后，`Q04_Q04C_init` 最后 2 处 `/* cond */` 已经清零，当前代表性输出变成了：

```c
if (global_mvar < 50300 || global_mvar > 51200 || npc_g != 0)
{
    if (!(global_imm_2) && (global_mvar < 50300 || global_mvar > 51200 || npc_g != 0) && npc_g == 5 || (global_mvar < 50300 || global_mvar > 51200 || npc_g != 0) && npc_g != 5)
    {
    }
    else
    {
        giSetNpcVisible("SN008", true);
    }
}
```

以及后续事件体/对象显隐分支也不再残留 `/* cond */`。

## 15. `giWait(double)` 与 `PUSH_U32_PAIR`

`Q06 / Q09` 后续又暴露了一条类型恢复缺口：

- 结构本身已经没有问题
- 但个别 `giWait(...)` 还会掉成 `/* unknown */`
- 更糟时，参数甚至会错误继承上一条栈值

这次核到原始 IR 后，结论非常直接：

- `giWait` 的签名本来就是 `void giWait( double )`
- PAL4 VM 在大量脚本里会用：
  - `PUSH_U32_PAIR`
  - `PUSH_DOUBLE_CONST`
- 来压入 `double` 常量

代表样本是 `Q09 / func5003`：

```text
vm.Emit("PUSH_U32_PAIR", 0x00000000u, 0x40000000u);
vm.CallNative(-239, "giWait", ...);
```

这对应该是：

```c
giWait(2.0);
```

之前的问题不是脚本本身有歧义，而是源码恢复链没有把 `0x42` 当成真正的 `double` 字面量处理。这里此前一度把 `0x54` 也误算进来，但后续已由 IDA 复核：`0x54` 的 VM 长度是 `4`，compact 长度应为 `1`，并不是 8 字节立即数。因此当时会出现：

- `giWait(/* unknown */)`
- `giWait(maze_var2)`
- 这类明显不合理的结果就出现了

这一轮已补齐：

- `format_double_literal(low, high)`
- `reconstruct_symbolic_state(...)`
- `infer_stable_local_aliases(...)`
- `reconstruct_branch_condition_for_block(...)`
- `format_symbolic_value(..., "double")`

修完后：

- `Q06` 已没有 `unknown`
- `Q09` 已没有 `unknown`
- `Q09 / func5003` 中连续三条等待都已恢复成 `giWait(2.0);`

## 16. `FCMP_IMM (0x67)` 的 compact 长度漏项

`M08` 里剩下的 3 处 `/* cond */` 看起来像控制流问题：

```c
giPlayerCurrentGetPosY();
if (/* cond */)
{
    func7500();
}
else
{
    func7501();
}
```

但把 `M08_2_init / M08_3_init / M08_4_init` 的原始字节流直接抠出来后，问题其实更底层：

- 三处都是同一串模式
  - `LOAD_LOCAL`
  - `FCMP_IMM`
  - `STACK_POPN 0x0200`
  - `STORE_PAIR`
  - `JMP_IF_NEG_SKIP`
- 对应原始 compact 字节都是：

```text
67 00 00 02 43
```

这说明：

- `0x67 / FCMP_IMM` 在 compact 流里本来就是带 4-byte 立即数的
- 这 4 字节是 `0x43020000`
- 解释成 `float` 后正好是 `130.0`

而我们之前的 `compact_opcode_len(...)` 漏掉了 `0x67`，把它错当成 1-byte opcode：

- 直接后果是 `imm_u32` 读不到
- 后面的 `STACK_POPN / STORE_PAIR / JMP_IF_NEG_SKIP` 全部错位
- 于是结构化层只能看到一个“比较模板”，却拿不到真正阈值

补上 `0x67 -> 5-byte` 之后，这 3 处条件一起恢复成了真实源码形态：

```c
if (giPlayerCurrentGetPosY() < 130.0)
{
    func7500();
}
else
{
    func7501();
}
```

这说明 `M08` 这里的问题不是 CFG 不够强，而是 compact 解码少了一个 opcode 长度定义。修复后：

- `M08` 整文件已达到 `unresolved=0 / /* cond */=0 / unknown=0`
- `M08_2_init / M08_3_init / M08_4_init` 三处共享模板全部一起恢复

对应回归已由 [smoke_m08_structured.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_m08_structured.ps1) 锁定。

这条能力现在由 [smoke_q09_structured.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_q09_structured.ps1) 锁定。

## 18. 最后 3 处 `/* cond */` 的闭环与一个性能坑

在 `Q04` 清零之后，剩下的结构化占位只剩 3 处：

- `M09 / func1001`
- `M10 / func7005`
- `M17 / func7001`

它们的共同点不是“条件完全不可恢复”，而是：

- 真实布尔值是在若干前驱 block 中逐步喂出来的
- 真正的 `JUMP_IF_FALSE / JUMP_IF_TRUE` 发生在 join block
- 一旦递归 `derive_block_entry_condition(...)` 在 loop 或 tractability 边界上断掉，join block 就会只剩 `None`

这轮补的不是脚本级 hardcode，而是两条更通用的恢复规则：

1. 新增 `derive_immediate_block_entry_condition(...)`
   - 当完整递归路径拿不到时，回退到“只看直接前驱边”的条件
   - 这对 feeder block 很关键，因为它们本来就只关心“上一跳是从哪条边来的”

2. 修正 `detect_control_flow_candidates(...)` 的增量推导循环
   - 之前 `loop` 候选也会被送进 `derive_join_branch_conditions(...)`
   - `loop` 候选稳定返回 `(None, None)`，却仍然把 `changed=True`
   - 结果就是某些函数会一直重跑 join 推导，看起来像“命令挂住不结束”
   - 现在只对 `branch / if / if_else` 候选做这一步，并且 `(None, None)` 不再触发更新

这两条组合之后，剩余 3 个样本都能在不引入新启发式入口扫描的前提下恢复：

- `M09 / func1001`

```c
if (global_mvar < 90100)
{
    giArenaLoad("Q06", "Q06Q", "", true);
    ...
}
else
{
    giMonsterStopPursuit();
    ...
}
```

- `M10 / func7005`

```c
if (local_3 >= 10)
{
    if (local_3 >= 100)
    {
    }
    else
    {
        local_1 = "wine" + "00" + "0";
    }
}
```

- `M17 / func7001`

```c
if ((!(local_1) || !(local_3) || !(local_4) || giGetVisibleObject("mark01")) && !(local_12) && !(local_7) && local_5 && local_6)
{
    if ((!(local_1) || !(local_3) || !(local_4) || giGetVisibleObject("mark01")) && !(local_12) && !(local_13) && !(local_7) && local_10 && local_5 && local_6 && local_8 && local_9)
    {
        giSetObjectVisible("mark03", true);
    }
    else
    {
        giSetObjectVisible("mark02", true);
    }
}
else
{
    giSetObjectVisible("mark01", true);
}
```

目前这 3 个函数的 `pal4-structured` 结果都已达到：

- `/* cond */ = 0`
- `unknown = 0`
- `unresolved = 0`

对应回归由 [smoke_remaining_structured.ps1](/I:/PAL4/projects/pal4_script_parser/tests/smoke_remaining_structured.ps1) 锁定。

## 19. 结构清零后的可读性压缩

当最后 3 处 `/* cond */` 清零后，还剩下一类“结构对了、但源码形态还不够自然”的问题：

- 内层 `if` 继续重复外层整串路径条件
- `if (A) { } else { body }` 这种 lowering 痕迹没有被收束

这轮做了两条针对性的通用优化。

### 19.1 `simplify_condition_under_path(...)` 现在会删除整段已知路径

之前它只会在“外层路径是纯 conjunction literal 列表”时删除已知原子，像下面这种就无能为力：

```c
if (outer_or_path)
{
    if (outer_or_path && local_a && local_b)
    {
        ...
    }
}
```

因为 `outer_or_path` 是一个 `or` 子树，不会被 `extract_conjunctive_literals(...)` 当成单个 literal。

现在新增了 `remove_known_expr(...)`：

- 能先删掉“整个已知路径表达式本身”
- 如果已知路径是 `and(...)`，还能删掉其中任意已经成立的子项

配合累计路径传递后，`M17 / func7001` 现在可以从：

```c
if ((!(local_1) || !(local_3) || !(local_4) || giGetVisibleObject("mark01")) && !(local_12) && !(local_13) && !(local_7) && local_10 && local_5 && local_6 && local_8 && local_9)
```

压成：

```c
if (!(local_13) && local_10 && local_8 && local_9)
```

### 19.2 渲染子块时现在传递“累计路径条件”

之前 `render_structured_region(...)` 递归进入 then/else 时，只把当前层的 `target_condition / fallthrough_condition` 传下去。

这会丢掉更外层已知条件，导致：

- 外层 if 的条件虽然已经成立
- 再下一层渲染时却不知道它成立
- 于是内层条件会把外层条件整串重新带回来

现在 then/else 子块收到的是：

- `path_condition && local_target_condition`
- `path_condition && local_fallthrough_condition`

这样路径知识会沿整棵结构化树继续传播。

### 19.3 空分支反转

最后再加了一条保守的形态优化：

```c
if (A)
{
}
else
{
    body;
}
```

在 `A` / `!A` 都已经有稳定条件文本时，改成：

```c
if (!A)
{
    body;
}
```

`M10 / func7005` 的典型结果是：

```c
if (local_3 >= 10)
{
    if (local_3 < 100)
    {
        local_1 = "wine" + "00" + "0";
    }
}
else
{
    local_1 = "wine" + "00";
}
```

这比之前的

```c
if (local_3 >= 100)
{
}
else
{
    ...
}
```

更接近真实源码作者会写出的形态。

## 20. 局部变量声明恢复：从“结构正确”走向“可重新编译”

到这一步为止，`pal4-structured` 已经能做到：

- `unresolved = 0`
- `unknown = 0`
- `/* cond */ = 0`

但如果目标换成“把反编译结果重新交回 PAL4 引擎编译执行”，还有一个真实缺口：

- 产物里仍有大量裸 `local_*`
- 而 PAL4 脚本语言本身是支持局部变量声明的

真实语法样本已经直接给出证据：

- [case_02_types.script.cs](/I:/Games/PAL4_game/pal4_geminicli/syntax_results/case_02_types.script.cs)
- [case_04_while.script.cs](/I:/Games/PAL4_game/pal4_geminicli/syntax_results/case_04_while.script.cs)

里面分别有：

```c
int a = 1;
float b = 0.5;
bool c = true;
string s = "ok";
```

以及：

```c
int i = 0;
while (i < 1)
{
    i = i + 1;
}
```

所以，“没有 unresolved”并不等于“可以回编”；局部变量声明是 compile-back 里独立的一条主线。

### 20.1 这轮加上的声明恢复策略

[decompile_csb.py](/I:/PAL4/projects/pal4_script_parser/tools/decompile_csb.py) 这轮新增了一套局部声明恢复 helper：

- `build_script_signature_maps(...)`
- `infer_local_declaration_lines(...)`
- `strip_line_comment_preserving_strings(...)`
- `split_top_level(...)`
- `parse_simple_call_expr(...)`

思路不是从原始字节码栈框架硬猜“源码里原本在哪声明”，而是更保守地：

1. 先拿已经恢复完成的最终 body 文本
2. 只看其中仍然存在的 `local_*`
3. 再结合这些证据去推类型：
   - native API 签名
   - typed script function 签名
   - 赋值右值
   - `if / while` 条件
   - `return` 表达式

最终只在高置信范围内输出：

- `bool`
- `int`
- `uint`
- `float`
- `double`
- `string`

并统一给默认初始化值：

```c
bool   -> false
int    -> 0
uint   -> 0
float  -> 0.0
double -> 0.0
string -> ""
```

### 20.2 代表结果

字符串/数值混合的场景函数：

- [func7005_M10.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_declarations_smoke/func7005_M10.structured.cs)

当前会输出：

```c
string local_1 = "";
int local_3 = 0;
string local_5 = "";
```

布尔门控函数：

- [func7001_M17.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_declarations_smoke/func7001_M17.structured.cs)

当前会输出成组 `bool local_* = false;`

typed string-return 函数：

- [func7006_M10.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_declarations_smoke/func7006_M10.structured.cs)

当前会输出：

```c
string local_3 = "";
string local_4 = "";
int local_5 = 0;
```

near-source 侧也同步接入了这条能力：

- [M10_1_init.near.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_declarations_smoke/M10_1_init.near.cs)

当前已经能补出：

```c
int ui_timer_save_data = 0;
```

### 20.3 配套修复：非 `void` native call 现在会保留可赋值表达式

为了让局部声明不只是“有类型但没来源”，这轮还顺手补了一条 value-flow 修复：

- 非 `void` native call 现在在 `reconstruct_symbolic_state(...)` 中会保留 `call_expr`
- 当后续字节码出现 `STORE_LAST_RETURN` 并且这条调用参数已可直接恢复时，源码层就能落成：

```c
local_x = giFoo(...);
```

这条修复是 compile-back 所必需的，因为没有它，很多局部变量即使声明出来，值来源仍只会停留在注释或栈语义里。

### 20.4 当前边界

这轮的结果应该理解成：

- “可重新编译”方向迈进了一步
- 不是“局部变量已经完全恢复成原作者源码”

尤其要保持诚实的一点：

- 当前声明恢复是“类型高置信 + 名称保守占位”
- 仍有少数 value-flow 还没完全回正

当前更准确的边界是：

- value-flow 主线已经能把一批非 `void` getter 恢复成显式源码赋值
- 但局部语义名目前仍只覆盖“高置信、单次赋值”的 getter / predicate 模式
- 算术临时量、多分支合流槽位、以及低置信 script-call 返回值，仍保持 `local_*`

### 20.5 `0x54` compact 长度纠偏后，`M10 / func7002` 与 `M10_1_init` 的 compile-back 主线继续闭环

这轮真正的根因不是脚本逻辑，而是 compact 解码器里把 `0x54` 误当成了 9-byte 指令。

IDA 证据已经能直接闭环：

- `dword_86C350[0x54] == 4`
- `csbBytecodeWrite (0x7FB760)` / `csbBytecodeRead (0x7FB7F0)` 都直接按这张 VM 长度表读写字节码
- 因为 CSB compact 写入会先写 opcode，再额外写 `vm_len - 4` 个字节，所以 `0x54` 的 compact 长度应为 `1`

这条修复落地后，之前从 `func7002` 中段开始的错位解释就一起消失了。代表结果：

- [func7002.after_054_fix.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/func7002.after_054_fix.structured.cs)
  - 已恢复出
    - `giGOBMovment("surface01", 1.5, 2.0896, 1.0, -0.7878, false);`
    - `giGOBScale("surface01", 1.0, 1.5, true);`
  - 同时把之前被错位吞掉的分支也重新结构化出来
- [M10_1_init.after_054_fix.near.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/M10_1_init.after_054_fix.near.cs)
  - 已恢复出
    - `ui_timer_save_data = giUiTimerGetSaveData();`
    - `giStartUiTimer(ui_timer_save_data, "func2004");`

这也说明当前 compile-back 主线已经从“补声明”继续推进到了“修非 void 返回值 + 修 compact 错位导致的中段值流丢失”。

### 20.6 `STORE_GLOBAL` 现在也能直接接住原生/脚本返回值

此前 `STORE_LOCAL` / `RESTORE_LOCAL` 已经能把这类模式恢复成源码赋值：

```c
local_x = giFoo(...);
```

但 `STORE_GLOBAL` 还没有吃到同一类值流，所以像 `M13 / func7001` 开头这三条：

```c
var_wu = /* int */;
var_feng = /* int */;
var_zi = /* int */;
```

虽然结构已经对了，还是会留下 compile-back 占位。

IR 证据表明它们的真实链路是：

```c
CallNative(giPlayerCurrentGetPosX)
RESTORE_REG1
FLOAT_TO_INT
STORE_GLOBAL(var_wu)
```

这轮把 `STORE_GLOBAL` 上的 `call_expr/script_call` 也接进了源码赋值，并且会 suppress 掉前面的独立调用行。修完后的代表结果见：

- [m13_func7001.after_global_return_fix.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/m13_func7001.after_global_return_fix.structured.cs)
- [m13_func7001.after_global_return_fix.near.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/m13_func7001.after_global_return_fix.near.cs)

现在已经能稳定输出：

```c
var_wu = giPlayerCurrentGetPosX();
var_feng = giPlayerCurrentGetPosY();
var_zi = giPlayerCurrentGetPosZ();
```

### 20.7 局部变量语义化：把高置信 getter / predicate 返回值提升成可读局部名

局部声明补齐之后，compile-back 主线虽然已经不再被裸 `local_*` 卡住，但阅读体验仍然很差。

这轮新增了一层独立于“稳定表达式别名”的局部语义化：

- 仍保留 `infer_stable_local_aliases(...)` 负责把单次赋值槽位直接替换成稳定表达式
- 另加 `infer_semantic_local_aliases(...)`，只对“单次赋值、右值是高置信 native getter / predicate”的局部量做保守命名

当前高置信模式包括：

- `giGetVisibleObject("...") -> *_visible`
- `giUiTimerGetSaveData() -> ui_timer_save_data`
- `giGetPropertyNumb(3253) -> property_3253_count`
- `giCheckPackProperty(3121, 1) -> has_property_3121`
- `giCheckEquipInInventory(3577) -> has_equipment_3577_in_inventory`
- `giGetRandnum(1, 5) -> random_1_5`
- `giPlayerGetLeader() -> leader_player_id`
- 其他 `giIs* / giHas* / giCan* / giGet* / gi*Get* / giCheck*` 的零参或可稳定识别模式

代表结果：

- [M10_1_init.near.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_semantics_smoke/M10_1_init.near.cs)
  - 当前已恢复为：
    - `int ui_timer_save_data = 0;`
    - `ui_timer_save_data = giUiTimerGetSaveData();`
    - `giStartUiTimer(ui_timer_save_data, "func2004");`
- [func7001_M17.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_semantics_smoke/func7001_M17.structured.cs)
  - 当前已恢复出：
    - `bool yellow_ball01_visible = false;`
    - `bool mark03_visible = false;`
    - 以及对应的 `*_visible = giGetVisibleObject("...");`
- [func2004_M10.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_semantics_smoke/func2004_M10.structured.cs)
  - 当前已恢复出：
    - `int property_3253_count = 0;`
    - `property_3253_count = giGetPropertyNumb(3253);`
- [func7001_M08.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_semantics_smoke/func7001_M08.structured.cs)
  - 当前已恢复出：
    - `bool has_property_3121 = false;`
    - `has_property_3121 = giCheckPackProperty(3121, 1);`
- [func4030_M01.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_semantics_smoke/func4030_M01.structured.cs)
  - 当前已恢复出：
    - `int random_1_5 = 0;`
    - `random_1_5 = giGetRandnum(1, 5);`
- [M02.structured.cs](/I:/PAL4/projects/pal4_script_parser/.test_tmp/local_semantics_smoke/M02.structured.cs)
  - 当前已恢复出：
    - `int select_dialog_last_select = 0;`
    - `int leader_player_id = 0;`

这层语义化的边界也需要明确：

- 它恢复的是“高置信语义别名”，不是原作者源码里的真实局部名
- 发生命名冲突、或语义证据不足时，会保守退回 `local_*`
- 目前不主动命名算术临时量、phi 合流槽位、或低置信 script-call 返回值
