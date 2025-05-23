import sys
import struct
import os

def parse_info_file(file_path):
    """解析info文件（字符串表）并返回字符串列表"""
    try:
        with open(file_path, 'rb') as f:
            data = f.read()
            
            print(f"INFO文件大小: {len(data)} 字节")
            
            # 打印文件的十六进制内容（前128字节）
            print("\nINFO文件十六进制内容 (前128字节):")
            for i in range(0, min(128, len(data)), 16):
                row_data = data[i:i+16]
                hex_values = ' '.join(f'{b:02X}' for b in row_data)
                ascii_values = ''.join(chr(b) if 32 <= b <= 126 else '.' for b in row_data)
                print(f"{i:04X}:  {hex_values:<48}  {ascii_values}")
            
            # 尝试提取字符串，多种方法
            # 方法1：以空字符分隔
            strings = []
            current_str = b''
            for byte in data:
                if byte == 0:  # 遇到空字符，表示字符串结束
                    if current_str:  # 如果有内容，则添加到列表
                        try:
                            strings.append(current_str.decode('utf-8', errors='replace'))
                        except:
                            strings.append(current_str.decode('latin-1', errors='replace'))
                        current_str = b''
                else:
                    current_str += bytes([byte])
            
            # 检查最后一个字符串
            if current_str:
                try:
                    strings.append(current_str.decode('utf-8', errors='replace'))
                except:
                    strings.append(current_str.decode('latin-1', errors='replace'))
            
            return strings
    except Exception as e:
        print(f"解析info文件时出错: {e}")
        return []

def parse_csb_header(file_path):
    """解析CSB文件头部信息"""
    try:
        with open(file_path, 'rb') as f:
            # 获取文件大小
            file_stat = os.stat(file_path)
            actual_size = file_stat.st_size
            print(f"CSB文件实际大小: {actual_size} 字节")
            
            # 读取前64字节作为头部
            header_data = f.read(64)
            
            if len(header_data) < 16:
                print(f"CSB文件太小，无法解析头部")
                return None
            
            # 打印头部信息
            print(f"CSB文件头部: {file_path}")
            print("-" * 60)
            
            # 打印完整的头部（十六进制）
            print("头部十六进制数据:")
            for i in range(0, len(header_data), 16):
                row_data = header_data[i:i+16]
                hex_values = ' '.join(f'{b:02X}' for b in row_data)
                ascii_values = ''.join(chr(b) if 32 <= b <= 126 else '.' for b in row_data)
                print(f"{i:04X}:  {hex_values:<48}  {ascii_values}")
            
            # 文件大小（前8字节）
            if len(header_data) >= 8:
                file_size_bytes = header_data[:8]
                try:
                    file_size = struct.unpack("<Q", file_size_bytes)[0]
                    print(f"\n文件大小标记: {file_size} (十六进制: {file_size:X})")
                except:
                    print("\n无法解析文件大小")
            
            # 版本号（接下来的8字节）
            if len(header_data) >= 16:
                version_bytes = header_data[8:16]
                try:
                    version1 = struct.unpack("<I", version_bytes[:4])[0]
                    version2 = struct.unpack("<I", version_bytes[4:8])[0]
                    print(f"版本标记: {version1}.{version2}")
                except:
                    print("无法解析版本号")
            
            # 查找"string"标识
            try:
                # 尝试在头部查找"string"字符串
                string_pos = header_data.find(b'string')
                if string_pos >= 0:
                    print(f"'string'标识位于偏移: 0x{string_pos:X}")
            except:
                pass
            
            return header_data
    except Exception as e:
        print(f"解析CSB头部时出错: {e}")
        return None

def search_strings_in_csb(csb_path, start_offset=0, chunk_size=4096):
    """在CSB文件中搜索可能的字符串"""
    try:
        with open(csb_path, 'rb') as f:
            # 跳到指定偏移
            f.seek(start_offset)
            
            # 读取数据
            data = f.read(chunk_size)
            
            print(f"CSB文件中的字符串 (从偏移 0x{start_offset:X} 开始):")
            print("-" * 60)
            
            # 寻找连续可打印ASCII字符 (至少4个字符)
            i = 0
            found_strings = []
            while i < len(data):
                # 找到一个可打印字符
                if 32 <= data[i] <= 126:
                    start = i
                    # 找到连续的可打印字符
                    while i < len(data) and (32 <= data[i] <= 126 or data[i] == 0):
                        if data[i] == 0:  # 遇到字符串结束符
                            break
                        i += 1
                    
                    # 字符串长度至少为4才记录
                    if i - start >= 4:
                        string_bytes = data[start:i]
                        try:
                            string_text = string_bytes.decode('ascii', errors='replace')
                            offset = start_offset + start
                            found_strings.append((offset, string_text))
                        except:
                            pass
                i += 1
            
            # 打印找到的字符串
            for offset, text in found_strings:
                print(f"偏移 0x{offset:X}: {text}")
                
            return found_strings
    except Exception as e:
        print(f"搜索字符串时出错: {e}")
        return []

def analyze_csb_structure(csb_path):
    """分析CSB文件结构，输出更详细的信息"""
    try:
        with open(csb_path, 'rb') as f:
            # 首先读取文件头
            header_data = f.read(64)
            
            print(f"\n=== CSB文件结构分析: {csb_path} ===")
            print("=" * 60)
            
            # 1. 文件大小
            if len(header_data) >= 8:
                file_size_bytes = header_data[:8]
                try:
                    file_size = struct.unpack("<Q", file_size_bytes)[0]
                    print(f"文件大小标记: {file_size} 字节")
                except:
                    print("无法解析文件大小字段")
            
            # 2. 版本
            if len(header_data) >= 16:
                version_bytes = header_data[8:16]
                try:
                    version1 = struct.unpack("<I", version_bytes[:4])[0]
                    version2 = struct.unpack("<I", version_bytes[4:8])[0]
                    print(f"版本信息: {version1}.{version2}")
                except:
                    print("无法解析版本信息")
            
            # 3. 字符串表信息
            string_marker = header_data.find(b'string')
            if string_marker >= 0:
                print(f"字符串表标识位于偏移: 0x{string_marker:X}")
                
                # 尝试解析字符串表位置信息
                # 基于观察，string标识后面可能有字符串表的偏移或大小信息
                if string_marker + 16 <= len(header_data):
                    potential_offset_bytes = header_data[string_marker+8:string_marker+12]
                    try:
                        potential_offset = struct.unpack("<I", potential_offset_bytes)[0]
                        print(f"可能的字符串表偏移或大小: {potential_offset} (0x{potential_offset:X})")
                    except:
                        pass
            
            # 4. 尝试识别数据段
            # 跳过头部，寻找数据结构的模式
            f.seek(64)  # 假设头部大小为64字节
            
            # 读取一部分数据来分析
            data_segment = f.read(256)
            
            # 在这里可以添加更多的分析逻辑，比如寻找特定的数据模式、指令序列等
            
            # 5. 输出一些十六进制数据，帮助识别模式
            print("\n数据段十六进制内容 (64-256字节):")
            for i in range(0, len(data_segment), 16):
                row_data = data_segment[i:i+16]
                hex_values = ' '.join(f'{b:02X}' for b in row_data)
                ascii_values = ''.join(chr(b) if 32 <= b <= 126 else '.' for b in row_data)
                print(f"{i+64:04X}:  {hex_values:<48}  {ascii_values}")
                
    except Exception as e:
        print(f"分析CSB结构时出错: {e}")

if __name__ == "__main__":
    # 检查命令行参数
    if len(sys.argv) < 2:
        print("用法: python parse_csb.py <csb文件路径> [info文件路径] [--search-strings [开始偏移]] [--analyze]")
        sys.exit(1)
    
    csb_path = sys.argv[1]
    
    # 解析CSB文件头部
    header_data = parse_csb_header(csb_path)
    print("\n")
    
    # 如果有--analyze参数，进行更详细的分析
    if "--analyze" in sys.argv:
        analyze_csb_structure(csb_path)
    
    # 如果提供了info文件路径，解析字符串表
    if len(sys.argv) > 2 and not sys.argv[2].startswith('--'):
        info_path = sys.argv[2]
        strings = parse_info_file(info_path)
        
        if strings:
            print(f"\n字符串表 (来自 {info_path}):")
            print("-" * 60)
            for i, s in enumerate(strings):
                if s.strip():  # 只打印非空字符串
                    print(f"[{i}] {s}")
    
    # 检查是否需要搜索字符串
    if "--search-strings" in sys.argv:
        search_idx = sys.argv.index("--search-strings")
        start_offset = 0
        
        # 检查是否提供了开始偏移
        if len(sys.argv) > search_idx + 1 and sys.argv[search_idx + 1].startswith("0x"):
            start_offset = int(sys.argv[search_idx + 1], 16)
        
        print("\n")
        search_strings_in_csb(csb_path, start_offset) 