#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PAL4 脚本生成器
用于生成测试用的CSB脚本文件

功能特点:
- 高级指令助记符
- 自动地址计算
- 标签和跳转
- 函数定义
- 数据段管理
"""

import struct
from typing import List, Dict, Optional, Any
from dataclasses import dataclass

@dataclass
class Label:
    """标签定义"""
    name: str
    address: int = -1

@dataclass
class Instruction:
    """指令定义"""
    mnemonic: str
    operands: List[Any]
    address: int = -1
    size: int = 0

class ScriptAssembler:
    """脚本汇编器"""
    
    def __init__(self):
        self.instructions: List[Instruction] = []
        self.labels: Dict[str, Label] = {}
        self.data_section: bytearray = bytearray()
        self.string_table: List[str] = []
        self.current_address = 0
        
        # 指令映射表
        self.instruction_map = {
            # 栈操作
            "PUSH": 0x02,      # 压入常量
            "POP": 0x01,       # 弹出 (通过调整栈指针)
            "LOAD_LOCAL": 0x04, # 加载局部变量
            "STORE_LOCAL": 0x08, # 存储局部变量
            "LOAD_MEM": 0x03,   # 取内存值
            "STORE_MEM": 0x05,  # 存储到内存
            "SWAP": 0x09,       # 交换栈顶两值
            "SAVE_TEMP": 0x0A,  # 保存到临时变量
            "LOAD_TEMP": 0x0B,  # 加载临时变量
            
            # 算术运算
            "ADD": 0x17,        # 整数加法
            "SUB": 0x18,        # 整数减法
            "MUL": 0x19,        # 整数乘法
            "DIV": 0x1A,        # 整数除法
            "MOD": 0x1B,        # 整数求余
            "NEG": 0x1C,        # 整数取负
            "CMP": 0x1D,        # 整数比较
            
            # 浮点运算
            "FADD": 0x21,       # 浮点加法
            "FSUB": 0x22,       # 浮点减法
            "FMUL": 0x23,       # 浮点乘法
            "FDIV": 0x24,       # 浮点除法
            "FNEG": 0x26,       # 浮点取负
            "FCMP": 0x27,       # 浮点比较
            
            # 控制流
            "JMP": 0x0E,        # 无条件跳转 (跳过代码段)
            "JZ": 0x0F,         # 条件跳转(假)
            "JNZ": 0x10,        # 条件跳转(真)
            "NOT": 0x11,        # 逻辑非
            "BOOL": 0x12,       # 布尔转换
            
            # 函数调用
            "CALL_SCRIPT": 0x0C,    # 调用子脚本
            "INIT_SCRIPT": 0x0D,    # 初始化脚本
            "CALL_FUNC": 0x61,      # 调用脚本函数
            "CALL_EXT": 0x62,       # 调用外部函数
            
            # 资源操作
            "LOAD_STRING": 0x5A,    # 加载字符串
            "LOAD_RESOURCE": 0x6D,  # 加载脚本资源
            "FREE_RESOURCE": 0x6E,  # 释放脚本资源
            
            # 其他
            "NOP": 0x00,        # 空操作 (栈指针增加0)
            "CHECK_NULL": 0x73, # 检查空指针
        }
    
    def label(self, name: str):
        """定义标签"""
        if name in self.labels:
            raise ValueError(f"标签 {name} 已存在")
        
        label = Label(name, self.current_address)
        self.labels[name] = label
        return self
    
    def emit(self, mnemonic: str, *operands) -> 'ScriptAssembler':
        """发出指令"""
        instruction = Instruction(mnemonic, list(operands), self.current_address)
        self.instructions.append(instruction)
        
        # 计算指令大小
        if mnemonic in self.instruction_map:
            opcode = self.instruction_map[mnemonic]
            instruction.size = self._calculate_instruction_size(opcode, operands)
            self.current_address += instruction.size
        else:
            raise ValueError(f"未知指令: {mnemonic}")
        
        return self
    
    def _calculate_instruction_size(self, opcode: int, operands: tuple) -> int:
        """计算指令大小"""
        base_size = 1  # 操作码
        
        # 根据操作码确定参数大小
        if opcode in [0x02, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x61, 0x62]:  # 需要4字节参数
            base_size += 4 * len(operands)
        elif opcode in [0x04, 0x08, 0x5A]:  # 需要2字节参数
            base_size += 2 * len(operands)
        elif opcode == 0x6D:  # 特殊：加载资源需要8字节参数
            base_size += 8
        
        return base_size
    
    def add_string(self, text: str) -> int:
        """添加字符串到字符串表"""
        string_id = len(self.string_table)
        self.string_table.append(text)
        return string_id
    
    def assemble(self) -> bytes:
        """汇编生成字节码"""
        # 第一遍：解析标签地址
        self._resolve_labels()
        
        # 第二遍：生成字节码
        bytecode = bytearray()
        
        for instruction in self.instructions:
            opcode = self.instruction_map[instruction.mnemonic]
            bytecode.append(opcode)
            
            # 添加操作数
            for operand in instruction.operands:
                if isinstance(operand, str) and operand in self.labels:
                    # 标签引用 - 转换为地址
                    label_addr = self.labels[operand].address
                    bytecode.extend(struct.pack("<I", label_addr))
                elif isinstance(operand, int):
                    # 立即数
                    if opcode in [0x04, 0x08, 0x5A]:  # 2字节参数
                        bytecode.extend(struct.pack("<H", operand & 0xFFFF))
                    else:  # 4字节参数
                        bytecode.extend(struct.pack("<I", operand & 0xFFFFFFFF))
                elif isinstance(operand, float):
                    # 浮点数
                    bytecode.extend(struct.pack("<f", operand))
                else:
                    raise ValueError(f"不支持的操作数类型: {type(operand)}")
        
        return bytes(bytecode)
    
    def _resolve_labels(self):
        """解析标签地址"""
        current_addr = 0
        
        for instruction in self.instructions:
            instruction.address = current_addr
            
            # 更新标签地址
            for label in self.labels.values():
                if label.address == current_addr:
                    label.address = current_addr
            
            current_addr += instruction.size
    
    def generate_csb(self, filename: str):
        """生成CSB文件"""
        with open(filename, "wb") as f:
            # 写入CSB头部
            f.write(b"CSB\x00")  # 魔数
            f.write(struct.pack("<I", 0x00010001))  # 版本
            
            # 写入字符串表
            f.write(b"string\x00\x00")
            for string in self.string_table:
                string_bytes = string.encode('utf-8')
                f.write(struct.pack("<I", len(string_bytes)))
                f.write(string_bytes)
            
            # 写入代码段
            bytecode = self.assemble()
            f.write(bytecode)
        
        print(f"已生成CSB文件: {filename}")

def create_arithmetic_test():
    """创建算术运算测试脚本"""
    assembler = ScriptAssembler()
    
    # 添加字符串
    result_str_id = assembler.add_string("算术运算结果")
    
    # 生成代码
    (assembler
     .emit("PUSH", 15)           # 压入 15
     .emit("PUSH", 7)            # 压入 7
     .emit("ADD")                # 15 + 7 = 22
     .emit("PUSH", 3)            # 压入 3
     .emit("MUL")                # 22 * 3 = 66
     .emit("PUSH", 6)            # 压入 6
     .emit("DIV")                # 66 / 6 = 11
     .emit("LOAD_STRING", result_str_id)  # 加载结果字符串
     .emit("CALL_EXT", 1))       # 调用打印函数
    
    assembler.generate_csb("arithmetic_test.csb")
    return "arithmetic_test.csb"

def create_control_flow_test():
    """创建控制流测试脚本"""
    assembler = ScriptAssembler()
    
    # 添加字符串
    true_str_id = assembler.add_string("条件为真")
    false_str_id = assembler.add_string("条件为假")
    end_str_id = assembler.add_string("程序结束")
    
    # 生成代码
    (assembler
     .emit("PUSH", 10)           # 压入 10
     .emit("PUSH", 5)            # 压入 5
     .emit("CMP")                # 比较 10 和 5
     .emit("PUSH", 0)            # 压入 0
     .emit("CMP")                # 检查比较结果是否大于0
     .emit("JZ", "false_branch") # 如果为假，跳转到false_branch
     
     # true分支
     .emit("LOAD_STRING", true_str_id)
     .emit("CALL_EXT", 1)        # 打印 "条件为真"
     .emit("JMP", "end")         # 跳转到结束
     
     # false分支
     .label("false_branch")
     .emit("LOAD_STRING", false_str_id)
     .emit("CALL_EXT", 1)        # 打印 "条件为假"
     
     # 结束
     .label("end")
     .emit("LOAD_STRING", end_str_id)
     .emit("CALL_EXT", 1))       # 打印 "程序结束"
    
    assembler.generate_csb("control_flow_test.csb")
    return "control_flow_test.csb"

def create_function_test():
    """创建函数调用测试脚本"""
    assembler = ScriptAssembler()
    
    # 添加字符串
    start_str_id = assembler.add_string("开始函数测试")
    calc_str_id = assembler.add_string("计算中...")
    result_str_id = assembler.add_string("函数调用完成")
    
    # 生成代码
    (assembler
     .emit("LOAD_STRING", start_str_id)
     .emit("CALL_EXT", 1)        # 打印开始消息
     
     # 准备函数参数
     .emit("PUSH", 100)          # 参数1
     .emit("PUSH", 25)           # 参数2
     .emit("LOAD_STRING", calc_str_id)
     .emit("CALL_EXT", 1)        # 打印计算消息
     
     # 调用脚本函数 (模拟)
     .emit("CALL_FUNC", 1)       # 调用函数ID=1
     
     .emit("LOAD_STRING", result_str_id)
     .emit("CALL_EXT", 1))       # 打印完成消息
    
    assembler.generate_csb("function_test.csb")
    return "function_test.csb"

def create_loop_test():
    """创建循环测试脚本"""
    assembler = ScriptAssembler()
    
    # 添加字符串
    start_str_id = assembler.add_string("开始循环")
    iter_str_id = assembler.add_string("循环迭代")
    end_str_id = assembler.add_string("循环结束")
    
    # 生成代码
    (assembler
     .emit("LOAD_STRING", start_str_id)
     .emit("CALL_EXT", 1)        # 打印开始消息
     
     .emit("PUSH", 0)            # 循环计数器
     
     # 循环开始
     .label("loop_start")
     .emit("SAVE_TEMP")          # 保存计数器到临时变量
     .emit("LOAD_STRING", iter_str_id)
     .emit("CALL_EXT", 1)        # 打印迭代消息
     
     .emit("LOAD_TEMP")          # 恢复计数器
     .emit("PUSH", 1)            # 压入1
     .emit("ADD")                # 计数器++
     
     .emit("SAVE_TEMP")          # 保存新的计数器值
     .emit("PUSH", 5)            # 循环次数
     .emit("CMP")                # 比较计数器和5
     .emit("PUSH", 0)            # 压入0
     .emit("CMP")                # 检查是否小于0 (即计数器 < 5)
     .emit("JNZ", "loop_start")  # 如果小于5，继续循环
     
     .emit("LOAD_STRING", end_str_id)
     .emit("CALL_EXT", 1))       # 打印结束消息
    
    assembler.generate_csb("loop_test.csb")
    return "loop_test.csb"

def create_complex_script():
    """创建复杂综合测试脚本"""
    assembler = ScriptAssembler()
    
    # 添加字符串
    title_str_id = assembler.add_string("PAL4脚本综合测试")
    math_str_id = assembler.add_string("数学运算测试")
    logic_str_id = assembler.add_string("逻辑判断测试")
    resource_str_id = assembler.add_string("资源管理测试")
    complete_str_id = assembler.add_string("所有测试完成")
    
    # 生成综合测试代码
    (assembler
     # 程序开始
     .emit("LOAD_STRING", title_str_id)
     .emit("CALL_EXT", 1)        # 打印标题
     
     # 数学运算部分
     .emit("LOAD_STRING", math_str_id)
     .emit("CALL_EXT", 1)
     
     .emit("PUSH", 3)            # 计算 3! = 6
     .emit("PUSH", 2)
     .emit("MUL")                # 3 * 2 = 6
     .emit("PUSH", 1)
     .emit("MUL")                # 6 * 1 = 6
     .emit("SAVE_TEMP")          # 保存结果
     
     # 逻辑判断部分
     .emit("LOAD_STRING", logic_str_id)
     .emit("CALL_EXT", 1)
     
     .emit("LOAD_TEMP")          # 恢复阶乘结果
     .emit("PUSH", 5)            # 比较是否大于5
     .emit("CMP")
     .emit("PUSH", 0)
     .emit("CMP")
     .emit("JZ", "skip_branch")  # 如果不大于5，跳过
     
     # 分支：大于5的情况
     .emit("PUSH", 1000)         # 做一些额外计算
     .emit("PUSH", 100)
     .emit("DIV")                # 1000 / 100 = 10
     .emit("CALL_EXT", 5)        # 调用随机数函数
     
     .label("skip_branch")
     
     # 资源管理部分
     .emit("LOAD_STRING", resource_str_id)
     .emit("CALL_EXT", 1)
     
     .emit("LOAD_RESOURCE", 1, 2) # 加载资源 ID=1, 类型=2
     .emit("CHECK_NULL")          # 检查资源是否有效
     .emit("CALL_EXT", 6)         # 调用音乐播放函数
     
     # 程序结束
     .emit("LOAD_STRING", complete_str_id)
     .emit("CALL_EXT", 1))        # 打印完成消息
    
    assembler.generate_csb("complex_test.csb")
    return "complex_test.csb"

def main():
    """主函数"""
    print("PAL4 脚本生成器")
    print("=" * 50)
    
    # 生成各种测试脚本
    scripts = [
        ("算术运算测试", create_arithmetic_test),
        ("控制流测试", create_control_flow_test),
        ("函数调用测试", create_function_test),
        ("循环测试", create_loop_test),
        ("综合测试", create_complex_script),
    ]
    
    generated_files = []
    
    for name, generator in scripts:
        print(f"\n生成 {name}...")
        try:
            filename = generator()
            generated_files.append(filename)
            print(f"✓ 成功生成: {filename}")
        except Exception as e:
            print(f"❌ 生成失败: {e}")
    
    print(f"\n总共生成了 {len(generated_files)} 个测试脚本:")
    for filename in generated_files:
        print(f"  - {filename}")
    
    print(f"\n使用方法:")
    print(f"  python demo_script_simulator.py {generated_files[0]} --debug")
    print(f"  python demo_script_simulator.py {generated_files[-1]} --step")

if __name__ == "__main__":
    main() 