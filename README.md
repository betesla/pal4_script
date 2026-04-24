# PAL4 Script Parser

PAL4 `.csb` 反编译、结构验证、运行时回归和真实编译验证工具仓库。

这个项目的目标不是“把脚本粗略跑起来”，而是围绕 PAL4 脚本格式、控制流、原生 API、运行时行为和真实 `launch.exe` 链路，逐步恢复可验证、可回归、可继续推进的研究结果。

## 主要能力

- 解析 `.csb` 结构并导出摘要
- 生成多种反编译产物，例如 `pal4-outline`、`pal4-near-source`、`pal4-structured`
- 做结构校验和批量 smoke test
- 生成可浏览的故事节点和场景资产索引
- 通过本地运行时和真实游戏进程做验证

## 仓库结构

```text
.
├── build_gcc.ps1              # GCC 构建运行时
├── run_csb_ui.ps1             # 启动本地 CSB 浏览器
├── src/                       # C++ 运行时和共享格式定义
├── native/                    # 真实 launch.exe 进程桥接相关代码
├── tools/                     # 反编译、导出、验证和辅助脚本
├── tests/                     # smoke test、验证脚本和使用说明
├── docs/                      # 研究笔记、格式说明和验证结论
├── spec/                      # 语义表、基准数据和测试输入
├── ui/                        # 本地可视化页面源码
├── ref/                       # 参考资料和补充说明
├── datas/                     # 本地样本数据目录，通常不完整且不建议直接发布
├── db/                        # 本地辅助数据
├── .test_tmp/                 # 临时构建和中间产物
├── .tested/                   # 测试过程中的本地状态
├── PROGRESS.md                # 当前研究进度与阶段记录
├── RULES.md                   # 仓库内协作和工作规则
└── LICENSE                    # 0BSD 许可证
```

目录职责简表：

- `src/`
  - C++ 运行时和共享格式定义
- `native/`
  - 真实 `launch.exe` 进程桥接相关代码
- `tools/`
  - 反编译、导出、验证和辅助脚本
- `tests/`
  - smoke test、验证脚本和使用说明
- `docs/`
  - 研究笔记、格式说明和验证结论
- `spec/`
  - 结构语义、基准数据和对照输入
- `ui/`
  - 本地可视化页面源码
- `ref/`
  - 参考资料和补充说明
- `datas/`
  - 本地样本数据目录，通常不完整且不建议直接发布
- `db/`
  - 本地辅助数据
- `.test_tmp/` 和 `.tested/`
  - 临时构建产物和本地测试状态

## 快速开始

前置条件：

- Windows
- `g++` 在 `PATH` 中
- `python` 在 `PATH` 中
- 如需真实游戏验证，还需要本地 PAL4 游戏环境

构建运行时：

```powershell
.\build_gcc.ps1
```

跑全量结构验证：

```powershell
.\tests\validate_all_csb.ps1 -Rebuild
```

启动本地 CSB 浏览器：

```powershell
.\run_csb_ui.ps1 -Rebuild -OpenBrowser
```

查看单项测试说明：

```powershell
Get-Content .\tests\README.md
```

## 生成物

以下内容会在本地生成，不建议提交到 GitHub：

- `pal4_runtime_gcc.exe`
- `pal4_story_node_browser.html`
- `*.obj`
- `*.log`
- `tests/reports/`
- `.test_tmp/`
- `.tested/`
- `pal4_real_compile_bridge.obj`
- `pal4_real_compile_host.obj`

这些路径已经在 `.gitignore` 中处理。

## 说明

- 这是一个研究型仓库，很多文档和脚本都围绕 PAL4 专有格式和运行时行为展开。
- 仓库中某些研究文档可能仍保留本地样本路径或实验痕迹，属于历史记录，不代表发布版必须保留原样。
- 仓库采用 `0BSD` 许可证，属于非常宽松的开源许可。
- 如果你要进一步清理公开版，可以再把少量本地绝对路径改成更通用的说明。
