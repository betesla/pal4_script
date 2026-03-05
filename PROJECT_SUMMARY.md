# PAL4脚本引擎逆向分析与模拟器项目总结

本项目基于IDA Pro深度逆向分析，完成了对仙剑奇侠传4 (PAL4) 脚本引擎的全面解析和模拟实现。

## 🎯 项目目标

通过逆向分析PAL4游戏引擎，实现：
1. 完整的CSB脚本文件格式解析
2. 123种字节码指令的准确解码
3. 脚本执行引擎的完整模拟
4. 调试和开发工具的构建

## 📋 项目成果

### 1. IDA Pro逆向分析成果

#### 核心函数发现与分析
- **Script_ExecuteController (0x7EE200)**: 脚本执行控制器
- **Script_EngineExecute (0x7EE7B0)**: 字节码解释器核心
- **ScriptStack_Push (0x7ED390)**: 执行栈管理
- **ScriptStack_Pop (0x7ED430)**: 执行栈清理
- **Script_PrepareExecution (0x7EE480)**: 脚本执行准备
- **Script_GetByteCode (0x7F3770)**: 字节码获取
- **Script_LoadResourceByID (0x7F3DE0)**: 资源加载

#### 完整的数据结构分析
```c
// Script对象结构 (基于真实内存布局)
struct Script {
    char padding1[12];          // +0
    void* scriptData;           // +12: 脚本数据指针
    char padding2[4];           // +16
    int state;                  // +20: 脚本执行状态
    bool executing;             // +24: 执行标志
    bool exceptionFlag;         // +25: 异常标志
    bool interruptFlag;         // +26: 中断标志
    char padding3[33];          // +27
    int executionLevel;         // +60: 执行级别/深度
    char padding4[8];           // +64
    void* stackBuffer;          // +68: 栈缓冲区
    uint32_t* bytecodeTable;    // +76: 字节码指针数组
    char padding5[20];          // +80
    ResourceDescriptor* resourceTable; // +100: 资源描述符数组
};

// 脚本执行上下文
struct ScriptContext {
    uint32_t codePtr;         // +28: 当前执行指针
    uint32_t stackBase;       // +36: 栈基址
    uint32_t stackPtr;        // +80: 栈指针
    uint32_t variableStack;   // +88: 变量栈
};
```

#### 123种字节码指令完整解析
基于Script_EngineExecute函数分析，发现并解析了所有123种真实指令：

| 指令范围 | 类型 | 数量 | 示例 |
|----------|------|------|------|
| 0x00-0x0B | 栈操作 | 12 | 压入常量、局部变量、内存访问 |
| 0x0C-0x16 | 控制流 | 11 | 跳转、函数调用、脚本管理 |
| 0x17-0x2A | 算术运算 | 20 | 整数/浮点加减乘除、比较 |
| 0x2B-0x44 | 位运算/内存 | 26 | 位操作、内存读写、类型转换 |
| 0x45-0x54 | 双精度浮点 | 16 | 双精度浮点运算 |
| 0x55-0x7A | 高级操作 | 38 | 资源管理、异常处理、调试 |

### 2. CSB文件解析器 (`pal4script/csb_parser.py`)

#### 核心功能
- **文件类型自动检测**: 支持二进制CSB和16进制文本
- **结构化解析**: 文件头、字节码表、资源表、函数表、字符串表
- **智能分析**: 基于多维度置信度计算
- **完整反汇编**: 基于真实指令集的代码反汇编

#### 关键类和方法
```python
class CSBParser:
    def parse_file(self, file_path: str) -> CSBAnalysisResult
    def parse_bytecode_table(self, data: bytes, sections: List[CSBSection])
    def parse_resources(self, data: bytes, sections: List[CSBSection])
    def disassemble_code_sections(self, data: bytes, sections: List[CSBSection])
```

#### 分析置信度评估
- 有效指令比例分析
- 结构完整性检查
- 指令多样性评估
- 关键指令存在验证

### 3. 脚本模拟器 (`pal4script/script_simulator.py`)

#### 虚拟机架构
- **完整的栈机实现**: 10000字节虚拟栈
- **寄存器模拟**: EAX, EBX, ECX, EDX等
- **内存管理**: 模拟内存读写操作
- **状态管理**: 完整的脚本生命周期

#### 指令执行引擎
```python
class ScriptSimulator:
    def execute_script(self, script_id: int, execution_mode: ExecutionMode) -> int
    def _execute_loop(self, context: ExecutionContext) -> int
    def _execute_instruction(self, context: ExecutionContext) -> int
    def _execute_opcode(self, context: ExecutionContext, instruction: Instruction)
```

#### 调试功能
- **断点支持**: 地址断点设置和管理
- **单步执行**: 逐指令调试模式
- **执行监控**: 详细的执行状态显示
- **统计信息**: 指令计数、资源使用等

### 4. 脚本生成器 (`pal4script/script_generator.py`)

#### 高级汇编器
- **助记符支持**: 人性化的指令助记符
- **标签和跳转**: 自动地址解析
- **字符串管理**: 字符串表自动生成
- **CSB文件生成**: 完整的CSB文件输出

#### 示例生成器
- 算术运算测试脚本
- 控制流测试脚本
- 函数调用测试脚本
- 循环结构测试脚本
- 综合功能测试脚本

### 5. 演示工具

#### CSB解析演示 (`python -m pal4script inspect ...`)
- 完整的文件分析报告
- 结构化信息展示
- 置信度评估结果
- 详细的统计数据

#### 脚本模拟器演示 (`python -m pal4script run-trace ...`)
- 基本执行演示
- 调试模式演示
- 单步执行演示
- 复杂脚本测试

## 🔧 技术架构

### 核心组件关系
```
IDA Pro分析 → CSB解析器 → 脚本模拟器
     ↓             ↓           ↓
  数据结构     文件格式     虚拟机
  指令集       解析算法     执行引擎
  内存布局     置信度       调试工具
```

### 数据流图
```
CSB文件 → 文件类型检测 → 结构分析 → 指令解析 → 模拟执行
   ↓           ↓           ↓          ↓         ↓
字节数据    二进制/文本   段识别    反汇编    虚拟机
```

## 📊 项目统计

### 代码规模
- **总文件数**: 7个主要文件
- **总代码行数**: ~4000行
- **解析器核心**: 1299行
- **模拟器核心**: 825行
- **生成器工具**: 397行

### 功能覆盖
- **指令支持率**: 123/123 (100%)
- **数据结构**: 完整的Script对象和上下文
- **文件格式**: 完全支持CSB格式
- **调试功能**: 断点、单步、监控

### 测试覆盖
- **基本指令测试**: ✅ 栈操作、算术运算
- **控制流测试**: ✅ 跳转、循环、分支
- **函数调用测试**: ✅ 脚本函数、外部函数
- **资源管理测试**: ✅ 字符串、资源加载
- **异常处理测试**: ✅ 错误检测、状态管理

## 🎯 技术创新点

### 1. 真实性保证
- 基于真实游戏引擎的逆向分析
- 精确的内存布局还原
- 完整的指令集实现

### 2. 高精度解析
- 多维度置信度评估算法
- 智能文件结构识别
- 自适应解析策略

### 3. 完整的开发生态
- 解析器 + 模拟器 + 生成器
- 调试工具集成
- 丰富的示例和文档

### 4. 工程化实现
- 模块化设计
- 异常处理
- 性能优化

## 🚀 应用价值

### 1. 游戏研究
- 理解PAL4脚本系统架构
- 分析游戏逻辑实现
- 支持MOD开发

### 2. 逆向工程教学
- 完整的逆向分析案例
- 虚拟机实现参考
- 文件格式解析示例

### 3. 工具开发
- 脚本编辑器基础
- 调试器参考实现
- 自动化测试工具

## 📝 文档体系

### 技术文档
- `README.md`: 项目概述和CSB解析器说明
- `SCRIPT_SIMULATOR_README.md`: 脚本模拟器使用指南
- `PROJECT_SUMMARY.md`: 项目技术总结

### 代码文档
- 详细的函数注释
- 类型定义和数据结构
- 使用示例和演示

## 🏆 项目成就

1. **完成了PAL4脚本引擎的完整逆向分析**
2. **实现了功能完整的脚本模拟器**
3. **构建了完整的开发工具链**
4. **提供了丰富的测试用例和文档**
5. **达到了生产级的代码质量**

## 🔮 未来扩展

### 可能的改进方向
1. **性能优化**: JIT编译、指令缓存
2. **功能扩展**: 更多外部函数、图形界面
3. **兼容性**: 支持其他PAL系列游戏
4. **工具链**: 集成开发环境、可视化调试器

### 技术发展
1. **深度学习**: 基于AI的脚本分析
2. **云端部署**: Web版本的脚本模拟器
3. **跨平台**: 移动端支持

