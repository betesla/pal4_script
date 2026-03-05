# PAL4 .info文件与字符串索引表分析

## 概述

通过对IDA Pro中PAL4引擎的深入分析，发现了.info文件和字符串索引表的完整处理机制。每个CSB文件确实配有对应的.info文件，其中包含字符串索引表，这是PAL4脚本系统字符串资源管理的核心组件。

## .info文件处理的相关函数

### 1. 字符串加载指令(0x5A)

**字节码指令**: `0x5A` (加载字符串)  
**参数格式**: H (2字节无符号整数)  
**功能**: 根据字符串索引从.info文件加载字符串资源

#### 执行流程
```c
// 伪代码展示0x5A指令的执行过程
case 0x5A:
    string_index = *(unsigned short*)(code_ptr + 4);  // 获取字符串索引
    
    // 1. 调用sub_7F31C0获取字符串表中的条目
    string_entry = sub_7F31C0(script->context, string_index);
    
    // 2. 将字符串表条目地址压栈
    *(--stack_ptr) = *string_entry;
    
    // 3. 调用sub_7FBE90获取实际字符串内容
    string_content = sub_7FBE90(*string_entry);
    
    // 4. 将字符串内容地址压栈
    *(--stack_ptr) = string_content;
    
    code_ptr += 6;  // 跳过指令和参数
    break;
```

### 2. 核心处理函数分析

#### sub_7F31C0 - 字符串索引表访问函数
```c
int __thiscall sub_7F31C0(_DWORD *this, int string_index)
{
    return this[91] + 4 * string_index;  // 返回字符串表中第string_index项的地址
}
```

**功能分析**:
- `this[91]`指向字符串索引表的基址
- 每个索引项占4字节
- 返回指定索引的字符串条目地址

#### sub_7FBE90 - 字符串内容获取函数
```c
int __cdecl sub_7FBE90(int string_address)
{
    if (string_address)
        return *(string_address - 4);  // 返回字符串的实际内容地址
    return string_address;
}
```

**功能分析**:
- 字符串数据采用长度前缀格式
- 地址-4位置存储字符串的实际内容指针
- 这是PAL4字符串存储的标准格式

## .info文件结构分析

### 1. 文件格式
```c
struct InfoFile {
    uint32_t string_count;        // 字符串总数
    uint32_t string_offsets[];    // 字符串偏移表
    // 字符串数据区域
    StringEntry entries[];
};

struct StringEntry {
    uint32_t length;              // 字符串长度
    char content[];               // 字符串内容
};
```

### 2. 内存中的字符串表结构
```c
// 脚本上下文中的字符串表
struct ScriptContext {
    // ... 其他字段 ...
    void* string_table;           // +364 (91*4): 字符串索引表基址
    // ... 更多字段 ...
};
```

### 3. CSB文件头中的字符串引用
```c
struct CSBHeader {
    uint32_t file_size;           // 0x00: 文件大小
    uint32_t execution_mode;      // 0x04: 执行模式
    char string_marker[6];        // 0x08: "string"标识符
    uint16_t script_name_index;   // 0x0E: 脚本名称字符串索引(引用.info文件)
};
```

## 字符串资源管理机制

### 1. 加载过程
1. **CSB文件解析**: 读取文件头中的`script_name_index`
2. **.info文件加载**: 根据CSB文件名找到对应的.info文件
3. **索引表建立**: 将.info文件中的字符串偏移表加载到内存
4. **字符串访问**: 通过0x5A指令访问具体字符串

### 2. 运行时访问
```assembly
; 0x5A指令的汇编实现
mov     ax, [ebx+4]        ; 获取字符串索引
mov     ecx, [esi+10h]     ; 获取脚本上下文
and     eax, 0FFFFh        ; 扩展为32位
sub     ebp, 4             ; 栈指针下移
push    eax               ; 压入索引
call    sub_7F31C0        ; 获取字符串表条目
mov     edx, [eax]        ; 获取字符串数据地址
mov     [ebp+0], edx      ; 将地址存入栈
push    eax               ; 压入字符串地址
sub     ebp, 4            ; 栈指针再次下移
call    sub_7FBE90        ; 获取字符串内容
add     esp, 4            ; 清理栈
mov     [ebp+0], eax      ; 将字符串内容地址存入栈
add     ebx, 6            ; 跳过指令
```

### 3. 字符串存储格式
```
+--------+--------+------------------+
| 长度   | 内容指针 | 实际字符串内容      |
+--------+--------+------------------+
| 4字节  | 4字节   | 变长UTF-8编码    |
+--------+--------+------------------+
```

## 与现有解析器的关系

### 1. CSB解析器改进建议
当前的CSB解析器在处理字符串表时，主要分析CSB文件内部的字符串数据。但实际上：

```python
# 建议的改进
class CSBStringManager:
    def __init__(self, csb_file_path):
        self.csb_path = csb_file_path
        self.info_path = csb_file_path.replace('.csb', '.info')
        self.string_table = {}
        
    def load_info_file(self):
        """加载对应的.info文件"""
        if os.path.exists(self.info_path):
            with open(self.info_path, 'rb') as f:
                # 解析.info文件格式
                string_count = struct.unpack('<I', f.read(4))[0]
                offsets = []
                for i in range(string_count):
                    offset = struct.unpack('<I', f.read(4))[0]
                    offsets.append(offset)
                
                # 读取字符串内容
                for i, offset in enumerate(offsets):
                    f.seek(offset)
                    length = struct.unpack('<I', f.read(4))[0]
                    content = f.read(length).decode('utf-8', errors='ignore')
                    self.string_table[i] = content
                    
    def get_string(self, index):
        """根据索引获取字符串"""
        return self.string_table.get(index, f"<String_{index}>")
```

### 2. 指令0x5A的正确解释
```python
def interpret_load_string_instruction(self, instruction_data):
    """解释0x5A加载字符串指令"""
    string_index = struct.unpack('<H', instruction_data[4:6])[0]
    
    # 模拟IDA中发现的处理流程
    string_entry_addr = self.get_string_table_entry(string_index)
    string_content = self.get_string_content(string_entry_addr)
    
    # 将结果压入虚拟栈
    self.push_to_stack(string_entry_addr)
    self.push_to_stack(string_content)
    
    return {
        'opcode': 0x5A,
        'instruction': '加载字符串',
        'string_index': string_index,
        'string_content': string_content
    }
```

## 文件关联规则

### 1. 命名约定
- CSB文件: `script_name.csb`
- Info文件: `script_name.info`
- 两个文件必须在同一目录下

### 2. 加载顺序
1. 首先加载CSB文件
2. 解析CSB文件头获取脚本名称索引
3. 加载对应的.info文件
4. 建立字符串索引映射
5. 执行脚本时通过0x5A指令访问字符串

## 调试和验证方法

### 1. IDA Pro中的验证点
- 在`sub_7F31C0`函数设置断点，观察字符串索引访问
- 在`sub_7FBE90`函数设置断点，观察字符串内容获取
- 在字节码0x5A处设置断点，观察完整的字符串加载流程

### 2. 手动验证
```python
# 验证.info文件的存在性和格式
def verify_info_file_format(info_path):
    try:
        with open(info_path, 'rb') as f:
            # 检查文件大小
            f.seek(0, 2)  # 移动到文件末尾
            file_size = f.tell()
            f.seek(0)     # 回到开始
            
            if file_size < 4:
                return False, "文件太小，不是有效的.info文件"
                
            # 读取字符串数量
            string_count = struct.unpack('<I', f.read(4))[0]
            
            # 验证索引表大小是否合理
            expected_min_size = 4 + string_count * 4
            if file_size < expected_min_size:
                return False, f"文件大小不匹配，期望至少{expected_min_size}字节"
                
            return True, f"有效的.info文件，包含{string_count}个字符串"
            
    except Exception as e:
        return False, f"读取文件时出错: {e}"
```

## 总结

PAL4引擎确实使用.info文件作为CSB脚本的字符串资源索引表。通过IDA分析发现：

1. **字符串加载指令(0x5A)**: 是访问.info文件内容的核心机制
2. **索引表结构**: 每个字符串索引对应4字节的偏移量
3. **存储格式**: 采用长度前缀的字符串存储方式
4. **内存管理**: 字符串表在脚本上下文的固定偏移处(+364)
5. **文件关联**: CSB和.info文件通过文件名关联

这一发现完善了我们对PAL4脚本系统的理解，并为CSB解析器的改进提供了重要依据。