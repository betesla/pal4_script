import sys

def read_binary_file(file_path, num_bytes=256):
    """
    读取二进制文件并以十六进制格式打印内容
    
    参数:
    file_path -- 文件路径
    num_bytes -- 要读取的字节数，默认为256
    """
    try:
        with open(file_path, 'rb') as f:
            # 读取指定字节数
            data = f.read(num_bytes)
            
            # 打印文件头信息
            print(f"文件: {file_path}")
            print(f"读取字节数: {len(data)}")
            print("-" * 60)
            
            # 以16字节为一行打印十六进制数据
            for i in range(0, len(data), 16):
                # 获取当前行的字节
                row_data = data[i:i+16]
                
                # 十六进制格式
                hex_values = ' '.join(f'{b:02X}' for b in row_data)
                
                # ASCII格式 (只显示可打印字符)
                ascii_values = ''.join(chr(b) if 32 <= b <= 126 else '.' for b in row_data)
                
                # 打印地址、十六进制和ASCII格式
                print(f"{i:08X}:  {hex_values:<48}  {ascii_values}")
            
    except FileNotFoundError:
        print(f"错误: 文件 {file_path} 未找到")
    except Exception as e:
        print(f"错误: {e}")

if __name__ == "__main__":
    # 检查命令行参数
    if len(sys.argv) < 2:
        print("用法: python read_binary.py <文件路径> [读取字节数]")
        sys.exit(1)
    
    file_path = sys.argv[1]
    
    # 如果提供了第二个参数，将其作为要读取的字节数
    num_bytes = int(sys.argv[2]) if len(sys.argv) > 2 else 256
    
    read_binary_file(file_path, num_bytes) 