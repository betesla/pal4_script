#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PAL4 脚本模拟执行器
基于IDA Pro真实分析的脚本引擎模拟器

功能特点:
- 完整的虚拟机实现
- 123种字节码指令支持
- Script对象状态管理
- 执行栈和调试支持
- 资源管理模拟
"""

import struct
import math
import sys
import bisect
import re
import json
from pathlib import Path
from typing import List, Dict, Optional, Any, Tuple, Callable
from dataclasses import dataclass, field
from enum import Enum
from .csb_parser import CSBParser, Instruction, ScriptObject, ResourceDescriptor


def _load_native_api_name_map() -> Dict[int, Dict[str, Any]]:
    """直接读取 spec/native_api_map.json，避免包级循环导入。"""
    path = Path(__file__).resolve().parent.parent / "spec" / "native_api_map.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    entries = data if isinstance(data, list) else []
    out: Dict[int, Dict[str, Any]] = {}
    for item in entries:
        if not isinstance(item, dict):
            continue
        fid = item.get("func_id")
        name = item.get("api_name")
        if isinstance(fid, int) and isinstance(name, str) and name:
            out[fid] = item
    return out

class ScriptState(Enum):
    """脚本状态枚举"""
    UNINITIALIZED = 0
    INITIALIZED = 1
    READY = 2
    EXECUTING = 3
    PAUSED = 4
    EXCEPTION = 5
    TERMINATED = 6

class ExecutionMode(Enum):
    """执行模式枚举"""
    FULL = 0        # 完整执行
    STEP = 1        # 步进执行

@dataclass
class VMRegister:
    """虚拟机寄存器"""
    eax: int = 0
    ebx: int = 0
    ecx: int = 0
    edx: int = 0
    esi: int = 0
    edi: int = 0
    esp: int = 0
    ebp: int = 0

@dataclass
class VMStack:
    """虚拟机栈"""
    data: List[int]
    pointer: int
    base: int
    base_pointer: int  # 栈基址指针，用于局部变量访问
    size: int
    
    def __init__(self, size: int = 10000):
        self.size = size
        self.data = [0] * size
        self.pointer = size  # 栈向下增长
        self.base = size
        self.base_pointer = size  # 初始化栈基址指针
    
    def push(self, value: int):
        """压入值到栈"""
        if self.pointer <= 0:
            raise RuntimeError("栈溢出")
        # 确保不会超出数组边界
        if self.pointer - 1 >= self.size:
            print(f"       WARNING: 栈指针越界: {self.pointer} - 1 >= {self.size}，忽略push操作")
            return
        self.pointer -= 1
        self.data[self.pointer] = value
    
    def pop(self) -> int:
        """从栈弹出值"""
        if self.pointer >= self.size:
            # 栈为空时返回0而不是抛出异常，避免执行中断
            return 0
        value = self.data[self.pointer]
        self.pointer += 1
        return value
    
    def peek(self, offset: int = 0) -> int:
        """查看栈顶值"""
        index = self.pointer + offset
        if index < 0 or index >= self.size:
            return 0  # 返回默认值而不是抛出异常
        return self.data[index]
    
    def set_top(self, value: int, offset: int = 0):
        """设置栈顶值"""
        index = self.pointer + offset
        if 0 <= index < self.size:
            self.data[index] = value
    
    def get_local(self, offset: int) -> int:
        """获取局部变量"""
        index = self.base - offset
        if 0 <= index < self.size:
            return self.data[index]
        return 0
    
    def set_local(self, offset: int, value: int):
        """设置局部变量"""
        index = self.base - offset
        if 0 <= index < self.size:
            self.data[index] = value

@dataclass
class ExecutionContext:
    """执行上下文"""
    script_id: int
    code_ptr: int
    stack: VMStack
    registers: VMRegister
    temp_var: int = 0  # 临时变量 (指令0x0A, 0x0B)
    execution_level: int = 0
    interrupted: bool = False
    exception_occurred: bool = False
    call_stack: List[Tuple[int, int]] = field(default_factory=list)  # [(return_pc, prev_base_pointer)]
    reg_tmp1: int = 0
    reg_tmp2: int = 0

@dataclass
class ExternalAPICall:
    """外部API调用记录"""
    index: int
    script_id: int
    offset: int
    func_id: int
    func_name: str
    args_snapshot: List[int]
    args_pretty: List[str]
    inferred_strings: List[str]
    implemented: bool
    source_opcode: int = 0x62
    error: Optional[str] = None


@dataclass
class ScriptFunctionCall:
    """脚本函数调用记录 (opcode 0x61 / 0x6D callback)"""
    index: int
    script_id: int
    offset: int
    func_id: int
    args_snapshot: List[int]
    resolved: bool
    error: Optional[str] = None


@dataclass
class ExternalScriptDispatch:
    """外部脚本分发记录 (opcode 0x62)"""
    index: int
    script_id: int
    offset: int
    encoded_id: int
    dispatched: bool
    fallback_external_api: bool
    error: Optional[str] = None


@dataclass
class ResourceLoadCall:
    """资源加载记录 (opcode 0x6D)"""
    index: int
    script_id: int
    offset: int
    resource_id: int
    callback_func_id: int
    resource_ptr: int
    callback_invoked: bool
    error: Optional[str] = None

class ScriptSimulator:
    """PAL4脚本模拟器"""
    
    def __init__(self):
        self._configure_console_output()
        self.scripts: Dict[int, 'VirtualScript'] = {}
        self.execution_stack: List[ExecutionContext] = []
        self.current_contexts: Dict[int, ExecutionContext] = {}  # 保持每个脚本的执行上下文
        self.current_instruction: Optional[Instruction] = None
        self.global_variables: Dict[str, int] = {}
        self.resources: Dict[int, Any] = {}
        self.memory: Dict[int, int] = {}
        self.heap_allocations: Dict[int, int] = {}
        self._heap_next: int = 0x60000000
        self.external_functions: Dict[int, Callable] = {}
        self.external_function_names: Dict[int, str] = {}
        self.script_functions: Dict[int, Tuple[int, int]] = {}  # 兼容旧路径：当前脚本函数表快照
        self.script_functions_by_script: Dict[int, Dict[int, Tuple[int, int, str]]] = {}
        self.api_call_history: List[ExternalAPICall] = []
        self.script_call_history: List[ScriptFunctionCall] = []
        self.external_dispatch_history: List[ExternalScriptDispatch] = []
        self.resource_load_history: List[ResourceLoadCall] = []
        self.string_heap: Dict[int, str] = {}
        self._string_ptr_base: int = 0x50000000
        self._string_ptr_next: int = self._string_ptr_base
        self.recent_loaded_strings: Dict[int, List[str]] = {}
        self.global_dialogue_cache: Dict[int, List[str]] = {}
        
        # 调试和监控
        self.debug_mode: bool = False
        self.breakpoints: set = set()
        self.instruction_count: int = 0
        self.max_instructions: int = 1000000  # 防止无限循环
        
        # 初始化外部函数
        self._init_external_functions()

    def _configure_console_output(self):
        """确保日志输出在Windows控制台不会因字符编码失败。"""
        try:
            sys.stdout.reconfigure(errors='replace')
        except Exception:
            pass
        try:
            sys.stderr.reconfigure(errors='replace')
        except Exception:
            pass
    
    def _init_external_functions(self):
        """初始化外部函数"""
        self.external_functions = {
            0x01: self._ext_print,
            0x02: self._ext_get_input,
            0x03: self._ext_math_sin,
            0x04: self._ext_math_cos,
            0x05: self._ext_random,
            0x06: self._ext_play_music,
            0x07: self._ext_show_dialog,
            0x08: self._ext_load_map,
            0x09: self._ext_save_game,
            0x0A: self._ext_load_game,
            -19: self._ext_stringbuffer_create_with_cstring,
            -57: self._ext_engine_noop,
            -65: self._ext_engine_noop,
            -110: self._ext_engine_noop,
            -233: self._ext_engine_noop,
            -237: self._ext_engine_noop,
            -238: self._ext_engine_noop,
            -297: self._ext_engine_noop,
        }
        self.external_function_names = {
            0x01: "print",
            0x02: "get_input",
            0x03: "math_sin",
            0x04: "math_cos",
            0x05: "random",
            0x06: "play_music",
            0x07: "show_dialog",
            0x08: "load_map",
            0x09: "save_game",
            0x0A: "load_game",
            -19: "play_video_or_cutscene",
            -41: "set_flag_or_state",
            -57: "native_api_-57",
            -65: "native_api_-65",
            -110: "native_api_-110",
            -233: "native_api_-233",
            -237: "native_api_-237",
            -238: "native_api_-238",
            -297: "native_api_-297",
        }
        # 覆盖默认负ID映射：优先使用 spec/native_api_map.json
        for fid, item in _load_native_api_name_map().items():
            api_name = item.get("api_name")
            if isinstance(api_name, str) and api_name:
                self.external_function_names[fid] = api_name
    
    def load_script(self, script_id: int, csb_file_path: str) -> 'VirtualScript':
        """加载脚本文件"""
        parser = CSBParser()
        result = parser.parse_file(csb_file_path)
        parsed_strings = [s.content for s in result.strings]
        if not parsed_strings and result.info_file_analysis and result.info_file_analysis.is_valid:
            parsed_strings = [s.content for s in result.info_file_analysis.strings]
        
        script = VirtualScript(
            script_id=script_id,
            instructions=result.instructions,
            functions=result.functions,
            strings=parsed_strings,
            resources=result.resources,
            bytecode_table=result.bytecode_table
        )
        try:
            script.raw_data = open(csb_file_path, "rb").read()
        except Exception:
            script.raw_data = b""
        
        self.scripts[script_id] = script
        self._register_script_functions(script_id, script)
        print(f"已加载脚本 {script_id}: {csb_file_path}")
        print(f"  指令数: {len(script.instructions)}")
        print(f"  函数数: {len(script.functions)}")
        print(f"  字符串数: {len(script.strings)}")
        
        return script
    
    def execute_script(self, script_id: int, execution_mode: ExecutionMode = ExecutionMode.FULL,
                      entry_point: int = None) -> int:
        """执行脚本 - 模拟Script_ExecuteController"""
        if script_id not in self.scripts:
            print(f"错误: 脚本 {script_id} 未加载")
            return -1
        
        script = self.scripts[script_id]
        if execution_mode == ExecutionMode.FULL and script.state != ScriptState.EXECUTING:
            self.api_call_history = []
            self.script_call_history = []
            self.external_dispatch_history = []
            self.resource_load_history = []
            self.string_heap = {}
            self._string_ptr_next = self._string_ptr_base
            self.recent_loaded_strings = {}
            self.global_dialogue_cache = {}
        
        # 验证脚本状态 - 允许多种可执行状态
        if script.state not in [ScriptState.INITIALIZED, ScriptState.READY, ScriptState.PAUSED]:
            if script.state == ScriptState.EXECUTING and execution_mode == ExecutionMode.STEP:
                # 单步模式下允许在执行状态继续
                pass
            else:
                print(f"错误: 脚本状态无效 {script.state}")
                return -1
        
        # 设置脚本状态
        if script.state != ScriptState.EXECUTING:
            script.state = ScriptState.READY
        
        # 获取或创建执行上下文
        if script_id in self.current_contexts and script.state == ScriptState.EXECUTING:
            # 使用现有的执行上下文（用于单步调试）
            context = self.current_contexts[script_id]
        else:
            # 确定代码起始位置
            if entry_point is None:
                # 如果没有指定入口点，使用第一条指令的偏移
                if script.instructions:
                    entry_point = script.instructions[0].offset
                else:
                    print("错误: 脚本中没有指令")
                    return -1
            
            # 创建新的执行上下文
            context = ExecutionContext(
                script_id=script_id,
                code_ptr=entry_point,
                stack=VMStack(),
                registers=VMRegister(),
                execution_level=len(self.execution_stack)
            )
            
            # 保存执行上下文
            self.current_contexts[script_id] = context
        
        # 压入执行栈（如果还没有）
        if not self.execution_stack or self.execution_stack[-1].script_id != script_id:
            self.execution_stack.append(context)
        
        script.state = ScriptState.EXECUTING
        
        result = -1
        try:
            if execution_mode == ExecutionMode.FULL:
                # 完整执行模式
                script.executing = True
                result = self._execute_loop(context)
            else:
                # 步进执行模式
                result = self._execute_single_step(context)
            
            return result
            
        except Exception as e:
            print(f"脚本执行异常: {e}")
            script.exception_flag = True
            script.state = ScriptState.EXCEPTION
            return 2  # 异常代码
        
        finally:
            # 清理
            script.executing = False
            script.interrupted = False
            if execution_mode == ExecutionMode.FULL and result == 1 and script.state == ScriptState.EXECUTING:
                script.state = ScriptState.TERMINATED
            if self.execution_stack and self.execution_stack[-1].script_id == script_id:
                self.execution_stack.pop()
            
            # 如果脚本完成或异常，清理上下文
            if script.state in [ScriptState.TERMINATED, ScriptState.EXCEPTION] or execution_mode == ExecutionMode.FULL:
                if script_id in self.current_contexts:
                    del self.current_contexts[script_id]
    
    def _execute_loop(self, context: ExecutionContext) -> int:
        """执行循环 - 模拟Script_EngineExecute的主循环"""
        script = self.scripts[context.script_id]
        
        while (script.state == ScriptState.EXECUTING and 
               not context.interrupted and 
               not context.exception_occurred and
               self.instruction_count < self.max_instructions):
            
            # 检查断点
            if self.debug_mode and context.code_ptr in self.breakpoints:
                print(f"断点命中: 0x{context.code_ptr:X}")
                script.state = ScriptState.PAUSED
                return 0  # 暂停
            
            # 执行单条指令
            result = self._execute_instruction(context)
            if result != 0:
                if result == 1 and script.state == ScriptState.EXECUTING:
                    script.state = ScriptState.TERMINATED
                return result
        
        # 检查结束条件
        if self.instruction_count >= self.max_instructions:
            print("警告: 达到最大指令数限制")
            return 3  # 终止
        
        if script.state == ScriptState.READY:
            return 1  # 成功完成

        if script.state == ScriptState.TERMINATED:
            return 1

        if script.state == ScriptState.EXECUTING and context.code_ptr >= script.code_end:
            script.state = ScriptState.TERMINATED
            return 1
        
        return 0  # 暂停或其他状态
    
    def _execute_single_step(self, context: ExecutionContext) -> int:
        """单步执行"""
        return self._execute_instruction(context)
    
    def _execute_instruction(self, context: ExecutionContext) -> int:
        """执行单条指令 - 模拟真实的字节码解释器"""
        script = self.scripts[context.script_id]
        
        # 查找当前指令
        current_instruction = script.instruction_map.get(context.code_ptr)
        
        if not current_instruction:
            next_index = bisect.bisect_right(script.instruction_offsets, context.code_ptr)
            if next_index < len(script.instruction_offsets):
                next_offset = script.instruction_offsets[next_index]
                print(f"警告: 代码指针落入空洞 0x{context.code_ptr:X}，跳转到下一条指令 0x{next_offset:X}")
                context.code_ptr = next_offset
                return 0
            if context.code_ptr >= script.code_end:
                script.state = ScriptState.TERMINATED
                return 1
            print(f"错误: 无效的代码指针 0x{context.code_ptr:X}")
            script.state = ScriptState.EXCEPTION
            return -1
        
        self.current_instruction = current_instruction
        
        self.instruction_count += 1
        
        if self.debug_mode:
            self._debug_print_instruction(context, current_instruction)
        
        # 执行指令
        try:
            self._execute_opcode(context, current_instruction)
        except Exception as e:
            print(f"指令执行错误 0x{current_instruction.opcode:02X}: {e}")
            context.exception_occurred = True
            script.state = ScriptState.EXCEPTION
            return 2
        
        return 0
    
    def _execute_opcode(self, context: ExecutionContext, instruction: Instruction):
        """执行具体的操作码"""
        opcode = instruction.opcode
        params = instruction.params
        stack = context.stack
        script = self.scripts[context.script_id]
        
        # 栈操作指令 (0x00-0x0B)
        if opcode == 0x00:  # 栈指针增加
            offset = int(params[0], 16) if params else 1
            old_pointer = stack.pointer
            # 限制栈指针不超出合理范围
            new_pointer = stack.pointer + offset
            if new_pointer > stack.size + 1000:  # 允许一些超出但不要太离谱
                print(f"       WARNING: 栈指针增加被限制: {old_pointer} + {offset} → 限制为 {stack.size}")
                stack.pointer = stack.size
            else:
                stack.pointer = new_pointer
            if self.debug_mode:
                print(f"       🔸 栈指针增加: {old_pointer} → {stack.pointer}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x01:  # 栈指针减少
            offset = int(params[0], 16) if params else 1
            old_pointer = stack.pointer
            # 防止栈指针变成负数
            new_pointer = stack.pointer - offset
            if new_pointer < 0:
                print(f"       WARNING: 栈指针减少被限制: {old_pointer} - {offset} → 限制为 0")
                stack.pointer = 0
            else:
                stack.pointer = new_pointer
            if self.debug_mode:
                print(f"       🔸 栈指针减少: {old_pointer} → {stack.pointer}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x02:  # 压入常量
            value = int(params[0], 16) if params else 0
            stack.push(value)
            print(f"       🟡 压入常量: 0x{value:X} ({value})")
            context.code_ptr += instruction.length
            
        elif opcode == 0x03:  # 取内存值 (模拟)
            addr = stack.peek()
            value = self._simulate_memory_read(addr)
            stack.set_top(value)
            print(f"       🔍 内存读取: [0x{addr:X}] → 0x{value:X}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x04:  # 加载局部变量
            offset = int(params[0], 16) if params else 0
            value = stack.get_local(offset)
            stack.push(value)
            print(f"       📥 加载局部变量: offset={offset}, value=0x{value:X}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x05:  # 存储到引用
            if stack.pointer < stack.size:
                addr = stack.pop()
                value = stack.peek()
                self._simulate_memory_write(addr, value)
                stack.pop()
                print(f"       💾 存储到引用: [0x{addr:X}] = 0x{value:X}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x06:  # 弹出栈顶
            if stack.pointer < stack.size:
                value = stack.pop()
                print(f"       ⬆️ 弹出栈顶: 0x{value:X}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x07:  # 获取局部变量地址
            offset = int(params[0]) if params else 0
            local_addr = stack.base_pointer + offset
            stack.push(local_addr)
            print(f"       📍 获取局部变量地址: offset={offset}, addr=0x{local_addr:X}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x08:  # 复制栈顶
            if stack.pointer < stack.size:
                value = stack.peek()
                stack.push(value)
                print(f"       📋 复制栈顶: 0x{value:X}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x09:  # 交换栈顶两元素
            if stack.pointer < stack.size - 1:
                val1 = stack.pop()
                val2 = stack.pop()
                stack.push(val1)
                stack.push(val2)
                print(f"       🔄 交换栈顶: 0x{val2:X} ↔ 0x{val1:X}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x0A:  # 加载临时变量
            stack.push(context.temp_var)
            print(f"       📤 加载临时变量: 0x{context.temp_var:X}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x0B:  # 存储临时变量
            if stack.pointer < stack.size:
                context.temp_var = stack.pop()
                print(f"       📥 存储临时变量: 0x{context.temp_var:X}")
            context.code_ptr += instruction.length
        
        # 控制流指令 (0x0C-0x16)
        elif opcode == 0x0C:  # 调用子脚本
            sub_script_id = int(params[0], 16) if params else 0
            print(f"       🎯 调用子脚本: ID={sub_script_id}")
            self._call_sub_script(context, sub_script_id)
            
        elif opcode == 0x0D:  # 初始化脚本
            script_id = int(params[0], 16) if params else 0
            print(f"       🚀 初始化脚本: ID={script_id}")
            self._prepare_script_execution(script_id)
            context.code_ptr += instruction.length
            
        elif opcode == 0x0E:  # 跳过代码段
            skip_offset = int(params[0], 16) if params else 0
            old_ptr = context.code_ptr
            context.code_ptr += skip_offset + instruction.length
            print(f"       ⏭️ 跳过代码段: 0x{old_ptr:X} → 0x{context.code_ptr:X}")
            
        elif opcode == 0x0F:  # 条件跳转(假)
            offset = int(params[0], 16) if params else 0
            if stack.pointer < stack.size:
                condition = stack.pop()
                if not condition:
                    old_ptr = context.code_ptr
                    context.code_ptr += offset
                    print(f"       ❌ 条件跳转(假): 条件=False, 跳转 0x{old_ptr:X} → 0x{context.code_ptr:X}")
                else:
                    print(f"       ✅ 条件跳转(假): 条件=True, 不跳转")
                    context.code_ptr += instruction.length
            else:
                print(f"       ⚠️ 条件跳转(假): 栈为空，不跳转")
                context.code_ptr += instruction.length
                
        elif opcode == 0x10:  # 条件跳转(真)
            offset = int(params[0], 16) if params else 0
            if stack.pointer < stack.size:
                condition = stack.pop()
                if condition:
                    old_ptr = context.code_ptr
                    context.code_ptr += offset + instruction.length
                    print(f"       ✅ 条件跳转(真): 条件=True, 跳转 0x{old_ptr:X} → 0x{context.code_ptr:X}")
                else:
                    print(f"       ❌ 条件跳转(真): 条件=False, 不跳转")
                    context.code_ptr += instruction.length
            else:
                print(f"       ⚠️ 条件跳转(真): 栈为空，不跳转")
                context.code_ptr += instruction.length
        
        elif opcode == 0x11:  # 逻辑非
            if stack.pointer < stack.size:
                value = stack.pop()
                result = 1 if value == 0 else 0
                stack.push(result)
                print(f"       ❗ 逻辑非: !({value}) = {result}")
            else:
                stack.push(1)
                print(f"       ❗ 逻辑非: 栈空，默认=1")
            context.code_ptr += instruction.length
            
        elif opcode == 0x12:  # 布尔转换
            if stack.pointer < stack.size:
                v = stack.pop()
                result = 1 if v != 0 else 0
                stack.push(result)
                print(f"       🔁 布尔转换: ({v}) -> {result}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x13:  # 检查负数
            if stack.pointer < stack.size:
                v = stack.pop() & 0xFFFFFFFF
                result = 1 if (v & 0x80000000) else 0
                stack.push(result)
                print(f"       🔍 检查负数位: (0x{v:X}) -> {result}")
            context.code_ptr += instruction.length

        elif opcode == 0x14:  # 检查非负数
            if stack.pointer < stack.size:
                v = stack.pop() & 0xFFFFFFFF
                result = 0 if (v & 0x80000000) else 1
                stack.push(result)
                print(f"       🔍 检查非负数位: (0x{v:X}) -> {result}")
            context.code_ptr += instruction.length

        elif opcode == 0x15:  # 检查正数
            if stack.pointer < stack.size:
                v = self._to_signed_32(stack.pop())
                result = 1 if v > 0 else 0
                stack.push(result)
                print(f"       🔍 检查正数: ({v}) -> {result}")
            context.code_ptr += instruction.length

        elif opcode == 0x16:  # 检查非正数
            if stack.pointer < stack.size:
                v = self._to_signed_32(stack.pop())
                result = 1 if v <= 0 else 0
                stack.push(result)
                print(f"       🔍 检查非正数: ({v}) -> {result}")
            context.code_ptr += instruction.length
        
        # 算术运算指令 (0x17-0x20)
        elif opcode == 0x17:  # 整数加法
            if stack.pointer < stack.size - 1:
                val2 = stack.pop()
                val1 = stack.pop()
                result = (val1 + val2) & 0xFFFFFFFF
                stack.push(result)
                print(f"       ➕ 整数加法: {val1} + {val2} = {result}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x18:  # 整数减法
            if stack.pointer < stack.size - 1:
                val2 = stack.pop()
                val1 = stack.pop()
                result = (val1 - val2) & 0xFFFFFFFF
                stack.push(result)
                print(f"       ➖ 整数减法: {val1} - {val2} = {result}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x19:  # 整数乘法
            if stack.pointer < stack.size - 1:
                val2 = stack.pop()
                val1 = stack.pop()
                result = (val1 * val2) & 0xFFFFFFFF
                stack.push(result)
                print(f"       ✖️ 整数乘法: {val1} * {val2} = {result}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x1A:  # 整数除法
            if stack.pointer < stack.size - 1:
                val2 = stack.pop()
                val1 = stack.pop()
                if val2 != 0:
                    result = val1 // val2
                    stack.push(result)
                    print(f"       ➗ 整数除法: {val1} / {val2} = {result}")
                else:
                    stack.push(0)
                    print(f"       ⚠️ 整数除法: {val1} / 0 = 0 (除零错误)")
            context.code_ptr += instruction.length
            
        elif opcode == 0x1B:  # 取模运算
            if stack.pointer < stack.size - 1:
                val2 = stack.pop()
                val1 = stack.pop()
                if val2 != 0:
                    result = val1 % val2
                    stack.push(result)
                    print(f"       🔄 取模运算: {val1} % {val2} = {result}")
                else:
                    stack.push(0)
                    print(f"       ⚠️ 取模运算: {val1} % 0 = 0 (除零错误)")
            context.code_ptr += instruction.length
            
        elif opcode == 0x1C:  # 取负数
            if stack.pointer < stack.size:
                value = stack.pop()
                result = (-value) & 0xFFFFFFFF
                stack.push(result)
                print(f"       ➖ 取负数: -({value}) = {result}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x1D:  # 整数比较
            if stack.pointer < stack.size - 1:
                val2 = stack.pop()
                val1 = stack.pop()
                if val1 < val2:
                    result = -1
                elif val1 > val2:
                    result = 1
                else:
                    result = 0
                stack.push(result)
                print(f"       🔍 整数比较: {val1} vs {val2} = {result}")
            context.code_ptr += instruction.length

        elif opcode == 0x1E:  # 整数增加（按地址）
            if stack.pointer < stack.size:
                addr = stack.peek() & 0xFFFFFFFF
                cur = self._simulate_memory_read(addr)
                self._simulate_memory_write(addr, (cur + 1) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x1F:  # 整数减少（按地址）
            if stack.pointer < stack.size:
                addr = stack.peek() & 0xFFFFFFFF
                cur = self._simulate_memory_read(addr)
                self._simulate_memory_write(addr, (cur - 1) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x20:  # 整数到浮点转换
            if stack.pointer < stack.size:
                int_val = stack.pop()
                float_val = float(int_val)
                float_bits = self._float_to_int(float_val)
                stack.push(float_bits)
                print(f"       🔄 整数转浮点: {int_val} → {float_val} (0x{float_bits:X})")
            context.code_ptr += instruction.length
        
        # 浮点运算指令 (0x21-0x2A)
        elif opcode == 0x21:  # 浮点加法
            if stack.pointer < stack.size - 1:
                val2 = self._int_to_float(stack.pop())
                val1 = self._int_to_float(stack.pop())
                result = self._float_to_int(val1 + val2)
                stack.push(result)
                print(f"       ➕ 浮点加法: {val1:.2f} + {val2:.2f} = {self._int_to_float(result):.2f}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x22:  # 浮点减法
            if stack.pointer < stack.size - 1:
                val2 = self._int_to_float(stack.pop())
                val1 = self._int_to_float(stack.pop())
                result = self._float_to_int(val1 - val2)
                stack.push(result)
                print(f"       ➖ 浮点减法: {val1:.2f} - {val2:.2f} = {self._int_to_float(result):.2f}")
            context.code_ptr += instruction.length
            
        elif opcode == 0x23:  # 浮点乘法
            if stack.pointer < stack.size - 1:
                val2 = self._int_to_float(stack.pop())
                val1 = self._int_to_float(stack.pop())
                result = self._float_to_int(val1 * val2)
                stack.push(result)
                print(f"       ✖️ 浮点乘法: {val1:.2f} * {val2:.2f} = {self._int_to_float(result):.2f}")
            context.code_ptr += instruction.length

        elif opcode == 0x24:  # 浮点除法
            if stack.pointer < stack.size - 1:
                val2 = self._int_to_float(stack.pop())
                val1 = self._int_to_float(stack.pop())
                if val2 != 0.0:
                    result = self._float_to_int(val1 / val2)
                    stack.push(result)
                else:
                    stack.push(0)
            context.code_ptr += instruction.length

        elif opcode == 0x25:  # 浮点模运算
            if stack.pointer < stack.size - 1:
                val2 = self._int_to_float(stack.pop())
                val1 = self._int_to_float(stack.pop())
                if val2 != 0.0:
                    stack.push(self._float_to_int(math.fmod(val1, val2)))
                else:
                    stack.push(0)
            context.code_ptr += instruction.length

        elif opcode == 0x26:  # 浮点取负
            if stack.pointer < stack.size:
                val = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(-val))
            context.code_ptr += instruction.length

        elif opcode == 0x27:  # 浮点比较
            if stack.pointer < stack.size - 1:
                b = self._int_to_float(stack.pop())
                a = self._int_to_float(stack.pop())
                result = -1 if a < b else (1 if a > b else 0)
                stack.push(result & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x28:  # 浮点增加
            if stack.pointer < stack.size:
                addr = stack.peek()
                cur = self._int_to_float(self._simulate_memory_read(addr))
                self._simulate_memory_write(addr, self._float_to_int(cur + 1.0))
            context.code_ptr += instruction.length

        elif opcode == 0x29:  # 浮点减少
            if stack.pointer < stack.size:
                addr = stack.peek()
                cur = self._int_to_float(self._simulate_memory_read(addr))
                self._simulate_memory_write(addr, self._float_to_int(cur - 1.0))
            context.code_ptr += instruction.length

        elif opcode == 0x2A:  # 浮点到整数转换
            if stack.pointer < stack.size:
                val = self._int_to_float(stack.pop())
                stack.push(int(val) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x2B:  # 按位取反
            if stack.pointer < stack.size:
                v = stack.pop() & 0xFFFFFFFF
                stack.push((~v) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x2C:  # 按位与
            if stack.pointer < stack.size - 1:
                b = stack.pop() & 0xFFFFFFFF
                a = stack.pop() & 0xFFFFFFFF
                stack.push((a & b) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x2D:  # 按位或
            if stack.pointer < stack.size - 1:
                b = stack.pop() & 0xFFFFFFFF
                a = stack.pop() & 0xFFFFFFFF
                stack.push((a | b) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x2E:  # 按位异或
            if stack.pointer < stack.size - 1:
                b = stack.pop() & 0xFFFFFFFF
                a = stack.pop() & 0xFFFFFFFF
                stack.push((a ^ b) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x2F:  # 左移
            if stack.pointer < stack.size - 1:
                b = stack.pop() & 0x1F
                a = stack.pop() & 0xFFFFFFFF
                stack.push((a << b) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x30:  # 逻辑右移
            if stack.pointer < stack.size - 1:
                b = stack.pop() & 0x1F
                a = stack.pop() & 0xFFFFFFFF
                stack.push((a >> b) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x31:  # 算术右移
            if stack.pointer < stack.size - 1:
                b = stack.pop() & 0x1F
                a = self._to_signed_32(stack.pop())
                stack.push((a >> b) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x32:  # 64位整数到浮点（简化）
            if stack.pointer < stack.size:
                v = self._to_signed_32(stack.pop())
                stack.push(self._float_to_int(float(v)))
            context.code_ptr += instruction.length

        elif opcode == 0x33:  # 浮点到整数转换2
            if stack.pointer < stack.size:
                v = self._int_to_float(stack.pop())
                stack.push(int(v) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x34:  # 指针比较（三路）
            if stack.pointer < stack.size - 1:
                b = stack.pop() & 0xFFFFFFFF
                a = stack.pop() & 0xFFFFFFFF
                result = -1 if a < b else (1 if a > b else 0)
                stack.push(result & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x35:  # 字节加载（有符号）
            if stack.pointer < stack.size:
                addr = stack.pop() & 0xFFFFFFFF
                raw = self._simulate_memory_read(addr) & 0xFF
                val = raw - 0x100 if raw & 0x80 else raw
                stack.push(val & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x36:  # 短整型加载（模拟）
            if stack.pointer < stack.size:
                addr = stack.pop() & 0xFFFFFFFF
                raw = self._simulate_memory_read(addr) & 0xFFFF
                val = raw - 0x10000 if (raw & 0x8000) else raw
                stack.push(val & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x37:  # 无符号字节加载
            if stack.pointer < stack.size:
                addr = stack.pop() & 0xFFFFFFFF
                stack.push(self._simulate_memory_read(addr) & 0xFF)
            context.code_ptr += instruction.length

        elif opcode == 0x38:  # 无符号短整型加载
            if stack.pointer < stack.size:
                addr = stack.pop() & 0xFFFFFFFF
                stack.push(self._simulate_memory_read(addr) & 0xFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x39:  # 存储字节
            if stack.pointer < stack.size - 1:
                addr = stack.pop() & 0xFFFFFFFF
                value = stack.pop() & 0xFF
                self._simulate_memory_write(addr, value)
            context.code_ptr += instruction.length

        elif opcode == 0x3A:  # 存储短整型
            if stack.pointer < stack.size - 1:
                addr = stack.pop() & 0xFFFFFFFF
                value = stack.pop() & 0xFFFF
                self._simulate_memory_write(addr, value)
            context.code_ptr += instruction.length

        elif opcode == 0x3B:  # 短整型增加
            if stack.pointer < stack.size:
                addr = stack.peek() & 0xFFFFFFFF
                cur = (self._simulate_memory_read(addr) & 0xFFFF)
                self._simulate_memory_write(addr, (cur + 1) & 0xFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x3C:  # 字节增加
            if stack.pointer < stack.size:
                addr = stack.peek() & 0xFFFFFFFF
                cur = (self._simulate_memory_read(addr) & 0xFF)
                self._simulate_memory_write(addr, (cur + 1) & 0xFF)
            context.code_ptr += instruction.length

        elif opcode == 0x3D:  # 短整型减少
            if stack.pointer < stack.size:
                addr = stack.peek() & 0xFFFFFFFF
                cur = (self._simulate_memory_read(addr) & 0xFFFF)
                self._simulate_memory_write(addr, (cur - 1) & 0xFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x3E:  # 字节减少
            if stack.pointer < stack.size:
                addr = stack.peek() & 0xFFFFFFFF
                cur = (self._simulate_memory_read(addr) & 0xFF)
                self._simulate_memory_write(addr, (cur - 1) & 0xFF)
            context.code_ptr += instruction.length

        elif opcode == 0x3F:  # 压入零
            stack.push(0)
            context.code_ptr += instruction.length

        elif opcode == 0x40:  # 内存复制
            size = int(params[0], 16) if params else 0
            if stack.pointer < stack.size - 1 and size > 0:
                src = stack.pop() & 0xFFFFFFFF
                dst = stack.pop() & 0xFFFFFFFF
                for i in range(size):
                    self._simulate_memory_write(dst + i, self._simulate_memory_read(src + i) & 0xFF)
            context.code_ptr += instruction.length

        elif opcode == 0x41:  # 加载全局变量地址
            key = int(params[0], 16) if params else 0
            addr = 0x30000000 + (key & 0xFFFF) * 4
            stack.push(addr)
            context.code_ptr += instruction.length

        elif opcode == 0x42:  # 压入常量对
            a = int(params[0], 16) if params else 0
            b = int(params[1], 16) if len(params) > 1 else 0
            stack.push(a)
            stack.push(b)
            context.code_ptr += instruction.length

        elif opcode == 0x43:  # 存储整数对
            if stack.pointer < stack.size - 2:
                addr = stack.pop() & 0xFFFFFFFF
                v1 = stack.pop() & 0xFFFFFFFF
                v2 = stack.pop() & 0xFFFFFFFF
                self._simulate_memory_write(addr, v1)
                self._simulate_memory_write(addr + 4, v2)
            context.code_ptr += instruction.length

        elif opcode == 0x44:  # 加载整数对
            if stack.pointer < stack.size:
                addr = stack.pop() & 0xFFFFFFFF
                stack.push(self._simulate_memory_read(addr))
                stack.push(self._simulate_memory_read(addr + 4))
            context.code_ptr += instruction.length

        elif opcode == 0x45:  # 双精度取负（简化为单精度位）
            if stack.pointer < stack.size:
                v = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(-v))
            context.code_ptr += instruction.length

        elif opcode == 0x46:  # 双精度增加
            if stack.pointer < stack.size:
                v = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(v + 1.0))
            context.code_ptr += instruction.length

        elif opcode == 0x47:  # 双精度减少
            if stack.pointer < stack.size:
                v = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(v - 1.0))
            context.code_ptr += instruction.length

        elif opcode == 0x48:  # 双精度加法
            if stack.pointer < stack.size - 1:
                b = self._int_to_float(stack.pop())
                a = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(a + b))
            context.code_ptr += instruction.length

        elif opcode == 0x49:  # 双精度减法
            if stack.pointer < stack.size - 1:
                b = self._int_to_float(stack.pop())
                a = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(a - b))
            context.code_ptr += instruction.length

        elif opcode == 0x4A:  # 双精度乘法
            if stack.pointer < stack.size - 1:
                b = self._int_to_float(stack.pop())
                a = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(a * b))
            context.code_ptr += instruction.length

        elif opcode == 0x4B:  # 双精度除法
            if stack.pointer < stack.size - 1:
                b = self._int_to_float(stack.pop())
                a = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(a / b) if b != 0.0 else 0)
            context.code_ptr += instruction.length

        elif opcode == 0x4C:  # 双精度求余
            if stack.pointer < stack.size - 1:
                b = self._int_to_float(stack.pop())
                a = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(math.fmod(a, b)) if b != 0.0 else 0)
            context.code_ptr += instruction.length

        elif opcode == 0x4D:  # 交换两对值
            if stack.pointer < stack.size - 3:
                v1 = stack.pop()
                v2 = stack.pop()
                v3 = stack.pop()
                v4 = stack.pop()
                stack.push(v2)
                stack.push(v1)
                stack.push(v4)
                stack.push(v3)
            context.code_ptr += instruction.length

        elif opcode == 0x4E:  # 双精度比较
            if stack.pointer < stack.size - 1:
                b = self._int_to_float(stack.pop())
                a = self._int_to_float(stack.pop())
                result = -1 if a < b else (1 if a > b else 0)
                stack.push(result & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x4F:  # 双精度到整数转换
            if stack.pointer < stack.size:
                v = self._int_to_float(stack.pop())
                stack.push(int(v) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x50:  # 双精度到整数转换2
            if stack.pointer < stack.size:
                v = self._int_to_float(stack.pop())
                stack.push(int(v) & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x51:  # 整数到双精度转换
            if stack.pointer < stack.size:
                v = self._to_signed_32(stack.pop())
                stack.push(self._float_to_int(float(v)))
            context.code_ptr += instruction.length

        elif opcode == 0x52:  # 浮点到双精度转换
            if stack.pointer < stack.size:
                v = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(float(v)))
            context.code_ptr += instruction.length

        elif opcode == 0x53:  # 双精度到浮点转换
            if stack.pointer < stack.size:
                v = self._int_to_float(stack.pop())
                stack.push(self._float_to_int(v))
            context.code_ptr += instruction.length

        elif opcode == 0x54:  # 加载双精度常量（简化为低32位）
            v = int(params[0], 16) if params else 0
            stack.push(v & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x55:  # 跳转表
            # 原生实现会根据表项重定向；模拟阶段只消费索引并顺序前进。
            _ = stack.pop() if stack.pointer < stack.size else 0
            context.code_ptr += instruction.length
        
        # 高级操作指令 (0x55-0x7A)
        elif opcode == 0x56:  # 保存单值寄存器
            if stack.pointer < stack.size:
                context.reg_tmp1 = stack.peek()
                print(f"       💾 保存临时寄存器1: 0x{context.reg_tmp1:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x57:  # 保存双值寄存器
            if stack.pointer < stack.size:
                context.reg_tmp1 = stack.peek(0)
            if stack.pointer < stack.size - 1:
                context.reg_tmp2 = stack.peek(1)
            print(f"       💾 保存临时寄存器双值: r1=0x{context.reg_tmp1:X} r2=0x{context.reg_tmp2:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x58:  # 恢复单值寄存器
            stack.push(context.reg_tmp1)
            print(f"       📤 恢复临时寄存器1: 0x{context.reg_tmp1:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x59:  # 恢复双值寄存器
            stack.push(context.reg_tmp2)
            stack.push(context.reg_tmp1)
            print(f"       📤 恢复临时寄存器双值: r1=0x{context.reg_tmp1:X} r2=0x{context.reg_tmp2:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x5A:  # 加载字符串
            string_id = int(params[0], 16) if params else 0
            string_value = self._load_string(context.script_id, string_id)
            string_ptr = self._intern_string(string_value)
            stack.push(string_ptr)
            self.recent_loaded_strings.setdefault(context.script_id, []).append(string_value)
            if len(self.recent_loaded_strings[context.script_id]) > 16:
                self.recent_loaded_strings[context.script_id] = self.recent_loaded_strings[context.script_id][-16:]
            print(f"       📝 加载字符串: ID={string_id}, 内容=\"{string_value}\", 指针=0x{string_ptr:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x5B:  # 条件调用脚本
            sub_script_id = int(params[0], 16) if params else 0
            cond = stack.pop() if stack.pointer < stack.size else 0
            if cond:
                self._call_sub_script(context, sub_script_id)
            else:
                context.code_ptr += instruction.length

        elif opcode == 0x5C:  # 条件调用函数
            func_id = int(params[0], 16) if params else 0
            cond = stack.pop() if stack.pointer < stack.size else 0
            if cond:
                self._call_script_function(context, self._to_signed_32(func_id))
            else:
                context.code_ptr += instruction.length

        elif opcode == 0x5D:  # 循环跳转
            offset = int(params[0], 16) if params else 0
            counter = self._to_signed_32(stack.pop()) if stack.pointer < stack.size else 0
            counter -= 1
            stack.push(counter & 0xFFFFFFFF)
            if counter > 0:
                context.code_ptr += offset
            else:
                context.code_ptr += instruction.length

        elif opcode == 0x5E:  # 数组访问
            base = stack.pop() if stack.pointer < stack.size else 0
            index = stack.pop() if stack.pointer < stack.size else 0
            item_size = int(params[0], 16) if params else 4
            stack.push((base + index * item_size) & 0xFFFFFFFF)
            context.code_ptr += instruction.length
            
        elif opcode == 0x61:  # 调用脚本函数
            raw_func_id = int(params[0], 16) if params else 0
            func_id = self._to_signed_32(raw_func_id)
            if func_id < 0:
                print(f"       🎯 调用引擎API: ID={func_id}")
                self._call_external_function(context, func_id, source_opcode=0x61)
                context.code_ptr += instruction.length
            else:
                print(f"       🎯 调用脚本函数: ID={func_id}")
                self._call_script_function(context, func_id)
            
        elif opcode == 0x62:  # 外部分发/外部脚本调用
            encoded_id = int(params[0], 16) if params else 0
            print(f"       🔧 外部分发调用: encoded_id=0x{encoded_id:X}")
            self._dispatch_external_script(context, encoded_id)
            context.code_ptr += instruction.length
            
        elif opcode == 0x6D:  # 加载脚本资源 + 可选回调
            resource_id = int(params[0], 16) if params else 0
            callback_func_id = int(params[1], 16) if len(params) > 1 else 0
            resource_ptr = self._load_script_resource(context.script_id, resource_id, callback_func_id)
            stack.push(resource_ptr)
            callback_invoked = False
            callback_error = None
            if callback_func_id:
                try:
                    self._call_script_function(context, callback_func_id)
                    callback_invoked = True
                except Exception as e:
                    callback_error = str(e)
            self.resource_load_history.append(
                ResourceLoadCall(
                    index=len(self.resource_load_history) + 1,
                    script_id=context.script_id,
                    offset=instruction.offset,
                    resource_id=resource_id,
                    callback_func_id=callback_func_id,
                    resource_ptr=resource_ptr,
                    callback_invoked=callback_invoked,
                    error=callback_error,
                )
            )
            print(
                f"       📦 加载脚本资源: ID={resource_id}, 回调={callback_func_id}, 指针=0x{resource_ptr:X}"
            )
            context.code_ptr += instruction.length

        elif opcode == 0x5F:  # 与立即数比较（无符号）
            imm = int(params[0], 16) if params else 0
            if stack.pointer < stack.size:
                lhs = stack.pop() & 0xFFFFFFFF
                rhs = imm & 0xFFFFFFFF
                result = -1 if lhs < rhs else (1 if lhs > rhs else 0)
                stack.push(result & 0xFFFFFFFF)
                print(f"       🔍 无符号比较: {lhs} vs {rhs} -> {result}")
            context.code_ptr += instruction.length

        elif opcode == 0x60:  # 与立即数比较（有符号）
            imm = int(params[0], 16) if params else 0
            if stack.pointer < stack.size:
                lhs = self._to_signed_32(stack.pop())
                rhs = self._to_signed_32(imm)
                result = -1 if lhs < rhs else (1 if lhs > rhs else 0)
                stack.push(result & 0xFFFFFFFF)
                print(f"       🔍 有符号比较: {lhs} vs {rhs} -> {result}")
            context.code_ptr += instruction.length

        elif opcode == 0x63:  # 加载全局变量
            key = int(params[0], 16) if params else 0
            value = self.global_variables.get(f"g_{key}", 0)
            stack.push(value)
            print(f"       🌐 读取全局变量 g_{key} -> 0x{value:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x64:  # 存储全局变量
            key = int(params[0], 16) if params else 0
            value = stack.pop() if stack.pointer < stack.size else 0
            self.global_variables[f"g_{key}"] = value & 0xFFFFFFFF
            print(f"       🌐 写入全局变量 g_{key} <- 0x{value & 0xFFFFFFFF:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x65:  # 捕获异常（简化）
            _handler = int(params[0], 16) if params else 0
            context.exception_occurred = False
            context.code_ptr += instruction.length

        elif opcode == 0x66:  # 内存分配
            size = int(params[0], 16) if params else 0
            ptr = self._heap_next
            alloc_size = max(4, size)
            self.heap_allocations[ptr] = alloc_size
            self._heap_next += (alloc_size + 3) & ~3
            stack.push(ptr)
            context.code_ptr += instruction.length

        elif opcode == 0x67:  # 内存释放
            ptr = stack.pop() if stack.pointer < stack.size else 0
            self.heap_allocations.pop(ptr, None)
            context.code_ptr += instruction.length

        elif opcode == 0x68:  # 字符串连接
            rhs_ptr = stack.pop() if stack.pointer < stack.size else 0
            lhs_ptr = stack.pop() if stack.pointer < stack.size else 0
            lhs = self.string_heap.get(lhs_ptr, str(lhs_ptr))
            rhs = self.string_heap.get(rhs_ptr, str(rhs_ptr))
            stack.push(self._intern_string(lhs + rhs))
            context.code_ptr += instruction.length

        elif opcode == 0x69:  # 字符串比较
            rhs_ptr = stack.pop() if stack.pointer < stack.size else 0
            lhs_ptr = stack.pop() if stack.pointer < stack.size else 0
            lhs = self.string_heap.get(lhs_ptr, str(lhs_ptr))
            rhs = self.string_heap.get(rhs_ptr, str(rhs_ptr))
            result = -1 if lhs < rhs else (1 if lhs > rhs else 0)
            stack.push(result & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x6A:  # 类型转换（简化）
            target_type = int(params[0], 16) if params else 0
            if stack.pointer < stack.size:
                value = stack.pop()
                if target_type == 0:
                    stack.push(self._to_signed_32(value) & 0xFFFFFFFF)
                elif target_type == 1:
                    stack.push(self._float_to_int(float(self._to_signed_32(value))))
                else:
                    stack.push(value & 0xFFFFFFFF)
            context.code_ptr += instruction.length

        elif opcode == 0x6B:  # 获取类型信息（简化）
            _ = stack.pop() if stack.pointer < stack.size else 0
            stack.push(0)
            context.code_ptr += instruction.length

        elif opcode == 0x6E:  # 释放资源（简化）
            resource_id = int(params[0], 16) if params else 0
            handle_ref = stack.pop() if stack.pointer < stack.size else 0
            # 简化策略：从资源池中清理匹配键；若是全局变量句柄则清零
            if isinstance(handle_ref, int):
                self.global_variables[f"handle_{handle_ref}"] = 0
            stale_keys = [k for k in self.resources.keys() if isinstance(k, tuple) and len(k) >= 2 and k[1] == resource_id]
            for k in stale_keys:
                self.resources.pop(k, None)
            print(f"       🧹 释放资源: id={resource_id}, handle_ref=0x{handle_ref & 0xFFFFFFFF:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x6F:  # 保存局部到临时寄存器并清零
            off = int(params[0], 16) if params else 0
            idx = context.stack.base_pointer - off
            if 0 <= idx < stack.size:
                context.reg_tmp1 = stack.data[idx]
                stack.data[idx] = 0
            else:
                context.reg_tmp1 = 0
            context.reg_tmp2 = 0
            print(f"       💾 保存局部并清零: off={off}, tmp=0x{context.reg_tmp1 & 0xFFFFFFFF:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x70:  # 从临时寄存器恢复局部
            off = int(params[0], 16) if params else 0
            idx = context.stack.base_pointer - off
            if 0 <= idx < stack.size:
                stack.data[idx] = context.reg_tmp1
            print(f"       📥 恢复局部: off={off}, value=0x{context.reg_tmp1 & 0xFFFFFFFF:X}")
            context.reg_tmp1 = 0
            context.code_ptr += instruction.length

        elif opcode == 0x71:  # 搬运局部到栈槽并清零源
            off = int(params[0], 16) if params else 0
            slot_idx = stack.pointer + off
            if 0 <= slot_idx < stack.size:
                local_off = stack.data[slot_idx]
                src_idx = context.stack.base_pointer - int(local_off)
                if 0 <= src_idx < stack.size:
                    stack.data[slot_idx] = stack.data[src_idx]
                    stack.data[src_idx] = 0
            print(f"       🔁 搬运局部到栈槽: slot_off={off}")
            context.code_ptr += instruction.length

        elif opcode == 0x72:  # 资源句柄覆盖赋值（简化）
            _res_id = int(params[0], 16) if params else 0
            _ = stack.pop() if stack.pointer < stack.size else 0
            print(f"       ♻️ 资源句柄覆盖赋值: id={_res_id}")
            context.code_ptr += instruction.length

        elif opcode == 0x6C:  # 调试断点
            print("       🧷 调试断点(no-op)")
            context.code_ptr += instruction.length

        elif opcode == 0x73:  # 空指针检查
            top = stack.peek() if stack.pointer < stack.size else 0
            if top == 0:
                # 在缺少真实对象模型的模拟环境中，0值并不总是可判定为致命错误。
                # 先记录告警并继续执行，避免把大量脚本误判为异常终止。
                print("       ⚠️ 空指针检查命中(容错模式继续执行)")
            else:
                print("       ✅ 空指针检查通过")
            context.code_ptr += instruction.length

        elif opcode == 0x74:  # 按地址读取字节
            addr = stack.peek() if stack.pointer < stack.size else 0
            val = self._simulate_memory_read(addr) & 0xFF
            stack.set_top(val)
            print(f"       🔎 读取字节: [0x{addr & 0xFFFFFFFF:X}] -> 0x{val:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x75:  # 按地址读取短整型
            addr = stack.peek() if stack.pointer < stack.size else 0
            val = self._simulate_memory_read(addr) & 0xFFFF
            stack.set_top(val)
            print(f"       🔎 读取短整型: [0x{addr & 0xFFFFFFFF:X}] -> 0x{val:X}")
            context.code_ptr += instruction.length

        elif opcode == 0x76:  # slot[offset] = local[slot[offset]]
            off = int(params[0], 16) if params else 0
            slot_idx = stack.pointer + off
            if 0 <= slot_idx < stack.size:
                local_off = int(stack.data[slot_idx])
                src_idx = context.stack.base_pointer - local_off
                if 0 <= src_idx < stack.size:
                    stack.data[slot_idx] = stack.data[src_idx]
            print(f"       📌 按索引加载局部值: slot_off={off}")
            context.code_ptr += instruction.length

        elif opcode == 0x77:  # slot[offset] = &local[slot[offset]]
            off = int(params[0], 16) if params else 0
            slot_idx = stack.pointer + off
            if 0 <= slot_idx < stack.size:
                local_off = int(stack.data[slot_idx])
                stack.data[slot_idx] = context.stack.base_pointer - local_off
            print(f"       📍 按索引加载局部地址: slot_off={off}")
            context.code_ptr += instruction.length

        elif opcode == 0x78:  # 压缩解压（简化透传）
            _mode = int(params[0], 16) if params else 0
            context.code_ptr += instruction.length

        elif opcode == 0x79:  # 校验和计算（简化）
            value = stack.pop() if stack.pointer < stack.size else 0
            checksum = (value ^ 0xA5A5A5A5) & 0xFFFFFFFF
            stack.push(checksum)
            context.code_ptr += instruction.length

        elif opcode == 0x7A:  # 返回/退出
            rid = int(params[0], 16) if params else -1
            if self._to_signed_32(rid) == -1:
                stack.push(0xFFFFFFFF)
            else:
                stack.push(0x70000000 | (rid & 0xFFFF))
            print(f"       🧩 加载资源描述符: id={self._to_signed_32(rid)}")
            context.code_ptr += instruction.length
            
        else:
            # 未实现的指令 - 跳过
            print(f"       WARNING: 未实现的指令: 0x{opcode:02X} - 跳过")
            context.code_ptr += instruction.length
    
    def _setup_event_listener(self, context: ExecutionContext, event_type: int):
        """设置事件监听器"""
        event_names = {
            0x6E697274: "脚本初始化事件",
            0x00000001: "用户输入事件", 
            0x00000002: "定时器事件",
            0x00000003: "碰撞检测事件",
            0x00000004: "对话事件",
            0x00000005: "战斗事件"
        }
        
        event_name = event_names.get(event_type, f"未知事件(0x{event_type:X})")
        print(f"           → 监听事件: {event_name}")
        
        # 模拟事件注册
        if event_type == 0x6E697274:  # 脚本初始化
            print(f"           → 脚本进入就绪状态，等待游戏引擎调用")
    
    def _call_sub_script(self, context: ExecutionContext, sub_script_id: int):
        """调用子脚本"""
        if sub_script_id in self.scripts:
            print(f"调用子脚本: {sub_script_id}")
            # 递归执行子脚本
            result = self.execute_script(sub_script_id, ExecutionMode.FULL)
            context.code_ptr += 8  # 假设指令长度为8
        else:
            print(f"警告: 子脚本 {sub_script_id} 不存在")
            context.code_ptr += 8
    
    def _prepare_script_execution(self, script_id: int):
        """准备脚本执行"""
        if script_id in self.scripts:
            script = self.scripts[script_id]
            script.state = ScriptState.READY
            print(f"脚本 {script_id} 准备执行")
    
    def _call_script_function(self, context: ExecutionContext, func_id: int):
        """调用脚本函数"""
        func_map = self.script_functions_by_script.get(context.script_id, {})
        call_offset = self.current_instruction.offset if self.current_instruction else context.code_ptr
        stack_depth = context.stack.size - context.stack.pointer
        snapshot_count = min(4, max(0, stack_depth))
        args_snapshot = [context.stack.peek(i) for i in range(snapshot_count)]
        call = ScriptFunctionCall(
            index=len(self.script_call_history) + 1,
            script_id=context.script_id,
            offset=call_offset,
            func_id=func_id,
            args_snapshot=args_snapshot,
            resolved=func_id in func_map,
        )
        if func_id in func_map:
            func_addr, param_count, func_name = func_map[func_id]
            print(f"调用脚本函数 {func_id} ({func_name}) at 0x{func_addr:X}")
            # 保存返回地址和上一个栈帧基址，切换到被调函数入口。
            return_pc = context.code_ptr + (self.current_instruction.length if self.current_instruction else 8)
            context.call_stack.append((return_pc, context.stack.base_pointer))
            context.stack.base_pointer = context.stack.pointer
            context.code_ptr = func_addr
        else:
            print(f"警告: 脚本函数 {func_id} 不存在")
            call.error = "unresolved_function_id"
            context.code_ptr += self.current_instruction.length if self.current_instruction else 8
        self.script_call_history.append(call)
    
    def _call_external_function(self, context: ExecutionContext, func_id: int, source_opcode: int = 0x62):
        """调用外部函数"""
        call_offset = self.current_instruction.offset if self.current_instruction else context.code_ptr
        stack_depth = context.stack.size - context.stack.pointer
        snapshot_count = min(4, max(0, stack_depth))
        args_snapshot = [context.stack.peek(i) for i in range(snapshot_count)]
        args_pretty = [self._format_arg_value(context.script_id, v) for v in args_snapshot]
        inferred_strings: List[str] = []
        if func_id == -19:
            recent = self.recent_loaded_strings.get(context.script_id, [])
            if recent:
                inferred_strings = recent[-4:]
            if not inferred_strings:
                inferred_strings = self._infer_strings_near_call(context.script_id, call_offset)
            if not inferred_strings:
                inferred_strings = self._infer_strings_global(context.script_id)
        api_name = self.external_function_names.get(func_id, f"unknown_{func_id}")
        implemented = func_id in self.external_functions
        call = ExternalAPICall(
            index=len(self.api_call_history) + 1,
            script_id=context.script_id,
            offset=call_offset,
            func_id=func_id,
            func_name=api_name,
            args_snapshot=args_snapshot,
            args_pretty=args_pretty,
            inferred_strings=inferred_strings,
            implemented=implemented,
            source_opcode=source_opcode,
        )
        if func_id in self.external_functions:
            func = self.external_functions[func_id]
            try:
                func(context)
            except Exception as e:
                call.error = str(e)
                print(f"外部函数 {func_id} 执行错误: {e}")
        else:
            print(f"警告: 外部函数 {func_id} 不存在")
        self.api_call_history.append(call)

    def _to_signed_32(self, value: int) -> int:
        """将无符号32位值转换为有符号整数。"""
        value &= 0xFFFFFFFF
        return value - 0x100000000 if value & 0x80000000 else value

    def _dispatch_external_script(self, context: ExecutionContext, encoded_id: int):
        """模拟opcode 0x62 的外部分发行为。"""
        call_offset = self.current_instruction.offset if self.current_instruction else context.code_ptr
        dispatched = False
        fallback_external_api = False
        error = None
        if encoded_id in self.scripts:
            dispatched = True
            self.execute_script(encoded_id, ExecutionMode.FULL)
        elif encoded_id in self.external_functions:
            # 兼容旧测试夹具：把0x62当外部API调用
            fallback_external_api = True
            self._call_external_function(context, encoded_id)
        else:
            error = "unbound_external_dispatch"
        self.external_dispatch_history.append(
            ExternalScriptDispatch(
                index=len(self.external_dispatch_history) + 1,
                script_id=context.script_id,
                offset=call_offset,
                encoded_id=encoded_id,
                dispatched=dispatched,
                fallback_external_api=fallback_external_api,
                error=error,
            )
        )
    
    def _load_string(self, script_id: int, string_id: int) -> str:
        """加载字符串资源"""
        script = self.scripts[script_id]
        if 0 <= string_id < len(script.strings):
            return script.strings[string_id]
        return f"<string_{string_id}>"

    def _register_script_functions(self, script_id: int, script: 'VirtualScript'):
        """注册脚本函数ID到入口偏移映射。"""
        func_map: Dict[int, Tuple[int, int, str]] = {}
        used_ids = set()
        instruction_offsets = script.instruction_offsets

        def _resolve_entry(func: Any) -> Optional[int]:
            candidates = []
            code_offset = getattr(func, "code_offset", None)
            if isinstance(code_offset, int):
                candidates.append(code_offset)
            desc = getattr(func, "descriptor", None)
            desc_ptr = getattr(desc, "function_ptr", None) if desc else None
            if isinstance(desc_ptr, int):
                candidates.append(desc_ptr)
            base = getattr(func, "offset", None)
            if isinstance(base, int):
                candidates.append(base)
            for c in candidates:
                if c in script.instruction_map:
                    return c
            for c in candidates:
                if isinstance(c, int):
                    nxt = next((o for o in instruction_offsets if o >= c), None)
                    if nxt is not None:
                        return nxt
            return instruction_offsets[0] if instruction_offsets else None

        for idx, func in enumerate(script.functions):
            entry = _resolve_entry(func)
            if entry is None:
                continue
            fid = getattr(func, "function_id", None)
            if not isinstance(fid, int) or fid <= 0:
                fid = idx + 1
            if fid in used_ids:
                continue
            used_ids.add(fid)
            desc = getattr(func, "descriptor", None)
            param_count = int(getattr(desc, "param_count", 0) or 0)
            name = str(getattr(func, "name", "") or f"func_{fid}")
            func_map[fid] = (entry, param_count, name)

        self.script_functions_by_script[script_id] = func_map
        if script_id == 1:
            self.script_functions = {k: (v[0], v[1]) for k, v in func_map.items()}

    def _intern_string(self, value: str) -> int:
        """把字符串注册到模拟内存池并返回稳定伪指针。"""
        for ptr, s in self.string_heap.items():
            if s == value:
                return ptr
        ptr = self._string_ptr_next
        self._string_ptr_next += 4
        self.string_heap[ptr] = value
        return ptr

    def _format_arg_value(self, script_id: int, value: int) -> str:
        """将参数值格式化为可读文本，优先还原字符串。"""
        if value in self.string_heap:
            return f"str:{self.string_heap[value]}"
        script = self.scripts.get(script_id)
        if script and 0 <= value < len(script.strings):
            return f"str_idx:{value}:{script.strings[value]}"
        return f"0x{value & 0xFFFFFFFF:X}"

    def _decode_gb_text(self, raw: bytes) -> str:
        for enc in ("gb18030", "gb2312", "utf-8"):
            try:
                t = raw.decode(enc).strip()
                t = "".join(ch for ch in t if ch.isprintable())
                if t:
                    return t
            except Exception:
                continue
        return ""

    def _infer_strings_near_call(self, script_id: int, call_offset: int) -> List[str]:
        script = self.scripts.get(script_id)
        if not script or not getattr(script, "raw_data", b""):
            return []
        data: bytes = script.raw_data
        start = max(0, call_offset - 128)
        end = min(len(data), call_offset + 4096)
        seg = data[start:end]
        out: List[str] = []
        p = 0
        while p < len(seg):
            q = seg.find(b"\x00", p)
            if q < 0:
                q = len(seg)
            if q - p >= 6:
                raw = seg[p:q]
                txt = self._decode_gb_text(raw)
                if txt and re.search(r"[\u4e00-\u9fff]", txt):
                    out.append(txt)
                    if len(out) >= 4:
                        break
            p = q + 1
        return out

    def _infer_strings_global(self, script_id: int) -> List[str]:
        if script_id in self.global_dialogue_cache:
            return self.global_dialogue_cache[script_id]
        script = self.scripts.get(script_id)
        if not script or not getattr(script, "raw_data", b""):
            return []
        data: bytes = script.raw_data
        out: List[str] = []
        p = 0
        while p < len(data):
            q = data.find(b"\x00", p)
            if q < 0:
                q = len(data)
            if q - p >= 8:
                raw = data[p:q]
                txt = self._decode_gb_text(raw)
                if txt and re.search(r"[\u4e00-\u9fff]", txt):
                    if any(k in txt for k in ("：", "，", "。", "？", "！", "云天河", "小山猪")):
                        out.append(txt)
                        if len(out) >= 4:
                            break
            p = q + 1
        self.global_dialogue_cache[script_id] = out
        return out
    
    def _load_script_resource(self, script_id: int, resource_id: int, resource_type: int) -> int:
        """加载脚本资源"""
        resource_key = (script_id, resource_id, resource_type)
        if resource_key not in self.resources:
            # 模拟资源加载
            self.resources[resource_key] = f"Resource_{resource_id}_{resource_type}"
            print(f"加载资源: 脚本{script_id}, ID{resource_id}, 类型{resource_type}")
        
        return hash(str(resource_key))  # 返回模拟的资源指针
    
    def _simulate_memory_read(self, addr: int) -> int:
        """模拟内存读取"""
        if addr in self.memory:
            return self.memory[addr] & 0xFFFFFFFF
        return (addr * 13 + 7) & 0xFFFFFFFF
    
    def _simulate_memory_write(self, addr: int, value: int):
        """模拟内存写入"""
        self.memory[addr & 0xFFFFFFFF] = value & 0xFFFFFFFF
        if self.debug_mode:
            print(f"内存写入: [0x{addr:X}] = 0x{value:X}")
    
    def _int_to_float(self, value: int) -> float:
        """整数位模式转浮点数"""
        return struct.unpack('f', struct.pack('I', value & 0xFFFFFFFF))[0]
    
    def _float_to_int(self, value: float) -> int:
        """浮点数转整数位模式"""
        return struct.unpack('I', struct.pack('f', value))[0]
    
    def _debug_print_instruction(self, context: ExecutionContext, instruction: Instruction):
        """调试打印指令信息"""
        stack_top = context.stack.peek() if context.stack.pointer < context.stack.size else 0
        params_str = " ".join(instruction.params) if instruction.params else ""
        
        print(f"[{self.instruction_count:6d}] "
              f"0x{context.code_ptr:08X}: "
              f"{instruction.opcode:02X} {instruction.name:20s} {params_str:15s} "
              f"| 栈顶=0x{stack_top:08X} 栈指针={context.stack.pointer}")
    
    # 外部函数实现
    def _ext_print(self, context: ExecutionContext):
        """打印函数"""
        if context.stack.pointer < context.stack.size:
            message_ptr = context.stack.pop()
            print(f"           🖨️ [游戏输出] 显示消息 (指针: 0x{message_ptr:X})")
            print(f"           ✨ 游戏界面更新完成")
    
    def _ext_get_input(self, context: ExecutionContext):
        """获取输入"""
        print(f"           ⌨️ [用户输入] 等待玩家输入...")
        # 模拟用户输入，不阻塞执行
        user_input = "模拟用户输入"
        result = hash(user_input) & 0xFFFFFFFF
        context.stack.push(result)
        print(f"           ✅ 获取到输入: \"{user_input}\" (0x{result:X})")
    
    def _ext_math_sin(self, context: ExecutionContext):
        """正弦函数"""
        if context.stack.pointer < context.stack.size:
            angle = self._int_to_float(context.stack.pop())
            result = math.sin(angle)
            result_int = self._float_to_int(result)
            context.stack.push(result_int)
            print(f"           🧮 [数学运算] sin({angle:.3f}) = {result:.3f}")
    
    def _ext_math_cos(self, context: ExecutionContext):
        """余弦函数"""
        if context.stack.pointer < context.stack.size:
            angle = self._int_to_float(context.stack.pop())
            result = math.cos(angle)
            result_int = self._float_to_int(result)
            context.stack.push(result_int)
            print(f"           🧮 [数学运算] cos({angle:.3f}) = {result:.3f}")
    
    def _ext_random(self, context: ExecutionContext):
        """随机数生成"""
        import random
        value = random.randint(0, 0xFFFFFFFF)
        context.stack.push(value)
        print(f"           🎲 [随机数] 生成随机数: {value} (0x{value:X})")
    
    def _ext_play_music(self, context: ExecutionContext):
        """播放音乐"""
        if context.stack.pointer < context.stack.size:
            music_id = context.stack.pop()
            music_files = {
                1: "title_theme.mp3",
                2: "battle_music.mp3",
                3: "peaceful_town.mp3",
                4: "dungeon_ambient.mp3"
            }
            music_name = music_files.get(music_id, f"unknown_music_{music_id}.mp3")
            print(f"           🎵 [音频系统] 播放音乐: {music_name} (ID: {music_id})")
            print(f"           🔊 音频引擎初始化完成")
    
    def _ext_show_dialog(self, context: ExecutionContext):
        """显示对话"""
        if context.stack.pointer < context.stack.size:
            dialog_id = context.stack.pop()
            dialog_samples = {
                1: "欢迎来到仙剑奇侠传四！",
                2: "你好，我是云天河。",
                3: "这里是青鸾峰...",
                4: "剧情对话内容..."
            }
            dialog_text = dialog_samples.get(dialog_id, f"对话内容{dialog_id}")
            print(f"           💬 [对话系统] 显示对话: \"{dialog_text}\" (ID: {dialog_id})")
            print(f"           🎭 UI界面已更新")
    
    def _ext_load_map(self, context: ExecutionContext):
        """加载地图"""
        if context.stack.pointer < context.stack.size:
            map_id = context.stack.pop()
            map_names = {
                1: "青鸾峰",
                2: "柳府后院", 
                3: "寿阳城",
                4: "琼华派"
            }
            map_name = map_names.get(map_id, f"未知地图{map_id}")
            print(f"           🗺️ [地图系统] 加载地图: {map_name} (ID: {map_id})")
            print(f"           🌟 场景渲染引擎已启动")
            print(f"           📍 玩家位置已更新")
    
    def _ext_save_game(self, context: ExecutionContext):
        """保存游戏"""
        if context.stack.pointer < context.stack.size:
            save_slot = context.stack.pop()
            print(f"           💾 [存档系统] 保存游戏到槽位: {save_slot}")
            print(f"           ✅ 游戏进度已保存")
    
    def _ext_load_game(self, context: ExecutionContext):
        """载入游戏"""
        if context.stack.pointer < context.stack.size:
            save_slot = context.stack.pop()
            print(f"           📂 [存档系统] 从槽位{save_slot}载入游戏")
            print(f"           ✅ 游戏状态已恢复")

    def _ext_engine_noop(self, context: ExecutionContext):
        """原生引擎API通用桩：仅记录调用，不改变流程。"""
        _ = context

    def _ext_stringbuffer_create_with_cstring(self, context: ExecutionContext):
        """模拟 StringBuffer_CreateWithCString：消费1个参数并返回字符串对象指针。"""
        raw = context.stack.pop() if context.stack.pointer < context.stack.size else 0
        text = self._format_arg_value(context.script_id, raw)
        if text.startswith("str:"):
            text = text[4:]
        elif text.startswith("str_idx:"):
            parts = text.split(":", 2)
            text = parts[2] if len(parts) == 3 else text
        ptr = self._intern_string(text)
        context.stack.push(ptr)
    
    def set_breakpoint(self, address: int):
        """设置断点"""
        self.breakpoints.add(address)
        print(f"设置断点: 0x{address:X}")
    
    def remove_breakpoint(self, address: int):
        """移除断点"""
        self.breakpoints.discard(address)
        print(f"移除断点: 0x{address:X}")
    
    def enable_debug(self):
        """启用调试模式"""
        self.debug_mode = True
        print("调试模式已启用")
    
    def disable_debug(self):
        """禁用调试模式"""
        self.debug_mode = False
        print("调试模式已禁用")
    
    def get_execution_stats(self) -> Dict[str, Any]:
        """获取执行统计"""
        return {
            "instruction_count": self.instruction_count,
            "loaded_scripts": len(self.scripts),
            "execution_stack_depth": len(self.execution_stack),
            "loaded_resources": len(self.resources),
            "global_variables": len(self.global_variables),
            "api_call_count": len(self.api_call_history),
            "script_call_count": len(self.script_call_history),
            "external_dispatch_count": len(self.external_dispatch_history),
            "resource_load_count": len(self.resource_load_history),
        }

    def get_api_call_history(self, limit: Optional[int] = None) -> List[ExternalAPICall]:
        """获取外部API调用历史"""
        if limit is None or limit >= len(self.api_call_history):
            return list(self.api_call_history)
        return self.api_call_history[-limit:]

    def get_script_call_history(self, limit: Optional[int] = None) -> List[ScriptFunctionCall]:
        """获取脚本函数调用历史"""
        if limit is None or limit >= len(self.script_call_history):
            return list(self.script_call_history)
        return self.script_call_history[-limit:]

    def get_external_dispatch_history(self, limit: Optional[int] = None) -> List[ExternalScriptDispatch]:
        if limit is None or limit >= len(self.external_dispatch_history):
            return list(self.external_dispatch_history)
        return self.external_dispatch_history[-limit:]

    def get_resource_load_history(self, limit: Optional[int] = None) -> List[ResourceLoadCall]:
        if limit is None or limit >= len(self.resource_load_history):
            return list(self.resource_load_history)
        return self.resource_load_history[-limit:]

    def get_api_call_summary(self) -> List[Dict[str, Any]]:
        """获取外部API调用统计"""
        summary: Dict[int, Dict[str, Any]] = {}
        for call in self.api_call_history:
            item = summary.setdefault(call.func_id, {
                "func_id": call.func_id,
                "func_name": call.func_name,
                "count": 0,
                "implemented": call.implemented,
                "error_count": 0
            })
            item["count"] += 1
            item["implemented"] = item["implemented"] or call.implemented
            if call.error:
                item["error_count"] += 1
        return sorted(summary.values(), key=lambda x: x["count"], reverse=True)

    def get_script_call_summary(self) -> List[Dict[str, Any]]:
        """获取脚本函数调用统计"""
        summary: Dict[int, Dict[str, Any]] = {}
        for call in self.script_call_history:
            item = summary.setdefault(call.func_id, {
                "func_id": call.func_id,
                "count": 0,
                "resolved_count": 0,
                "error_count": 0
            })
            item["count"] += 1
            if call.resolved:
                item["resolved_count"] += 1
            if call.error:
                item["error_count"] += 1
        return sorted(summary.values(), key=lambda x: x["count"], reverse=True)

    def get_external_dispatch_summary(self) -> List[Dict[str, Any]]:
        summary: Dict[int, Dict[str, Any]] = {}
        for call in self.external_dispatch_history:
            item = summary.setdefault(call.encoded_id, {
                "encoded_id": call.encoded_id,
                "count": 0,
                "dispatch_count": 0,
                "fallback_external_api_count": 0,
                "error_count": 0,
            })
            item["count"] += 1
            if call.dispatched:
                item["dispatch_count"] += 1
            if call.fallback_external_api:
                item["fallback_external_api_count"] += 1
            if call.error:
                item["error_count"] += 1
        return sorted(summary.values(), key=lambda x: x["count"], reverse=True)

    def get_resource_load_summary(self) -> List[Dict[str, Any]]:
        summary: Dict[int, Dict[str, Any]] = {}
        for call in self.resource_load_history:
            item = summary.setdefault(call.resource_id, {
                "resource_id": call.resource_id,
                "count": 0,
                "callback_invoked_count": 0,
                "error_count": 0,
            })
            item["count"] += 1
            if call.callback_invoked:
                item["callback_invoked_count"] += 1
            if call.error:
                item["error_count"] += 1
        return sorted(summary.values(), key=lambda x: x["count"], reverse=True)
    
    def reset_script(self, script_id: int):
        """重置脚本状态"""
        if script_id in self.scripts:
            script = self.scripts[script_id]
            script.state = ScriptState.READY
            script.executing = False
            script.exception_flag = False
            script.interrupted = False
            
            # 清理执行上下文
            if script_id in self.current_contexts:
                del self.current_contexts[script_id]
            
            # 从执行栈中移除
            self.execution_stack = [ctx for ctx in self.execution_stack if ctx.script_id != script_id]
            self.script_functions_by_script.pop(script_id, None)
            if script_id == 1:
                self.script_functions = {}
            self.api_call_history = []
            self.script_call_history = []
            self.external_dispatch_history = []
            self.resource_load_history = []
            
            print(f"脚本 {script_id} 已重置")

@dataclass
class VirtualScript:
    """虚拟脚本对象"""
    script_id: int
    instructions: List[Instruction]
    functions: List[Any]
    strings: List[str]
    resources: List[ResourceDescriptor]
    bytecode_table: Any
    
    # Script对象状态
    state: ScriptState = ScriptState.UNINITIALIZED
    executing: bool = False
    exception_flag: bool = False
    interrupted: bool = False
    execution_level: int = 0
    instruction_map: Dict[int, Instruction] = None
    instruction_offsets: List[int] = None
    code_end: int = 0
    
    def __post_init__(self):
        self.state = ScriptState.INITIALIZED
        self.instruction_map = {instr.offset: instr for instr in self.instructions}
        self.instruction_offsets = sorted(self.instruction_map.keys())
        self.code_end = max((instr.offset + instr.length) for instr in self.instructions) if self.instructions else 0
