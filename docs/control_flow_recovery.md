# 控制流恢复研究

## 1. 当前目标

在不猜测源码语义的前提下，把 `.csb` 字节码里的跳转结构先恢复成：

- 基本块
- CFG 边
- 可验证的结构候选

当前阶段的目标不是直接把所有分支都强行提升成 `if / while`，而是先把“哪些地方可以安全提升”分辨出来。

## 2. 当前实现

仓库已新增：

- `tools/decompile_csb.py --format pal4-cfg`
- `tools/decompile_csb.py --format pal4-structured`

它会输出：

- 基本块起止偏移
- 前驱 / 后继
- 条件分支的 target / fallthrough / join
- 回边形成的 loop 候选

## 3. 控制流恢复规则

### 3.1 基本块划分

leader 来源：

- 函数入口
- 所有 branch target
- 所有 branch / jump / `INIT_SCRIPT` 后的下一条指令

终结块的主要情况：

- `0x0E`：无条件跳转，只连到 target
- `0x0F / 0x10 / 0x5B / 0x5C / 0x5D / 0x5E`：条件跳转，连到 target 和 fallthrough
- `0x0D`：结束块
- 其他：顺序流向下一块

### 3.2 结构候选

当前报告里识别三类候选：

- `if`
  - 条件块的一个后继正好是 immediate postdominator
- `if_else`
  - 条件块两个分支都汇入共同 join，join 不是任一直接后继
- `loop`
  - 出现回边，且能构造 natural loop 成员集合

这些候选是 **CFG 级证据**，不是最终源码 AST。

## 4. 当前样本结论

### `M01_1_init`

`pal4-cfg` 输出显示：

- `block_count = 10`
- 可稳定识别出 3 个 `if` 候选
- 可稳定识别出 1 个 `if_else` 候选
- 条件文本当前已能恢复为：
  - `global_mvar != 10300`
  - `global_mvar != 10602`
  - `global_mvar < 11100`
  - `global_mvar != 11100`

这说明当前 CFG 划分已经足以抓到典型 diamond 结构。

若存在 [Pal4db.json](/I:/PAL4/projects/pal4_script_parser/db/Pal4db.json)，条件还会自动附带剧情码标签，例如：

- `global_mvar == 10300 /* 序章 / 1-2-1.沉溪猎猪 / 进洞抓山猪 / 晚起祭父 */`
- `global_mvar >= 11100 /* 序章 / 1-3-1.红衣少女 / 进密室查看 */`

### `func2001`

`pal4-cfg` 输出显示：

- `block_count = 3`
- 入口处存在一个单独的 `if` 候选
- 入口条件当前可恢复为：
  - `global_mvar != 10300`

说明这类“大段线性剧情 + 入口条件门控”的函数，至少入口条件已经可以稳定结构化。

### `func9001`

现在对于像 `func9001` 这种**头块纯条件、没有可见副作用**的 loop，已经能进一步提升成真正的：

```cs
while (local_3 <= 99)
{
    ...
}
```

### `func2004`

对“头块只有一个条件检查调用”的 loop，现在也能做更自然的保守恢复：

```cs
while (!(giCheckMagicMastered()))
{
    ...
}
```

这类模式仍然比完全泛化 loop 安全得多，因为：

- 头块只包含一个零参数条件调用
- 该调用同时就是分支条件来源
- 没有额外副作用语句被丢弃

## 5. 下一步怎么把 CFG 提升成源码

后续要继续做两层恢复：

### 5.1 条件表达式恢复

当前 `pal4-cfg` 只知道“这里有条件分支”，还不知道条件本身对应哪段源码表达式。

要继续追：

- 分支前比较/逻辑 opcode 形成的栈表达式
- 例如 `CMP_IMM_* / PTR_CMP / TO_BOOL / LOGICAL_NOT`
- 把“栈顶布尔值”重新拼回条件表达式

### 5.2 结构化输出

当满足下面条件时，才适合把 near-source 中的注释提升成真正结构：

- `if`
  - target / fallthrough / join 已稳定
  - 条件表达式已恢复
- `if_else`
  - diamond 已闭合
  - then / else 两个分支都能明确界定
- `while`
  - 识别到 loop header + back edge
  - 条件块位置与退出边明确

## 6. 当前已能折叠成结构化输出的范围

`pal4-structured` 当前只做一件事：

- 把 **CFG 证据充分** 的简单 `if / if_else` 折叠成结构化源码块
- 对最小、低风险的 loop 样本，折叠成 `while (cond)` 或保守的调用型 `while (!(call()))`

目前已验证：

### `M01_1_init`

可以稳定折叠成连续的 `if` 和 `if-else`：

```cs
if (global_mvar == 10300) { ... }
if (global_mvar == 10602) { ... }
if (global_mvar >= 11100) { ... }
if (global_mvar != 11100) { ... } else { ... }
```

### `func2001`

可以把入口条件折叠成：

```cs
if (global_mvar == 10300)
{
    ...
}
```

这说明：

- CFG + 条件表达式恢复已经足以支持一小批“低风险结构化”
- 但还不能据此宣称所有函数都能安全结构化

### `func9001`

现在已能把纯条件头块 loop 直接提升成：

```cs
while (local_3 <= 99)
{
    ...
}
```

### `func2004`

对于“头块只有一个零参数条件检查调用”的 loop，现在已能提升成：

```cs
while (!(giCheckMagicMastered()))
{
    ...
}
```

### `Q06 / func1083`

现在已能恢复出第一批 `switch / case` 结构，样例形式为：

```cs
switch (local_2)
{
    case 0:
        ...
        break;
    case 1:
        ...
        break;
    case 2:
        ...
        break;
    case 3:
        ...
        break;
    default:
        ...
        break;
}
```

## 7. 当前保守结论

已经可以确认：

- 控制流恢复的第一步应该是 **CFG / postdominator / natural loop**
- 第二步可以开始做 **块内条件表达式恢复**
- 不能直接从 near-source 里的线性调用串反推 `if / while`
- `M01_1_init` 这类函数已经适合作为第一批结构化恢复样本
