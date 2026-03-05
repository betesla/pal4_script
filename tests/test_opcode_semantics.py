import unittest

from pal4script.csb_parser import Instruction, InstructionDecoder
from pal4script.script_simulator import (
    ExecutionContext,
    ScriptSimulator,
    VMRegister,
    VMStack,
    VirtualScript,
)


def _make_instruction(opcode: int, params=None, offset: int = 0x100) -> Instruction:
    name, _fmt, length, desc = InstructionDecoder.INSTRUCTIONS[opcode]
    return Instruction(
        offset=offset,
        opcode=opcode,
        name=name,
        params=list(params or []),
        length=length,
        raw_bytes=b"",
        description=desc,
    )


def _make_ctx(sim: ScriptSimulator) -> ExecutionContext:
    stack = VMStack(size=256)
    ctx = ExecutionContext(
        script_id=1,
        code_ptr=0x100,
        stack=stack,
        registers=VMRegister(),
    )
    sim.scripts[1] = VirtualScript(
        script_id=1,
        instructions=[],
        functions=[],
        strings=["string", "NewGame", "A", "B"],
        resources=[],
        bytecode_table=None,
    )
    return ctx


class TestOpcodeSemantics(unittest.TestCase):
    def test_all_123_opcodes_execute_without_exception(self):
        sim = ScriptSimulator()
        for opcode in range(0x7B):
            ctx = _make_ctx(sim)
            # 预填栈，避免多数双目/内存指令因空栈导致无效路径。
            for v in (0x10, 0x20, 0x30, 0x40, 0x50):
                ctx.stack.push(v)
            params = []
            fmt = InstructionDecoder.INSTRUCTIONS[opcode][1]
            for _ in fmt:
                params.append("4")
            ins = _make_instruction(opcode, params=params)
            sim.current_instruction = ins
            sim._execute_opcode(ctx, ins)
            self.assertNotEqual(ctx.code_ptr, 0x100, f"opcode 0x{opcode:02X} did not advance pc")

    def test_store_byte_and_word_are_persistent(self):
        sim = ScriptSimulator()
        ctx = _make_ctx(sim)

        # 0x39 STORE_BYTE: pop addr, pop value(low8)
        ctx.stack.push(0x000001AA)
        ctx.stack.push(0x1000)
        ins39 = _make_instruction(0x39)
        sim.current_instruction = ins39
        sim._execute_opcode(ctx, ins39)
        self.assertEqual(sim._simulate_memory_read(0x1000) & 0xFF, 0xAA)

        # 0x3A STORE_WORD: pop addr, pop value(low16)
        ctx.stack.push(0x0001BEEF)
        ctx.stack.push(0x1004)
        ins3a = _make_instruction(0x3A)
        sim.current_instruction = ins3a
        sim._execute_opcode(ctx, ins3a)
        self.assertEqual(sim._simulate_memory_read(0x1004) & 0xFFFF, 0xBEEF)

    def test_float_div_mod_zero_behavior(self):
        sim = ScriptSimulator()
        ctx = _make_ctx(sim)

        # 0x24: val1/val2, val2=0 => push 0
        ctx.stack.push(sim._float_to_int(7.0))
        ctx.stack.push(sim._float_to_int(0.0))
        ins24 = _make_instruction(0x24)
        sim.current_instruction = ins24
        sim._execute_opcode(ctx, ins24)
        self.assertEqual(ctx.stack.pop(), 0)

        # 0x25: fmod with zero => push 0
        ctx.stack.push(sim._float_to_int(7.0))
        ctx.stack.push(sim._float_to_int(0.0))
        ins25 = _make_instruction(0x25)
        sim.current_instruction = ins25
        sim._execute_opcode(ctx, ins25)
        self.assertEqual(ctx.stack.pop(), 0)

    def test_heap_alloc_free_roundtrip(self):
        sim = ScriptSimulator()
        ctx = _make_ctx(sim)
        ins66 = _make_instruction(0x66, params=["0x00000020"])
        sim.current_instruction = ins66
        sim._execute_opcode(ctx, ins66)
        ptr = ctx.stack.pop()
        self.assertIn(ptr, sim.heap_allocations)
        self.assertEqual(sim.heap_allocations[ptr], 0x20)

        ctx.stack.push(ptr)
        ins67 = _make_instruction(0x67)
        sim.current_instruction = ins67
        sim._execute_opcode(ctx, ins67)
        self.assertNotIn(ptr, sim.heap_allocations)

    def test_string_concat_and_compare(self):
        sim = ScriptSimulator()
        ctx = _make_ctx(sim)
        pa = sim._intern_string("你好")
        pb = sim._intern_string("世界")

        ctx.stack.push(pa)
        ctx.stack.push(pb)
        ins68 = _make_instruction(0x68)
        sim.current_instruction = ins68
        sim._execute_opcode(ctx, ins68)
        pc = ctx.stack.pop()
        self.assertEqual(sim.string_heap[pc], "你好世界")

        # compare equal => 0
        ctx.stack.push(pc)
        ctx.stack.push(sim._intern_string("你好世界"))
        ins69 = _make_instruction(0x69)
        sim.current_instruction = ins69
        sim._execute_opcode(ctx, ins69)
        self.assertEqual(ctx.stack.pop(), 0)

    def test_checksum_opcode_79(self):
        sim = ScriptSimulator()
        ctx = _make_ctx(sim)
        ctx.stack.push(0x12345678)
        ins = _make_instruction(0x79)
        sim.current_instruction = ins
        sim._execute_opcode(ctx, ins)
        self.assertEqual(ctx.stack.pop(), 0x12345678 ^ 0xA5A5A5A5)


if __name__ == "__main__":
    unittest.main()
