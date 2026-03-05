import struct
import os
import re
from typing import List, Dict, Optional, Tuple, Any, Union
from dataclasses import dataclass
from enum import Enum


def _decode_text_candidates(raw: bytes) -> str:
    """按常见脚本编码尝试解码，优先保留中文可读性。"""
    if not raw:
        return ""
    data = raw.rstrip(b"\x00")
    if not data:
        return ""
    for enc in ("utf-8", "gb18030", "gb2312", "big5", "utf-16le"):
        try:
            txt = data.decode(enc)
            txt = "".join(ch for ch in txt if ch.isprintable())
            if txt:
                return txt
        except Exception:
            continue
    fallback = data.decode("latin-1", errors="ignore")
    return "".join(ch for ch in fallback if ch.isprintable())


def _looks_meaningful_text(text: str) -> bool:
    if not text:
        return False
    t = text.strip()
    if len(t) < 2 or len(t) > 512:
        return False
    cjk = len(re.findall(r"[\u4e00-\u9fff]", t))
    alnum = sum(1 for ch in t if ch.isalnum())
    allowed = set(" \t\r\n<>=/\\.,:;!?+-_*()[]{}'\"#%&|@`~，。！？、：；（）【】《》…—")
    bad = sum(1 for ch in t if (not ch.isalnum()) and (ch not in allowed) and (not re.match(r"[\u4e00-\u9fff]", ch)))
    # 中文文本优先：至少两个汉字且噪音低
    if cjk >= 2 and bad * 5 <= len(t):
        return True
    # 纯英文/脚本标签文本：字母数字足够且噪音极低
    if cjk == 0 and alnum >= 3 and bad == 0:
        return True
    return False

@dataclass
class InfoFileHeader:
    """Info文件头结构 - 基于IDA分析的.info文件格式"""
    string_count: int               # 字符串数量
    string_offsets: List[int]       # 字符串偏移表
    
@dataclass
class InfoStringEntry:
    """Info文件中的字符串条目"""
    index: int                      # 字符串索引
    offset: int                     # 在.info文件中的偏移
    length: int                     # 字符串长度
    content: str                    # 字符串内容
    
@dataclass
class InfoFileAnalysis:
    """Info文件分析结果"""
    file_path: str
    file_size: int
    header: InfoFileHeader
    strings: List[InfoStringEntry]
    is_valid: bool
    error_message: Optional[str] = None

class InfoFileParser:
    """Info文件解析器 - 基于PAL4引擎的字符串索引表处理机制"""
    
    def __init__(self):
        pass
    
    def parse_info_file(self, info_path: str) -> Optional[InfoFileAnalysis]:
        """解析.info文件 - 修正版本，开头是第一个字符串（脚本名称）"""
        if not os.path.exists(info_path):
            return InfoFileAnalysis(
                file_path=info_path,
                file_size=0,
                header=InfoFileHeader(0, []),
                strings=[],
                is_valid=False,
                error_message=f"文件不存在: {info_path}"
            )
        
        try:
            with open(info_path, 'rb') as f:
                data = f.read()
                file_size = len(data)
                
                if file_size < 8:
                    return InfoFileAnalysis(
                        file_path=info_path,
                        file_size=file_size,
                        header=InfoFileHeader(0, []),
                        strings=[],
                        is_valid=False,
                        error_message="文件太小，不是有效的.info文件"
                    )
                
                strings = []
                offset = 0
                
                # 1. 读取第一个字符串（脚本名称）- 以null结尾
                script_name_start = offset
                while offset < file_size and data[offset] != 0:
                    offset += 1
                
                if offset > script_name_start:
                    script_name = _decode_text_candidates(data[script_name_start:offset])
                    strings.append(InfoStringEntry(
                        index=0,
                        offset=script_name_start,
                        length=offset - script_name_start,
                        content=script_name
                    ))
                
                # 跳过null终止符
                if offset < file_size and data[offset] == 0:
                    offset += 1
                
                # 2. 读取字符串索引信息（4字节）
                if offset + 4 <= file_size:
                    string_index = struct.unpack('<I', data[offset:offset+4])[0]
                    offset += 4
                    
                    # 跳过可能的padding（null字节）
                    while offset < file_size and data[offset] == 0:
                        offset += 1
                
                # 3. 读取其余字符串
                string_count = 1  # 已经有了脚本名称
                
                while offset < file_size:
                    # 查找下一个以null结尾的字符串
                    string_start = offset
                    while offset < file_size and data[offset] != 0:
                        offset += 1
                        
                    if offset > string_start:
                        content = _decode_text_candidates(data[string_start:offset])
                        if len(content) > 0:
                            strings.append(InfoStringEntry(
                                index=string_count,
                                offset=string_start,
                                length=len(content),
                                content=content
                            ))
                            string_count += 1
                    
                    # 跳过当前字符
                    if offset < file_size:
                        offset += 1
                
                # 创建header
                header = InfoFileHeader(len(strings), [s.offset for s in strings])
                
                return InfoFileAnalysis(
                    file_path=info_path,
                    file_size=file_size,
                    header=header,
                    strings=strings,
                    is_valid=len(strings) > 0,
                    error_message=None if len(strings) > 0 else "未找到有效字符串"
                )
                
        except Exception as e:
            return InfoFileAnalysis(
                file_path=info_path,
                file_size=0,
                header=InfoFileHeader(0, []),
                strings=[],
                is_valid=False,
                error_message=f"解析文件时出错: {e}"
            )
    
    def get_string_by_index(self, info_analysis: InfoFileAnalysis, index: int) -> Optional[str]:
        """根据索引获取字符串 - 模拟Script_GetStringTableEntry + String_GetContentFromEntry"""
        if not info_analysis.is_valid or index < 0 or index >= len(info_analysis.strings):
            return None
            
        return info_analysis.strings[index].content
    
    def find_associated_info_file(self, csb_path: str) -> Optional[str]:
        """查找CSB文件对应的.info文件"""
        base_name = os.path.splitext(csb_path)[0]
        info_path = base_name + '.info'
        
        if os.path.exists(info_path):
            return info_path
            
        # 尝试在同一目录下查找
        csb_dir = os.path.dirname(csb_path)
        csb_name = os.path.splitext(os.path.basename(csb_path))[0]
        
        possible_paths = [
            os.path.join(csb_dir, f"{csb_name}.info"),
            os.path.join(csb_dir, f"{csb_name.lower()}.info"),
            os.path.join(csb_dir, f"{csb_name.upper()}.info"),
        ]
        
        for path in possible_paths:
            if os.path.exists(path):
                return path
                
        return None

class FileType(Enum):
    HEX_TEXT = "hex_text"
    CSB_BINARY = "csb_binary"
    UNKNOWN = "unknown"

@dataclass
class CSBHeader:
    """CSB文件头结构 - 基于CSB分析文档的真实结构"""
    file_size: int                  # 0x00: 文件大小（4字节）
    execution_mode: int             # 0x04: 执行模式（4字节，0=完整执行，1=步进执行，>=2无效）
    script_name_ref: bytes          # 0x08: "string" + 4字节索引，引用.info文件的第一个字符串（脚本名称）
    bytecode_table_offset: int      # 字节码表偏移 (对应Script对象+76)
    resource_table_offset: int      # 资源表偏移 (对应Script对象+100)
    function_table_offset: int      # 函数表偏移
    string_table_offset: int        # 字符串表偏移
    memory_manager_offset: int      # 内存管理器偏移 (对应Script对象+69)
    code_section_offset: int        # 代码段偏移
    data_section_offset: int        # 数据段偏移

@dataclass 
class ResourceDescriptor:
    """资源描述符结构 - 基于IDA分析"""
    resource_id: int
    resource_data_offset: int       # offset +48
    size: int                      # offset +20
    allocator_index: int           # offset +76
    deallocator_index: int         # offset +80
    flags: int
    type_info: int

@dataclass
class FunctionDescriptor:
    """函数描述符结构 - 基于IDA分析"""
    function_ptr: int              # offset +0
    param_offset: int              # offset +4
    param_count: int               # offset +8
    flags: int                     # offset +16
    return_type: int               # offset +20
    resource_size: int             # offset +24
    name: str
    
@dataclass
class ScriptContext:
    """脚本执行上下文 - 基于IDA分析"""
    code_ptr: int                  # offset +28: 当前执行指针
    stack_base: int                # offset +36: 栈基址
    stack_ptr: int                 # offset +80: 栈指针
    stack_buffer_ptr: int          # offset +68: 栈缓冲区指针
    stack_size: int                # offset +72: 栈大小
    variable_stack: int            # offset +88: 变量栈

@dataclass
class BytecodeTable:
    """字节码表结构"""
    table_ptr: int                 # 表指针地址
    entry_count: int               # 条目数量
    entries: List[int]             # 字节码地址列表

@dataclass
class Function:
    offset: int
    name: str
    name_length: int
    descriptor: Optional[FunctionDescriptor] = None
    code_offset: Optional[int] = None
    code_size: Optional[int] = None
    function_id: Optional[int] = None

@dataclass
class Instruction:
    offset: int
    opcode: int
    name: str
    params: List[str]
    length: int
    raw_bytes: bytes
    description: str = ""

@dataclass
class StringEntry:
    offset: int
    index: int
    length: int
    content: str

@dataclass
class StringTableInfo:
    """字符串表信息 - 基于PAL4引擎的CSB字符串处理机制"""
    string_identifier_offset: int      # "string"标识符位置 (通常在0x10)
    padding_start: int                 # padding区域开始位置
    padding_end: int                   # padding区域结束位置
    actual_strings_start: int          # 实际字符串数据开始位置
    string_index_map: Dict[int, int]   # 字符串ID到偏移的映射
    entries: List[StringEntry]         # 字符串条目列表
    has_valid_structure: bool          # 是否有有效的字符串表结构

@dataclass
class CSBSection:
    """CSB文件段信息"""
    name: str
    offset: int
    size: int
    type: str  # 'header', 'functions', 'strings', 'code', 'data', 'bytecode_table', 'resource_table'

@dataclass
class CSBAnalysisResult:
    file_path: str
    file_size: int
    file_type: FileType
    header: Optional[CSBHeader]
    sections: List[CSBSection]
    functions: List[Function]
    instructions: List[Instruction]
    strings: List[StringEntry]
    string_table_info: Optional[StringTableInfo]  # 新增：详细的字符串表信息
    resources: List[ResourceDescriptor]
    bytecode_table: Optional[BytecodeTable]
    script_context: Optional[ScriptContext]
    byte_statistics: Dict[int, int]
    valid_instruction_ratio: float
    analysis_confidence: float
    script_object: Optional["ScriptObject"] = None
    execution_flow: Dict[str, Any] = None
    known_functions: List["ScriptFunction"] = None
    csb_opcodes: List[Dict[str, Any]] = None
    info_file_analysis: Optional[InfoFileAnalysis] = None  # 新增：.info文件分析结果

@dataclass
class ScriptObject:
    """完整的Script对象结构 - 基于IDA分析的Script_ExecuteController函数"""
    script_data: int               # offset +12: 脚本数据指针
    state: int                     # offset +20: 脚本执行状态 (ScriptState枚举)
    executing: bool                # offset +24: 执行标志
    exception_flag: bool           # offset +25: 异常标志
    interrupt_flag: bool           # offset +26: 中断标志
    execution_level: int           # offset +60: 执行级别/深度
    
    # 脚本状态枚举
    SCRIPT_UNINITIALIZED = 0
    SCRIPT_INITIALIZED = 1
    SCRIPT_READY = 2
    SCRIPT_EXECUTING = 3
    SCRIPT_PAUSED = 4
    SCRIPT_EXCEPTION = 5
    SCRIPT_TERMINATED = 6

@dataclass
class ScriptFunction:
    """脚本函数信息 - 基于IDA分析"""
    address: int
    name: str
    description: str
    parameters: List[str]
    return_type: str

class InstructionDecoder:
    """基于IDA真实Script_EngineExecute函数分析的指令解码器"""
    
    # 基于Script_EngineExecute函数的精确指令定义
    INSTRUCTIONS = {
        # 栈操作指令 (0x00-0x0B)
        0x00: ("栈指针增加", "H", 6, "stackPtr += v8; codePtr += 6"),
        0x01: ("栈指针减少", "H", 6, "stackPtr -= v9; codePtr += 6"),
        0x02: ("压入常量", "I", 8, "*(--stackPtr) = v10; codePtr += 8"),
        0x03: ("取内存值", "", 4, "*stackPtr = *(_DWORD *)*stackPtr; codePtr += 4"),
        0x04: ("加载局部变量", "h", 6, "*(--stackPtr) = *(stackBase - v11); codePtr += 6"),
        0x05: ("存储到引用", "", 4, "*v12 = v13; ++stackPtr; codePtr += 4"),
        0x06: ("存储到引用并弹出", "", 4, "*v14 = v15; stackPtr += 2; codePtr += 4"),
        0x07: ("获取局部变量地址", "h", 6, "*(--stackPtr) = stackBase - 4*offset; codePtr += 6"),
        0x08: ("存储值到局部变量", "h", 6, "*(stackBase - v18) = *stackPtr++; codePtr += 6"),
        0x09: ("交换栈顶两个值", "", 4, "swap(*stackPtr, stackPtr[1]); codePtr += 4"),
        0x0A: ("保存栈顶值到临时变量", "", 4, "v143 = *stackPtr; codePtr += 4"),
        0x0B: ("加载临时变量到栈", "", 4, "*(--stackPtr) = v143; codePtr += 4"),
        
        # 控制流指令 (0x0C-0x16)
        0x0C: ("调用子脚本", "I", 8, "Script_GetByteCode + sub_7EE5E0调用"),
        0x0D: ("初始化脚本", "H", 6, "Script_PrepareExecution调用"),
        0x0E: ("跳过代码段", "I", 8, "codePtr += *(_DWORD *)(codePtr + 4) + 8"),
        0x0F: ("条件跳转(假)", "I", 8, "if (!*stackPtr) codePtr += offset"),
        0x10: ("条件跳转(真)", "I", 8, "if (*stackPtr) { ++stackPtr; codePtr += offset + 8; }"),
        0x11: ("逻辑非", "", 4, "*stackPtr = (*stackPtr == 0); codePtr += 4"),
        0x12: ("布尔转换", "", 4, "*stackPtr = (*stackPtr != 0); codePtr += 4"),
        0x13: ("检查负数", "", 4, "*stackPtr = ((*stackPtr & 0x80000000) != 0); codePtr += 4"),
        0x14: ("检查非负数", "", 4, "*stackPtr = ((*stackPtr & 0x80000000) == 0); codePtr += 4"),
        0x15: ("检查正数", "", 4, "*stackPtr = ((int)*stackPtr > 0); codePtr += 4"),
        0x16: ("检查非正数", "", 4, "*stackPtr = ((int)*stackPtr <= 0); codePtr += 4"),
        
        # 算术运算指令 (0x17-0x2A)
        0x17: ("整数加法", "", 4, "*stackPtr = stackPtr[1] + *stackPtr; ++stackPtr; codePtr += 4"),
        0x18: ("整数减法", "", 4, "*stackPtr = stackPtr[1] - *stackPtr; ++stackPtr; codePtr += 4"),
        0x19: ("整数乘法", "", 4, "*stackPtr *= *stackPtr++; codePtr += 4"),
        0x1A: ("整数除法", "", 4, "整数除法运算，检查除零"),
        0x1B: ("整数求余", "", 4, "整数求余运算，检查除零"),
        0x1C: ("整数取负", "", 4, "*stackPtr = -*stackPtr; codePtr += 4"),
        0x1D: ("整数比较", "", 4, "三路比较返回-1/0/1"),
        0x1E: ("整数增加", "", 4, "++*(_DWORD *)*stackPtr; codePtr += 4"),
        0x1F: ("整数减少", "", 4, "--*(_DWORD *)*stackPtr; codePtr += 4"),
        0x20: ("整数到浮点转换", "", 4, "fild + fstp转换"),
        0x21: ("浮点加法", "", 4, "fld + fadd + fstp操作"),
        0x22: ("浮点减法", "", 4, "fld + fsub + fstp操作"),
        0x23: ("浮点乘法", "", 4, "fld + fmul + fstp操作"),
        0x24: ("浮点除法", "", 4, "fld + fdiv + fstp操作，检查除零"),
        0x25: ("浮点模运算", "", 4, "浮点模运算，使用_CIasin_0"),
        0x26: ("浮点取负", "", 4, "fld + fchs + fstp操作"),
        0x27: ("浮点比较", "", 4, "浮点三路比较"),
        0x28: ("浮点增加", "", 4, "浮点数++操作"),
        0x29: ("浮点减少", "", 4, "浮点数--操作"),
        0x2A: ("浮点到整数转换", "", 4, "_ftol转换函数"),
        
        # 位运算指令 (0x2B-0x34)
        0x2B: ("按位取反", "", 4, "*stackPtr = ~*stackPtr; codePtr += 4"),
        0x2C: ("按位与", "", 4, "按位与运算"),
        0x2D: ("按位或", "", 4, "按位或运算"),
        0x2E: ("按位异或", "", 4, "按位异或运算"),
        0x2F: ("左移", "", 4, "左移运算"),
        0x30: ("右移", "", 4, "逻辑右移运算"),
        0x31: ("算术右移", "", 4, "算术右移运算"),
        0x32: ("64位整数到浮点", "", 4, "64位整数转浮点"),
        0x33: ("浮点到整数转换2", "", 4, "同0x2A的_ftol转换"),
        0x34: ("指针比较", "", 4, "指针三路比较"),
        
        # 内存操作指令 (0x35-0x44)
        0x35: ("字节加载", "", 4, "*stackPtr = *(char *)stackPtr; codePtr += 4"),
        0x36: ("短整型加载", "", 4, "*stackPtr = *(__int16 *)stackPtr; codePtr += 4"),
        0x37: ("无符号字节加载", "", 4, "*stackPtr = *(unsigned __int8 *)stackPtr; codePtr += 4"),
        0x38: ("无符号短整型加载", "", 4, "*stackPtr = *(unsigned __int16 *)stackPtr; codePtr += 4"),
        0x39: ("存储字节", "", 4, "字节存储操作"),
        0x3A: ("存储短整型", "", 4, "短整型存储操作"),
        0x3B: ("短整型增加", "", 4, "++*(_WORD *)*stackPtr; codePtr += 4"),
        0x3C: ("字节增加", "", 4, "++*(_BYTE *)*stackPtr; codePtr += 4"),
        0x3D: ("短整型减少", "", 4, "--*(_WORD *)*stackPtr; codePtr += 4"),
        0x3E: ("字节减少", "", 4, "--*(_BYTE *)*stackPtr; codePtr += 4"),
        0x3F: ("压入零", "", 4, "*(--stackPtr) = 0; codePtr += 4"),
        0x40: ("内存复制", "H", 6, "qmemcpy操作，检查空指针"),
        0x41: ("加载全局变量", "I", 8, "全局变量地址加载"),
        0x42: ("压入常量对", "II", 12, "压入两个4字节常量"),
        0x43: ("存储整数对", "", 4, "存储两个整数值"),
        0x44: ("加载整数对", "", 4, "加载两个整数值"),
        
        # 双精度浮点指令 (0x45-0x54)
        0x45: ("双精度取负", "", 4, "双精度浮点取负"),
        0x46: ("双精度增加", "", 4, "双精度浮点++"),
        0x47: ("双精度减少", "", 4, "双精度浮点--"),
        0x48: ("双精度加法", "", 4, "双精度浮点加法"),
        0x49: ("双精度减法", "", 4, "双精度浮点减法"),
        0x4A: ("双精度乘法", "", 4, "双精度浮点乘法"),
        0x4B: ("双精度除法", "", 4, "双精度浮点除法，检查除零"),
        0x4C: ("双精度求余", "", 4, "双精度浮点求余"),
        0x4D: ("交换两对值", "", 4, "交换栈上两对64位值"),
        0x4E: ("双精度比较", "", 4, "双精度浮点三路比较"),
        0x4F: ("双精度到整数转换", "", 4, "_ftol转换"),
        0x50: ("双精度到整数转换2", "", 4, "同0x4F"),
        0x51: ("整数到双精度转换", "", 4, "整数转双精度浮点"),
        0x52: ("浮点到双精度转换", "", 4, "单精度转双精度"),
        0x53: ("双精度到浮点转换", "", 4, "双精度转单精度"),
        0x54: ("加载双精度常量", "Q", 12, "加载8字节双精度常量"),
        
        # 高级操作指令 (0x55-0x7A)
        0x55: ("跳转表", "", 4, "计算跳转表索引并跳转"),
        0x56: ("保存单值寄存器", "", 4, "保存栈顶到执行上下文临时寄存器"),
        0x57: ("保存双值寄存器", "", 4, "保存两个栈值到执行上下文临时寄存器"),
        0x58: ("恢复单值寄存器", "", 4, "恢复执行上下文临时寄存器到栈"),
        0x59: ("恢复双值寄存器", "", 4, "恢复执行上下文两个临时寄存器到栈"),
        0x5A: ("加载字符串", "H", 6, "Script_GetStringTableEntry + String_GetContentFromEntry调用"),
        0x5B: ("条件调用脚本", "I", 8, "条件脚本调用"),
        0x5C: ("条件调用函数", "I", 8, "条件函数调用"),
        0x5D: ("循环跳转", "I", 8, "循环控制跳转"),
        0x5E: ("数组访问", "I", 8, "数组元素访问"),
        0x5F: ("整数比较(立即数)", "I", 8, "与立即数比较，结果写回栈顶"),
        0x60: ("整数比较(有符号立即数)", "I", 8, "与立即数比较，结果写回栈顶"),
        0x61: ("调用原生函数", "I", 8, "Script_ExecuteFunction调用"),
        0x62: ("调用外部脚本", "I", 8, "通过编码ID查找并切换到外部脚本字节码"),
        0x63: ("加载全局变量", "I", 8, "按索引加载全局变量到栈"),
        0x64: ("存储全局变量", "I", 8, "按索引写回栈顶到全局变量"),
        0x65: ("捕获异常", "I", 8, "异常处理"),
        0x66: ("内存分配", "I", 8, "动态内存分配"),
        0x67: ("内存释放", "", 4, "释放分配的内存"),
        0x68: ("字符串连接", "", 4, "字符串连接操作"),
        0x69: ("字符串比较", "", 4, "字符串比较操作"),
        0x6A: ("类型转换", "I", 8, "数据类型转换"),
        0x6B: ("获取类型信息", "", 4, "获取变量类型信息"),
        0x6C: ("调试断点", "", 4, "调试断点指令"),
        0x6D: ("加载资源并回调", "II", 12, "Script_LoadResourceByID并可回调Script_ExecuteFunction"),
        0x6E: ("释放资源", "I", 8, "释放脚本资源句柄"),
        0x6F: ("保存局部到寄存器并清零", "H", 6, "tmp = local[offset]; local[offset] = 0"),
        0x70: ("从寄存器恢复局部", "H", 6, "local[offset] = tmp; tmp = 0"),
        0x71: ("搬运局部到栈槽并清零", "H", 6, "slot[offset] = local[slot[offset]]; local[...] = 0"),
        0x72: ("资源句柄覆盖赋值", "I", 8, "资源句柄覆盖赋值并处理旧资源释放"),
        0x73: ("空指针检查", "", 4, "若栈顶为0则抛出null pointer错误"),
        0x74: ("按地址读取字节", "", 4, "*(uint8*)addr -> 栈顶"),
        0x75: ("按地址读取短整型", "", 4, "*(uint16*)addr -> 栈顶"),
        0x76: ("按索引加载局部值", "H", 6, "slot[offset] = local[slot[offset]]"),
        0x77: ("按索引加载局部地址", "H", 6, "slot[offset] = &local[slot[offset]]"),
        0x78: ("压缩解压", "I", 8, "数据压缩解压"),
        0x79: ("校验和计算", "", 4, "计算数据校验和"),
        0x7A: ("加载资源描述符指针", "I", 8, "arg==-1压入-1，否则压入资源描述符指针")
    }

    def decode_instruction(self, data: bytes, offset: int) -> Optional[Instruction]:
        """解码单条指令，基于真实的Script_EngineExecute实现"""
        if offset >= len(data):
            return None
            
        opcode = data[offset]
        
        if opcode in self.INSTRUCTIONS:
            instr_name, param_format, instr_len, description = self.INSTRUCTIONS[opcode]
            
            # 特殊处理可变长度指令 - 基于IDA分析
            if opcode == 0x0E:  # 跳过代码段: _EBX += *(_DWORD *)(_EBX + 4) + 8
                if offset + 8 <= len(data):
                    skip_offset = struct.unpack('<I', data[offset+4:offset+8])[0]
                    instr_len = skip_offset + 8
                else:
                    instr_len = 8
                    
            elif opcode in [0x0F, 0x10, 0x5B, 0x5C, 0x5D, 0x5E]:  # 条件跳转指令
                # 这些指令在静态分析中使用固定长度8字节
                instr_len = 8
                
            elif opcode == 0x55:  # 跳转表: _EBX += 8 * (_DWORD)v93 + 4
                # 跳转表长度取决于栈顶值，静态分析时无法确定
                # 使用最小长度4字节，实际执行时会动态计算
                instr_len = 4
            
            # 解析参数
            params = []
            param_offset = offset + 1
            
            if param_format:
                for fmt in param_format:
                    if fmt == 'I':  # 4字节无符号整数
                        if param_offset + 4 <= len(data):
                            param_val = struct.unpack("<I", data[param_offset:param_offset+4])[0]
                            params.append(f"0x{param_val:08X}")
                            param_offset += 4
                    elif fmt == 'H':  # 2字节无符号整数
                        if param_offset + 2 <= len(data):
                            param_val = struct.unpack("<H", data[param_offset:param_offset+2])[0]
                            params.append(f"0x{param_val:04X}")
                            param_offset += 2
                    elif fmt == 'h':  # 2字节有符号整数
                        if param_offset + 2 <= len(data):
                            param_val = struct.unpack("<h", data[param_offset:param_offset+2])[0]
                            params.append(f"{param_val}")
                            param_offset += 2
            
            # 确保不会超出文件边界
            actual_len = min(instr_len, len(data) - offset)
            raw_bytes = data[offset:offset + actual_len]
            
            return Instruction(
                offset=offset,
                opcode=opcode,
                name=instr_name,
                params=params,
                length=actual_len,
                raw_bytes=raw_bytes,
                description=description
            )
        else:
            # 未知指令
            return Instruction(
                offset=offset,
                opcode=opcode,
                name="未知指令",
                params=[],
                length=1,
                raw_bytes=data[offset:offset+1] if offset < len(data) else b'',
                description="未识别的操作码"
            )

    def decode_instruction_with_info(self, data: bytes, offset: int, info_analysis: Optional[InfoFileAnalysis] = None) -> Optional[Instruction]:
        """解码指令，如果可能的话使用.info文件中的字符串信息增强解释"""
        instruction = self.decode_instruction(data, offset)
        
        if instruction is None:
            return None
        
        # 特殊处理0x5A字符串加载指令
        if instruction.opcode == 0x5A and info_analysis and info_analysis.is_valid:
            # 从参数中提取字符串索引
            if len(instruction.params) > 0:
                try:
                    # 参数格式为"0x####"，需要转换为整数
                    string_index = int(instruction.params[0], 16)
                    
                    # 从.info文件中获取对应的字符串
                    string_content = None
                    if string_index < len(info_analysis.strings):
                        string_content = info_analysis.strings[string_index].content
                    
                    if string_content:
                        # 增强指令描述
                        enhanced_description = f"加载字符串[{string_index}]: \"{string_content}\""
                        enhanced_params = [f"{instruction.params[0]} (\"{string_content}\")"]
                        
                        return Instruction(
                            offset=instruction.offset,
                            opcode=instruction.opcode,
                            name=instruction.name,
                            params=enhanced_params,
                            length=instruction.length,
                            raw_bytes=instruction.raw_bytes,
                            description=enhanced_description
                        )
                except (ValueError, IndexError):
                    pass
        
        return instruction

    def get_instruction_info(self, opcode: int) -> Optional[Tuple[str, str, int, str]]:
        """获取指令信息"""
        return self.INSTRUCTIONS.get(opcode)

class CSBStructureAnalyzer:
    """CSB文件结构分析器 - 基于IDA分析的真实结构"""
    
    def __init__(self):
        self.decoder = InstructionDecoder()
        self.info_parser = InfoFileParser()
    
    def analyze_file_structure(self, data: bytes) -> Tuple[List[CSBSection], CSBHeader]:
        """分析CSB文件结构，基于CSB分析文档的真实结构"""
        sections = []
        header = None
        
        # 基于CSB分析文档的结构查找
        bytecode_table_pos = self._find_bytecode_table(data)
        resource_table_pos = self._find_resource_table(data)
        string_table_pos = self._find_string_table(data)
        function_table_pos = self._find_function_table(data)
        
        # 构建文件头 - 按照CSB分析文档的格式
        if len(data) >= 16:
            try:
                # 0x00: 文件大小（4字节）
                file_size = struct.unpack("<I", data[0:4])[0]
                
                # 0x04: 执行模式（4字节）
                execution_mode = struct.unpack("<I", data[4:8])[0]
                
                # 0x08: "string" + 4字节索引，引用脚本名称
                script_name_ref = data[8:16] if len(data) >= 16 else b""
                
                header = CSBHeader(
                    file_size=file_size,
                    execution_mode=execution_mode,
                    script_name_ref=script_name_ref,
                    bytecode_table_offset=bytecode_table_pos,
                    resource_table_offset=resource_table_pos,
                    function_table_offset=function_table_pos,
                    string_table_offset=string_table_pos,
                    memory_manager_offset=0,  # 需要进一步分析
                    code_section_offset=0,
                    data_section_offset=0
                )
                
                sections.append(CSBSection("header", 0, 16, "header"))
            except Exception as e:
                print(f"解析CSB头部失败: {e}")
                pass
        
        # 添加各个段
        if bytecode_table_pos != -1:
            size = self._estimate_table_size(data, bytecode_table_pos, 4)
            sections.append(CSBSection("bytecode_table", bytecode_table_pos, size, "bytecode_table"))
        
        if resource_table_pos != -1:
            size = self._estimate_table_size(data, resource_table_pos, 32)  # ResourceDescriptor大小
            sections.append(CSBSection("resource_table", resource_table_pos, size, "resource_table"))
        
        if string_table_pos != -1:
            size = self._estimate_string_section_size(data, string_table_pos)
            sections.append(CSBSection("strings", string_table_pos, size, "strings"))
        
        if function_table_pos != -1:
            size = self._estimate_table_size(data, function_table_pos, 28)  # FunctionDescriptor大小
            sections.append(CSBSection("functions", function_table_pos, size, "functions"))
        
        # 查找代码段（跳过CSB头部）
        code_candidates = self._find_code_sections(data)
        for i, (start, size, confidence) in enumerate(code_candidates):
            if confidence > 0.3 and start >= 16:  # 确保代码段不在头部
                sections.append(CSBSection(f"code_{i}", start, size, "code"))
        
        return sections, header
    
    def _find_bytecode_table(self, data: bytes) -> int:
        """查找字节码表，对应Script对象+76偏移"""
        # 查找指向字节码的指针数组
        for offset in range(0, len(data) - 16, 4):
            try:
                # 检查是否为有效的指针数组
                ptr1 = struct.unpack("<I", data[offset:offset+4])[0]
                ptr2 = struct.unpack("<I", data[offset+4:offset+8])[0]
                
                if (0 < ptr1 < len(data) and 0 < ptr2 < len(data) and
                    abs(ptr2 - ptr1) < 10000):  # 合理的字节码大小
                    return offset
            except:
                continue
        return -1
    
    def _find_resource_table(self, data: bytes) -> int:
        """查找资源表，对应Script对象+100偏移"""
        # 查找资源描述符数组的特征
        for offset in range(0, len(data) - 32, 4):
            if self._is_resource_descriptor(data, offset):
                return offset
        return -1
    
    def _find_string_table(self, data: bytes) -> int:
        """查找字符串表 - 基于PAL4引擎的CSB字符串处理机制"""
        # 首先在0x10位置查找"string"标识符
        if len(data) > 0x16 and data[0x10:0x16] == b"string":
            return 0x10
        
        # 如果0x10位置没有"string"，在其他位置搜索
        string_pos = data.find(b"string")
        if string_pos != -1:
            return string_pos
        
        # 查找字符串表的其他特征
        for offset in range(0, len(data) - 8, 4):
            if self._is_string_table(data, offset):
                return offset
        return -1
    
    def _find_function_table(self, data: bytes) -> int:
        """查找函数表"""
        # 查找函数名或函数描述符
        newgame_pos = data.find(b"NewGame")
        if newgame_pos != -1:
            # 向前查找可能的函数表
            for offset in range(max(0, newgame_pos - 500), newgame_pos, 4):
                if self._is_function_descriptor(data, offset):
                    return offset
        return -1
    
    def _is_resource_descriptor(self, data: bytes, offset: int) -> bool:
        """检查是否为资源描述符"""
        if offset + 32 > len(data):
            return False
        
        try:
            # 检查资源描述符的特征
            size = struct.unpack("<I", data[offset+20:offset+24])[0]  # offset +20
            allocator_idx = struct.unpack("<I", data[offset+76:offset+80])[0] if offset+80 <= len(data) else 0
            
            return (0 < size < 1000000 and allocator_idx < 100)
        except:
            return False
    
    def _is_string_table(self, data: bytes, offset: int) -> bool:
        """检查是否为字符串表"""
        if offset + 8 > len(data):
            return False
        
        try:
            # 检查字符串长度字段
            str_len = struct.unpack("<I", data[offset:offset+4])[0]
            if 0 < str_len < 1000:
                # 检查后续数据是否为可打印字符
                content = data[offset+4:offset+4+min(str_len, 50)]
                return all(32 <= b <= 126 or b in [0, 9, 10, 13] for b in content)
        except:
            pass
        return False
    
    def _is_function_descriptor(self, data: bytes, offset: int) -> bool:
        """检查是否为函数描述符"""
        if offset + 28 > len(data):
            return False
        
        try:
            # 检查函数描述符的特征 
            param_count = struct.unpack("<I", data[offset+8:offset+12])[0]
            return_type = struct.unpack("<I", data[offset+20:offset+24])[0]
            
            return (param_count < 20 and return_type < 10)
        except:
            return False
    
    def _estimate_table_size(self, data: bytes, start_pos: int, entry_size: int) -> int:
        """估算表的大小"""
        size = entry_size
        pos = start_pos + entry_size
        
        # 检查连续的有效条目
        while pos < len(data) - entry_size:
            if entry_size == 4:  # 指针数组
                try:
                    ptr = struct.unpack("<I", data[pos:pos+4])[0]
                    if not (0 < ptr < len(data)):
                        break
                except:
                    break
            elif entry_size == 32:  # 资源描述符
                if not self._is_resource_descriptor(data, pos):
                    break
            elif entry_size == 28:  # 函数描述符
                if not self._is_function_descriptor(data, pos):
                    break
            
            size += entry_size
            pos += entry_size
            
            # 防止无限循环
            if size > 10000:
                break
        
        return size
    
    def _estimate_string_section_size(self, data: bytes, start_pos: int) -> int:
        """估算字符串段大小"""
        if data[start_pos:start_pos+6] == b"string":
            start_pos += 6
        
        size = 0
        pos = start_pos
        
        while pos < len(data) - 4:
            try:
                str_len = struct.unpack("<I", data[pos:pos+4])[0]
                if str_len == 0 or str_len > 1000:
                    break
                
                # 检查字符串内容
                if pos + 4 + str_len > len(data):
                    break
                
                content = data[pos+4:pos+4+str_len]
                if not all(32 <= b <= 126 or b in [0, 9, 10, 13] for b in content[:min(50, len(content))]):
                    break
                
                size += 4 + str_len
                pos += 4 + str_len
            except:
                break
        
        return max(size, 100)
    
    def _find_code_sections(self, data: bytes) -> List[Tuple[int, int, float]]:
        """查找代码段，基于真实的字节码指令，跳过CSB头部"""
        candidates = []
        
        # 基于字节码表查找代码段，从CSB头部之后开始（跳过前16字节）
        for start in range(16, len(data) - 100, 16):
            confidence = self._evaluate_code_quality(data, start, 500)
            if confidence > 0.2:
                size = self._estimate_code_section_size(data, start)
                candidates.append((start, size, confidence))
        
        return self._merge_adjacent_sections(candidates)
    
    def _evaluate_code_quality(self, data: bytes, start: int, max_length: int) -> float:
        """评估代码质量，基于真实指令集"""
        if start >= len(data):
            return 0.0
        
        valid_count = 0
        total_count = 0
        offset = start
        
        while offset < min(start + max_length, len(data)) and total_count < 100:
            opcode = data[offset]
            total_count += 1
            
            if opcode in self.decoder.INSTRUCTIONS:
                valid_count += 1
                _, _, instr_len, _ = self.decoder.INSTRUCTIONS[opcode]
                
                # 特殊处理动态长度指令
                if opcode == 0x55 and offset + 4 < len(data):
                    jump_count = struct.unpack("<I", data[offset+1:offset+5])[0]
                    if jump_count < 100:  # 合理的跳转表大小
                        instr_len = 4 + 8 * jump_count
                    else:
                        instr_len = 4
                
                offset += instr_len
            else:
                offset += 1
        
        return valid_count / total_count if total_count > 0 else 0.0
    
    def _estimate_code_section_size(self, data: bytes, start: int) -> int:
        """估算代码段大小"""
        offset = start
        instruction_count = 0
        consecutive_unknown = 0
        
        while offset < len(data) and instruction_count < 2000:
            opcode = data[offset]
            
            if opcode in self.decoder.INSTRUCTIONS:
                _, _, instr_len, _ = self.decoder.INSTRUCTIONS[opcode]
                
                # 特殊处理动态长度指令
                if opcode == 0x55 and offset + 4 < len(data):
                    jump_count = struct.unpack("<I", data[offset+1:offset+5])[0]
                    if jump_count < 100:
                        instr_len = 4 + 8 * jump_count
                    else:
                        instr_len = 4
                
                offset += instr_len
                instruction_count += 1
                consecutive_unknown = 0
            else:
                offset += 1
                consecutive_unknown += 1
                
                # 如果连续遇到太多未知指令，可能到达了代码段末尾
                if consecutive_unknown > 30:
                    break
        
        return offset - start
    
    def _merge_adjacent_sections(self, candidates: List[Tuple[int, int, float]]) -> List[Tuple[int, int, float]]:
        """合并相邻的代码段"""
        if not candidates:
            return []
        
        # 按起始位置排序
        candidates.sort(key=lambda x: x[0])
        merged = [candidates[0]]
        
        for start, size, confidence in candidates[1:]:
            last_start, last_size, last_confidence = merged[-1]
            
            # 如果两个段相邻或重叠，合并它们
            if start <= last_start + last_size + 128:
                new_end = max(last_start + last_size, start + size)
                new_confidence = max(last_confidence, confidence)
                merged[-1] = (last_start, new_end - last_start, new_confidence)
            else:
                merged.append((start, size, confidence))
        
        return merged

class CSBParser:
    """完整的CSB文件解析器 - 基于IDA分析的真实结构"""
    
    def __init__(self):
        self.decoder = InstructionDecoder()
        self.analyzer = CSBStructureAnalyzer()
        self.info_parser = InfoFileParser()  # 新增：.info文件解析器
        
        # CSB指令码定义（基于CSB分析文档）
        self.csb_opcodes = {
            0x03: "加载.csb文件",
            0x04: "加载.csb文件，并执行init函数", 
            0x06: "播放视频",
            0x07: "执行函数",
            0x08: "定义函数",
            0x09: "播放音乐",
            0x0A: "定义或执行函数（迷宫初始化）",
            0x0C: "定义或执行函数（场景初始化）"
        }
        
        # 添加已知的关键函数信息
        self.known_functions = {
            0x7EE200: ScriptFunction(
                address=0x7EE200,
                name="Script_ExecuteController",
                description="脚本执行控制器 - 管理脚本的执行流程，支持完整执行和步进调试模式",
                parameters=["Script* script", "double timestamp", "ExecutionMode executionMode"],
                return_type="int"
            ),
            0x7EE7B0: ScriptFunction(
                address=0x7EE7B0,
                name="Script_EngineExecute", 
                description="脚本字节码解释器核心 - 执行123种字节码指令的虚拟机",
                parameters=["Script* script", "double timestamp", "int flags"],
                return_type="void"
            ),
            0x7ED390: ScriptFunction(
                address=0x7ED390,
                name="ScriptStack_Push",
                description="脚本执行栈压入操作 - 将脚本对象加入全局执行栈，支持嵌套调用",
                parameters=["Script* script"],
                return_type="int"
            ),
            0x7ED430: ScriptFunction(
                address=0x7ED430,
                name="ScriptStack_Pop",
                description="脚本执行栈弹出操作 - 从全局执行栈中移除当前脚本对象",
                parameters=[],
                return_type="int"
            ),
            0x7EE480: ScriptFunction(
                address=0x7EE480,
                name="Script_PrepareExecution",
                description="脚本执行准备 - 初始化脚本执行环境和上下文",
                parameters=["Script* script"],
                return_type="void"
            ),
            0x7F3770: ScriptFunction(
                address=0x7F3770,
                name="Script_GetByteCode",
                description="获取字节码 - 从字节码表中获取指定索引的字节码地址",
                parameters=["Script* script", "int index"],
                return_type="void*"
            ),
            0x7F3DE0: ScriptFunction(
                address=0x7F3DE0,
                name="Script_LoadResourceByID",
                description="按ID加载脚本资源 - 从资源表中加载指定ID的资源",
                parameters=["Script* script", "int resourceId"],
                return_type="void*"
            ),
            0x7F9910: ScriptFunction(
                address=0x7F9910,
                name="Script_ExecuteFunction",
                description="执行脚本函数 - 调用脚本中定义的函数",
                parameters=["Script* script", "int functionId"],
                return_type="int"
            )
        }
    
    def detect_file_type(self, data: bytes) -> FileType:
        """检测文件类型"""
        try:
            # 检查是否为十六进制文本
            text_data = data.decode('ascii').strip()
            if all(c in '0123456789abcdefABCDEF\n\r\t ' for c in text_data):
                return FileType.HEX_TEXT
        except UnicodeDecodeError:
            pass
        
        # 检查CSB二进制文件特征
        if len(data) >= 16:
            # 查找典型的CSB标识
            if (b"string" in data[:200] or 
                b"NewGame" in data[:500] or
                b"func" in data[:500] or
                self._has_bytecode_patterns(data)):
                return FileType.CSB_BINARY
        
        return FileType.UNKNOWN
    
    def _has_bytecode_patterns(self, data: bytes) -> bool:
        """检查是否包含字节码模式"""
        # 检查是否包含有效的指令序列
        valid_opcodes = 0
        for i in range(0, min(len(data), 1000)):
            if data[i] in self.decoder.INSTRUCTIONS:
                valid_opcodes += 1
        
        return valid_opcodes > 50  # 如果有足够多的有效操作码
    
    def parse_bytecode_table(self, data: bytes, sections: List[CSBSection]) -> Optional[BytecodeTable]:
        """解析字节码表，对应Script对象+76偏移"""
        bytecode_sections = [s for s in sections if s.type == "bytecode_table"]
        if not bytecode_sections:
            return None
        
        section = bytecode_sections[0]
        entries = []
        
        offset = section.offset
        entry_count = 0
        
        # 读取字节码地址数组
        while offset < section.offset + section.size - 4:
            try:
                ptr = struct.unpack("<I", data[offset:offset+4])[0]
                if 0 < ptr < len(data):
                    entries.append(ptr)
                    entry_count += 1
                    offset += 4
                else:
                    break
            except:
                break
        
        return BytecodeTable(
            table_ptr=section.offset,
            entry_count=entry_count,
            entries=entries
        )
    
    def parse_resources(self, data: bytes, sections: List[CSBSection]) -> List[ResourceDescriptor]:
        """解析资源表，基于ResourceDescriptor结构"""
        resources = []
        
        resource_sections = [s for s in sections if s.type == "resource_table"]
        if not resource_sections:
            return resources
        
        section = resource_sections[0]
        offset = section.offset
        resource_id = 0
        
        while offset < section.offset + section.size - 32:
            try:
                # 解析ResourceDescriptor结构
                if offset + 80 <= len(data):
                    resource_data_offset = struct.unpack("<I", data[offset+48:offset+52])[0]  # +48
                    size = struct.unpack("<I", data[offset+20:offset+24])[0]  # +20
                    allocator_index = struct.unpack("<I", data[offset+76:offset+80])[0]  # +76
                    deallocator_index = 0  # +80偏移需要更多数据
                    
                    if 0 < size < 1000000:  # 合理的资源大小
                        resources.append(ResourceDescriptor(
                            resource_id=resource_id,
                            resource_data_offset=resource_data_offset,
                            size=size,
                            allocator_index=allocator_index,
                            deallocator_index=deallocator_index,
                            flags=0,
                            type_info=0
                        ))
                        resource_id += 1
                
                offset += 32  # ResourceDescriptor的估计大小
            except:
                offset += 4
        
        return resources
    
    def parse_functions(self, data: bytes, sections: List[CSBSection]) -> List[Function]:
        """解析函数定义，基于FunctionDescriptor结构"""
        functions = []
        
        # 查找函数段
        func_sections = [s for s in sections if s.type == "functions"]
        if not func_sections:
            # 如果没有明确的函数段，在整个文件中搜索
            func_sections = [CSBSection("full_file", 0, len(data), "functions")]
        
        for section in func_sections:
            offset = section.offset
            end = offset + section.size
            
            while offset < end - 28:  # FunctionDescriptor最小大小
                # 尝试解析FunctionDescriptor
                if self._try_parse_function_descriptor(data, offset):
                    try:
                        function_ptr = struct.unpack("<I", data[offset:offset+4])[0]  # +0
                        param_offset = struct.unpack("<I", data[offset+4:offset+8])[0]  # +4
                        param_count = struct.unpack("<I", data[offset+8:offset+12])[0]  # +8
                        flags = struct.unpack("<I", data[offset+16:offset+20])[0]  # +16
                        return_type = struct.unpack("<I", data[offset+20:offset+24])[0]  # +20
                        resource_size = struct.unpack("<I", data[offset+24:offset+28])[0]  # +24
                        
                        descriptor = FunctionDescriptor(
                            function_ptr=function_ptr,
                            param_offset=param_offset,
                            param_count=param_count,
                            flags=flags,
                            return_type=return_type,
                            resource_size=resource_size,
                            name=f"func_{len(functions)}"
                        )
                        
                        functions.append(Function(
                            offset=offset,
                            name=descriptor.name,
                            name_length=len(descriptor.name),
                            descriptor=descriptor
                        ))
                        
                        offset += 28
                        continue
                    except:
                        pass
                
                # 尝试查找函数名
                name_len = data[offset]
                if 3 <= name_len <= 64 and offset + name_len + 1 < len(data):
                    try:
                        func_name = data[offset+1:offset+1+name_len].decode('ascii', errors='ignore')
                        
                        # 检查是否为有效的函数名
                        if (func_name.isalnum() or 
                            any(keyword in func_name.lower() for keyword in 
                                ['init', 'func', 'newgame', 'music', 'main', 'start', 'end'])):
                            
                            functions.append(Function(
                                offset=offset,
                                name=func_name,
                                name_length=name_len
                            ))
                            offset += name_len + 1
                            continue
                    except UnicodeDecodeError:
                        pass
                
                offset += 1

        # 回退：部分脚本（如 samples/script.csb）函数表不是28字节描述符，
        # 而是 [u32 id][u32 name_len][name][0][u32 entry_hint] 的紧凑结构。
        if not functions:
            functions = self._parse_compact_function_records(data)

        return functions

    def _parse_compact_function_records(self, data: bytes) -> List[Function]:
        """解析紧凑函数记录，兼容 script.csb 这类函数名结构"""
        results: List[Function] = []
        seen = set()
        offset = 0
        max_len = len(data)

        while offset + 17 < max_len:
            try:
                func_id = struct.unpack("<I", data[offset:offset+4])[0]
                name_len = struct.unpack("<I", data[offset+4:offset+8])[0]
            except Exception:
                offset += 1
                continue

            if not (0 < func_id < 0x10000 and 3 <= name_len <= 64):
                offset += 1
                continue

            name_start = offset + 8
            name_end = name_start + name_len
            if name_end + 5 > max_len:
                offset += 1
                continue

            if data[name_end] != 0:
                offset += 1
                continue

            name_bytes = data[name_start:name_end]
            if not self._looks_like_function_name(name_bytes):
                offset += 1
                continue

            try:
                name = name_bytes.decode("ascii", errors="ignore")
                entry_hint = struct.unpack("<I", data[name_end+1:name_end+5])[0]
            except Exception:
                offset += 1
                continue

            if name.lower() in {"string"}:
                offset += 1
                continue

            descriptor = FunctionDescriptor(
                function_ptr=entry_hint,
                param_offset=0,
                param_count=0,
                flags=0,
                return_type=0,
                resource_size=0,
                name=name
            )

            code_offset = self._pick_code_offset_near_hint(data, entry_hint)
            key = (name, code_offset if code_offset is not None else entry_hint, offset)
            if key not in seen:
                seen.add(key)
                results.append(Function(
                    offset=offset,
                    name=name,
                    name_length=name_len,
                    descriptor=descriptor,
                    code_offset=code_offset,
                    function_id=func_id,
                ))

            offset = name_end + 5

        return results

    def _looks_like_function_name(self, name_bytes: bytes) -> bool:
        """判断字节串是否像函数名（ASCII字母数字下划线）"""
        if not name_bytes:
            return False
        has_alpha = False
        for b in name_bytes:
            is_valid = (
                48 <= b <= 57 or   # 0-9
                65 <= b <= 90 or   # A-Z
                97 <= b <= 122 or  # a-z
                b == 95            # _
            )
            if not is_valid:
                return False
            if 65 <= b <= 90 or 97 <= b <= 122:
                has_alpha = True
        return has_alpha

    def _pick_code_offset_near_hint(self, data: bytes, hint: int) -> Optional[int]:
        """根据hint就近选择可能的代码入口偏移"""
        if not (0 <= hint < len(data)):
            return None

        start = max(16, hint)
        end = min(len(data), start + 256)
        for pos in range(start, end):
            opcode = data[pos]
            if opcode == 0:
                continue
            if opcode in self.decoder.INSTRUCTIONS:
                return pos
        return None
    
    def _try_parse_function_descriptor(self, data: bytes, offset: int) -> bool:
        """尝试解析函数描述符"""
        if offset + 28 > len(data):
            return False
        
        try:
            param_count = struct.unpack("<I", data[offset+8:offset+12])[0]
            return_type = struct.unpack("<I", data[offset+20:offset+24])[0]
            resource_size = struct.unpack("<I", data[offset+24:offset+28])[0]
            
            return (param_count < 20 and return_type < 10 and resource_size < 100000)
        except:
            return False
    
    def parse_strings(self, data: bytes, sections: List[CSBSection]) -> List[StringEntry]:
        """解析字符串表"""
        strings = []
        
        # 查找字符串段
        string_sections = [s for s in sections if s.type == "strings"]
        
        for section in string_sections:
            offset = section.offset
            
            # 跳过"string"标识符
            if data[offset:offset+6] == b"string":
                offset += 6
                
                # 读取字符串表
                while offset < section.offset + section.size - 4:
                    try:
                        # 尝试读取字符串长度
                        str_len = struct.unpack("<I", data[offset:offset+4])[0]
                        if 0 < str_len < 1000 and offset + 4 + str_len < len(data):
                            str_content = _decode_text_candidates(data[offset+4:offset+4+str_len])
                            strings.append(StringEntry(
                                offset=offset,
                                index=len(strings),
                                length=str_len,
                                content=str_content
                            ))
                            offset += 4 + str_len
                        else:
                            offset += 4
                    except:
                        offset += 4
        
        return strings

    def parse_loose_strings_gbk(self, data: bytes) -> List[StringEntry]:
        """宽松扫描 null 终止字符串，兜底提取 GB 系中文文本。"""
        entries: List[StringEntry] = []
        seen: set = set()
        start = 0
        idx = 0
        for i, b in enumerate(data + b"\x00"):
            if b != 0:
                continue
            if i - start >= 4:
                raw = data[start:i]
                text = ""
                for enc in ("gb18030", "gb2312", "utf-8"):
                    try:
                        candidate = raw.decode(enc).strip()
                    except Exception:
                        continue
                    candidate = "".join(ch for ch in candidate if ch.isprintable())
                    if _looks_meaningful_text(candidate):
                        text = candidate
                        break
                if text and _looks_meaningful_text(text):
                    key = (start, text)
                    if key not in seen:
                        seen.add(key)
                        entries.append(
                            StringEntry(
                                offset=start,
                                index=idx,
                                length=len(raw),
                                content=text,
                            )
                        )
                        idx += 1
            start = i + 1
        return entries
    
    def parse_string_table_info(self, data: bytes) -> Optional[StringTableInfo]:
        """解析字符串表详细信息 - 基于PAL4引擎的处理机制"""
        # 首先查找"string"标识符位置
        string_identifier_offset = -1
        
        # 优先检查0x10位置
        if len(data) > 0x16 and data[0x10:0x16] == b"string":
            string_identifier_offset = 0x10
        else:
            # 在其他位置搜索
            string_pos = data.find(b"string")
            if string_pos != -1:
                string_identifier_offset = string_pos
        
        if string_identifier_offset == -1:
            return None
        
        try:
            # 分析padding区域
            padding_start = string_identifier_offset + 6
            padding_end = padding_start
            
            # 动态跳过padding区域（0x00填充）
            while padding_end < len(data) and data[padding_end] == 0x00:
                padding_end += 1
            
            # 找到实际字符串数据开始位置
            actual_strings_start = padding_end
            
            # 解析字符串条目
            entries = []
            string_index_map = {}
            offset = actual_strings_start
            string_id = 0
            
            while offset < len(data) - 4:
                try:
                    # 读取字符串长度
                    str_len = struct.unpack("<I", data[offset:offset+4])[0]
                    
                    # 检查长度是否合理
                    if str_len == 0:
                        # 可能到达字符串表末尾
                        break
                    elif str_len > 1000 or offset + 4 + str_len > len(data):
                        # 长度不合理，可能已经离开字符串表
                        break
                    
                    # 读取字符串内容
                    str_content = data[offset+4:offset+4+str_len]
                    
                    # 验证字符串内容是否合理
                    try:
                        decoded_content = _decode_text_candidates(str_content).rstrip('\x00')
                        # 解码为空，认为不是有效条目
                        if decoded_content:
                            entry = StringEntry(
                                offset=offset,
                                index=string_id,
                                length=str_len,
                                content=decoded_content
                            )
                            entries.append(entry)
                            string_index_map[string_id] = offset
                            string_id += 1
                        else:
                            # 不是有效字符串，可能已经离开字符串表
                            break
                    except Exception:
                        # 解码失败，可能已经离开字符串表
                        break
                    
                    offset += 4 + str_len
                    
                    # 防止无限循环
                    if len(entries) > 1000:
                        break
                        
                except struct.error:
                    break
            
            return StringTableInfo(
                string_identifier_offset=string_identifier_offset,
                padding_start=padding_start,
                padding_end=padding_end,
                actual_strings_start=actual_strings_start,
                string_index_map=string_index_map,
                entries=entries,
                has_valid_structure=len(entries) > 0
            )
            
        except Exception as e:
            print(f"解析字符串表时发生错误: {e}")
            return None
    
    def parse_script_context(self, data: bytes, sections: List[CSBSection]) -> Optional[ScriptContext]:
        """解析脚本执行上下文，基于Script_PrepareExecution分析"""
        # 查找可能的脚本上下文结构
        for section in sections:
            if section.type in ["header", "code"]:
                offset = section.offset
                
                # 尝试解析ScriptContext结构
                if offset + 32 < len(data):
                    try:
                        # 基于IDA分析的偏移量
                        code_ptr = struct.unpack("<I", data[offset+28:offset+32])[0] if offset+32 <= len(data) else 0
                        stack_base = struct.unpack("<I", data[offset+36:offset+40])[0] if offset+40 <= len(data) else 0
                        stack_ptr = struct.unpack("<I", data[offset+80:offset+84])[0] if offset+84 <= len(data) else 0
                        
                        if all(0 < ptr < len(data) for ptr in [code_ptr, stack_base, stack_ptr] if ptr > 0):
                            return ScriptContext(
                                code_ptr=code_ptr,
                                stack_base=stack_base,
                                stack_ptr=stack_ptr,
                                stack_buffer_ptr=0,
                                stack_size=0,
                                variable_stack=0
                            )
                    except:
                        continue
        
        return None
    
    def disassemble_code_sections(self, data: bytes, sections: List[CSBSection], 
                                 max_instructions: int = None, info_analysis: Optional[InfoFileAnalysis] = None) -> List[Instruction]:
        """反汇编代码段，基于真实的字节码指令，跳过CSB头部，支持.info文件增强解码"""
        instructions = []
        
        # 查找代码段，确保跳过CSB头部
        code_sections = [s for s in sections if s.type == "code" and s.offset >= 16]
        if not code_sections:
            # 如果没有明确的代码段，从真正的代码起始位置开始
            code_start = self.find_code_start_offset(data)
            code_sections = [CSBSection("auto_detected_code", code_start, len(data) - code_start, "code")]
        
        total_count = 0
        for section in code_sections:
            if max_instructions and total_count >= max_instructions:
                break
                
            section_instructions = self._disassemble_section(
                data, section.offset, section.size, 
                max_instructions - total_count if max_instructions else None,
                info_analysis  # 传递.info文件分析结果
            )
            instructions.extend(section_instructions)
            total_count += len(section_instructions)

        # 回退策略：如果代码段过短，直接从检测到的代码起点扫描到文件末尾，避免漏掉真实调用路径
        if len(instructions) < 200 and len(data) > 0:
            code_start = self.find_code_start_offset(data)
            fallback_max = max_instructions if max_instructions else None
            instructions = self._disassemble_section(
                data,
                code_start,
                len(data) - code_start,
                fallback_max,
                info_analysis,
            )
        
        return instructions
    
    def _find_likely_code_sections(self, data: bytes) -> List[CSBSection]:
        """查找可能的代码段"""
        sections = []
        
        # 基于启发式规则查找代码段，跳过CSB头部（前16字节）
        candidates = [
            (16, 200),          # CSB头部之后开始
            (32, 500),          # 头部之后
            (128, 800),         # 常见代码起始位置
        ]
        
        # 查找字符串表后的位置
        string_pos = data.find(b"string")
        if string_pos != -1:
            candidates.append((string_pos + 100, 1000))
        
        # 查找函数名附近
        newgame_pos = data.find(b"NewGame")
        if newgame_pos != -1:
            candidates.extend([
                (max(0, newgame_pos - 200), 400),
                (newgame_pos + 50, 500),
            ])
        
        for start, max_size in candidates:
            if start < len(data):
                actual_size = min(max_size, len(data) - start)
                confidence = self.analyzer._evaluate_code_quality(data, start, actual_size)
                if confidence > 0.2:
                    sections.append(CSBSection(f"code_{start}", start, actual_size, "code"))
        
        return sections
    
    def _disassemble_section(self, data: bytes, start: int, size: int, 
                           max_instructions: int = None, info_analysis: Optional[InfoFileAnalysis] = None) -> List[Instruction]:
        """反汇编单个段，智能检测数据段边界，支持.info文件增强解码"""
        instructions = []
        offset = start
        end = min(start + size, len(data))
        count = 0
        consecutive_invalid = 0
        
        while offset < end:
            if max_instructions and count >= max_instructions:
                break
            
            # 使用带有.info文件上下文的指令解码器
            if info_analysis:
                instruction = self.decoder.decode_instruction_with_info(data, offset, info_analysis)
            else:
                instruction = self.decoder.decode_instruction(data, offset)
                
            if not instruction:
                consecutive_invalid += 1
                if consecutive_invalid >= 5:  # 连续5个无效字节，可能是数据段
                    break
                offset += 1
                continue
            
            instructions.append(instruction)
            offset += instruction.length
            count += 1
            consecutive_invalid = 0  # 重置无效计数
        
        return instructions
    
    def _is_likely_data_section(self, data: bytes, offset: int) -> bool:
        """检查是否可能是数据段的开始"""
        if offset >= len(data):
            return True
            
        # 检查连续的无效字节
        invalid_count = 0
        for i in range(offset, min(offset + 8, len(data))):
            byte = data[i]
            if byte > 0x7A or byte == 0xFF:  # 超过最大指令码或填充字节
                invalid_count += 1
            else:
                break
        
        # 如果连续3个以上无效字节，很可能是数据段
        return invalid_count >= 3
    
    def calculate_byte_statistics(self, data: bytes) -> Dict[int, int]:
        """计算字节统计信息"""
        byte_freq = {}
        for byte in data:
            byte_freq[byte] = byte_freq.get(byte, 0) + 1
        return byte_freq
    
    def calculate_analysis_confidence(self, instructions: List[Instruction], 
                                    sections: List[CSBSection]) -> Tuple[float, float]:
        """计算分析置信度"""
        if not instructions:
            return 0.0, 0.0
        
        valid_instructions = [i for i in instructions if i.name != "未知指令"]
        valid_ratio = len(valid_instructions) / len(instructions)
        
        # 基于多个因素计算整体置信度
        confidence_factors = []
        
        # 因素1: 有效指令比例
        confidence_factors.append(valid_ratio)
        
        # 因素2: 是否找到了典型的脚本结构
        has_functions = any(s.type == "functions" for s in sections)
        has_strings = any(s.type == "strings" for s in sections)
        has_bytecode_table = any(s.type == "bytecode_table" for s in sections)
        has_resources = any(s.type == "resource_table" for s in sections)
        
        structure_confidence = (0.3 * has_functions + 0.2 * has_strings + 
                              0.3 * has_bytecode_table + 0.2 * has_resources)
        confidence_factors.append(structure_confidence)
        
        # 因素3: 指令多样性（基于真实的123种指令）
        unique_opcodes = len(set(i.opcode for i in valid_instructions))
        diversity_confidence = min(1.0, unique_opcodes / 123.0)  # 123种真实指令
        confidence_factors.append(diversity_confidence)
        
        # 因素4: 关键指令的存在
        key_opcodes = {0x0C, 0x0D, 0x61, 0x62, 0x6D}  # 调用、初始化、资源加载等
        found_key_opcodes = len(set(i.opcode for i in valid_instructions) & key_opcodes)
        key_confidence = found_key_opcodes / len(key_opcodes)
        confidence_factors.append(key_confidence)
        
        overall_confidence = sum(confidence_factors) / len(confidence_factors)
        
        return valid_ratio, overall_confidence
    
    def parse_script_object(self, data: bytes, offset: int) -> Optional[ScriptObject]:
        """解析Script对象结构"""
        if offset + 64 > len(data):
            return None
        
        try:
            # 解析Script对象的关键字段
            script_data = struct.unpack("<I", data[offset+12:offset+16])[0]
            state = struct.unpack("<I", data[offset+20:offset+24])[0]
            executing = bool(data[offset+24])
            exception_flag = bool(data[offset+25])
            interrupt_flag = bool(data[offset+26])
            execution_level = struct.unpack("<I", data[offset+60:offset+64])[0] if offset+64 <= len(data) else 0
            
            return ScriptObject(
                script_data=script_data,
                state=state,
                executing=executing,
                exception_flag=exception_flag,
                interrupt_flag=interrupt_flag,
                execution_level=execution_level
            )
        except:
            return None
    
    def analyze_script_execution_flow(self, instructions: List[Instruction]) -> Dict[str, Any]:
        """分析脚本执行流程"""
        flow_analysis = {
            "function_calls": [],
            "script_calls": [],
            "resource_loads": [],
            "control_flow": [],
            "execution_patterns": {}
        }
        
        for instr in instructions:
            # 分析函数调用
            if instr.opcode == 0x61:  # 调用脚本函数
                flow_analysis["function_calls"].append({
                    "offset": instr.offset,
                    "function_id": instr.params[0] if instr.params else "unknown"
                })
            
            # 分析子脚本调用
            elif instr.opcode == 0x0C:  # 调用子脚本
                flow_analysis["script_calls"].append({
                    "offset": instr.offset,
                    "script_id": instr.params[0] if instr.params else "unknown"
                })
            
            # 分析资源加载
            elif instr.opcode == 0x6D:  # 加载脚本资源
                flow_analysis["resource_loads"].append({
                    "offset": instr.offset,
                    "resource_id": instr.params[0] if instr.params else "unknown",
                    "resource_type": instr.params[1] if len(instr.params) > 1 else "unknown"
                })
            
            # 分析控制流
            elif instr.opcode in [0x0F, 0x10, 0x5B, 0x5C, 0x5D, 0x5E]:  # 各种跳转指令
                flow_analysis["control_flow"].append({
                    "offset": instr.offset,
                    "type": instr.name,
                    "target": instr.params[0] if instr.params else "unknown"
                })
        
        # 统计执行模式
        flow_analysis["execution_patterns"] = {
            "total_function_calls": len(flow_analysis["function_calls"]),
            "total_script_calls": len(flow_analysis["script_calls"]),
            "total_resource_loads": len(flow_analysis["resource_loads"]),
            "total_jumps": len(flow_analysis["control_flow"]),
            "complexity_score": self._calculate_complexity_score(flow_analysis)
        }
        
        return flow_analysis
    
    def _calculate_complexity_score(self, flow_analysis: Dict[str, Any]) -> float:
        """计算脚本复杂度分数"""
        function_calls = len(flow_analysis["function_calls"])
        script_calls = len(flow_analysis["script_calls"])
        resource_loads = len(flow_analysis["resource_loads"])
        jumps = len(flow_analysis["control_flow"])
        
        # 复杂度计算公式
        complexity = (
            function_calls * 2.0 +      # 函数调用权重较高
            script_calls * 3.0 +        # 子脚本调用权重最高
            resource_loads * 1.5 +      # 资源加载中等权重
            jumps * 1.0                 # 跳转基础权重
        )
        
        return complexity
    
    def get_function_info(self, address: int) -> Optional[ScriptFunction]:
        """获取函数信息"""
        return self.known_functions.get(address)
    
    def find_code_start_offset(self, data: bytes) -> int:
        """查找真正的代码起始位置，基于PAL4引擎机制跳过CSB头部和字符串引用"""
        # CSB头部结构：
        # 0x00-0x03: 文件大小
        # 0x04-0x07: 执行模式  
        # 0x08-0x0F: "string" + 4字节索引
        # 0x10开始: 字符串数据区域（需要动态跳过）
        
        offset = 16  # 跳过基本头部
        
        # 检查0x10位置是否有"string"标识符
        if offset < len(data) and data[offset:offset+6] == b"string":
            offset += 6  # 跳过"string"标识符
            
            # 动态跳过padding区域（0x00填充）
            while offset < len(data) and data[offset] == 0x00:
                offset += 1
            
            # 跳过字符串表部分，寻找代码开始位置
            while offset < len(data) - 4:
                try:
                    # 检查是否为字符串长度字段
                    str_len = struct.unpack("<I", data[offset:offset+4])[0]
                    
                    if 0 < str_len < 1000 and offset + 4 + str_len < len(data):
                        # 这是一个有效的字符串，跳过它
                        str_content = data[offset+4:offset+4+str_len]
                        try:
                            str_content.decode('utf-8', errors='strict')
                            offset += 4 + str_len  # 跳过这个字符串
                            continue
                        except UnicodeDecodeError:
                            # 不是有效字符串，可能到达了字符串表末尾
                            break
                    else:
                        # 长度不合理，可能已经离开字符串表
                        break
                except struct.error:
                    break
        
        # 从当前位置开始寻找第一个有效的指令
        while offset < len(data) - 4:
            opcode = data[offset]
            if opcode in self.decoder.INSTRUCTIONS:
                return offset
            offset += 1
        
        return 16  # 默认返回头部之后
    
    def analyze_csb_opcodes(self, data: bytes) -> List[Dict[str, Any]]:
        """分析CSB文件中的指令码"""
        opcodes_found = []
        
        # 在文件中搜索已知的指令码
        for offset in range(len(data) - 4):
            if offset + 4 <= len(data):
                opcode = struct.unpack("<I", data[offset:offset+4])[0]
                
                if opcode in self.csb_opcodes:
                    # 尝试找到相关的函数名或字符串
                    context = ""
                    
                    # 向后查找可能的函数名
                    for search_offset in range(offset + 4, min(offset + 100, len(data))):
                        try:
                            # 查找可能的字符串
                            if data[search_offset:search_offset+4] == b"func":
                                end_pos = search_offset
                                while end_pos < len(data) and data[end_pos] != 0:
                                    end_pos += 1
                                if end_pos > search_offset:
                                    context = data[search_offset:end_pos].decode('ascii', errors='ignore')
                                    break
                            elif data[search_offset:search_offset+7] == b"NewGame":
                                context = "NewGame"
                                break
                            elif b"_init" in data[search_offset:search_offset+20]:
                                end_pos = search_offset
                                while end_pos < len(data) and data[end_pos] != 0:
                                    end_pos += 1
                                if end_pos > search_offset:
                                    potential_name = data[search_offset:end_pos].decode('ascii', errors='ignore')
                                    if "_init" in potential_name:
                                        context = potential_name
                                        break
                        except:
                            continue
                    
                    opcodes_found.append({
                        "offset": offset,
                        "opcode": opcode,
                        "description": self.csb_opcodes[opcode],
                        "context": context
                    })
        
        return opcodes_found
    
    def parse_file(self, file_path: str) -> CSBAnalysisResult:
        """解析CSB文件并返回完整的分析结果"""
        with open(file_path, 'rb') as f:
            data = f.read()
        
        if not data:
            raise ValueError(f"文件为空: {file_path}")
        
        # 检测文件类型
        file_type = self.detect_file_type(data)
        
        # 如果是16进制文本，先转换
        if file_type == FileType.HEX_TEXT:
            hex_str = data.decode('ascii').strip()
            hex_str = ''.join(hex_str.split())  # 移除所有空白字符
            data = bytes.fromhex(hex_str)
            file_type = FileType.CSB_BINARY
        
        # 新增：查找并解析对应的.info文件
        info_file_analysis = None
        info_file_path = self.info_parser.find_associated_info_file(file_path)
        if info_file_path:
            print(f"找到关联的.info文件: {info_file_path}")
            info_file_analysis = self.info_parser.parse_info_file(info_file_path)
            if info_file_analysis and info_file_analysis.is_valid:
                print(f"成功解析.info文件，包含 {len(info_file_analysis.strings)} 个字符串")
            else:
                print(f".info文件解析失败: {info_file_analysis.error_message if info_file_analysis else '未知错误'}")
        else:
            print("未找到关联的.info文件")
        
        # 分析文件结构
        sections, header = self.analyzer.analyze_file_structure(data)
        
        # 解析各个部分
        bytecode_table = self.parse_bytecode_table(data, sections)
        resources = self.parse_resources(data, sections)
        functions = self.parse_functions(data, sections)
        strings = self.parse_strings(data, sections)
        if not strings:
            strings = self.parse_loose_strings_gbk(data)
        
        # 新增：解析详细的字符串表信息
        string_table_info = self.parse_string_table_info(data)
        
        script_context = self.parse_script_context(data, sections)
        instructions = self.disassemble_code_sections(data, sections, 2000, info_file_analysis)  # 限制指令数量
        
        # 新增：解析Script对象
        script_object = None
        for section in sections:
            if section.type == "header":
                script_object = self.parse_script_object(data, section.offset)
                if script_object:
                    break
        
        # 新增：分析执行流程
        execution_flow = self.analyze_script_execution_flow(instructions)
        
        # 新增：分析CSB指令码
        csb_opcodes = self.analyze_csb_opcodes(data)
        
        # 计算统计信息
        byte_statistics = self.calculate_byte_statistics(data)
        valid_ratio, confidence = self.calculate_analysis_confidence(instructions, sections)
        
        result = CSBAnalysisResult(
            file_path=file_path,
            file_size=len(data),
            file_type=file_type,
            header=header,
            sections=sections,
            functions=functions,
            instructions=instructions,
            strings=strings,
            string_table_info=string_table_info,  # 新增：详细的字符串表信息
            resources=resources,
            bytecode_table=bytecode_table,
            script_context=script_context,
            byte_statistics=byte_statistics,
            valid_instruction_ratio=valid_ratio,
            analysis_confidence=confidence,
            info_file_analysis=info_file_analysis  # 新增：.info文件分析结果
        )
        
        # 添加新的分析结果
        result.script_object = script_object
        result.execution_flow = execution_flow
        result.known_functions = list(self.known_functions.values())
        result.csb_opcodes = csb_opcodes
        
        return result 
