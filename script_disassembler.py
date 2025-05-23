import struct
import sys
import os

# CSB指令码定义（根据分析文档完善）
CSB_COMMANDS = {
    0x03: "加载.csb文件",
    0x04: "加载.csb文件并执行init函数", 
    0x06: "播放视频",
    0x07: "执行函数",
    0x08: "定义函数",
    0x09: "播放音乐", 
    0x0A: "定义或执行函数（迷宫初始化）",
    0x0C: "定义或执行函数（场景初始化）"
}

# 脚本引擎指令定义字典 - 基于真实的Script_EngineExecute函数
SCRIPT_INSTRUCTIONS = {
    0x00: ("栈指针增加", "H", 6),              # case 0: 栈指针 += 2字节参数
    0x01: ("栈指针减少", "H", 6),              # case 1: 栈指针 -= 2字节参数  
    0x02: ("压入常量", "I", 8),                # case 2: 将4字节常量压入栈
    0x03: ("取内存值", "", 4),                 # case 3: *stackPtr = **stackPtr
    0x04: ("加载局部变量", "h", 6),            # case 4: 加载局部变量到栈 (2字节有符号偏移)
    0x05: ("存储到引用", "", 4),               # case 5: 存储到引用地址
    0x06: ("存储到引用并弹出", "", 4),         # case 6: 存储到引用地址并弹出栈
    0x07: ("获取局部变量地址", "h", 6),        # case 7: 获取局部变量地址压栈
    0x08: ("存储值到局部变量", "h", 6),        # case 8: 存储栈顶值到局部变量
    0x09: ("交换栈顶两个值", "", 4),           # case 9: 交换栈顶两个值
    0x0A: ("保存栈顶值到临时变量", "", 4),     # case 10: 保存栈顶值到临时变量
    0x0B: ("加载临时变量到栈", "", 4),         # case 11: 加载临时变量到栈
    0x0C: ("调用子脚本", "I", 8),              # case 12: 调用子脚本
    0x0D: ("初始化脚本", "H", 6),              # case 13: 脚本初始化
    0x0E: ("跳过代码段", "I", 8),              # case 14: 跳过指定字节数的代码
    0x0F: ("条件跳转(假)", "I", 8),            # case 15: 如果栈顶为假则跳转
    0x10: ("条件跳转(真)", "I", 8),            # case 16: 如果栈顶为真则跳转
    0x11: ("逻辑非", "", 4),                   # case 17: 栈顶值逻辑非操作
    0x12: ("布尔转换", "", 4),                 # case 18: 将栈顶值转换为布尔
    0x13: ("检查负数", "", 4),                 # case 19: 检查是否为负数
    0x14: ("检查非负数", "", 4),               # case 20: 检查是否为非负数
    0x15: ("检查正数", "", 4),                 # case 21: 检查是否为正数
    0x16: ("检查非正数", "", 4),               # case 22: 检查是否为非正数
    0x17: ("整数加法", "", 4),                 # case 23: 整数加法
    0x18: ("整数减法", "", 4),                 # case 24: 整数减法
    0x19: ("整数乘法", "", 4),                 # case 25: 整数乘法
    0x1A: ("整数除法", "", 4),                 # case 26: 整数除法
    0x1B: ("整数求余", "", 4),                 # case 27: 整数求余
    0x1C: ("整数取负", "", 4),                 # case 28: 整数取负
    0x1D: ("整数比较", "", 4),                 # case 29: 整数比较 (-1, 0, 1)
    0x1E: ("整数增加", "", 4),                 # case 30: 整数++
    0x1F: ("整数减少", "", 4),                 # case 31: 整数--
    0x20: ("整数到浮点转换", "", 4),           # case 32: 整数转浮点
    0x21: ("浮点加法", "", 4),                 # case 33: 浮点加法
    0x22: ("浮点减法", "", 4),                 # case 34: 浮点减法
    0x23: ("浮点乘法", "", 4),                 # case 35: 浮点乘法
    0x24: ("浮点除法", "", 4),                 # case 36: 浮点除法
    0x25: ("浮点模运算", "", 4),               # case 37: 浮点模运算
    0x26: ("浮点取负", "", 4),                 # case 38: 浮点取负
    0x27: ("浮点比较", "", 4),                 # case 39: 浮点比较
    0x28: ("浮点增加", "", 4),                 # case 40: 浮点++
    0x29: ("浮点减少", "", 4),                 # case 41: 浮点--
    0x2A: ("浮点到整数转换", "", 4),           # case 42: 浮点转整数
    0x2B: ("按位取反", "", 4),                 # case 43: 按位取反
    0x2C: ("按位与", "", 4),                   # case 44: 按位与
    0x2D: ("按位或", "", 4),                   # case 45: 按位或
    0x2E: ("按位异或", "", 4),                 # case 46: 按位异或
    0x2F: ("左移", "", 4),                     # case 47: 左移
    0x30: ("右移", "", 4),                     # case 48: 右移
    0x31: ("算术右移", "", 4),                 # case 49: 算术右移
    0x32: ("64位整数到浮点", "", 4),           # case 50: 64位整数转浮点
    0x33: ("浮点到整数转换", "", 4),           # case 51: 同0x2A
    0x34: ("指针比较", "", 4),                 # case 52: 指针比较
    0x35: ("字节加载", "", 4),                 # case 53: 加载字节值
    0x36: ("短整型加载", "", 4),               # case 54: 加载短整型值
    0x37: ("无符号字节加载", "", 4),           # case 55: 加载无符号字节值
    0x38: ("无符号短整型加载", "", 4),         # case 56: 加载无符号短整型值
    0x39: ("存储字节", "", 4),                 # case 57: 存储字节值
    0x3A: ("存储短整型", "", 4),               # case 58: 存储短整型值
    0x3B: ("短整型增加", "", 4),               # case 59: 短整型++
    0x3C: ("字节增加", "", 4),                 # case 60: 字节++
    0x3D: ("短整型减少", "", 4),               # case 61: 短整型--
    0x3E: ("字节减少", "", 4),                 # case 62: 字节--
    0x3F: ("压入零", "", 4),                   # case 63: 压入0到栈
    0x40: ("内存复制", "H", 6),                # case 64: 内存复制操作
    0x41: ("加载全局变量", "I", 8),            # case 65: 加载全局变量地址
    0x42: ("压入常量对", "II", 12),            # case 66: 压入两个4字节常量
    0x43: ("存储整数对", "", 4),               # case 67: 存储两个整数
    0x44: ("加载整数对", "", 4),               # case 68: 加载两个整数
    0x45: ("双精度取负", "", 4),               # case 69: 双精度浮点取负
    0x46: ("双精度增加", "", 4),               # case 70: 双精度浮点++
    0x47: ("双精度减少", "", 4),               # case 71: 双精度浮点--
    0x48: ("双精度加法", "", 4),               # case 72: 双精度浮点加法
    0x49: ("双精度减法", "", 4),               # case 73: 双精度浮点减法
    0x4A: ("双精度乘法", "", 4),               # case 74: 双精度浮点乘法
    0x4B: ("双精度除法", "", 4),               # case 75: 双精度浮点除法
    0x4C: ("双精度求余", "", 4),               # case 76: 双精度浮点求余
    0x4D: ("交换两对值", "", 4),               # case 77: 交换栈上两对值
    0x4E: ("双精度比较", "", 4),               # case 78: 双精度浮点比较
    0x4F: ("双精度到整数转换", "", 4),         # case 79: 双精度转整数
    0x50: ("双精度到整数转换", "", 4),         # case 80: 同0x4F
    0x51: ("双精度到浮点转换", "", 4),         # case 81: 双精度转单精度
    0x52: ("整数到双精度转换", "", 4),         # case 82: 整数转双精度
    0x53: ("64位整数到双精度", "", 4),         # case 83: 64位整数转双精度
    0x54: ("浮点到双精度转换", "", 4),         # case 84: 单精度转双精度
    0x55: ("多重跳转", "", 4),                 # case 85: 多重跳转表
    0x56: ("设置上下文对象", "", 4),           # case 86: 设置上下文对象
    0x57: ("设置上下文对象对", "", 4),         # case 87: 设置上下文对象对
    0x58: ("获取上下文对象", "", 4),           # case 88: 获取上下文对象
    0x59: ("获取上下文对象对", "", 4),         # case 89: 获取上下文对象对
    0x5A: ("加载字符串", "H", 6),              # case 90: 加载字符串引用
    0x5B: ("条件跳转(负数)", "I", 8),          # case 91: 如果为负数则跳转
    0x5C: ("条件跳转(非负数)", "I", 8),        # case 92: 如果为非负数则跳转
    0x5D: ("条件跳转(正数)", "I", 8),          # case 93: 如果为正数则跳转
    0x5E: ("条件跳转(非正数)", "I", 8),        # case 94: 如果为非正数则跳转
    0x5F: ("与常量比较", "I", 8),              # case 95: 与4字节常量比较
    0x60: ("与常量比较指针", "I", 8),          # case 96: 指针与常量比较
    0x61: ("调用脚本函数", "I", 8),            # case 97: 调用脚本函数
    0x62: ("调用外部函数", "I", 8),            # case 98: 调用外部函数
    0x63: ("加载间接全局变量", "I", 8),        # case 99: 加载间接全局变量
    0x64: ("存储间接全局变量", "I", 8),        # case 100: 存储间接全局变量
    0x65: ("整数加常量", "I", 8),              # case 101: 整数加常量
    0x66: ("整数减常量", "I", 8),              # case 102: 整数减常量
    0x67: ("浮点与常量比较", "I", 8),          # case 103: 浮点与常量比较
    0x68: ("浮点加常量", "I", 8),              # case 104: 浮点加常量
    0x69: ("浮点减常量", "I", 8),              # case 105: 浮点减常量
    0x6A: ("整数乘常量", "I", 8),              # case 106: 整数乘常量
    0x6B: ("浮点乘常量", "I", 8),              # case 107: 浮点乘常量
    0x6C: ("检查脚本暂停或调试点", "", 4),     # case 108: 检查脚本暂停/调试
    0x6D: ("加载脚本资源", "II", 12),          # case 109: 加载脚本资源
    0x6E: ("释放脚本资源", "I", 8),            # case 110: 释放脚本资源
    0x6F: ("异常处理开始", "h", 6),            # case 111: 异常处理开始
    0x70: ("异常处理结束", "h", 6),            # case 112: 异常处理结束
    0x71: ("加载栈变量", "H", 6),              # case 113: 加载栈变量
    0x72: ("加载脚本对象", "I", 8),            # case 114: 加载脚本对象
    0x73: ("检查空指针", "", 4),               # case 115: 检查空指针
    0x74: ("无符号字节值加载", "", 4),         # case 116: 加载无符号字节值
    0x75: ("无符号短整型值加载", "", 4),       # case 117: 加载无符号短整型值
    0x76: ("加载栈变量值", "H", 6),            # case 118: 加载栈变量值
    0x77: ("获取变量地址", "H", 6),            # case 119: 获取变量地址
    0x78: ("交换三个值(1)", "", 4),            # case 120: 交换三个值模式1
    0x79: ("交换三个值(2)", "", 4),            # case 121: 交换三个值模式2
    0x7A: ("获取资源类型ID", "I", 8),          # case 122: 获取资源类型ID
}

class CSBParser:
    def __init__(self):
        self.string_table = []
        self.functions = {}
        
    def parse_csb_header(self, data):
        """解析CSB文件头部"""
        header_info = {}
        
        # 读取文件大小（前8字节）
        if len(data) >= 8:
            file_size = struct.unpack("<Q", data[0:8])[0]
            header_info['file_size'] = file_size
            
        # 读取版本信息（接下来8字节）
        if len(data) >= 16:
            version = struct.unpack("<II", data[8:16])
            header_info['version'] = f"V{version[1]}.{version[0]}"
            
        # 查找"string"标识
        string_marker = b"string"
        string_pos = data.find(string_marker, 16)
        if string_pos != -1:
            header_info['string_marker_pos'] = string_pos
            
        return header_info
        
    def find_functions(self, data):
        """查找并识别函数定义"""
        functions = []
        offset = 0
        
        while offset < len(data) - 10:
            # 查找函数名模式
            if offset + 4 < len(data):
                # 检查是否是函数名长度标记
                name_len = data[offset]
                if 3 <= name_len <= 50 and offset + name_len + 1 < len(data):
                    # 尝试读取函数名
                    try:
                        func_name = data[offset+1:offset+1+name_len].decode('ascii')
                        # 检查是否是有效的函数名（包含_init、func、NewGame等）
                        if ('init' in func_name or 'func' in func_name or 
                            'NewGame' in func_name or 'MUSIC' in func_name):
                            functions.append({
                                'offset': offset,
                                'name': func_name,
                                'name_length': name_len
                            })
                            offset += name_len + 1
                            continue
                    except UnicodeDecodeError:
                        pass
            offset += 1
            
        return functions
        
    def parse_string_reference(self, data, offset):
        """解析字符串引用（4字节索引）"""
        if offset + 4 <= len(data):
            string_index = struct.unpack("<I", data[offset:offset+4])[0]
            return string_index
        return None
        
    def disassemble_instruction_stream(self, data, start_offset, end_offset=None):
        """反汇编指令流"""
        if end_offset is None:
            end_offset = len(data)
            
        instructions = []
        offset = start_offset
        
        while offset < end_offset and offset < len(data):
            instr_offset = offset
            
            if offset >= len(data):
                break
                
            opcode = data[offset]
            offset += 1
            
            if opcode in SCRIPT_INSTRUCTIONS:
                instr_name, param_format, instr_len = SCRIPT_INSTRUCTIONS[opcode]
                
                # 解析参数
                params = []
                param_offset = offset
                
                if param_format:
                    for fmt in param_format:
                        if fmt == 'I':  # 4字节整数
                            if param_offset + 4 <= len(data):
                                param_val = struct.unpack("<I", data[param_offset:param_offset+4])[0]
                                params.append(f"0x{param_val:08X}")
                                param_offset += 4
                        elif fmt == 'H':  # 2字节整数
                            if param_offset + 2 <= len(data):
                                param_val = struct.unpack("<H", data[param_offset:param_offset+2])[0]
                                params.append(f"0x{param_val:04X}")
                                param_offset += 2
                        elif fmt == 'h':  # 2字节有符号整数
                            if param_offset + 2 <= len(data):
                                param_val = struct.unpack("<h", data[param_offset:param_offset+2])[0]
                                params.append(f"{param_val}")
                                param_offset += 2
                
                instructions.append({
                    'offset': instr_offset,
                    'opcode': opcode,
                    'name': instr_name,
                    'params': params,
                    'length': instr_len
                })
                
                # 确保整条指令长度正确
                offset = instr_offset + instr_len
            else:
                # 未知指令，记录并跳过
                instructions.append({
                    'offset': instr_offset,
                    'opcode': opcode,
                    'name': '未知指令',
                    'params': [],
                    'length': 1
                })
                
        return instructions

def detect_file_type(data):
    """检测文件类型"""
    # 检查是否是16进制文本文件
    try:
        text_data = data.decode('ascii').strip()
        if all(c in '0123456789abcdefABCDEF\n\r\t ' for c in text_data):
            return 'hex_text'
    except UnicodeDecodeError:
        pass
    
    # 检查是否是CSB二进制文件
    if b"string" in data[:100]:
        return 'csb_binary'
        
    return 'unknown'

def disassemble_script(filepath):
    """反汇编脚本文件，显示每条指令"""
    try:
        # 读取文件
        with open(filepath, 'rb') as f:
            data = f.read()
        
        if not data:
            print(f"文件为空: {filepath}")
            return
            
        print(f"解析文件: {filepath}")
        print(f"文件大小: {len(data)} 字节")
        
        # 检测文件类型
        file_type = detect_file_type(data)
        print(f"文件类型: {file_type}")
        
        # 如果是16进制文本，先转换为二进制
        if file_type == 'hex_text':
            try:
                hex_str = data.decode('ascii').strip().replace('\n', '').replace('\r', '').replace(' ', '').replace('\t', '')
                data = bytes.fromhex(hex_str)
                print(f"转换后二进制大小: {len(data)} 字节")
            except Exception as e:
                print(f"十六进制转换失败: {e}")
                return
        
        # 显示文件头部的十六进制内容
        print("\n===== 文件头部十六进制内容 =====")
        for i in range(0, min(128, len(data)), 16):
            row = data[i:i+16]
            hex_str = ' '.join(f'{b:02X}' for b in row)
            ascii_str = ''.join(chr(b) if 32 <= b <= 126 else '.' for b in row)
            print(f"{i:04X}:  {hex_str:<48} |{ascii_str}|")
        
        parser = CSBParser()
        
        # 解析CSB文件头
        if file_type == 'csb_binary' or b"string" in data[:100]:
            header = parser.parse_csb_header(data)
            print("\n===== CSB文件头信息 =====")
            for key, value in header.items():
                print(f"{key}: {value}")
                
            # 查找函数
            functions = parser.find_functions(data)
            print(f"\n===== 发现的函数 ({len(functions)}个) =====")
            for func in functions[:10]:  # 只显示前10个
                print(f"偏移量: 0x{func['offset']:06X}, 名称: {func['name']}, 长度: {func['name_length']}")
        
        # 尝试解析指令流
        print("\n===== 指令反汇编 =====")
        print("偏移量  | 操作码 | 指令名称           | 参数")
        print("-" * 70)
        
        # 寻找可能的指令起始位置
        start_offsets = []
        
        # 如果有string标记，从其后开始
        string_pos = data.find(b'string')
        if string_pos != -1:
            start_offsets.append(string_pos + 10)
        
        # 也尝试从文件开头和一些固定偏移开始
        start_offsets.extend([0, 16, 32, 64, 128])
        
        for start_offset in start_offsets:
            if start_offset >= len(data):
                continue
                
            print(f"\n--- 从偏移 0x{start_offset:X} 开始解析 ---")
            
            instructions = parser.disassemble_instruction_stream(data, start_offset)
            
            if instructions:
                valid_count = 0
                for instr in instructions[:20]:  # 只显示前20条
                    if instr['name'] != '未知指令':
                        valid_count += 1
                    params_str = ', '.join(instr['params']) if instr['params'] else ''
                    print(f"0x{instr['offset']:06X} | 0x{instr['opcode']:02X}   | {instr['name'].ljust(25)} | {params_str}")
                
                if valid_count > 5:  # 如果有超过5条有效指令，继续显示
                    if len(instructions) > 20:
                        print(f"... (还有 {len(instructions) - 20} 条指令)")
                    break
            else:
                print("无有效指令")
                
        print("\n===== 统计信息 =====")
        # 统计每种字节的出现频率
        byte_freq = {}
        for byte in data:
            byte_freq[byte] = byte_freq.get(byte, 0) + 1
            
        # 显示最常见的字节值
        common_bytes = sorted(byte_freq.items(), key=lambda x: x[1], reverse=True)[:10]
        print("最常见的字节值:")
        for byte_val, count in common_bytes:
            if byte_val in SCRIPT_INSTRUCTIONS:
                print(f"  0x{byte_val:02X}: {count}次 - {SCRIPT_INSTRUCTIONS[byte_val][0]}")
            else:
                print(f"  0x{byte_val:02X}: {count}次")
    
    except Exception as e:
        import traceback
        print(f"解析错误: {e}")
        print("错误详情:")
        traceback.print_exc()

if __name__ == "__main__":
    if len(sys.argv) > 1:
        script_path = sys.argv[1]
        try:
            disassemble_script(script_path)
        except Exception as e:
            print(f"脚本执行错误: {e}")
            import traceback
            traceback.print_exc()
    else:
        print("用法: python script_disassembler.py <脚本文件路径>")
        print("支持的文件类型:")
        print("  - CSB二进制文件")
        print("  - 16进制文本文件")
        print("  - 混合格式文件")