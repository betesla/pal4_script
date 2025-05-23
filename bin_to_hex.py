#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sys
import os

def binary_to_hex_string(input_file, output_file=None):
    """
    读取二进制文件并将每个字节转换为十六进制字符串表示形式
    """
    # 检查输入文件是否存在
    if not os.path.exists(input_file):
        print(f"错误：文件 '{input_file}' 不存在")
        return False
    
    try:
        # 读取二进制文件
        with open(input_file, 'rb') as f:
            binary_data = f.read()
        
        # 将每个字节转换为两位十六进制字符串
        hex_string = ''
        for byte in binary_data:
            hex_string += f"{byte:02x}"
        
        # 如果指定了输出文件，则写入文件
        if output_file:
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write(hex_string)
            print(f"转换完成！结果已保存到 '{output_file}'")
        else:
            # 否则打印到控制台（可能很长）
            print(hex_string)
        
        return True
    
    except Exception as e:
        print(f"处理文件时出错: {str(e)}")
        return False

def main():
    # 检查命令行参数
    if len(sys.argv) < 2:
        print("用法: python bin_to_hex.py 输入文件 [输出文件]")
        print("示例: python bin_to_hex.py scripts/M01.csb M01_hex.txt")
        return
    
    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else None
    
    binary_to_hex_string(input_file, output_file)

if __name__ == "__main__":
    main() 