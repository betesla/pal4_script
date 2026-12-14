from __future__ import annotations

import argparse
import itertools
import json
import re
import struct
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.script_condition_rewrites import (
    COMPARE_ARG_PATTERN,
    COMPARE_FN_PATTERN,
    negate_expr,
    rewrite_script_bool_condition_text,
)

RUNTIME_EXE = REPO_ROOT / "pal4_runtime_gcc.exe"
VM_LENGTHS_SPEC = REPO_ROOT / "spec" / "vm_opcode_lengths.ida.json"
NATIVE_API_MAP = REPO_ROOT / "spec" / "native_api_map.json"
NATIVE_API_SIGNATURES = REPO_ROOT / "spec" / "native_api_signatures.json"
NATIVE_API_SEMANTICS = REPO_ROOT / "spec" / "native_api_semantics.json"
GLOBAL_VARIABLE_NAMES = REPO_ROOT / "spec" / "global_variable_names.json"
PAL4_DB_JSON = REPO_ROOT / "db" / "Pal4db.json"

INT_BINARY_OPERATORS = {0x17: "+", 0x18: "-", 0x19: "*", 0x1A: "/", 0x1B: "%"}
INT_IMMEDIATE_OPERATORS = {0x65: "+", 0x66: "-", 0x6A: "*"}

_GLOBAL_VARIABLE_NAME_CACHE: dict[int, str] | None = None


def read_u16(data: bytes, offset: int) -> int:
    if offset + 2 > len(data):
        return 0
    return data[offset] | (data[offset + 1] << 8)


def read_u32(data: bytes, offset: int) -> int:
    if offset + 4 > len(data):
        return 0
    return (
        data[offset]
        | (data[offset + 1] << 8)
        | (data[offset + 2] << 16)
        | (data[offset + 3] << 24)
    )


def read_i32(data: bytes, offset: int) -> int:
    value = read_u32(data, offset)
    if value & 0x80000000:
        value -= 0x100000000
    return value


def compact_opcode_len(op: int) -> int:
    if op > 0x7A:
        return 1
    lens = [1] * 0x7B
    for item in [0x00, 0x01, 0x04, 0x07, 0x08, 0x0D, 0x40, 0x5A, 0x6F, 0x70, 0x71, 0x76, 0x77]:
        lens[item] = 3
    for item in [
        0x02,
        0x0C,
        0x0E,
        0x0F,
        0x10,
        0x41,
        0x5B,
        0x5C,
        0x5D,
        0x5E,
        0x5F,
        0x60,
        0x61,
        0x62,
        0x63,
        0x64,
        0x65,
        0x66,
        0x67,
        0x6A,
        0x6E,
        0x72,
        0x78,
        0x7A,
    ]:
        lens[item] = 5
    for item in [0x42, 0x6D]:
        lens[item] = 9
    return lens[op]


def opcode_name(op: int) -> str:
    names = {
        0x00: "STACK_POPN",
        0x01: "STACK_PUSH_ZERO_N",
        0x02: "PUSH_U32",
        0x03: "LOAD_INDIRECT",
        0x04: "LOAD_LOCAL",
        0x05: "STORE_REF",
        0x06: "STORE_REF_POP",
        0x07: "LOAD_LOCAL_ADDR",
        0x08: "STORE_LOCAL",
        0x09: "SWAP_TOP2",
        0x0A: "SAVE_TEMP",
        0x0B: "LOAD_TEMP",
        0x0C: "CALL_SCRIPT",
        0x0D: "INIT_SCRIPT",
        0x0E: "SKIP_CODE",
        0x0F: "JUMP_IF_FALSE",
        0x10: "JUMP_IF_TRUE",
        0x11: "LOGICAL_NOT",
        0x12: "TO_BOOL",
        0x13: "IS_NEGATIVE",
        0x14: "IS_NONNEGATIVE",
        0x15: "IS_POSITIVE",
        0x16: "IS_NONPOSITIVE",
        0x17: "INT_ADD",
        0x18: "INT_SUB",
        0x19: "INT_MUL",
        0x1A: "INT_DIV",
        0x1B: "INT_MOD",
        0x1C: "INT_NEG",
        0x1D: "INT_CMP",
        0x1E: "INT_INC",
        0x1F: "INT_DEC",
        0x20: "INT_TO_FLOAT",
        0x21: "FLOAT_ADD",
        0x22: "FLOAT_SUB",
        0x23: "FLOAT_MUL",
        0x24: "FLOAT_DIV",
        0x25: "FLOAT_MOD",
        0x26: "FLOAT_NEG",
        0x27: "FLOAT_CMP",
        0x28: "FLOAT_INC",
        0x29: "FLOAT_DEC",
        0x2A: "FLOAT_TO_INT",
        0x2B: "BIT_NOT",
        0x2C: "BIT_AND",
        0x2D: "BIT_OR",
        0x2E: "BIT_XOR",
        0x2F: "SHL",
        0x30: "SHR",
        0x31: "SAR",
        0x32: "I64_TO_FLOAT",
        0x33: "FLOAT_TO_INT_ALT",
        0x34: "PTR_CMP",
        0x35: "LOAD_I8",
        0x36: "LOAD_I16",
        0x37: "LOAD_U8",
        0x38: "LOAD_U16",
        0x39: "STORE_I8",
        0x3A: "STORE_I16",
        0x3B: "INC_I16",
        0x3C: "INC_I8",
        0x3D: "DEC_I16",
        0x3E: "DEC_I8",
        0x3F: "PUSH_ZERO",
        0x40: "MEMCPY",
        0x41: "LOAD_GLOBAL_IMM",
        0x42: "PUSH_U32_PAIR",
        0x43: "STORE_PAIR",
        0x44: "LOAD_PAIR",
        0x45: "DOUBLE_NEG",
        0x46: "DOUBLE_INC",
        0x47: "DOUBLE_DEC",
        0x48: "DOUBLE_ADD",
        0x49: "DOUBLE_SUB",
        0x4A: "DOUBLE_MUL",
        0x4B: "DOUBLE_DIV",
        0x4C: "DOUBLE_MOD",
        0x4D: "SWAP_PAIR",
        0x4E: "DOUBLE_CMP",
        0x4F: "DOUBLE_TO_INT",
        0x50: "DOUBLE_TO_INT_ALT",
        0x51: "INT_TO_DOUBLE",
        0x52: "FLOAT_TO_DOUBLE",
        0x53: "DOUBLE_TO_FLOAT",
        0x54: "OP_0x54",
        0x55: "SKIP_INLINE_ARGS",
        0x56: "SAVE_REG1",
        0x57: "SAVE_REG2",
        0x58: "RESTORE_REG1",
        0x59: "RESTORE_REG2",
        0x5A: "PUSH_STR_IDX16",
        0x5B: "JMP_IF_NEG_SKIP",
        0x5C: "JMP_IF_NONNEG_SKIP",
        0x5D: "JMP_IF_POS_SKIP",
        0x5E: "JMP_IF_NONPOS_SKIP",
        0x5F: "CMP_IMM_U32",
        0x60: "CMP_IMM_I32",
        0x61: "CALL_NATIVE",
        0x62: "CALL_DISPATCH",
        0x63: "LOAD_GLOBAL",
        0x64: "STORE_GLOBAL",
        0x65: "ADD_IMM",
        0x66: "SUB_IMM",
        0x67: "FCMP_IMM",
        0x68: "FADD_IMM",
        0x69: "FSUB_IMM",
        0x6A: "MUL_IMM",
        0x6B: "FMUL_IMM",
        0x6C: "DEBUG_BREAK",
        0x6D: "LOAD_RESOURCE",
        0x6E: "FREE_RESOURCE",
        0x6F: "SAVE_LOCAL_ZERO",
        0x70: "RESTORE_LOCAL",
        0x71: "MOVE_LOCAL_TO_SLOT",
        0x72: "RESOURCE_HANDLE_ASSIGN",
        0x73: "NULL_CHECK",
        0x74: "DEREF_BYTE_LOAD",
        0x75: "DEREF_WORD_LOAD",
        0x76: "LOAD_LOCAL_BY_INDEX",
        0x77: "LOAD_LOCAL_ADDR_BY_INDEX",
        0x78: "ROTATE3_LEFT",
        0x79: "ROTATE3_RIGHT",
        0x7A: "LOAD_RESOURCE_DESC",
    }
    return names.get(op, f"OP_0x{op:02X}")


BRANCH_OPS = {
    0x0E: ("Jump", 8),
    0x0F: ("JumpIfFalse", 8),
    0x10: ("JumpIfTrue", 8),
    0x5B: ("JumpIfNegative", 8),
    0x5C: ("JumpIfNonNegative", 8),
    0x5D: ("JumpIfPositive", 8),
    0x5E: ("JumpIfNonPositive", 8),
}


@dataclass
class FunctionInfo:
    function_id: int
    name: str
    offset: int
    entry_offset: int
    bytecode_vm_bytes: int
    bytecode_compact_size: int
    typeinfo_count: int = 0
    primary_type_summary: str = ""
    extra_type_summaries: list[str] | None = None


@dataclass
class Instruction:
    offset: int
    rel_offset: int
    opcode: int
    name: str
    compact_len: int
    vm_len: int
    imm_u16: int | None = None
    imm_u32: int | None = None
    imm_i32: int | None = None
    extra_u32: int | None = None
    target_offset: int | None = None


@dataclass
class NativeSignature:
    api_id: int
    api_name: str
    signature: str
    return_type: str
    param_types: list[str]


@dataclass
class NativeSemantics:
    api_name: str
    summary: str
    param_notes: list[str]
    param_names: list[str]
    source: str
    confidence: str


@dataclass
class SymbolicValue:
    kind: str
    raw: int | None = None
    text: str | None = None
    slot: int | None = None
    origin_offset: int | None = None


@dataclass
class ReconstructedCall:
    api_id: int
    api_name: str
    signature: NativeSignature | None
    rendered_args: list[str]
    source_line: str | None
    notes: list[str]


@dataclass
class ReconstructedScriptCall:
    function_id: int
    function_name: str
    rendered_args: list[str]
    source_line: str | None
    notes: list[str]


@dataclass
class BasicBlock:
    block_id: int
    start_offset: int
    end_offset: int
    instruction_offsets: list[int]
    successor_offsets: list[int]
    predecessor_offsets: list[int]


@dataclass
class ControlFlowCandidate:
    kind: str
    header_offset: int
    branch_offset: int
    target_offset: int | None
    fallthrough_offset: int | None
    target_condition: str | None = None
    fallthrough_condition: str | None = None
    join_offset: int | None = None
    latch_offset: int | None = None
    member_offsets: list[int] | None = None
    conditions_are_path_scoped: bool = False


@dataclass
class SwitchCaseEntry:
    value: int
    body_offset: int


@dataclass
class SwitchCandidate:
    header_offset: int
    lhs: str
    join_offset: int
    cases: list[SwitchCaseEntry]
    default_offset: int | None
    compare_offsets: list[int]


@dataclass
class Expr:
    kind: str
    text: str
    lhs: str | None = None
    rhs: str | None = None


@dataclass
class StoryCodeInfo:
    code: int
    chapter: str | None = None
    story_desc: str | None = None
    mission_name: str | None = None
    story_name: str | None = None

    def short_label(self) -> str:
        parts = [part for part in [self.chapter, self.story_desc, self.mission_name, self.story_name] if part]
        return " / ".join(parts)


def load_vm_lengths() -> list[int]:
    payload = json.loads(VM_LENGTHS_SPEC.read_text(encoding="utf-8"))
    lengths = payload["lengths"]
    if len(lengths) != 256:
        raise ValueError("vm opcode length table must have 256 entries")
    return [int(item) for item in lengths]


def load_native_api_names() -> dict[int, str]:
    payload = json.loads(NATIVE_API_MAP.read_text(encoding="utf-8"))
    result: dict[int, str] = {}
    for entry in payload:
        result[int(entry["script_func_id"])] = str(entry["api_name"])
    return result


def load_native_signatures() -> dict[int, NativeSignature]:
    if not NATIVE_API_SIGNATURES.exists():
        return {}
    payload = json.loads(NATIVE_API_SIGNATURES.read_text(encoding="utf-8"))
    result: dict[int, NativeSignature] = {}
    for entry in payload:
        api_id = entry.get("script_func_id")
        if api_id is None:
            continue
        signature = NativeSignature(
            api_id=int(api_id),
            api_name=str(entry["api_name"]),
            signature=str(entry["signature"]),
            return_type=str(entry["return_type"]),
            param_types=[str(item["type"]) for item in entry.get("params", [])],
        )
        result[signature.api_id] = signature
    return result


def load_native_semantics() -> dict[str, NativeSemantics]:
    if not NATIVE_API_SEMANTICS.exists():
        return {}
    payload = json.loads(NATIVE_API_SEMANTICS.read_text(encoding="utf-8"))
    result: dict[str, NativeSemantics] = {}
    for entry in payload:
        api_name = entry.get("api_name")
        summary = entry.get("summary")
        if not isinstance(api_name, str) or not isinstance(summary, str):
            continue
        result[api_name] = NativeSemantics(
            api_name=api_name,
            summary=summary,
            param_notes=[str(item) for item in entry.get("param_notes", []) if isinstance(item, str)],
            param_names=[str(item) for item in entry.get("param_names", []) if isinstance(item, str)],
            source=str(entry.get("source", "unknown")),
            confidence=str(entry.get("confidence", "unknown")),
        )
    return result


def _type_position_note(param_type: str, same_type_index: int, same_type_total: int) -> str:
    if param_type == "bool":
        return "附加布尔控制标志" if same_type_total == 1 else f"附加布尔控制标志{same_type_index}"
    if param_type == "int":
        return "附加整型参数" if same_type_total == 1 else f"附加整型参数{same_type_index}"
    if param_type == "float":
        return "附加浮点参数" if same_type_total == 1 else f"附加浮点参数{same_type_index}"
    if param_type == "double":
        return "附加双精度参数" if same_type_total == 1 else f"附加双精度参数{same_type_index}"
    if param_type == "string":
        return "附加字符串参数" if same_type_total == 1 else f"附加字符串参数{same_type_index}"
    return "附加参数" if same_type_total == 1 else f"附加参数{same_type_index}"


def _generic_param_notes(param_types: list[str], start_index: int = 0) -> list[str]:
    notes: list[str] = []
    for idx in range(start_index, len(param_types)):
        param_type = param_types[idx]
        same_type_positions = [pos for pos in range(start_index, len(param_types)) if param_types[pos] == param_type]
        same_type_index = same_type_positions.index(idx) + 1
        notes.append(_type_position_note(param_type, same_type_index, len(same_type_positions)))
    return notes


def _movement_notes(include_subject: str | None, include_duration: bool, include_flag: bool) -> list[str]:
    notes: list[str] = []
    if include_subject:
        notes.append(include_subject)
    if include_duration:
        notes.append("移动时长")
    notes.extend(["目标 X 坐标", "目标 Y 坐标", "目标 Z 坐标"])
    if include_flag:
        notes.append("附加布尔控制标志")
    return notes


def infer_full_param_notes(api_name: str, param_types: list[str]) -> list[str]:
    if not param_types:
        return []

    exact: dict[str, list[str]] = {
        "gi2DSoundPlay": ["音效资源名", "音效播放整型参数"],
        "gi2DSoundStopID": ["音效实例编号"],
        "giAddCombatMonster": ["怪物编号", "战斗附加整型参数"],
        "giAddEquipment": ["装备编号", "是否显示提示"],
        "giAddMoney": ["金钱变化值", "是否显示提示"],
        "giAddPlayerEquip": ["玩家编号", "装备编号"],
        "giAddPrescription": ["配方编号", "是否显示提示"],
        "giAlwaysJump": ["是否启用持续跳跃"],
        "giArenaSkillEnable": ["是否启用场景技能"],
        "giCameraCtrlDist": ["相机距离值", "附加布尔控制标志"],
        "giCameraCtrlYPR": ["偏航角 Y", "俯仰角 P", "滚转角 R", "附加布尔控制标志"],
        "giCameraCtrlYPRD": ["偏航角 Y", "俯仰角 P", "滚转角 R", "距离 D", "附加布尔控制标志"],
        "giCameraRunCircle": ["附加布尔控制标志"],
        "giConfigCombatGroundCamera": ["战斗地面镜头配置名"],
        "giConfigCombatParam": ["主开关布尔值", "战斗整型参数1", "战斗整型参数2", "战斗整型参数3"],
        "giConfigCombatVipMonster": ["战斗首领怪配置值"],
        "giEffectAttachToCurrentPlayer": ["特效资源名", "附加布尔控制标志"],
        "giEffectAttachToNpc": ["NPC 名称或编号", "特效资源名", "附加布尔控制标志"],
        "giEffectAttachToPlayer": ["玩家编号", "特效资源名", "附加布尔控制标志"],
        "giEffectDetachFromNpc": ["NPC 名称或编号"],
        "giEffectDetachFromPlayer": ["玩家编号"],
        "giEffectPlay": ["特效资源名", "特效附加整型参数", "目标 X 坐标", "目标 Y 坐标", "目标 Z 坐标"],
        "giEffectPlayWithCurrentPlayer": ["特效资源名", "特效附加整型参数"],
        "giEffectPlayWithNPC": ["特效资源名", "特效附加整型参数", "NPC 名称或编号"],
        "giEffectPlayWithOBJ": ["特效资源名", "特效附加整型参数", "游戏对象名"],
        "giEffectPlayWithPlayer": ["特效资源名", "特效附加整型参数", "玩家编号"],
        "giEnableShadow": ["是否启用阴影"],
        "giEnableSTS": ["系统状态值"],
        "giFlashInRed": ["持续时长", "附加布尔控制标志1", "附加布尔控制标志2"],
        "giFlashInWhite": ["持续时长", "附加布尔控制标志"],
        "giFlashOutRed": ["持续时长", "附加布尔控制标志1", "附加布尔控制标志2"],
        "giFlashOutWhite": ["持续时长", "附加布尔控制标志1", "附加布尔控制标志2"],
        "giGOBDetachFromNPC": ["NPC 名称或编号"],
        "giGOBDetachFromPlayer": ["玩家编号"],
        "giGOBReset": ["游戏对象名"],
        "giGOBScale": ["游戏对象名", "缩放浮点参数1", "缩放浮点参数2", "附加布尔控制标志"],
        "giGOBSetPosition": ["游戏对象名", "目标 X 坐标", "目标 Y 坐标", "目标 Z 坐标"],
        "giGOBAttachToCurrentPlayer": ["游戏对象名", "挂点或附着点名", "附加布尔控制标志"],
        "giGOBAttachToNpc": ["游戏对象名", "挂点或附着点名", "NPC 名称或编号", "附加布尔控制标志"],
        "giGOBAttachToPlayer": ["游戏对象名", "挂点或附着点名", "玩家编号", "附加布尔控制标志"],
        "giGameObjectSetResearch": ["游戏对象名", "是否可调查或交互"],
        "giGetGoodsOpenCondition": ["商品编号"],
        "giGetPalTestResult": ["测试项编号"],
        "giGetPlayerLevel": ["玩家编号"],
        "giGetVisibleMonster": ["怪物名称或编号"],
        "giGrantMagicSystem": ["系统开关标志1", "系统开关标志2"],
        "giGrantSmithSystem": ["系统开关标志1", "系统开关标志2", "系统开关标志3", "系统开关标志4"],
        "giGrantSystemUi": ["系统界面编号", "是否启用或解锁"],
        "giLINGSHALegsInjured": ["NPC 名称或编号"],
        "giMSTBlendIn": ["怪物名称或编号", "淡入时长", "附加布尔控制标志"],
        "giMSTBlendOut": ["怪物名称或编号", "渐隐时长", "附加布尔控制标志"],
        "giMstAttachEffect": ["怪物名称或编号", "特效资源名", "特效附加整型参数"],
        "giMstDetachEffect": ["怪物名称或编号"],
        "giMonsterSetVisible": ["怪物名称或编号", "是否可见"],
        "giNPCFlyTo": _movement_notes("NPC 名称或编号", False, True),
        "giNpcAttachEffect": ["NPC 名称或编号", "特效资源名", "特效附加整型参数"],
        "giNpcBackTo": _movement_notes("NPC 名称或编号", False, True),
        "giNpcBlendIn": ["NPC 名称或编号", "淡入时长", "附加布尔控制标志"],
        "giNpcBlendOut": ["NPC 名称或编号", "渐隐时长", "附加布尔控制标志"],
        "giNpcCreate": ["NPC 名称或编号", "NPC 模板或资源名", "目标 X 坐标", "目标 Y 坐标", "目标 Z 坐标"],
        "giNpcDelete": ["NPC 名称或编号"],
        "giNpcDoAction": ["NPC 名称或编号", "动作名", "动作附加整型参数", "附加布尔控制标志"],
        "giNpcEndAction": ["NPC 名称或编号", "附加布尔控制标志"],
        "giNpcEndActionRepeat": ["NPC 名称或编号"],
        "giNpcFaceToCurrentPlayer": ["NPC 名称或编号", "附加布尔控制标志"],
        "giNpcFaceToNpc": ["NPC 名称或编号", "目标 NPC 名称或编号", "附加布尔控制标志"],
        "giNpcFaceToPlayer": ["NPC 名称或编号", "玩家编号", "附加布尔控制标志"],
        "giNpcResetEmotion": ["NPC 名称或编号"],
        "giNpcRunTo": _movement_notes("NPC 名称或编号", False, True),
        "giNpcSetDir": ["NPC 名称或编号", "方向角度", "附加布尔控制标志"],
        "giNpcSetRot": ["NPC 名称或编号", "旋转配置名"],
        "giNpcWalkTo": _movement_notes("NPC 名称或编号", False, True),
        "giOBJBlendIn": ["场景对象名", "淡入时长", "附加布尔控制标志"],
        "giOBJBlendOut": ["场景对象名", "渐隐时长", "附加布尔控制标志"],
        "giObjectDoAction": ["场景对象名", "动作名", "动作附加整型参数", "附加布尔控制标志"],
        "giOpenSystemUi": ["系统界面编号"],
        "giOpenWeather": ["天气状态编号"],
        "giPayMoney": ["金钱变化值", "是否显示提示"],
        "giPetShow": ["是否显示宠物"],
        "giPlayerAddSkill": ["玩家编号", "技能编号", "附加布尔控制标志"],
        "giPlayerAttachCollision": ["玩家编号"],
        "giPlayerBackTo": _movement_notes("玩家编号", False, True),
        "giPlayerBlendIn": ["玩家编号", "淡入时长", "附加布尔控制标志"],
        "giPlayerBlendOut": ["玩家编号", "渐隐时长", "附加布尔控制标志"],
        "giPlayerCurrentDoAction": ["动作名", "动作附加整型参数", "附加布尔控制标志"],
        "giPlayerCurrentFaceToGOB": ["游戏对象名", "附加布尔控制标志"],
        "giPlayerCurrentMovment": _movement_notes(None, True, True),
        "giPlayerCurrentWalkTo": _movement_notes(None, False, True),
        "giPlayerDetachCollision": ["玩家编号"],
        "giPlayerDetachEffect": ["玩家编号"],
        "giPlayerDoAction": ["玩家编号", "动作名", "动作附加整型参数", "附加布尔控制标志"],
        "giPlayerEndActionRepeat": ["玩家编号"],
        "giPlayerFaceToCurrentPlayer": ["玩家编号", "附加布尔控制标志"],
        "giPlayerFaceToNpc": ["玩家编号", "NPC 名称或编号", "附加布尔控制标志"],
        "giPlayerFaceToPlayer": ["玩家编号", "目标玩家编号", "附加布尔控制标志"],
        "giPlayerForbidenSkill": ["玩家编号", "技能编号", "是否禁用技能"],
        "giPlayerGarb1": ["玩家编号"],
        "giPlayerGarb2": ["玩家编号"],
        "giPlayerHookEffect": ["玩家编号", "特效资源名", "特效附加整型参数"],
        "giPlayerRandomPosition": ["玩家编号", "随机浮点参数1", "随机浮点参数2"],
        "giPlayerResetEmotion": ["玩家编号"],
        "giPlayerRunTo": _movement_notes("玩家编号", False, True),
        "giPlayerSetAttr": ["玩家编号", "属性编号", "属性值"],
        "giPlayerSetDir": ["玩家编号", "方向角度", "附加布尔控制标志"],
        "giPlayerSetPosRot": ["玩家编号", "目标 X 坐标", "目标 Y 坐标", "目标 Z 坐标", "朝向角度"],
        "giPlayerSetRot": ["玩家编号", "旋转配置名"],
        "giPlayerCurrentRandomPosition": ["随机浮点参数1", "随机浮点参数2"],
        "giRemoveEquipment": ["装备编号", "是否显示提示"],
        "giScriptMusicPlay": ["音乐资源名", "播放模式编号", "附加浮点参数1", "附加浮点参数2"],
        "giSetGoodsOpenCondition": ["商品编号", "开启条件值"],
        "giSetMinimapExpmode": ["小地图探索模式值"],
        "giSetMinimapLevel": ["小地图层级值"],
        "giSetPlayerLevel": ["玩家编号", "等级值"],
        "giSetTempGameState": ["临时游戏状态值"],
        "giShowCommonDialog": ["对话文本", "对话框浮点参数1", "对话框浮点参数2"],
        "giShowCommonDialogInSelectMode": ["对话文本", "对话框浮点参数1", "对话框浮点参数2"],
        "giShowHint": ["提示文本", "提示窗口浮点参数1", "提示窗口浮点参数2"],
        "giShowInnDialog": ["附加布尔控制标志"],
        "giShowPoetry": ["诗词编号", "附加布尔控制标志"],
        "giShowTutorial": ["教程编号"],
        "giStartJigsawGame": ["小游戏编号"],
        "giStartPuzzleGame": ["小游戏编号"],
        "giSystemExchange": ["系统交换模式编号"],
    }
    if api_name in exact:
        return exact[api_name][:]
    return _generic_param_notes(param_types)


def complete_native_semantics(
    native_semantics: dict[str, NativeSemantics],
    native_signatures: dict[int, NativeSignature],
) -> dict[str, NativeSemantics]:
    semantics_by_name = dict(native_semantics)
    signatures_by_name = {signature.api_name: signature for signature in native_signatures.values()}
    for api_name, semantics in list(semantics_by_name.items()):
        signature = signatures_by_name.get(api_name)
        if signature is None or not signature.param_types:
            continue
        existing_notes = list(semantics.param_notes)
        if len(existing_notes) >= len(signature.param_types):
            continue
        inferred = infer_full_param_notes(api_name, signature.param_types)
        completed_notes = list(existing_notes)
        for idx in range(len(existing_notes), min(len(signature.param_types), len(inferred))):
            completed_notes.append(inferred[idx])
        if len(completed_notes) < len(signature.param_types):
            completed_notes.extend(_generic_param_notes(signature.param_types, len(completed_notes)))
        source = semantics.source
        if completed_notes != existing_notes and "auto-param-notes" not in source:
            source = f"{source}+auto-param-notes"
        semantics_by_name[api_name] = NativeSemantics(
            api_name=semantics.api_name,
            summary=semantics.summary,
            param_notes=completed_notes[: len(signature.param_types)],
            param_names=list(semantics.param_names[: len(signature.param_types)]),
            source=source,
            confidence=semantics.confidence,
        )
    return semantics_by_name


def load_global_variable_names() -> dict[int, str]:
    if not GLOBAL_VARIABLE_NAMES.exists():
        return {-1: "global_mvar"}
    payload = json.loads(GLOBAL_VARIABLE_NAMES.read_text(encoding="utf-8"))
    result: dict[int, str] = {}
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        index = entry.get("index")
        name = entry.get("name")
        if isinstance(index, int) and isinstance(name, str) and name:
            result[index] = name
    result.setdefault(-1, "global_mvar")
    return result


def get_global_variable_names() -> dict[int, str]:
    global _GLOBAL_VARIABLE_NAME_CACHE
    if _GLOBAL_VARIABLE_NAME_CACHE is None:
        _GLOBAL_VARIABLE_NAME_CACHE = load_global_variable_names()
    return _GLOBAL_VARIABLE_NAME_CACHE


def load_story_code_labels() -> dict[int, StoryCodeInfo]:
    if not PAL4_DB_JSON.exists():
        return {}

    payload = json.loads(PAL4_DB_JSON.read_text(encoding="utf-8"))
    result: dict[int, StoryCodeInfo] = {}

    def ensure(code: int) -> StoryCodeInfo:
        if code not in result:
            result[code] = StoryCodeInfo(code=code)
        return result[code]

    for block in payload.get("blocks", []):
        if block.get("kind") != "table":
            continue
        name = str(block.get("name", ""))
        columns = block.get("columns") or block.get("headers") or block.get("fields") or []
        rows = block.get("rows") or []
        column_names = [str(item.get("name", "")) for item in columns]
        index_of = {col: idx for idx, col in enumerate(column_names)}

        if name == "Mission" and {"QUEST_ID", "NAME"} <= index_of.keys():
            for row in rows:
                values = row.get("values", [])
                if not isinstance(values, list):
                    continue
                code = values[index_of["QUEST_ID"]]
                if not isinstance(code, int):
                    continue
                info = ensure(code)
                mission_name = values[index_of["NAME"]]
                if isinstance(mission_name, str):
                    info.mission_name = mission_name
            continue

        if name == "Story" and {"ID", "NAME"} <= index_of.keys():
            for row in rows:
                values = row.get("values", [])
                if not isinstance(values, list):
                    continue
                code = values[index_of["ID"]]
                if not isinstance(code, int):
                    continue
                info = ensure(code)
                story_name = values[index_of["NAME"]]
                if isinstance(story_name, str):
                    info.story_name = story_name
            continue

        if name == "StoryDesc" and {"ID", "CHAPTER", "MEMO"} <= index_of.keys():
            for row in rows:
                values = row.get("values", [])
                if not isinstance(values, list):
                    continue
                code = values[index_of["ID"]]
                if not isinstance(code, int):
                    continue
                info = ensure(code)
                chapter = values[index_of["CHAPTER"]]
                memo = values[index_of["MEMO"]]
                if isinstance(chapter, str):
                    info.chapter = chapter
                if isinstance(memo, str):
                    info.story_desc = memo
            continue

    return result


def run_runtime_json(*args: str) -> Any:
    proc = subprocess.run(
        [str(RUNTIME_EXE), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or f"runtime exit code {proc.returncode}")
    return json.loads(proc.stdout)


def load_function_table(csb_path: Path) -> list[FunctionInfo]:
    payload = run_runtime_json("list-functions", str(csb_path))
    probe_payload = run_runtime_json("probe", str(csb_path))
    layout_probe = probe_payload.get("layout_probe", {})
    complex_records = layout_probe.get("complex_records", [])
    section_complex_func_count = int(layout_probe.get("section_complex_func_count", 0) or 0)
    function_records = complex_records[2 : 2 + section_complex_func_count]
    result = []
    for idx, item in enumerate(payload["functions"]):
        function_record = function_records[idx] if idx < len(function_records) else {}
        result.append(
            FunctionInfo(
                function_id=int(item["function_id"]),
                name=str(item["name"]),
                offset=int(item["offset"]),
                entry_offset=int(item["entry_offset"]),
                bytecode_vm_bytes=int(item["bytecode_vm_bytes"]),
                bytecode_compact_size=int(item["bytecode_compact_size"]),
                typeinfo_count=int(function_record.get("typeinfo_count", 0) or 0),
                primary_type_summary=str(function_record.get("primary_type_summary", "") or ""),
                extra_type_summaries=[str(x) for x in function_record.get("extra_type_summaries", []) or []],
            )
        )
    return result


def can_render_direct_script_call(target: FunctionInfo | None) -> bool:
    if target is None:
        return False
    return target.typeinfo_count == 0


def typed_typeinfo_hint(fn: FunctionInfo) -> str | None:
    if fn.typeinfo_count <= 0:
        return None
    extras = fn.extra_type_summaries or []
    extras_text = ", ".join(extras) if extras else "-"
    primary = fn.primary_type_summary or "-"
    return f"primary={primary}; extras=[{extras_text}]"


def typed_prototype_hint(fn: FunctionInfo) -> str | None:
    if fn.typeinfo_count <= 0:
        return None
    ret = fn.primary_type_summary or "void"
    params = fn.extra_type_summaries or []
    params_text = ", ".join(params)
    return f"{ret} {fn.name}({params_text})"


def typed_param_specs(fn: FunctionInfo) -> list[tuple[int, str, str]]:
    params = fn.extra_type_summaries or []
    if not params:
        return []
    slots: list[int] = [0]
    for index in range(1, len(params)):
        slots.append((0x10000 - index) & 0xFFFF)
    return [(slot, param_type, f"arg{idx}") for idx, (slot, param_type) in enumerate(zip(slots, params))]


def can_render_typed_void_signature(fn: FunctionInfo) -> bool:
    return fn.typeinfo_count > 0 and fn.primary_type_summary == "void"


def has_typed_params(fn: FunctionInfo) -> bool:
    return fn.typeinfo_count > 0 and bool(fn.extra_type_summaries)


def normalize_source_type_summary(type_summary: str) -> str:
    normalized = type_summary.strip()
    if normalized == "array<string>":
        return "string"
    return normalized


def render_function_signature(fn: FunctionInfo) -> str:
    if has_typed_params(fn):
        params = typed_param_specs(fn)
        if params:
            params_text = ", ".join(f"{param_type} {param_name}" for _, param_type, param_name in params)
            safe_return_types = {"void", "bool", "int", "uint", "float", "double", "string"}
            normalized_return = normalize_source_type_summary(fn.primary_type_summary)
            return_type = normalized_return if normalized_return in safe_return_types else "void"
            return f"{return_type} {fn.name}({params_text})"
    return f"void {fn.name}()"


def apply_typed_param_aliases_text(text: str, fn: FunctionInfo) -> str:
    aliased = text
    specs = typed_param_specs(fn)
    for slot, _, param_name in sorted(specs, key=lambda item: len(f"local_{item[0]}"), reverse=True):
        aliased = re.sub(rf"\blocal_{slot}\b", param_name, aliased)
    return aliased


def apply_typed_param_aliases_lines(lines: list[str], fn: FunctionInfo) -> list[str]:
    if not has_typed_params(fn):
        return lines
    return [apply_typed_param_aliases_text(line, fn) for line in lines]


def infer_stable_local_aliases(
    instructions: list[Instruction],
    native_signatures: dict[int, NativeSignature],
    runtime_strings: list[str],
) -> dict[int, str]:
    expr_stack: list[Expr] = []
    saved_temp: Expr | None = None
    locals_map: dict[int, Expr] = {}
    local_store_counts: dict[int, int] = {}
    last_return: Expr | None = None

    def pop_expr() -> Expr:
        return expr_stack.pop() if expr_stack else expr_unknown()

    def expr_for_local(slot: int) -> Expr:
        return locals_map.get(slot, Expr(kind="local", text=f"local_{slot}"))

    def parse_expr_slot(expr: Expr) -> int | None:
        if expr.kind == "literal":
            try:
                return int(expr.text, 0)
            except ValueError:
                return None
        if expr.kind == "local" and expr.text.startswith("local_"):
            try:
                return int(expr.text[6:], 0)
            except ValueError:
                return None
        return None

    def slot_from_local_addr(expr: Expr) -> int | None:
        if expr.kind == "local_addr" and expr.text.startswith("&local_"):
            try:
                return int(expr.text[7:], 0)
            except ValueError:
                return None
        return None

    def global_imm_index_from_addr(expr: Expr) -> int | None:
        if expr.kind == "global_imm_addr" and expr.text.startswith("&global_imm_"):
            try:
                return int(expr.text[12:], 0)
            except ValueError:
                return None
        return None

    def deref_expr(expr: Expr) -> Expr:
        slot = slot_from_local_addr(expr)
        if slot is not None:
            return expr_for_local(slot)
        global_imm = global_imm_index_from_addr(expr)
        if global_imm is not None:
            return expr_global_imm_value(global_imm)
        return expr

    def store_local(slot: int, expr: Expr) -> None:
        locals_map[slot] = expr
        local_store_counts[slot] = local_store_counts.get(slot, 0) + 1

    for inst in instructions:
        if inst.opcode == 0x01 and inst.imm_u16 is not None:
            for _ in range(inst.imm_u16):
                expr_stack.append(expr_literal_u32(0))
            continue
        if inst.opcode == 0x02 and inst.imm_u32 is not None:
            expr_stack.append(expr_literal_u32(inst.imm_u32))
            continue
        if inst.opcode == 0x41 and inst.imm_u32 is not None:
            expr_stack.append(expr_global_imm_addr(inst.imm_u32))
            continue
        if inst.opcode == 0x42 and inst.imm_u32 is not None and inst.extra_u32 is not None:
            expr_stack.append(Expr(kind="literal", text=format_double_literal(inst.imm_u32, inst.extra_u32)))
            continue
        if inst.opcode == 0x3F:
            expr_stack.append(expr_literal_u32(0))
            continue
        if inst.opcode == 0x5A and inst.imm_u16 is not None:
            text = runtime_strings[inst.imm_u16] if inst.imm_u16 < len(runtime_strings) else None
            expr_stack.append(Expr(kind="string_lit", text=markdown_quote(text) if text is not None else f"str_idx:{inst.imm_u16}"))
            continue
        if inst.opcode == 0x63 and inst.imm_i32 is not None:
            expr_stack.append(Expr(kind="global", text=format_global_symbol(inst.imm_i32)))
            continue
        if inst.opcode == 0x04 and inst.imm_u16 is not None:
            expr_stack.append(expr_for_local(inst.imm_u16))
            continue
        if inst.opcode == 0x07 and inst.imm_u16 is not None:
            expr_stack.append(Expr(kind="local_addr", text=f"&local_{inst.imm_u16}"))
            continue
        if inst.opcode == 0x09 and len(expr_stack) >= 2:
            expr_stack[-1], expr_stack[-2] = expr_stack[-2], expr_stack[-1]
            continue
        if inst.opcode == 0x58:
            expr_stack.append(last_return if last_return is not None else expr_unknown())
            continue
        if inst.opcode == 0x59:
            expr_stack.append(expr_unknown())
            continue
        if inst.opcode == 0x03:
            expr_stack.append(deref_expr(pop_expr()))
            continue
        if inst.opcode in (0x74, 0x75):
            expr_stack.append(deref_expr(pop_expr()))
            continue
        if inst.opcode == 0x08 and inst.imm_u16 is not None:
            store_local(inst.imm_u16, pop_expr())
            continue
        if inst.opcode == 0x70 and inst.imm_u16 is not None:
            store_local(inst.imm_u16, last_return if last_return is not None else expr_unknown(f"local_{inst.imm_u16}"))
            last_return = None
            continue
        if inst.opcode == 0x6F and inst.imm_u16 is not None:
            last_return = expr_for_local(inst.imm_u16)
            store_local(inst.imm_u16, expr_literal_u32(0))
            continue
        if inst.opcode in {0x05, 0x06, 0x39, 0x3A}:
            addr = pop_expr()
            value = expr_stack[-1] if inst.opcode == 0x05 and expr_stack else pop_expr()
            slot = slot_from_local_addr(addr)
            if slot is not None:
                store_local(slot, value)
            continue
        if inst.opcode == 0x0A:
            saved_temp = expr_stack[-1] if expr_stack else expr_unknown()
            continue
        if inst.opcode == 0x0B:
            expr_stack.append(saved_temp if saved_temp is not None else expr_unknown())
            continue
        if inst.opcode == 0x00 and inst.imm_u16 is not None:
            for _ in range(min(inst.imm_u16, len(expr_stack))):
                expr_stack.pop()
            continue
        if inst.opcode == 0x11:
            expr_stack.append(Expr(kind="bool", text=negate_expr(expr_text(pop_expr()))))
            continue
        if inst.opcode in INT_BINARY_OPERATORS:
            rhs = pop_expr()
            lhs = pop_expr()
            operator = INT_BINARY_OPERATORS[inst.opcode]
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(lhs)} {operator} {expr_text(rhs)})"))
            continue
        if inst.opcode == 0x1C:
            operand = pop_expr()
            expr_stack.append(Expr(kind="arith", text=f"-({expr_text(operand)})"))
            continue
        if inst.opcode in INT_IMMEDIATE_OPERATORS and inst.imm_i32 is not None:
            lhs = pop_expr()
            rhs = expr_literal_i32(inst.imm_i32)
            operator = INT_IMMEDIATE_OPERATORS[inst.opcode]
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(lhs)} {operator} {expr_text(rhs)})"))
            continue
        if inst.opcode == 0x76 and inst.imm_u16 is not None and len(expr_stack) > inst.imm_u16:
            slot = parse_expr_slot(expr_stack[-1 - inst.imm_u16])
            expr_stack[-1 - inst.imm_u16] = expr_for_local(slot) if slot is not None else expr_unknown()
            continue
        if inst.opcode == 0x6D:
            if expr_stack and expr_stack[-1].kind == "local_addr":
                expr_stack.pop()
            continue
        if inst.opcode == 0x61 and inst.imm_i32 is not None:
            if inst.imm_i32 == -19:
                last_return = pop_expr() if expr_stack else expr_unknown("string_builder")
                continue
            if inst.imm_i32 == -26 and len(expr_stack) >= 2:
                top = pop_expr()
                below = pop_expr()
                call_expr = Expr(kind="call", text=f"({expr_text(top)} + {expr_text(below)})")
                expr_stack.append(call_expr)
                last_return = call_expr
                continue
            signature = native_signatures.get(inst.imm_i32)
            argc = len(signature.param_types) if signature is not None else 0
            args: list[Expr] = [pop_expr() for _ in range(min(argc, len(expr_stack)))]
            if signature is not None and signature.return_type != "void":
                call_text = f"{signature.api_name}({', '.join(expr_text(item) for item in args)})" if args else f"{signature.api_name}()"
                call_expr = Expr(kind="call", text=call_text)
                expr_stack.append(call_expr)
                last_return = call_expr
            else:
                last_return = None
            continue

    aliases: dict[int, str] = {}
    for slot, expr in locals_map.items():
        if local_store_counts.get(slot) != 1:
            continue
        if expr.kind not in {"arith", "bool", "global", "literal", "call", "string_lit", "local"}:
            continue
        if expr.kind == "literal" and expr.text in {"0", "0u", "0.0"}:
            continue
        if expr.text == f"local_{slot}":
            continue
        aliases[slot] = expr.text
    return aliases


def apply_stable_local_aliases_lines(lines: list[str], aliases: dict[int, str]) -> list[str]:
    if not aliases:
        return lines
    # A reconstructed assignment materializes the local. Substituting an
    # expression for it would replace the assignment target as well as reads.
    assigned_slots = {
        int(match[1])
        for line in lines
        if (match := re.match(r"\s*local_(\d+)\s*=(?!=)", line))
    }
    result = list(lines)
    for slot, replacement in sorted(aliases.items(), key=lambda item: len(f"local_{item[0]}"), reverse=True):
        if slot in assigned_slots:
            continue
        pattern = rf"\blocal_{slot}\b"
        result = [re.sub(pattern, replacement, line) for line in result]
    return result


def normalize_stable_aliases_for_function(aliases: dict[int, str], fn: FunctionInfo) -> dict[int, str]:
    if not aliases:
        return aliases
    return {slot: apply_typed_param_aliases_text(text, fn) for slot, text in aliases.items()}


PAL4_RESERVED_IDENTIFIERS = {
    "if",
    "else",
    "while",
    "for",
    "switch",
    "case",
    "default",
    "break",
    "continue",
    "return",
    "true",
    "false",
    "void",
    "int",
    "uint",
    "float",
    "double",
    "bool",
    "string",
}


def snake_case_identifier(name: str) -> str:
    if not name:
        return ""
    cleaned = safe_identifier(name)
    cleaned = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", cleaned)
    cleaned = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned.lower()


def parse_string_literal_text(text: str) -> str | None:
    normalized = strip_balanced_outer_parens(text.strip())
    match = re.fullmatch(r'"((?:[^"\\]|\\.)*)"', normalized)
    if not match:
        return None
    inner = match.group(1)
    return inner.replace('\\"', '"').replace("\\\\", "\\")


def parse_constant_string_expr(text: str) -> str | None:
    normalized = strip_balanced_outer_parens(text.strip())
    literal = parse_string_literal_text(normalized)
    if literal is not None:
        return literal
    parts = split_top_level(normalized, "+")
    if len(parts) <= 1:
        return None
    resolved_parts: list[str] = []
    for part in parts:
        item = parse_string_literal_text(part)
        if item is None:
            return None
        resolved_parts.append(item)
    return "".join(resolved_parts)


def parse_int_literal_expr(text: str) -> int | None:
    normalized = strip_balanced_outer_parens(text.strip())
    if not normalized:
        return None
    try:
        return int(normalized, 0)
    except ValueError:
        return None


def semantic_base_name_for_call(call_name: str, args: list[str]) -> str | None:
    if call_name == "giUiTimerGetSaveData":
        return "ui_timer_save_data"

    if call_name == "giGetVisibleObject" and len(args) == 1:
        object_name = parse_constant_string_expr(args[0])
        if object_name:
            return f"{snake_case_identifier(object_name)}_visible"

    if call_name == "giGetVisibleMonster" and len(args) == 1:
        monster_name = parse_constant_string_expr(args[0])
        if monster_name:
            return f"{snake_case_identifier(monster_name)}_visible"
        return "visible_monster"

    if call_name == "giGetPropertyNumb":
        property_id = parse_int_literal_expr(args[0]) if args else None
        if property_id is not None and property_id >= 0:
            return f"property_{property_id}_count"
        return "property_count"

    if call_name == "giCheckPackProperty":
        property_id = parse_int_literal_expr(args[0]) if args else None
        if property_id is not None and property_id >= 0:
            return f"has_property_{property_id}"
        return "has_pack_property"

    if call_name == "giCheckEquipInInventory":
        equip_id = parse_int_literal_expr(args[0]) if args else None
        if equip_id is not None and equip_id >= 0:
            return f"has_equipment_{equip_id}_in_inventory"
        return "has_equipment_in_inventory"

    if call_name == "giGetMoney":
        return "money_amount"

    if call_name == "giGetRandnum":
        lower_bound = parse_int_literal_expr(args[0]) if len(args) >= 1 else None
        upper_bound = parse_int_literal_expr(args[1]) if len(args) >= 2 else None
        if lower_bound is not None and upper_bound is not None:
            return f"random_{lower_bound}_{upper_bound}"
        return "random_value"

    if call_name == "giPlayerGetLeader":
        return "leader_player_id"

    if call_name == "giPlayerCurrentGetPosX":
        return "current_player_pos_x"
    if call_name == "giPlayerCurrentGetPosY":
        return "current_player_pos_y"
    if call_name == "giPlayerCurrentGetPosZ":
        return "current_player_pos_z"

    if not call_name.startswith("gi"):
        return None

    raw_name = call_name[2:]
    if raw_name.startswith("Is") and len(raw_name) > 2:
        return f"is_{snake_case_identifier(raw_name[2:])}"
    if raw_name.startswith("Has") and len(raw_name) > 3:
        return f"has_{snake_case_identifier(raw_name[3:])}"
    if raw_name.startswith("Can") and len(raw_name) > 3:
        return f"can_{snake_case_identifier(raw_name[3:])}"
    if raw_name.startswith("Check") and len(raw_name) > 5:
        return snake_case_identifier(raw_name[5:])
    if raw_name.startswith("Get") and len(raw_name) > 3:
        return snake_case_identifier(raw_name[3:])

    infix_get_match = re.fullmatch(r"(.+?)Get(.+)", raw_name)
    if infix_get_match is not None:
        return snake_case_identifier(f"{infix_get_match.group(1)}_{infix_get_match.group(2)}")
    return None


def semantic_local_identifier(base_name: str, reserved: set[str]) -> str | None:
    candidate = snake_case_identifier(base_name)
    if not candidate:
        return None
    if candidate in PAL4_RESERVED_IDENTIFIERS:
        candidate = f"{candidate}_value"
    if candidate in reserved:
        return None
    return candidate


def infer_semantic_local_aliases(
    body_lines: list[str],
    current_function: FunctionInfo,
    native_signatures_by_name: dict[str, NativeSignature],
) -> dict[int, str]:
    assignment_counts: dict[int, int] = {}
    slot_exprs: dict[int, str] = {}
    for raw_line in body_lines:
        line = strip_line_comment_preserving_strings(raw_line).strip()
        assignment_match = re.fullmatch(r"(local_\d+)\s*=\s*(.+);", line)
        if assignment_match is None:
            continue
        slot = parse_local_slot(assignment_match.group(1))
        if slot is None:
            continue
        assignment_counts[slot] = assignment_counts.get(slot, 0) + 1
        slot_exprs[slot] = assignment_match.group(2).strip()

    reserved = set(PAL4_RESERVED_IDENTIFIERS)
    reserved.add(current_function.name)
    for index in range(len(current_function.extra_type_summaries or [])):
        reserved.add(f"arg{index}")

    candidates: dict[int, str] = {}
    used_names: set[str] = set()
    for slot, rhs in sorted(slot_exprs.items()):
        if assignment_counts.get(slot) != 1:
            continue
        parsed_call = parse_simple_call_expr(rhs)
        if parsed_call is None:
            continue
        call_name, args = parsed_call
        signature = native_signatures_by_name.get(call_name)
        if signature is None:
            continue
        return_type = normalize_local_decl_type(signature.return_type)
        if return_type is None or return_type == "void":
            continue
        base_name = semantic_base_name_for_call(call_name, args)
        if base_name is None:
            continue
        identifier = semantic_local_identifier(base_name, reserved | used_names)
        if identifier is None:
            continue
        candidates[slot] = identifier
        used_names.add(identifier)
    return candidates


def apply_semantic_local_aliases_lines(lines: list[str], aliases: dict[int, str]) -> list[str]:
    if not aliases:
        return lines
    result = list(lines)
    for slot, replacement in sorted(aliases.items(), key=lambda item: len(f"local_{item[0]}"), reverse=True):
        pattern = rf"\blocal_{slot}\b"
        result = [re.sub(pattern, replacement, line) for line in result]
    return result


SAFE_LOCAL_DECL_TYPES = {"bool", "int", "uint", "float", "double", "string"}
LOCAL_DECL_DEFAULTS = {
    "bool": "false",
    "int": "0",
    "uint": "0",
    "float": "0.0",
    "double": "0.0",
    "string": '""',
}
LOCAL_TYPE_TIEBREAKER = {
    "string": 60,
    "double": 50,
    "float": 45,
    "int": 40,
    "uint": 35,
    "bool": 30,
}


def normalize_local_decl_type(type_name: str | None) -> str | None:
    if not type_name:
        return None
    normalized = normalize_source_type_summary(type_name)
    if normalized == "bits":
        return "uint"
    if normalized in SAFE_LOCAL_DECL_TYPES:
        return normalized
    return None


def build_script_signature_maps(all_functions: list[FunctionInfo]) -> tuple[dict[str, str], dict[str, list[str]]]:
    return_types: dict[str, str] = {}
    param_types: dict[str, list[str]] = {}
    for fn in all_functions:
        normalized_return = normalize_local_decl_type(fn.primary_type_summary)
        if normalized_return and normalized_return != "void":
            return_types[fn.name] = normalized_return
        normalized_params = [
            item for item in (normalize_local_decl_type(type_name) for type_name in (fn.extra_type_summaries or [])) if item is not None
        ]
        if normalized_params:
            param_types[fn.name] = normalized_params
    return return_types, param_types


def strip_line_comment_preserving_strings(text: str) -> str:
    in_string = False
    escaped = False
    for index, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_string:
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if not in_string and ch == "/" and index + 1 < len(text) and text[index + 1] == "/":
            return text[:index].rstrip()
    return text.rstrip()


def split_top_level(text: str, delimiter: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    in_string = False
    escaped = False
    start = 0
    index = 0
    while index < len(text):
        ch = text[index]
        if escaped:
            escaped = False
            index += 1
            continue
        if ch == "\\" and in_string:
            escaped = True
            index += 1
            continue
        if ch == '"':
            in_string = not in_string
            index += 1
            continue
        if not in_string:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif depth == 0 and text.startswith(delimiter, index):
                parts.append(text[start:index].strip())
                index += len(delimiter)
                start = index
                continue
        index += 1
    if start == 0:
        return [text.strip()]
    parts.append(text[start:].strip())
    return parts


def parse_simple_call_expr(text: str) -> tuple[str, list[str]] | None:
    normalized = strip_balanced_outer_parens(text.strip())
    match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\(", normalized)
    if not match:
        return None
    open_index = normalized.find("(", match.start(1))
    if open_index < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    close_index = -1
    for index in range(open_index, len(normalized)):
        ch = normalized[index]
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_string:
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close_index = index
                break
    if close_index != len(normalized) - 1:
        return None
    args_text = normalized[open_index + 1 : close_index].strip()
    args = split_top_level(args_text, ",") if args_text else []
    return match.group(1), args


def parse_local_slot(text: str) -> int | None:
    match = re.fullmatch(r"local_(\d+)", strip_balanced_outer_parens(text.strip()))
    if not match:
        return None
    return int(match.group(1))


def iter_local_slots(text: str) -> list[int]:
    return [int(match.group(1)) for match in re.finditer(r"\blocal_(\d+)\b", text)]


def add_local_type_evidence(evidence: dict[int, dict[str, int]], slot: int, type_name: str | None, score: int) -> None:
    normalized = normalize_local_decl_type(type_name)
    if normalized is None or normalized == "void":
        return
    slot_scores = evidence.setdefault(slot, {})
    slot_scores[normalized] = max(score, slot_scores.get(normalized, 0))


def choose_local_types(evidence: dict[int, dict[str, int]]) -> dict[int, str]:
    chosen: dict[int, str] = {}
    for slot, slot_scores in evidence.items():
        if not slot_scores:
            continue
        chosen[slot] = max(slot_scores.items(), key=lambda item: (item[1], LOCAL_TYPE_TIEBREAKER.get(item[0], 0)))[0]
    return chosen


def infer_expr_result_type(
    expr: str,
    known_types: dict[int, str],
    native_signatures_by_name: dict[str, NativeSignature],
    script_return_types_by_name: dict[str, str],
) -> str | None:
    normalized = strip_balanced_outer_parens(expr.strip())
    if not normalized:
        return None
    slot = parse_local_slot(normalized)
    if slot is not None:
        return known_types.get(slot)
    if re.fullmatch(r'"(?:[^"\\]|\\.)*"', normalized):
        return "string"
    if normalized in {"true", "false"}:
        return "bool"
    if re.fullmatch(r"-?\d+", normalized):
        return "int"
    if re.fullmatch(r"-?(?:\d+\.\d*|\d*\.\d+)(?:[eE][-+]?\d+)?", normalized) or re.fullmatch(r"-?\d+[eE][-+]?\d+", normalized):
        return "float"
    if normalized.startswith("!(") and strip_balanced_outer_parens(normalized[1:]) == normalized[2:-1].strip():
        return "bool"
    if comparison_complement_key(normalized) is not None:
        return "bool"
    parsed_call = parse_simple_call_expr(normalized)
    if parsed_call is not None:
        call_name, _ = parsed_call
        signature = native_signatures_by_name.get(call_name)
        if signature is not None:
            return normalize_local_decl_type(signature.return_type)
        return script_return_types_by_name.get(call_name)
    for delimiter in ("+", "-", "*", "/", "%"):
        parts = split_top_level(normalized, delimiter)
        if len(parts) <= 1:
            continue
        part_types = [
            infer_expr_result_type(part, known_types, native_signatures_by_name, script_return_types_by_name)
            for part in parts
        ]
        if delimiter == "+" and any(part_type == "string" for part_type in part_types):
            return "string"
        if any(part_type in {"double", "float"} for part_type in part_types):
            return "float"
        if any(part_type in {"int", "uint"} for part_type in part_types):
            return "int"
    return None


def collect_call_arg_type_evidence(
    expr: str,
    evidence: dict[int, dict[str, int]],
    native_signatures_by_name: dict[str, NativeSignature],
    script_param_types_by_name: dict[str, list[str]],
) -> None:
    parsed_call = parse_simple_call_expr(expr)
    if parsed_call is None:
        return
    call_name, args = parsed_call
    signature = native_signatures_by_name.get(call_name)
    expected_types = signature.param_types if signature is not None else script_param_types_by_name.get(call_name, [])
    for arg_text, expected_type in zip(args, expected_types):
        normalized_type = normalize_local_decl_type(expected_type)
        if normalized_type is None:
            continue
        arg_slot = parse_local_slot(arg_text)
        if arg_slot is not None:
            add_local_type_evidence(evidence, arg_slot, normalized_type, 6)
            continue
        if normalized_type == "string":
            for slot in iter_local_slots(arg_text):
                add_local_type_evidence(evidence, slot, "string", 3)


def collect_expected_expr_local_evidence(expr: str, expected_type: str, evidence: dict[int, dict[str, int]]) -> None:
    normalized = strip_balanced_outer_parens(expr.strip())
    direct_slot = parse_local_slot(normalized)
    if direct_slot is not None:
        add_local_type_evidence(evidence, direct_slot, expected_type, 5)
        return
    if expected_type == "string":
        for part in split_top_level(normalized, "+"):
            slot = parse_local_slot(part)
            if slot is not None:
                add_local_type_evidence(evidence, slot, "string", 4)


def collect_condition_local_type_evidence(
    condition_text: str,
    evidence: dict[int, dict[str, int]],
    known_types: dict[int, str],
    native_signatures_by_name: dict[str, NativeSignature],
    script_return_types_by_name: dict[str, str],
    script_param_types_by_name: dict[str, list[str]],
) -> None:
    normalized = strip_balanced_outer_parens(condition_text.strip())
    if not normalized:
        return
    for op in ("||", "&&"):
        parts = split_top_level_bool(normalized, op)
        if len(parts) > 1:
            for part in parts:
                collect_condition_local_type_evidence(
                    part,
                    evidence,
                    known_types,
                    native_signatures_by_name,
                    script_return_types_by_name,
                    script_param_types_by_name,
                )
            return
    if normalized.startswith("!(") and strip_balanced_outer_parens(normalized[1:]) == normalized[2:-1].strip():
        inner = normalized[2:-1].strip()
        inner_slot = parse_local_slot(inner)
        if inner_slot is not None:
            add_local_type_evidence(evidence, inner_slot, "bool", 2)
        else:
            collect_condition_local_type_evidence(
                inner,
                evidence,
                known_types,
                native_signatures_by_name,
                script_return_types_by_name,
                script_param_types_by_name,
            )
        return
    comparison = comparison_complement_key(normalized)
    if comparison is not None:
        lhs, op, rhs = comparison
        lhs_slot = parse_local_slot(lhs)
        rhs_slot = parse_local_slot(rhs)
        lhs_type = infer_expr_result_type(lhs, known_types, native_signatures_by_name, script_return_types_by_name)
        rhs_type = infer_expr_result_type(rhs, known_types, native_signatures_by_name, script_return_types_by_name)
        if lhs_slot is not None:
            inferred = rhs_type
            if inferred is None and op in {"<", ">", "<=", ">="}:
                inferred = "int"
            add_local_type_evidence(evidence, lhs_slot, inferred, 5)
        if rhs_slot is not None:
            inferred = lhs_type
            if inferred is None and op in {"<", ">", "<=", ">="}:
                inferred = "int"
            add_local_type_evidence(evidence, rhs_slot, inferred, 5)
        collect_call_arg_type_evidence(lhs, evidence, native_signatures_by_name, script_param_types_by_name)
        collect_call_arg_type_evidence(rhs, evidence, native_signatures_by_name, script_param_types_by_name)
        return
    direct_slot = parse_local_slot(normalized)
    if direct_slot is not None:
        add_local_type_evidence(evidence, direct_slot, "bool", 2)
        return
    collect_call_arg_type_evidence(normalized, evidence, native_signatures_by_name, script_param_types_by_name)


def infer_local_declaration_lines(
    body_lines: list[str],
    current_function: FunctionInfo,
    native_signatures_by_name: dict[str, NativeSignature],
    script_return_types_by_name: dict[str, str],
    script_param_types_by_name: dict[str, list[str]],
) -> list[str]:
    code_lines = [strip_line_comment_preserving_strings(line).strip() for line in body_lines if strip_line_comment_preserving_strings(line).strip()]
    seen_slots = sorted({slot for line in code_lines for slot in iter_local_slots(line)})
    if not seen_slots:
        return []
    evidence: dict[int, dict[str, int]] = {}
    normalized_return_type = normalize_local_decl_type(current_function.primary_type_summary)
    for _ in range(4):
        known_types = choose_local_types(evidence)
        previous = dict(known_types)
        for line in code_lines:
            assignment_match = re.fullmatch(r"(local_\d+)\s*=\s*(.+);", line)
            if assignment_match:
                lhs_slot = parse_local_slot(assignment_match.group(1))
                rhs = assignment_match.group(2).strip()
                rhs_type = infer_expr_result_type(rhs, known_types, native_signatures_by_name, script_return_types_by_name)
                if lhs_slot is not None:
                    add_local_type_evidence(evidence, lhs_slot, rhs_type, 6)
                if rhs_type == "string":
                    collect_expected_expr_local_evidence(rhs, "string", evidence)
                collect_call_arg_type_evidence(rhs, evidence, native_signatures_by_name, script_param_types_by_name)
                continue

            return_match = re.fullmatch(r"return\s+(.+);", line)
            if return_match:
                if normalized_return_type is not None and normalized_return_type != "void":
                    returned_expr = return_match.group(1).strip()
                    collect_expected_expr_local_evidence(returned_expr, normalized_return_type, evidence)
                    collect_call_arg_type_evidence(returned_expr, evidence, native_signatures_by_name, script_param_types_by_name)
                continue

            control_match = re.fullmatch(r"(if|while)\s*\((.+)\)", line)
            if control_match:
                collect_condition_local_type_evidence(
                    control_match.group(2),
                    evidence,
                    known_types,
                    native_signatures_by_name,
                    script_return_types_by_name,
                    script_param_types_by_name,
                )
                continue

            collect_call_arg_type_evidence(line.rstrip(";"), evidence, native_signatures_by_name, script_param_types_by_name)
        if choose_local_types(evidence) == previous:
            break

    final_types = choose_local_types(evidence)
    declaration_lines: list[str] = []
    for slot in seen_slots:
        type_name = final_types.get(slot, "int")
        initializer = LOCAL_DECL_DEFAULTS.get(type_name, "0")
        declaration_lines.append(f"    {type_name} local_{slot} = {initializer};")
    if declaration_lines and body_lines:
        declaration_lines.append("")
    return declaration_lines


def render_typed_script_call_source_line(call: ReconstructedScriptCall) -> str:
    line = call.source_line or f"{call.function_name}();"
    return re.sub(r"/\*\s*[^*]+\s*\*/\s*", "", line)


def is_local_only_comment(note_line: str) -> bool:
    stripped = note_line.strip()
    return stripped.startswith("// local_")


COMPILE_BACK_REUSE_LOCAL_CONDITION_CALLS = {
    "giGetRandnum",
    "giGetQuestDialogResult",
    "giSelectDialogGetLastSelect",
}


def split_code_and_comment_preserving_strings(text: str) -> tuple[str, str]:
    in_string = False
    escaped = False
    for index, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_string:
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if not in_string and ch == "/" and index + 1 < len(text) and text[index + 1] == "/":
            return text[:index].rstrip(), text[index:]
    return text.rstrip(), ""


def normalize_compile_back_condition_text(text: str) -> str:
    normalized = strip_balanced_outer_parens(text.strip())
    match = re.fullmatch(r"bool\((.+)\)\s*==\s*bool\((0|1)\)", normalized)
    if match:
        inner = strip_balanced_outer_parens(match.group(1).strip())
        return inner if match.group(2) == "1" else negate_expr(inner)
    match = re.fullmatch(r"bool\((.+)\)", normalized)
    if match:
        return strip_balanced_outer_parens(match.group(1).strip())
    return text.strip()


def rewrite_compile_back_control_line(line: str) -> str:
    code, comment = split_code_and_comment_preserving_strings(line)
    match = re.fullmatch(r"(\s*)(if|while)\s*\((.+)\)", code)
    if match is None:
        return line
    indent, keyword, condition = match.groups()
    normalized_condition = normalize_compile_back_condition_text(condition)
    rebuilt = f"{indent}{keyword} ({normalized_condition})"
    return f"{rebuilt} {comment}".rstrip() if comment else rebuilt


def local_used_after_index(lines: list[str], local_name: str, start_index: int) -> bool:
    pattern = re.compile(rf"\b{re.escape(local_name)}\b")
    for line in lines[start_index:]:
        code, _ = split_code_and_comment_preserving_strings(line)
        if pattern.search(code):
            return True
    return False


def normalize_compile_back_body_lines(lines: list[str]) -> list[str]:
    if not lines:
        return lines

    normalized = [rewrite_compile_back_control_line(line) for line in lines]
    kept: list[str] = []
    index = 0
    while index < len(normalized):
        line = normalized[index]
        code, comment = split_code_and_comment_preserving_strings(line)
        assign_match = re.fullmatch(r"(\s*)(local_\d+)\s*=\s*(.+);", code)
        if assign_match is not None:
            indent, local_name, rhs = assign_match.groups()
            next_index = index + 1
            while next_index < len(normalized) and not split_code_and_comment_preserving_strings(normalized[next_index])[0].strip():
                next_index += 1
            if next_index < len(normalized):
                next_code, next_comment = split_code_and_comment_preserving_strings(normalized[next_index])
                control_match = re.fullmatch(r"(\s*)(if|while)\s*\((.+)\)", next_code)
                if control_match is not None:
                    next_indent, keyword, condition = control_match.groups()
                    normalized_condition = normalize_compile_back_condition_text(condition)
                    replacement_condition: str | None = None
                    replacement_requires_assignment = False
                    simple_call = parse_simple_call_expr(rhs.strip())
                    if (
                        simple_call is not None
                        and simple_call[0] in COMPILE_BACK_REUSE_LOCAL_CONDITION_CALLS
                        and rhs.strip() in normalized_condition
                    ):
                        replacement_condition = normalized_condition.replace(rhs.strip(), local_name)
                        replacement_requires_assignment = True
                    bare_condition = strip_balanced_outer_parens(normalized_condition)
                    if replacement_condition is None and bare_condition == local_name:
                        replacement_condition = rhs.strip()
                    elif replacement_condition is None and bare_condition in {rhs.strip(), strip_balanced_outer_parens(rhs.strip())}:
                        replacement_condition = normalized_condition
                    elif replacement_condition is None and bare_condition in {f"!({local_name})", f"!{local_name}"}:
                        replacement_condition = negate_expr(rhs.strip())
                    if replacement_condition is not None:
                        rebuilt = f"{next_indent}{keyword} ({replacement_condition})"
                        normalized[next_index] = f"{rebuilt} {next_comment}".rstrip() if next_comment else rebuilt
                        if replacement_requires_assignment or local_used_after_index(normalized, local_name, next_index + 1):
                            kept.append(line)
                            index += 1
                            continue
                        index += 1
                        continue
        kept.append(line)
        index += 1
    return kept


def leading_indent_units(line: str) -> int:
    count = 0
    while line.startswith("    " * (count + 1)):
        count += 1
    return count


def strip_story_comments_from_condition(text: str) -> str:
    return re.sub(r"/\*.*?\*/", "", text).strip()


def parse_if_condition_from_line(line: str) -> str | None:
    code, _ = split_code_and_comment_preserving_strings(line)
    match = re.fullmatch(r"\s*if\s*\((.+)\)", code.strip())
    if match is None:
        return None
    return match.group(1).strip()


@dataclass(frozen=True)
class RenderedRawStmt:
    text: str


@dataclass(frozen=True)
class RenderedIfStmt:
    condition: str
    then_block: tuple["RenderedStmt", ...]
    else_block: tuple["RenderedStmt", ...] | None = None


RenderedStmt = RenderedRawStmt | RenderedIfStmt


def parse_rendered_block_stmt(
    lines: list[str],
    start_index: int,
    indent: int,
) -> tuple[RenderedStmt, int] | None:
    if start_index >= len(lines):
        return None
    line = lines[start_index]
    if leading_indent_units(line) != indent:
        return None
    condition = parse_if_condition_from_line(line)
    if condition is None:
        content = line[len("    " * indent) :] if line.startswith("    " * indent) else line.lstrip()
        return RenderedRawStmt(content), start_index + 1

    if start_index + 1 >= len(lines) or leading_indent_units(lines[start_index + 1]) != indent or lines[start_index + 1].strip() != "{":
        content = line[len("    " * indent) :] if line.startswith("    " * indent) else line.lstrip()
        return RenderedRawStmt(content), start_index + 1

    then_block, index = parse_rendered_block(lines, start_index + 2, indent + 1)
    if index >= len(lines) or leading_indent_units(lines[index]) != indent or lines[index].strip() != "}":
        content = line[len("    " * indent) :] if line.startswith("    " * indent) else line.lstrip()
        return RenderedRawStmt(content), start_index + 1
    index += 1

    else_block: tuple[RenderedStmt, ...] | None = None
    if index < len(lines) and leading_indent_units(lines[index]) == indent and lines[index].strip() == "else":
        if index + 1 < len(lines) and leading_indent_units(lines[index + 1]) == indent and lines[index + 1].strip() == "{":
            parsed_else, next_index = parse_rendered_block(lines, index + 2, indent + 1)
            if next_index < len(lines) and leading_indent_units(lines[next_index]) == indent and lines[next_index].strip() == "}":
                else_block = parsed_else
                index = next_index + 1

    return RenderedIfStmt(condition=condition, then_block=then_block, else_block=else_block), index


def parse_rendered_block(
    lines: list[str],
    start_index: int,
    indent: int,
) -> tuple[tuple[RenderedStmt, ...], int]:
    statements: list[RenderedStmt] = []
    index = start_index
    while index < len(lines):
        line = lines[index]
        if line.strip() == "":
            statements.append(RenderedRawStmt(""))
            index += 1
            continue
        current_indent = leading_indent_units(line)
        if current_indent < indent:
            break
        if current_indent == indent and line.strip() == "}":
            break
        parsed = parse_rendered_block_stmt(lines, index, indent)
        if parsed is None:
            break
        statement, index = parsed
        statements.append(statement)
    return tuple(statements), index


def condition_implies(inner_condition: str, outer_condition: str) -> bool:
    inner_clean = strip_story_comments_from_condition(inner_condition)
    outer_clean = strip_story_comments_from_condition(outer_condition)
    if not inner_clean or not outer_clean:
        return False
    return simplify_condition_under_path(outer_clean, inner_clean) == "true"


def normalize_bool_expr_text(text: str) -> str:
    return render_bool_expr(simplify_bool_expr(parse_bool_expr(strip_story_comments_from_condition(text))))


def rewrite_guarded_noop_if(stmt: RenderedIfStmt) -> RenderedIfStmt | None:
    non_blank_then = [item for item in stmt.then_block if not is_blank_rendered_stmt(item)]
    if len(non_blank_then) != 1 or not isinstance(non_blank_then[0], RenderedIfStmt):
        return None
    inner = non_blank_then[0]
    if inner.else_block is not None or stmt.else_block is None:
        return None

    outer_expr = simplify_bool_expr(parse_bool_expr(strip_story_comments_from_condition(stmt.condition)))
    inner_expr = simplify_bool_expr(parse_bool_expr(strip_story_comments_from_condition(inner.condition)))
    if outer_expr.kind != "or" or len(outer_expr.children) != 2:
        return None

    guard_expr: BoolExpr | None = None
    for child in outer_expr.children:
        if child == inner_expr:
            continue
        guard_expr = child
        break
    if guard_expr is None:
        return None

    negated_guard = simplify_bool_expr(BoolExpr(kind="not", children=(guard_expr,)))
    guard_condition = render_bool_expr(negated_guard)
    if guard_condition in {"true", "false"}:
        return None

    return RenderedIfStmt(
        condition=guard_condition,
        then_block=(
            RenderedIfStmt(
                condition=inner.condition,
                then_block=inner.then_block,
                else_block=stmt.else_block,
            ),
        ),
        else_block=None,
    )


def is_blank_rendered_stmt(stmt: RenderedStmt) -> bool:
    return isinstance(stmt, RenderedRawStmt) and not stmt.text.strip()


def is_side_effect_free_condition_text(text: str) -> bool:
    stripped = strip_story_comments_from_condition(text)
    return re.search(r"\b[A-Za-z_]\w*\s*\(", stripped) is None


def collect_rendered_if_chain(stmt: RenderedIfStmt) -> tuple[list[tuple[str, tuple[RenderedStmt, ...]]], tuple[RenderedStmt, ...] | None]:
    branches: list[tuple[str, tuple[RenderedStmt, ...]]] = []
    current = stmt
    while True:
        branches.append((current.condition, current.then_block))
        if current.else_block is None:
            return branches, None
        non_blank_else = [item for item in current.else_block if not is_blank_rendered_stmt(item)]
        if len(non_blank_else) == 1 and isinstance(non_blank_else[0], RenderedIfStmt):
            current = non_blank_else[0]
            continue
        return branches, current.else_block


def common_rendered_prefix_length(blocks: list[tuple[RenderedStmt, ...]]) -> int:
    if not blocks:
        return 0
    max_len = min(len(block) for block in blocks)
    prefix_len = 0
    for index in range(max_len):
        first = blocks[0][index]
        if not isinstance(first, RenderedRawStmt) or not first.text.strip():
            break
        if any(block[index] != first for block in blocks[1:]):
            break
        prefix_len += 1
    return prefix_len


def rebuild_rendered_if_chain(
    branches: list[tuple[str, tuple[RenderedStmt, ...]]],
    else_block: tuple[RenderedStmt, ...] | None,
) -> RenderedIfStmt:
    current_else = else_block
    for condition, then_block in reversed(branches[1:]):
        current_else = (RenderedIfStmt(condition=condition, then_block=then_block, else_block=current_else),)
    first_condition, first_then = branches[0]
    return RenderedIfStmt(condition=first_condition, then_block=first_then, else_block=current_else)


def hoist_common_prefix_from_pure_if_chain(
    stmt: RenderedIfStmt,
) -> tuple[tuple[RenderedStmt, ...], RenderedIfStmt]:
    branches, else_block = collect_rendered_if_chain(stmt)
    if len(branches) < 2 or any(not is_side_effect_free_condition_text(condition) for condition, _ in branches):
        return (), stmt
    blocks = [then_block for _, then_block in branches]
    if else_block is not None:
        blocks.append(else_block)
    if len(blocks) < 2:
        return (), stmt
    prefix_len = common_rendered_prefix_length(blocks)
    if prefix_len <= 0:
        return (), stmt
    hoisted = blocks[0][:prefix_len]
    trimmed_branches = [(condition, block[prefix_len:]) for condition, block in branches]
    trimmed_else = else_block[prefix_len:] if else_block is not None else None
    return hoisted, rebuild_rendered_if_chain(trimmed_branches, trimmed_else)


def flatten_rendered_if_stmt(stmt: RenderedIfStmt) -> RenderedIfStmt:
    flattened = stmt

    while True:
        non_blank_then = [item for item in flattened.then_block if not is_blank_rendered_stmt(item)]
        if len(non_blank_then) != 1 or not isinstance(non_blank_then[0], RenderedIfStmt):
            break
        inner = non_blank_then[0]
        if inner.else_block is None or flattened.else_block is None:
            break
        if not condition_implies(inner.condition, flattened.condition):
            break
        flattened = RenderedIfStmt(
            condition=inner.condition,
            then_block=inner.then_block,
            else_block=(
                RenderedIfStmt(
                    condition=flattened.condition,
                    then_block=inner.else_block,
                    else_block=flattened.else_block,
                ),
            ),
        )

    rewritten = rewrite_guarded_noop_if(flattened)
    if rewritten is not None:
        flattened = rewritten

    then_block = tuple(flatten_rendered_stmt(item) for item in flattened.then_block)
    else_block = tuple(flatten_rendered_stmt(item) for item in flattened.else_block) if flattened.else_block is not None else None
    return RenderedIfStmt(condition=flattened.condition, then_block=then_block, else_block=else_block)


def flatten_rendered_stmt(stmt: RenderedStmt) -> RenderedStmt:
    if isinstance(stmt, RenderedIfStmt):
        return flatten_rendered_if_stmt(stmt)
    return stmt


def render_rendered_else_if_stmt(stmt: RenderedIfStmt, indent: int, path_condition: str | None = None) -> list[str]:
    prefix = "    " * indent
    rendered_condition = simplify_condition_under_path(stmt.condition, path_condition) or stmt.condition
    lines = [f"{prefix}else if ({rendered_condition})", f"{prefix}{{"]
    then_path_condition = simplify_condition_conjunction(path_condition, rendered_condition)
    lines.extend(render_rendered_block(stmt.then_block, indent + 1, then_path_condition))
    lines.append(f"{prefix}}}")
    if stmt.else_block is not None:
        non_blank_else = [item for item in stmt.else_block if not is_blank_rendered_stmt(item)]
        else_path_condition = simplify_condition_conjunction(path_condition, negate_expr(strip_story_comments_from_condition(rendered_condition)))
        if len(non_blank_else) == 1 and isinstance(non_blank_else[0], RenderedIfStmt) and len(stmt.else_block) == 1:
            lines.extend(render_rendered_else_if_stmt(non_blank_else[0], indent, else_path_condition))
        else:
            lines.append(f"{prefix}else")
            lines.append(f"{prefix}{{")
            lines.extend(render_rendered_block(stmt.else_block, indent + 1, else_path_condition))
            lines.append(f"{prefix}}}")
    return lines


def render_rendered_stmt(stmt: RenderedStmt, indent: int, path_condition: str | None = None) -> list[str]:
    prefix = "    " * indent
    if isinstance(stmt, RenderedRawStmt):
        return [prefix + stmt.text if stmt.text else ""]

    hoisted_prefix, hoisted_stmt = hoist_common_prefix_from_pure_if_chain(stmt)
    if hoisted_prefix:
        lines: list[str] = []
        for item in hoisted_prefix:
            lines.extend(render_rendered_stmt(item, indent, path_condition))
        lines.extend(render_rendered_stmt(hoisted_stmt, indent, path_condition))
        return lines

    rendered_condition = simplify_condition_under_path(stmt.condition, path_condition) or stmt.condition
    lines = [f"{prefix}if ({rendered_condition})", f"{prefix}{{"]
    then_path_condition = simplify_condition_conjunction(path_condition, rendered_condition)
    lines.extend(render_rendered_block(stmt.then_block, indent + 1, then_path_condition))
    lines.append(f"{prefix}}}")
    if stmt.else_block is not None:
        non_blank_else = [item for item in stmt.else_block if not is_blank_rendered_stmt(item)]
        else_path_condition = simplify_condition_conjunction(path_condition, negate_expr(strip_story_comments_from_condition(rendered_condition)))
        if len(non_blank_else) == 1 and isinstance(non_blank_else[0], RenderedIfStmt) and len(stmt.else_block) == 1:
            lines.extend(render_rendered_else_if_stmt(non_blank_else[0], indent, else_path_condition))
        else:
            lines.append(f"{prefix}else")
            lines.append(f"{prefix}{{")
            lines.extend(render_rendered_block(stmt.else_block, indent + 1, else_path_condition))
            lines.append(f"{prefix}}}")
    return lines


def render_rendered_block(statements: tuple[RenderedStmt, ...], indent: int, path_condition: str | None = None) -> list[str]:
    lines: list[str] = []
    for stmt in statements:
        lines.extend(render_rendered_stmt(stmt, indent, path_condition))
    return lines


def flatten_implied_if_else_lines(lines: list[str], indent: int = 1) -> list[str]:
    if not lines:
        return lines
    statements, index = parse_rendered_block(lines, 0, indent)
    if index != len(lines):
        return lines
    flattened = tuple(flatten_rendered_stmt(stmt) for stmt in statements)
    return render_rendered_block(flattened, indent)


def load_trace_events(csb_path: Path, function_name: str, max_steps: int) -> dict[int, dict[str, Any]]:
    payload = run_runtime_json("run", str(csb_path), "--function-name", function_name, "--max-steps", str(max_steps))
    events: dict[int, dict[str, Any]] = {}
    for event in payload.get("events", []):
        events[int(event["offset"])] = event
    return events


def normalize_runtime_string_entry(text: str) -> str:
    if not text.startswith("hex:"):
        return text
    hex_text = text[4:].strip()
    if not hex_text:
        return text
    try:
        blob = bytes(int(part, 16) for part in hex_text.split())
    except ValueError:
        return text
    decoded = blob.decode("gbk", errors="ignore").strip("\x00")
    if decoded:
        return decoded
    return text


def load_runtime_strings(csb_path: Path) -> list[str]:
    payload = run_runtime_json("probe", str(csb_path))
    return [normalize_runtime_string_entry(str(item)) for item in payload.get("runtime_strings", [])]


def build_offset_maps(data: bytes, function: FunctionInfo, vm_lengths: list[int]) -> tuple[dict[int, int], dict[int, int]]:
    compact_to_vm: dict[int, int] = {}
    vm_to_compact: dict[int, int] = {}
    compact_rel = 0
    vm_rel = 0
    while compact_rel < function.bytecode_compact_size:
        pc = function.entry_offset + compact_rel
        op = data[pc]
        compact_len = compact_opcode_len(op)
        vm_len = vm_lengths[op]
        if compact_len <= 0 or vm_len <= 0:
            break
        compact_to_vm[compact_rel] = vm_rel
        vm_to_compact[vm_rel] = compact_rel
        compact_rel += compact_len
        vm_rel += vm_len
    compact_to_vm[compact_rel] = vm_rel
    vm_to_compact[vm_rel] = compact_rel
    return compact_to_vm, vm_to_compact


def translate_vm_target(function: FunctionInfo, compact_rel: int, vm_delta: int, vm_len: int, compact_to_vm: dict[int, int], vm_to_compact: dict[int, int]) -> int | None:
    current_vm = compact_to_vm.get(compact_rel)
    if current_vm is None:
        return None
    target_vm = current_vm + vm_delta + vm_len
    if target_vm < 0:
        return None
    target_rel = vm_to_compact.get(target_vm)
    if target_rel is None:
        return None
    return function.entry_offset + target_rel


def parse_instructions(data: bytes, function: FunctionInfo, vm_lengths: list[int]) -> list[Instruction]:
    compact_to_vm, vm_to_compact = build_offset_maps(data, function, vm_lengths)
    out: list[Instruction] = []
    compact_rel = 0
    while compact_rel < function.bytecode_compact_size:
        offset = function.entry_offset + compact_rel
        op = data[offset]
        compact_len = compact_opcode_len(op)
        vm_len = vm_lengths[op]
        inst = Instruction(
            offset=offset,
            rel_offset=compact_rel,
            opcode=op,
            name=opcode_name(op),
            compact_len=compact_len,
            vm_len=vm_len,
        )
        if compact_len == 3:
            inst.imm_u16 = read_u16(data, offset + 1)
        elif compact_len == 5:
            inst.imm_u32 = read_u32(data, offset + 1)
            inst.imm_i32 = read_i32(data, offset + 1)
        elif compact_len == 9:
            inst.imm_u32 = read_u32(data, offset + 1)
            inst.imm_i32 = read_i32(data, offset + 1)
            inst.extra_u32 = read_u32(data, offset + 5)

        if op in BRANCH_OPS and inst.imm_i32 is not None:
            inst.target_offset = translate_vm_target(
                function,
                compact_rel,
                inst.imm_i32,
                BRANCH_OPS[op][1],
                compact_to_vm,
                vm_to_compact,
            )
        out.append(inst)
        compact_rel += compact_len
    return out


def safe_identifier(name: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z_]", "_", name)
    if not cleaned:
        cleaned = "Generated"
    if cleaned[0].isdigit():
        cleaned = "_" + cleaned
    return cleaned


def csharp_string(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def csharp_uint(value: int) -> str:
    return f"0x{value:08X}u"


def csharp_int(value: int) -> str:
    return str(value)


def event_stack_snapshot(event: dict[str, Any] | None) -> list[str]:
    if not event:
        return []
    if event.get("stack_snapshot"):
        return [str(item) for item in event["stack_snapshot"]]
    if event.get("args"):
        return [str(item) for item in event["args"]]
    return []


def format_trace_snapshot(event: dict[str, Any] | None) -> str:
    snapshot = event_stack_snapshot(event)
    if not snapshot:
        return "Array.Empty<string>()"
    values = ", ".join(csharp_string(item) for item in snapshot)
    return f"new[] {{ {values} }}"


def extract_string_evidence(event: dict[str, Any] | None) -> list[str]:
    if not event:
        return []

    is_string_builder = int(event.get("api_id", 0)) == -19 or str(event.get("api_name", "")) == "StringBuffer_CreateWithCString"
    if is_string_builder:
        snapshot_strings: list[str] = []
        for item in event_stack_snapshot(event):
            if item.startswith("str:"):
                snapshot_strings.append(item[4:])
            elif item.startswith("str_idx:"):
                parts = item.split(":", 2)
                if len(parts) == 3:
                    snapshot_strings.append(parts[2])
            elif item.startswith("csb_str_id:"):
                parts = item.split(":", 2)
                if len(parts) == 3:
                    snapshot_strings.append(parts[2])
        if snapshot_strings:
            return [snapshot_strings[-1]]

    found: list[str] = []
    seen: set[str] = set()

    def add(value: str) -> None:
        if not value or value in seen:
            return
        seen.add(value)
        found.append(value)

    for item in event.get("inferred_strings", []):
        add(str(item))

    for item in event_stack_snapshot(event):
        if item.startswith("str:"):
            add(item[4:])
            continue
        if is_string_builder and item.startswith("str_idx:"):
            parts = item.split(":", 2)
            if len(parts) == 3:
                add(parts[2])
            continue
        if is_string_builder and item.startswith("csb_str_id:"):
            parts = item.split(":", 2)
            if len(parts) == 3:
                add(parts[2])

    return found


def markdown_quote(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def collect_native_api_names(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"\b(gi[A-Za-z0-9_]+)\s*\(", text)))


def render_native_semantic_comment(semantics: NativeSemantics) -> str:
    parts = [semantics.summary]
    if semantics.param_notes:
        param_text = "，".join(f"第{index + 1}参={note}" for index, note in enumerate(semantics.param_notes))
        parts.append(f"参数：{param_text}")
    return "；".join(part for part in parts if part)


def semantic_comment_for_text(text: str, native_semantics: dict[str, NativeSemantics]) -> str | None:
    names = collect_native_api_names(text)
    comments = [render_native_semantic_comment(native_semantics[name]) for name in names if name in native_semantics]
    if not comments:
        return None
    return "；".join(dict.fromkeys(comments))


def append_semantic_comment(text: str, native_semantics: dict[str, NativeSemantics]) -> str:
    comment = semantic_comment_for_text(text, native_semantics)
    if not comment:
        return text
    if "//" in text:
        return text
    return f"{text} // {comment}"


def to_signed32(value: int) -> int:
    value &= 0xFFFFFFFF
    if value & 0x80000000:
        value -= 0x100000000
    return value


def format_float_literal(raw_value: int) -> str:
    value = struct.unpack("<f", struct.pack("<I", raw_value & 0xFFFFFFFF))[0]
    text = f"{value:.9f}".rstrip("0").rstrip(".")
    if text in {"-0", "+0", ""}:
        text = "0"
    if "." not in text:
        text += ".0"
    return text


def format_double_literal(low_value: int, high_value: int) -> str:
    value = struct.unpack("<d", struct.pack("<II", low_value & 0xFFFFFFFF, high_value & 0xFFFFFFFF))[0]
    text = f"{value:.15f}".rstrip("0").rstrip(".")
    if text in {"-0", "+0", ""}:
        text = "0"
    if "." not in text:
        text += ".0"
    return text


def format_symbolic_value(value: SymbolicValue, declared_type: str) -> str:
    if value.kind == "global" and value.text is not None:
        return value.text
    if value.kind == "local" and value.text is not None:
        return value.text
    if declared_type == "string":
        if value.kind in {"string_lit", "string_obj", "string_id"} and value.text is not None:
            return markdown_quote(value.text)
        if value.kind in {"string_expr", "script_call", "local", "global"} and value.text is not None:
            return value.text
        return "/* string */"
    if declared_type == "bool":
        if value.kind in {"call_expr", "script_call"} and value.text is not None:
            return value.text
        if value.raw in (0, 1):
            return "true" if value.raw else "false"
        return "/* bool */"
    if declared_type == "float":
        if value.text is not None and value.kind not in {"string_lit", "string_obj", "string_id"}:
            return value.text
        if value.kind in {"call_expr", "script_call"} and value.text is not None:
            return value.text
        if value.raw is not None:
            return format_float_literal(value.raw)
        return "/* float */"
    if declared_type == "double":
        if value.text is not None:
            return value.text
        return "/* double */"
    if declared_type == "int":
        if value.kind in {"call_expr", "script_call", "int_expr"} and value.text is not None:
            return value.text
        if value.raw is not None:
            return str(to_signed32(value.raw))
        return "/* int */"
    if declared_type == "uint":
        if value.kind in {"call_expr", "script_call", "int_expr"} and value.text is not None:
            return value.text
        if value.raw is not None:
            return str(value.raw & 0xFFFFFFFF)
        return "/* uint */"
    if declared_type == "bits":
        if value.raw is not None:
            return f"0x{value.raw & 0xFFFFFFFF:08X}"
        return "/* bits */"
    if value.text is not None:
        return markdown_quote(value.text)
    if value.raw is not None:
        return f"0x{value.raw & 0xFFFFFFFF:08X}"
    return "/* unknown */"


def format_symbolic_value_for_type_summary(value: SymbolicValue, type_summary: str) -> str:
    normalized = type_summary.strip()
    if normalized == "bool":
        return format_symbolic_value(value, "bool")
    if normalized == "double":
        return format_symbolic_value(value, "double")
    if normalized == "array<string>":
        return format_symbolic_value(value, "string")
    if value.kind in {"global", "local"} and value.text is not None:
        return value.text
    if value.kind == "string_lit" and value.text is not None:
        return markdown_quote(value.text)
    if value.text is not None and value.kind not in {"string_obj"}:
        return value.text
    if value.raw is not None:
        return str(to_signed32(value.raw))
    return "/* unknown */"


def normalize_reconstructed_args(api_name: str, rendered_args: list[str]) -> list[str]:
    return list(rendered_args)


def has_unresolved_placeholder_args(rendered_args: list[str]) -> bool:
    return any(arg.startswith("/* ") and arg.endswith(" */") for arg in rendered_args)


def clone_symbolic_value(
    value: SymbolicValue,
    *,
    slot: int | None = None,
    kind: str | None = None,
    text: str | None = None,
    origin_offset: int | None = None,
) -> SymbolicValue:
    return SymbolicValue(
        kind=kind if kind is not None else value.kind,
        raw=value.raw,
        text=text if text is not None else value.text,
        slot=slot if slot is not None else value.slot,
        origin_offset=origin_offset if origin_offset is not None else value.origin_offset,
    )


def symbolic_source_expr(value: SymbolicValue) -> str:
    if value.kind in {"string_lit", "string_obj"} and value.text is not None:
        return markdown_quote(value.text)
    if value.text is not None:
        return value.text
    if value.kind == "local" and value.slot is not None:
        return f"local_{value.slot}"
    if value.kind == "global" and value.text is not None:
        return value.text
    if value.raw is not None:
        return str(to_signed32(value.raw))
    return "/* unknown */"


def make_symbolic_unary_expr(value: SymbolicValue, operator: str, *, kind: str = "arith_expr") -> SymbolicValue:
    operand_text = symbolic_source_expr(value)
    if operand_text == "/* unknown */":
        return SymbolicValue(kind="unknown")
    return SymbolicValue(kind=kind, text=f"{operator}({operand_text})")


def make_symbolic_binary_expr(
    lhs: SymbolicValue, rhs: SymbolicValue, operator: str, *, kind: str = "arith_expr"
) -> SymbolicValue:
    lhs_text = symbolic_source_expr(lhs)
    rhs_text = symbolic_source_expr(rhs)
    if lhs_text == "/* unknown */" or rhs_text == "/* unknown */":
        return SymbolicValue(kind="unknown")
    return SymbolicValue(kind=kind, text=f"({lhs_text} {operator} {rhs_text})")


def coerce_symbolic_value_to_floatish(value: SymbolicValue) -> SymbolicValue:
    if value.text is not None and value.kind not in {"string_lit", "string_obj", "string_id"}:
        return clone_symbolic_value(value, kind="arith_expr")
    if value.raw is not None:
        return SymbolicValue(kind="float_lit", text=format_float_literal(value.raw))
    return SymbolicValue(kind="unknown")


def is_empty_string_expr_text(text: str) -> bool:
    return text in {'""', "''"}


def combine_string_source_expr(lhs: SymbolicValue, rhs: SymbolicValue) -> str:
    lhs_text = symbolic_source_expr(lhs)
    rhs_text = symbolic_source_expr(rhs)
    if is_empty_string_expr_text(lhs_text):
        return rhs_text
    if is_empty_string_expr_text(rhs_text):
        return lhs_text
    return f"{lhs_text} + {rhs_text}"


def find_reg1_store_targets(instructions: list[Instruction], native_signatures: dict[int, NativeSignature]) -> dict[int, int]:
    targets: dict[int, int] = {}
    for index, inst in enumerate(instructions):
        if inst.opcode != 0x61 or inst.imm_i32 is None:
            continue
        signature = native_signatures.get(inst.imm_i32)
        if signature is None or signature.return_type == "void":
            continue
        next_index = index + 1
        while next_index < len(instructions) and instructions[next_index].opcode == 0x0D:
            next_index += 1
        if next_index >= len(instructions) or instructions[next_index].opcode != 0x58:
            continue
        store_index = next_index + 1
        while store_index < len(instructions) and instructions[store_index].opcode == 0x0D:
            store_index += 1
        if store_index >= len(instructions):
            continue
        store_inst = instructions[store_index]
        if store_inst.opcode == 0x08 and store_inst.imm_u16 is not None:
            targets[inst.offset] = store_inst.imm_u16
    return targets


def find_integer_reference_updates(instructions: list[Instruction]) -> dict[int, int]:
    loads = {}
    for addr, save, load, arithmetic, restore, store in zip(
        instructions, instructions[1:], instructions[2:], instructions[3:], instructions[4:], instructions[5:]
    ):
        if (
            addr.opcode == 0x07 and addr.imm_u16 is not None
            and save.opcode == 0x0A and load.opcode == 0x03
            and (arithmetic.opcode in INT_BINARY_OPERATORS or arithmetic.opcode in INT_IMMEDIATE_OPERATORS)
            and restore.opcode == 0x0B and store.opcode in {0x05, 0x06}
        ):
            loads[load.offset] = addr.imm_u16
    return loads


def reconstruct_symbolic_state(
    instructions: list[Instruction],
    current_function: FunctionInfo,
    function_by_id: dict[int, FunctionInfo],
    api_names: dict[int, str],
    native_signatures: dict[int, NativeSignature],
    native_semantics: dict[str, NativeSemantics],
    runtime_strings: list[str],
    trace_events: dict[int, dict[str, Any]],
    story_labels: dict[int, StoryCodeInfo],
) -> tuple[dict[int, list[str]], dict[int, ReconstructedCall], dict[int, ReconstructedScriptCall]]:
    stack: list[SymbolicValue] = []
    locals_map: dict[int, SymbolicValue] = {}
    temp_value: SymbolicValue | None = None
    last_return: SymbolicValue | None = None
    annotations: dict[int, list[str]] = {}
    calls: dict[int, ReconstructedCall] = {}
    script_calls: dict[int, ReconstructedScriptCall] = {}
    recent_string_slots: list[int] = []
    terminal_save_offsets: set[int] = set()
    reg1_store_targets = find_reg1_store_targets(instructions, native_signatures)
    integer_reference_updates = find_integer_reference_updates(instructions)
    mutable_integer_locals = set(integer_reference_updates.values())
    restore_before_exit = False
    for inst in reversed(instructions):
        if inst.opcode == 0x0D:
            restore_before_exit = False
            continue
        if inst.opcode == 0x70:
            restore_before_exit = True
            continue
        if inst.opcode == 0x6F and not restore_before_exit:
            terminal_save_offsets.add(inst.offset)

    def pop_many(count: int) -> list[SymbolicValue]:
        popped: list[SymbolicValue] = []
        for _ in range(min(count, len(stack))):
            popped.append(stack.pop())
        return popped

    def add_annotation(offset: int, line: str) -> None:
        annotations.setdefault(offset, []).append(line)

    def mark_recent_string_slot(slot: int) -> None:
        if slot in recent_string_slots:
            recent_string_slots.remove(slot)
        recent_string_slots.append(slot)

    def suppress_direct_call_line(origin_offset: int | None) -> None:
        if origin_offset is None:
            return
        reconstructed = calls.get(origin_offset)
        if reconstructed is not None:
            reconstructed.source_line = None

    for inst in instructions:
        if inst.opcode == 0x01 and inst.imm_u16 is not None:
            for _ in range(inst.imm_u16):
                stack.append(SymbolicValue(kind="u32", raw=0))
            continue

        if inst.opcode == 0x02 and inst.imm_u32 is not None:
            stack.append(SymbolicValue(kind="u32", raw=inst.imm_u32))
            continue

        if inst.opcode == 0x42 and inst.imm_u32 is not None and inst.extra_u32 is not None:
            stack.append(SymbolicValue(kind="double_lit", text=format_double_literal(inst.imm_u32, inst.extra_u32)))
            continue

        if inst.opcode == 0x3F:
            stack.append(SymbolicValue(kind="u32", raw=0))
            continue

        if inst.opcode == 0x63 and inst.imm_i32 is not None:
            stack.append(SymbolicValue(kind="global", raw=inst.imm_i32 & 0xFFFFFFFF, text=format_global_symbol(inst.imm_i32)))
            continue

        if inst.opcode == 0x04 and inst.imm_u16 is not None:
            stack.append(locals_map.get(inst.imm_u16, SymbolicValue(kind="local", slot=inst.imm_u16, text=f"local_{inst.imm_u16}")))
            continue

        if inst.opcode == 0x5A and inst.imm_u16 is not None:
            text = runtime_strings[inst.imm_u16] if inst.imm_u16 < len(runtime_strings) else None
            stack.append(SymbolicValue(kind="string_id", raw=inst.imm_u16, text=text))
            stack.append(SymbolicValue(kind="string_lit", text=text))
            continue

        if inst.opcode == 0x07 and inst.imm_u16 is not None:
            stack.append(SymbolicValue(kind="local_addr", slot=inst.imm_u16))
            continue

        if inst.opcode == 0x09 and len(stack) >= 2:
            stack[-1], stack[-2] = stack[-2], stack[-1]
            continue

        if inst.opcode == 0x0A:
            temp_value = stack[-1] if stack else None
            continue

        if inst.opcode == 0x0B:
            if temp_value is not None:
                stack.append(temp_value)
            continue

        if inst.opcode == 0x03 and stack:
            top = stack[-1]
            if top.kind == "local_addr" and top.slot is not None:
                if inst.offset in integer_reference_updates:
                    # In loops, use the current local, not its last static initializer.
                    stack[-1] = SymbolicValue(kind="local", slot=top.slot, text=f"local_{top.slot}")
                else:
                    stack[-1] = locals_map.get(top.slot, SymbolicValue(kind="unknown", slot=top.slot))
            else:
                stack[-1] = SymbolicValue(kind="unknown")
            continue

        if inst.opcode == 0x58:
            stack.append(clone_symbolic_value(last_return) if last_return is not None else SymbolicValue(kind="unknown"))
            continue

        if inst.opcode == 0x59:
            stack.append(SymbolicValue(kind="unknown"))
            continue

        if inst.opcode in INT_BINARY_OPERATORS:
            operands = pop_many(2)
            if len(operands) == 2:
                rhs, lhs = operands
                stack.append(make_symbolic_binary_expr(lhs, rhs, INT_BINARY_OPERATORS[inst.opcode], kind="int_expr"))
            else:
                stack.append(SymbolicValue(kind="unknown"))
            continue

        if inst.opcode in INT_IMMEDIATE_OPERATORS and inst.imm_i32 is not None and stack:
            immediate = SymbolicValue(kind="u32", raw=inst.imm_i32 & 0xFFFFFFFF)
            stack[-1] = make_symbolic_binary_expr(
                stack[-1], immediate, INT_IMMEDIATE_OPERATORS[inst.opcode], kind="int_expr"
            )
            continue

        if inst.opcode == 0x1C and stack:
            stack[-1] = make_symbolic_unary_expr(stack[-1], "-", kind="int_expr")
            continue

        if inst.opcode in {0x51, 0x52, 0x53} and stack:
            stack[-1] = clone_symbolic_value(stack[-1], kind="arith_expr")
            continue
        if inst.opcode == 0x54 and stack:
            stack[-1] = coerce_symbolic_value_to_floatish(stack[-1])
            continue

        if inst.opcode == 0x45 and stack:
            operand = stack.pop()
            stack.append(make_symbolic_unary_expr(operand, "-"))
            continue

        if inst.opcode == 0x46 and stack:
            operand = stack.pop()
            stack.append(make_symbolic_binary_expr(operand, SymbolicValue(kind="double_lit", text="1.0"), "+"))
            continue

        if inst.opcode == 0x47 and stack:
            operand = stack.pop()
            stack.append(make_symbolic_binary_expr(operand, SymbolicValue(kind="double_lit", text="1.0"), "-"))
            continue

        if inst.opcode in {0x48, 0x49, 0x4A, 0x4B, 0x4C} and len(stack) >= 2:
            rhs = stack.pop()
            lhs = stack.pop()
            operator = {
                0x48: "+",
                0x49: "-",
                0x4A: "*",
                0x4B: "/",
                0x4C: "%",
            }[inst.opcode]
            stack.append(make_symbolic_binary_expr(lhs, rhs, operator))
            continue
        if inst.opcode == 0x4E and len(stack) >= 2:
            rhs = stack.pop()
            lhs = stack.pop()
            stack.append(
                SymbolicValue(
                    kind="compare_result",
                    text=f"dcmp({symbolic_source_expr(lhs)}, {symbolic_source_expr(rhs)})",
                )
            )
            continue

        if inst.opcode == 0x00 and inst.imm_u16 is not None:
            pop_many(inst.imm_u16)
            continue

        if inst.opcode == 0x64:
            value = stack[-1] if stack else SymbolicValue(kind="unknown")
            if inst.imm_i32 is not None:
                target = inst.imm_i32
                assignment_line = render_global_assignment_line(target, value, story_labels)
                if assignment_line is not None:
                    if value.kind in {"call_expr", "script_call"}:
                        suppress_direct_call_line(value.origin_offset)
                    add_annotation(inst.offset, assignment_line)
                else:
                    value_text = format_symbolic_value(value, "bits")
                    symbol = format_global_symbol(target)
                    add_annotation(inst.offset, f"    // unresolved: {symbol} = {value_text};")
            pop_many(1)
            continue

        if inst.opcode == 0x08 and inst.imm_u16 is not None:
            stored = stack.pop() if stack else SymbolicValue(kind="unknown")
            stored = clone_symbolic_value(stored, slot=inst.imm_u16)
            locals_map[inst.imm_u16] = stored
            if stored.kind in {"string_obj", "string_expr"}:
                mark_recent_string_slot(inst.imm_u16)
            if stored.kind in {"script_call", "call_expr", "int_expr"} and stored.text is not None:
                suppress_direct_call_line(stored.origin_offset)
                add_annotation(inst.offset, f"    local_{inst.imm_u16} = {stored.text};")
                locals_map[inst.imm_u16] = SymbolicValue(kind="local", slot=inst.imm_u16, text=f"local_{inst.imm_u16}")
            elif stored.kind == "u32" and inst.imm_u16 in mutable_integer_locals:
                add_annotation(inst.offset, f"    local_{inst.imm_u16} = {format_symbolic_value(stored, 'int')};")
                locals_map[inst.imm_u16] = SymbolicValue(kind="local", slot=inst.imm_u16, text=f"local_{inst.imm_u16}")
            elif stored.kind == "string_lit" and stored.text is not None:
                add_annotation(inst.offset, f"    local_{inst.imm_u16} = {markdown_quote(stored.text)};")
            continue

        if inst.opcode in {0x05, 0x06, 0x39, 0x3A}:
            addr = stack.pop() if stack else SymbolicValue(kind="unknown")
            value = stack[-1] if inst.opcode == 0x05 and stack else (stack.pop() if stack else SymbolicValue(kind="unknown"))
            if addr.kind == "local_addr" and addr.slot is not None:
                stored = clone_symbolic_value(value, slot=addr.slot)
                locals_map[addr.slot] = stored
                if stored.kind in {"string_obj", "string_expr"}:
                    mark_recent_string_slot(addr.slot)
                if stored.kind in {"script_call", "call_expr", "int_expr"} and stored.text is not None:
                    suppress_direct_call_line(stored.origin_offset)
                    add_annotation(inst.offset, f"    local_{addr.slot} = {stored.text};")
                    locals_map[addr.slot] = SymbolicValue(kind="local", slot=addr.slot, text=f"local_{addr.slot}")
                elif stored.kind == "string_lit" and stored.text is not None:
                    add_annotation(inst.offset, f"    local_{addr.slot} = {markdown_quote(stored.text)};")
            continue

        if inst.opcode == 0x6D:
            if stack and stack[-1].kind == "local_addr":
                stack.pop()
            continue

        if inst.opcode == 0x6E:
            pop_many(1)
            continue

        if inst.opcode == 0x6F and inst.imm_u16 is not None:
            saved = locals_map.get(inst.imm_u16, SymbolicValue(kind="local", slot=inst.imm_u16, text=f"local_{inst.imm_u16}"))
            last_return = clone_symbolic_value(saved, slot=inst.imm_u16)
            locals_map[inst.imm_u16] = SymbolicValue(kind="u32", raw=0, slot=inst.imm_u16, text="0")
            if (
                inst.offset in terminal_save_offsets
                and current_function.primary_type_summary
                and current_function.primary_type_summary != "void"
            ):
                return_expr = format_symbolic_value_for_type_summary(saved, current_function.primary_type_summary)
                add_annotation(inst.offset, f"    return {return_expr};")
            continue

        if inst.opcode == 0x70 and inst.imm_u16 is not None:
            stored = last_return if last_return is not None else SymbolicValue(kind="unknown")
            stored = clone_symbolic_value(stored, slot=inst.imm_u16)
            locals_map[inst.imm_u16] = stored
            if stored.kind in {"string_obj", "string_expr"}:
                mark_recent_string_slot(inst.imm_u16)
            if stored.kind in {"script_call", "call_expr"} and stored.text is not None:
                suppress_direct_call_line(stored.origin_offset)
                add_annotation(inst.offset, f"    local_{inst.imm_u16} = {stored.text};")
                locals_map[inst.imm_u16] = SymbolicValue(kind="local", slot=inst.imm_u16, text=f"local_{inst.imm_u16}")
            elif stored.kind == "string_obj" and stored.text is not None:
                add_annotation(inst.offset, f"    // local_{inst.imm_u16} = {markdown_quote(stored.text)}")
            elif stored.text is not None:
                add_annotation(inst.offset, f"    // local_{inst.imm_u16} = {stored.text}")
            else:
                add_annotation(inst.offset, f"    // local_{inst.imm_u16} = <{stored.kind}>")
            last_return = None
            continue

        if inst.opcode == 0x76 and inst.imm_u16 is not None and len(stack) > inst.imm_u16:
            ref = stack[-1 - inst.imm_u16]
            if ref.raw is not None:
                slot = ref.raw & 0xFFFF
                stack[-1 - inst.imm_u16] = locals_map.get(slot, SymbolicValue(kind="unknown", slot=slot))
            else:
                stack[-1 - inst.imm_u16] = SymbolicValue(kind="unknown")
            continue

        if inst.opcode == 0x0C and inst.imm_u32 is not None:
            target = function_by_id.get(inst.imm_u32)
            argc = len(target.extra_type_summaries or []) if target is not None else 0
            arg_values: list[SymbolicValue] = pop_many(argc) if argc > 0 else []
            rendered_args = []
            if target is not None and argc > 0:
                rendered_args = [
                    f"/* {type_summary} */ {format_symbolic_value_for_type_summary(value, type_summary)}"
                    for value, type_summary in zip(arg_values, target.extra_type_summaries or [])
                ]
            source_line = None
            if target is not None and rendered_args:
                source_line = f"{target.name}({', '.join(rendered_args)});"
            render_line_no_comments = render_typed_script_call_source_line(
                ReconstructedScriptCall(
                    function_id=inst.imm_u32,
                    function_name=target.name if target is not None else f"func_{inst.imm_u32}",
                    rendered_args=rendered_args,
                    source_line=source_line,
                    notes=[],
                )
            ).rstrip(";")
            if target is not None and target.primary_type_summary and target.primary_type_summary != "void":
                last_return = SymbolicValue(kind="script_call", text=render_line_no_comments, origin_offset=inst.offset)
            else:
                last_return = None
            script_calls[inst.offset] = ReconstructedScriptCall(
                function_id=inst.imm_u32,
                function_name=target.name if target is not None else f"func_{inst.imm_u32}",
                rendered_args=rendered_args,
                source_line=source_line,
                notes=[],
            )
            continue

        if inst.opcode != 0x61 or inst.imm_i32 is None:
            continue

        api_id = inst.imm_i32
        api_name = api_names.get(api_id, f"api_{api_id}")
        signature = native_signatures.get(api_id)
        notes: list[str] = []
        rendered_args: list[str] = []
        source_line: str | None = None

        if api_id == -19:
            built_text: str | None = None
            if len(stack) >= 2 and stack[-1].kind == "string_lit" and stack[-2].kind == "string_id":
                built_text = stack[-1].text
                pop_many(2)
            elif len(stack) >= 1 and stack[-1].kind == "string_lit":
                built_text = stack[-1].text
                pop_many(1)
            if built_text is None:
                evidence = extract_string_evidence(trace_events.get(inst.offset))
                if evidence:
                    built_text = evidence[-1]
            last_return = SymbolicValue(kind="string_obj", text=built_text)
            if built_text is not None:
                notes.append(f"build_string {markdown_quote(built_text)}")
            calls[inst.offset] = ReconstructedCall(
                api_id=api_id,
                api_name=api_name,
                signature=signature,
                rendered_args=rendered_args,
                source_line=source_line,
                notes=notes,
            )
            continue

        if api_id == -17 and len(stack) >= 2:
            dest = stack.pop()
            src = stack.pop()
            assigned_expr = symbolic_source_expr(src)
            last_return = SymbolicValue(kind="string_expr", text=assigned_expr, slot=dest.slot)
            if dest.slot is not None:
                locals_map[dest.slot] = clone_symbolic_value(last_return, slot=dest.slot)
                mark_recent_string_slot(dest.slot)
                add_annotation(inst.offset, f"    local_{dest.slot} = {assigned_expr};")
            calls[inst.offset] = ReconstructedCall(
                api_id=api_id,
                api_name=api_name,
                signature=signature,
                rendered_args=[symbolic_source_expr(src), symbolic_source_expr(dest)],
                source_line=None,
                notes=["string buffer assign"],
            )
            continue

        if api_id == -18 and len(stack) >= 2:
            dest = stack.pop()
            src = stack.pop()
            appended_expr = combine_string_source_expr(dest, src)
            last_return = SymbolicValue(kind="string_expr", text=appended_expr, slot=dest.slot)
            if dest.slot is not None:
                locals_map[dest.slot] = clone_symbolic_value(last_return, slot=dest.slot)
                mark_recent_string_slot(dest.slot)
                add_annotation(inst.offset, f"    local_{dest.slot} = {appended_expr};")
            calls[inst.offset] = ReconstructedCall(
                api_id=api_id,
                api_name=api_name,
                signature=signature,
                rendered_args=[symbolic_source_expr(src), symbolic_source_expr(dest)],
                source_line=None,
                notes=["string buffer append"],
            )
            continue

        if api_id == -26 and len(stack) >= 2:
            top = stack.pop()
            below = stack.pop()
            combined_expr = combine_string_source_expr(top, below)
            last_return = SymbolicValue(kind="string_expr", text=combined_expr)
            calls[inst.offset] = ReconstructedCall(
                api_id=api_id,
                api_name=api_name,
                signature=signature,
                rendered_args=[symbolic_source_expr(top), symbolic_source_expr(below)],
                source_line=None,
                notes=["string buffer create concat"],
            )
            continue

        arg_values: list[SymbolicValue] = []
        source_expr: str | None = None
        if signature is not None:
            if len(stack) >= len(signature.param_types):
                arg_values = pop_many(len(signature.param_types))
            else:
                notes.append("stack underflow while reconstructing call arguments")
            rendered_args = [
                format_symbolic_value(value, declared_type)
                for value, declared_type in zip(arg_values, signature.param_types)
            ]
            rendered_args = normalize_reconstructed_args(api_name, rendered_args)
            direct_render_complete = len(rendered_args) == len(signature.param_types)
            suppress_for_local_store = inst.offset in reg1_store_targets
            if api_name == "giTalk" and has_unresolved_placeholder_args(rendered_args):
                direct_render_complete = False
            if direct_render_complete and not suppress_for_local_store:
                source_expr = f"{api_name}({', '.join(rendered_args)})"
                source_line = f"{source_expr};"
                source_line = append_semantic_comment(source_line, native_semantics)
            elif direct_render_complete:
                source_expr = f"{api_name}({', '.join(rendered_args)})"
            elif api_name == "giTalk":
                fallback_slots = [slot for slot in reversed(recent_string_slots) if slot in locals_map]
                if len(fallback_slots) >= 2:
                    rendered_args = [symbolic_source_expr(locals_map[fallback_slots[0]]), symbolic_source_expr(locals_map[fallback_slots[1]])]
                    source_expr = f"{api_name}({', '.join(rendered_args)})"
                    source_line = f"{source_expr};"
                    source_line = append_semantic_comment(source_line, native_semantics)
                    notes.append("recovered giTalk args from recent string locals")
        else:
            notes.append("signature unavailable")

        if signature is None or signature.return_type == "void":
            last_return = None
        elif source_expr is not None:
            last_return = SymbolicValue(kind="call_expr", text=source_expr, origin_offset=inst.offset)
        else:
            last_return = SymbolicValue(kind="unknown", text=api_name)

        calls[inst.offset] = ReconstructedCall(
            api_id=api_id,
            api_name=api_name,
            signature=signature,
            rendered_args=rendered_args,
            source_line=source_line,
            notes=notes,
        )

    return annotations, calls, script_calls


def next_instruction_map(instructions: list[Instruction]) -> dict[int, int | None]:
    result: dict[int, int | None] = {}
    for index, inst in enumerate(instructions):
        result[inst.offset] = instructions[index + 1].offset if index + 1 < len(instructions) else None
    return result


def expr_unknown(label: str = "unknown") -> Expr:
    return Expr(kind="unknown", text=label)


def coerce_expr_to_floatish(expr: Expr) -> Expr:
    if expr.kind == "literal":
        try:
            return Expr(kind="literal", text=format_float_literal(int(expr.text, 0)))
        except ValueError:
            return expr
    return expr


def format_global_symbol(index: int) -> str:
    name = get_global_variable_names().get(index)
    if name is not None:
        return name
    return f"global[{index}]"


def story_code_comment(code: int, story_labels: dict[int, StoryCodeInfo]) -> str | None:
    info = story_labels.get(code)
    if info is None:
        return None
    label = info.short_label()
    return label or None


def render_global_assignment_line(index: int, value: SymbolicValue, story_labels: dict[int, StoryCodeInfo]) -> str | None:
    symbol = format_global_symbol(index)
    if symbol == "global_mvar":
        if value.raw is not None:
            code = value.raw & 0xFFFFFFFF
            label = story_code_comment(code, story_labels)
            if label:
                return f"    {symbol} = {code}; // 0x{code:08X}, {label}"
            return f"    {symbol} = {code}; // 0x{code:08X}"
        return f"    {symbol} = {format_symbolic_value(value, 'int')};"

    if index in get_global_variable_names():
        return f"    {symbol} = {format_symbolic_value(value, 'int')};"

    return None


def annotate_global_mvar_condition(text: str, story_labels: dict[int, StoryCodeInfo]) -> str:
    match = re.search(r"(global_mvar\s*[!<>=]+\s*)(\d+)", text)
    if not match:
        return text
    code = int(match.group(2))
    label = story_code_comment(code, story_labels)
    if not label:
        return text
    return f"{text} /* {label} */"


def expr_literal_u32(value: int) -> Expr:
    return Expr(kind="literal", text=str(value & 0xFFFFFFFF))


def expr_literal_i32(value: int) -> Expr:
    return Expr(kind="literal", text=str(to_signed32(value)))


def expr_literal_float(bits: int) -> Expr:
    return Expr(kind="literal", text=format_float_literal(bits))


def expr_global_imm_addr(index: int) -> Expr:
    return Expr(kind="global_imm_addr", text=f"&global_imm_{index}")


def expr_global_imm_value(index: int) -> Expr:
    return Expr(kind="global_imm", text=f"global_imm_{index}")


def is_effectively_empty_function(instructions: list[Instruction]) -> bool:
    return bool(instructions) and all(inst.opcode in {0x6C, 0x0D} for inst in instructions)


def expr_text(expr: Expr | None) -> str:
    return expr.text if expr is not None else "unknown"


def branch_condition_from_expr(branch_opcode: int, expr: Expr | None) -> tuple[str | None, str | None]:
    if expr is None:
        return None, None

    if expr.kind == "compare_result" and expr.lhs is not None and expr.rhs is not None:
        lhs = expr.lhs
        rhs = expr.rhs
        if branch_opcode == 0x0F:
            return f"{lhs} == {rhs}", f"{lhs} != {rhs}"
        if branch_opcode == 0x10:
            return f"{lhs} != {rhs}", f"{lhs} == {rhs}"
        if branch_opcode == 0x5B:
            return f"{lhs} < {rhs}", f"{lhs} >= {rhs}"
        if branch_opcode == 0x5C:
            return f"{lhs} >= {rhs}", f"{lhs} < {rhs}"
        if branch_opcode == 0x5D:
            return f"{lhs} > {rhs}", f"{lhs} <= {rhs}"
        if branch_opcode == 0x5E:
            return f"{lhs} <= {rhs}", f"{lhs} > {rhs}"

    text = expr_text(expr)
    if branch_opcode == 0x0F:
        return negate_expr(text), text
    if branch_opcode == 0x10:
        return text, negate_expr(text)
    if branch_opcode == 0x5B:
        return f"({text}) < 0", f"({text}) >= 0"
    if branch_opcode == 0x5C:
        return f"({text}) >= 0", f"({text}) < 0"
    if branch_opcode == 0x5D:
        return f"({text}) > 0", f"({text}) <= 0"
    if branch_opcode == 0x5E:
        return f"({text}) <= 0", f"({text}) > 0"
    return None, None


def reconstruct_branch_condition_for_block(
    block: BasicBlock,
    instructions: list[Instruction],
    native_signatures: dict[int, NativeSignature],
    runtime_strings: list[str],
) -> Expr | None:
    if not block.instruction_offsets:
        return None
    inst_map = {inst.offset: inst for inst in instructions}
    expr_stack: list[Expr] = []
    saved_temp: Expr | None = None
    locals_map: dict[int, Expr] = {}
    last_return: Expr | None = None

    def pop_expr() -> Expr:
        return expr_stack.pop() if expr_stack else expr_unknown()

    def parse_expr_slot(expr: Expr) -> int | None:
        if expr.kind == "literal":
            try:
                return int(expr.text, 0)
            except ValueError:
                return None
        if expr.kind == "local" and expr.text.startswith("local_"):
            try:
                return int(expr.text[6:], 0)
            except ValueError:
                return None
        return None

    def expr_for_local(slot: int) -> Expr:
        return locals_map.get(slot, Expr(kind="local", text=f"local_{slot}"))

    def slot_from_local_addr(expr: Expr) -> int | None:
        if expr.kind == "local_addr" and expr.text.startswith("&local_"):
            try:
                return int(expr.text[7:], 0)
            except ValueError:
                return None
        return None

    def global_imm_index_from_addr(expr: Expr) -> int | None:
        if expr.kind == "global_imm_addr" and expr.text.startswith("&global_imm_"):
            try:
                return int(expr.text[12:], 0)
            except ValueError:
                return None
        return None

    def deref_expr(expr: Expr) -> Expr:
        slot = slot_from_local_addr(expr)
        if slot is not None:
            return expr_for_local(slot)
        global_imm = global_imm_index_from_addr(expr)
        if global_imm is not None:
            return expr_global_imm_value(global_imm)
        return expr

    for offset in block.instruction_offsets:
        inst = inst_map[offset]
        if inst.offset == block.end_offset and inst.opcode in BRANCH_OPS:
            break

        if inst.opcode == 0x01 and inst.imm_u16 is not None:
            for _ in range(inst.imm_u16):
                expr_stack.append(expr_literal_u32(0))
            continue
        if inst.opcode == 0x02 and inst.imm_u32 is not None:
            expr_stack.append(expr_literal_u32(inst.imm_u32))
            continue
        if inst.opcode == 0x41 and inst.imm_u32 is not None:
            expr_stack.append(expr_global_imm_addr(inst.imm_u32))
            continue
        if inst.opcode == 0x42 and inst.imm_u32 is not None and inst.extra_u32 is not None:
            expr_stack.append(Expr(kind="literal", text=format_double_literal(inst.imm_u32, inst.extra_u32)))
            continue
        if inst.opcode == 0x3F:
            expr_stack.append(expr_literal_u32(0))
            continue
        if inst.opcode == 0x5A and inst.imm_u16 is not None:
            text = runtime_strings[inst.imm_u16] if inst.imm_u16 < len(runtime_strings) else None
            expr_stack.append(Expr(kind="string_lit", text=markdown_quote(text) if text is not None else f"str_idx:{inst.imm_u16}"))
            continue
        if inst.opcode == 0x63 and inst.imm_i32 is not None:
            expr_stack.append(Expr(kind="global", text=format_global_symbol(inst.imm_i32)))
            continue
        if inst.opcode == 0x04 and inst.imm_u16 is not None:
            expr_stack.append(expr_for_local(inst.imm_u16))
            continue
        if inst.opcode == 0x07 and inst.imm_u16 is not None:
            expr_stack.append(Expr(kind="local_addr", text=f"&local_{inst.imm_u16}"))
            continue
        if inst.opcode == 0x09 and len(expr_stack) >= 2:
            expr_stack[-1], expr_stack[-2] = expr_stack[-2], expr_stack[-1]
            continue
        if inst.opcode == 0x70 and inst.imm_u16 is not None:
            locals_map[inst.imm_u16] = last_return if last_return is not None else expr_unknown(f"local_{inst.imm_u16}")
            last_return = None
            continue
        if inst.opcode == 0x6F and inst.imm_u16 is not None:
            last_return = expr_for_local(inst.imm_u16)
            locals_map[inst.imm_u16] = expr_literal_u32(0)
            continue
        if inst.opcode == 0x0A:
            saved_temp = expr_stack[-1] if expr_stack else expr_unknown()
            continue
        if inst.opcode == 0x0B:
            expr_stack.append(saved_temp if saved_temp is not None else expr_unknown())
            continue
        if inst.opcode == 0x58:
            expr_stack.append(last_return if last_return is not None else expr_unknown())
            continue
        if inst.opcode == 0x59:
            expr_stack.append(expr_unknown())
            continue
        if inst.opcode == 0x00 and inst.imm_u16 is not None:
            for _ in range(min(inst.imm_u16, len(expr_stack))):
                expr_stack.pop()
            continue
        if inst.opcode == 0x03:
            operand = pop_expr()
            expr_stack.append(deref_expr(operand))
            continue
        if inst.opcode in (0x35, 0x36, 0x37, 0x38):
            if expr_stack:
                expr_stack[-1] = deref_expr(expr_stack[-1])
            continue
        if inst.opcode in {0x05, 0x06, 0x39, 0x3A}:
            addr = pop_expr()
            value = expr_stack[-1] if inst.opcode == 0x05 and expr_stack else pop_expr()
            slot = slot_from_local_addr(addr)
            if slot is not None:
                locals_map[slot] = value
            continue
        if inst.opcode == 0x08 and inst.imm_u16 is not None:
            value = pop_expr()
            locals_map[inst.imm_u16] = value
            continue
        if inst.opcode in (0x74, 0x75):
            operand = pop_expr()
            expr_stack.append(deref_expr(operand))
            continue
        if inst.opcode == 0x76 and inst.imm_u16 is not None and len(expr_stack) > inst.imm_u16:
            slot = parse_expr_slot(expr_stack[-1 - inst.imm_u16])
            expr_stack[-1 - inst.imm_u16] = expr_for_local(slot) if slot is not None else expr_unknown()
            continue
        if inst.opcode == 0x77 and inst.imm_u16 is not None and len(expr_stack) > inst.imm_u16:
            slot = parse_expr_slot(expr_stack[-1 - inst.imm_u16])
            expr_stack[-1 - inst.imm_u16] = (
                Expr(kind="local_addr", text=f"&local_{slot}") if slot is not None else expr_unknown()
            )
            continue
        if inst.opcode == 0x6D:
            if expr_stack and expr_stack[-1].kind == "local_addr":
                expr_stack.pop()
            continue
        if inst.opcode == 0x6E:
            if expr_stack and expr_stack[-1].kind == "local_addr":
                expr_stack.pop()
            continue
        if inst.opcode == 0x11:
            operand = pop_expr()
            expr_stack.append(Expr(kind="bool", text=negate_expr(expr_text(operand))))
            continue
        if inst.opcode == 0x12:
            operand = pop_expr()
            expr_stack.append(Expr(kind="bool", text=f"bool({expr_text(operand)})"))
            continue
        if inst.opcode == 0x13:
            operand = pop_expr()
            if operand.kind == "compare_result" and operand.lhs is not None and operand.rhs is not None:
                expr_stack.append(Expr(kind="bool", text=f"{operand.lhs} < {operand.rhs}"))
            else:
                expr_stack.append(Expr(kind="bool", text=f"({expr_text(operand)} < 0)"))
            continue
        if inst.opcode == 0x14:
            operand = pop_expr()
            if operand.kind == "compare_result" and operand.lhs is not None and operand.rhs is not None:
                expr_stack.append(Expr(kind="bool", text=f"{operand.lhs} >= {operand.rhs}"))
            else:
                expr_stack.append(Expr(kind="bool", text=f"({expr_text(operand)} >= 0)"))
            continue
        if inst.opcode == 0x15:
            operand = pop_expr()
            if operand.kind == "compare_result" and operand.lhs is not None and operand.rhs is not None:
                expr_stack.append(Expr(kind="bool", text=f"{operand.lhs} > {operand.rhs}"))
            else:
                expr_stack.append(Expr(kind="bool", text=f"({expr_text(operand)} > 0)"))
            continue
        if inst.opcode == 0x16:
            operand = pop_expr()
            if operand.kind == "compare_result" and operand.lhs is not None and operand.rhs is not None:
                expr_stack.append(Expr(kind="bool", text=f"{operand.lhs} <= {operand.rhs}"))
            else:
                expr_stack.append(Expr(kind="bool", text=f"({expr_text(operand)} <= 0)"))
            continue
        if inst.opcode in INT_BINARY_OPERATORS:
            rhs = pop_expr()
            lhs = pop_expr()
            operator = INT_BINARY_OPERATORS[inst.opcode]
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(lhs)} {operator} {expr_text(rhs)})"))
            continue
        if inst.opcode in {0x1C, 0x45}:
            operand = pop_expr()
            expr_stack.append(Expr(kind="arith", text=f"-({expr_text(operand)})"))
            continue
        if inst.opcode == 0x46:
            operand = pop_expr()
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(operand)} + 1.0)"))
            continue
        if inst.opcode == 0x47:
            operand = pop_expr()
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(operand)} - 1.0)"))
            continue
        if inst.opcode == 0x48:
            rhs = pop_expr()
            lhs = pop_expr()
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(lhs)} + {expr_text(rhs)})"))
            continue
        if inst.opcode == 0x49:
            rhs = pop_expr()
            lhs = pop_expr()
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(lhs)} - {expr_text(rhs)})"))
            continue
        if inst.opcode == 0x4A:
            rhs = pop_expr()
            lhs = pop_expr()
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(lhs)} * {expr_text(rhs)})"))
            continue
        if inst.opcode == 0x4B:
            rhs = pop_expr()
            lhs = pop_expr()
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(lhs)} / {expr_text(rhs)})"))
            continue
        if inst.opcode == 0x4C:
            rhs = pop_expr()
            lhs = pop_expr()
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(lhs)} % {expr_text(rhs)})"))
            continue
        if inst.opcode in {0x51, 0x52, 0x53}:
            operand = pop_expr()
            expr_stack.append(operand)
            continue
        if inst.opcode == 0x54:
            operand = pop_expr()
            expr_stack.append(coerce_expr_to_floatish(operand))
            continue
        if inst.opcode == 0x1D:
            rhs = pop_expr()
            lhs = pop_expr()
            expr_stack.append(Expr(kind="compare_result", text=f"cmp({expr_text(lhs)}, {expr_text(rhs)})", lhs=expr_text(lhs), rhs=expr_text(rhs)))
            continue
        if inst.opcode == 0x27:
            rhs = pop_expr()
            lhs = pop_expr()
            expr_stack.append(Expr(kind="compare_result", text=f"fcmp({expr_text(lhs)}, {expr_text(rhs)})", lhs=expr_text(lhs), rhs=expr_text(rhs)))
            continue
        if inst.opcode == 0x34:
            rhs = pop_expr()
            lhs = pop_expr()
            expr_stack.append(Expr(kind="compare_result", text=f"pcmp({expr_text(lhs)}, {expr_text(rhs)})", lhs=expr_text(lhs), rhs=expr_text(rhs)))
            continue
        if inst.opcode == 0x4E:
            rhs = pop_expr()
            lhs = pop_expr()
            expr_stack.append(Expr(kind="compare_result", text=f"dcmp({expr_text(lhs)}, {expr_text(rhs)})", lhs=expr_text(lhs), rhs=expr_text(rhs)))
            continue
        if inst.opcode == 0x5F and inst.imm_u32 is not None:
            lhs = pop_expr()
            rhs = expr_literal_u32(inst.imm_u32)
            expr_stack.append(Expr(kind="compare_result", text=f"ucmp({expr_text(lhs)}, {expr_text(rhs)})", lhs=expr_text(lhs), rhs=expr_text(rhs)))
            continue
        if inst.opcode == 0x60 and inst.imm_i32 is not None:
            lhs = pop_expr()
            rhs = expr_literal_i32(inst.imm_i32)
            expr_stack.append(Expr(kind="compare_result", text=f"icmp({expr_text(lhs)}, {expr_text(rhs)})", lhs=expr_text(lhs), rhs=expr_text(rhs)))
            continue
        if inst.opcode == 0x67 and inst.imm_u32 is not None:
            lhs = pop_expr()
            rhs = expr_literal_float(inst.imm_u32)
            expr_stack.append(Expr(kind="compare_result", text=f"fcmp({expr_text(lhs)}, {expr_text(rhs)})", lhs=expr_text(lhs), rhs=expr_text(rhs)))
            continue
        if inst.opcode in INT_IMMEDIATE_OPERATORS and inst.imm_i32 is not None:
            lhs = pop_expr()
            rhs = expr_literal_i32(inst.imm_i32)
            operator = INT_IMMEDIATE_OPERATORS[inst.opcode]
            expr_stack.append(Expr(kind="arith", text=f"({expr_text(lhs)} {operator} {expr_text(rhs)})"))
            continue
        if inst.opcode == 0x61 and inst.imm_i32 is not None:
            if inst.imm_i32 == -19:
                built_text = pop_expr() if expr_stack else expr_unknown("string_builder")
                last_return = built_text
                continue
            if inst.imm_i32 == -26 and len(expr_stack) >= 2:
                top = pop_expr()
                below = pop_expr()
                last_return = Expr(kind="call", text=f"({expr_text(top)} + {expr_text(below)})")
                expr_stack.append(last_return)
                continue
            signature = native_signatures.get(inst.imm_i32)
            argc = len(signature.param_types) if signature is not None else 0
            args: list[Expr] = []
            for _ in range(min(argc, len(expr_stack))):
                args.append(pop_expr())
            if signature is not None and signature.return_type != "void":
                if argc == 0:
                    call_text = f"{signature.api_name}()"
                elif len(args) == argc:
                    call_text = f"{signature.api_name}({', '.join(expr_text(item) for item in args)})"
                else:
                    call_text = f"{signature.api_name}(...)"
                call_expr = Expr(kind="call", text=call_text)
                last_return = call_expr
                expr_stack.append(call_expr)
            else:
                last_return = None
            continue
        if inst.opcode == 0x62:
            expr_stack.append(expr_unknown("dispatch_result"))
            continue

    return expr_stack[-1] if expr_stack else None


def expr_truth_value(expr: Expr | None) -> bool | None:
    if expr is None:
        return None
    if expr.kind == "literal":
        try:
            return int(expr.text, 0) != 0
        except ValueError:
            return None
    normalized = expr_text(expr).strip()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    return None


def is_condition_tractable(
    text: str | None,
    *,
    allow_unknown: bool = False,
    max_len: int = 240,
    max_ops: int = 12,
) -> bool:
    if text in (None, ""):
        return True
    assert text is not None
    if not allow_unknown and "unknown" in text:
        return False
    if len(text) > max_len:
        return False
    op_count = text.count("&&") + text.count("||")
    if op_count > max_ops:
        return False
    return True


def combine_condition_and(path_cond: str | None, branch_cond: str | None) -> str | None:
    return simplify_condition_conjunction(path_cond, branch_cond)


def combine_condition_or(terms: list[str]) -> str | None:
    unique: list[str] = []
    seen: set[str] = set()
    for item in terms:
        if item and item not in seen:
            seen.add(item)
            unique.append(item)
    if not unique:
        return None
    if len(unique) == 1:
        return simplify_condition_text(unique[0])
    return simplify_condition_text(" || ".join(f"({item})" for item in unique))


def simplify_condition_conjunction(lhs: str | None, rhs: str | None) -> str | None:
    left = simplify_condition_text(lhs)
    right = simplify_condition_text(rhs)
    if left in (None, "", "true"):
        return right
    if right in (None, "", "true"):
        return left
    if left == "false" or right == "false":
        return "false"
    if left == right:
        return left

    # If one side already implies the other, keep the stricter condition instead of
    # emitting a duplicated, longer conjunction.
    if simplify_condition_under_path(left, right) == "true":
        return right
    if simplify_condition_under_path(right, left) == "true":
        return left

    return simplify_condition_text(f"({left}) && ({right})")


DERIVED_CONDITION_MAX_LEN = 256
DERIVED_CONDITION_MAX_OPS = 12
DERIVED_CONDITION_COMPLEX_OR_FALLBACK_MIN_TERMS = 3
HIDDEN_GLOBAL_IMM_ATOM_RE = re.compile(r"global_imm_\d+")
TRUTHY_COMPARE_CALL_RE = re.compile(
    rf"(?P<op>{COMPARE_FN_PATTERN})\(\s*(?P<lhs>{COMPARE_ARG_PATTERN})\s*,\s*(?P<rhs>{COMPARE_ARG_PATTERN})\s*\)"
)


@dataclass(frozen=True)
class BoolExpr:
    kind: str
    value: str | bool | None = None
    children: tuple["BoolExpr", ...] = ()


@lru_cache(maxsize=8192)
def strip_balanced_outer_parens(text: str) -> str:
    current = text.strip()
    while current.startswith("(") and current.endswith(")"):
        depth = 0
        balanced = True
        for index, ch in enumerate(current):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and index != len(current) - 1:
                    balanced = False
                    break
            if depth < 0:
                balanced = False
                break
        if not balanced or depth != 0:
            break
        current = current[1:-1].strip()
    return current


@lru_cache(maxsize=8192)
def split_top_level_bool(text: str, op: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    index = 0
    while index < len(text):
        ch = text[index]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and text.startswith(op, index):
            parts.append(text[start:index].strip())
            index += len(op)
            start = index
            continue
        index += 1
    if start == 0:
        return [text.strip()]
    parts.append(text[start:].strip())
    return parts


@lru_cache(maxsize=8192)
def parse_bool_expr(text: str) -> BoolExpr:
    normalized = strip_balanced_outer_parens(text)
    if not normalized:
        return BoolExpr(kind="const", value=True)
    if normalized == "true":
        return BoolExpr(kind="const", value=True)
    if normalized == "false":
        return BoolExpr(kind="const", value=False)

    parts = split_top_level_bool(normalized, "||")
    if len(parts) > 1:
        return BoolExpr(kind="or", children=tuple(parse_bool_expr(item) for item in parts))

    parts = split_top_level_bool(normalized, "&&")
    if len(parts) > 1:
        return BoolExpr(kind="and", children=tuple(parse_bool_expr(item) for item in parts))

    if normalized.startswith("!(") and strip_balanced_outer_parens(normalized[1:]) == normalized[2:-1].strip():
        return BoolExpr(kind="not", children=(parse_bool_expr(normalized[2:-1]),))
    if normalized.startswith("!"):
        inner = normalized[1:].strip()
        if inner:
            return BoolExpr(kind="not", children=(parse_bool_expr(inner),))

    return BoolExpr(kind="atom", value=normalized)


@lru_cache(maxsize=8192)
def is_hidden_global_imm_atom(text: str) -> bool:
    return HIDDEN_GLOBAL_IMM_ATOM_RE.fullmatch(strip_balanced_outer_parens(text)) is not None


def prune_hidden_global_imm_expr(expr: BoolExpr) -> BoolExpr | None:
    if expr.kind == "const":
        return expr
    if expr.kind == "atom":
        return None if is_hidden_global_imm_atom(str(expr.value)) else expr
    if expr.kind == "not":
        child = prune_hidden_global_imm_expr(expr.children[0])
        if child is None:
            return None
        if child.kind == "const":
            return BoolExpr(kind="const", value=not bool(child.value))
        return BoolExpr(kind="not", children=(child,))
    if expr.kind == "and":
        children = [child for child in (prune_hidden_global_imm_expr(item) for item in expr.children) if child is not None]
        if not children:
            return None
        return make_and_expr(children)
    if expr.kind == "or":
        children = [child for child in (prune_hidden_global_imm_expr(item) for item in expr.children) if child is not None]
        if not children:
            return None
        return make_or_expr(children)
    return expr


@lru_cache(maxsize=8192)
def render_truthy_compare_call_atom(text: str) -> str | None:
    normalized = strip_balanced_outer_parens(text)
    match = TRUTHY_COMPARE_CALL_RE.fullmatch(normalized)
    if match is None:
        return None
    return f"{match.group('lhs').strip()} != {match.group('rhs').strip()}"


@lru_cache(maxsize=8192)
def comparison_complement_key(text: str) -> tuple[str, str, str] | None:
    match = re.fullmatch(r"(.+?)\s*(==|!=|<=|>=|<|>)\s*(.+)", strip_balanced_outer_parens(text))
    if not match:
        return None
    lhs = match.group(1).strip()
    op = match.group(2)
    rhs = match.group(3).strip()
    return lhs, op, rhs


@lru_cache(maxsize=8192)
def negate_comparison_text(text: str) -> str | None:
    key = comparison_complement_key(text)
    if key is None:
        return None
    lhs, op, rhs = key
    negated = {
        "==": "!=",
        "!=": "==",
        "<": ">=",
        ">": "<=",
        "<=": ">",
        ">=": "<",
    }.get(op)
    if negated is None:
        return None
    return f"{lhs} {negated} {rhs}"


def are_complementary_atoms(lhs: BoolExpr, rhs: BoolExpr) -> bool:
    if lhs.kind == "not" and lhs.children[0] == rhs:
        return True
    if rhs.kind == "not" and rhs.children[0] == lhs:
        return True
    if lhs.kind != "atom" or rhs.kind != "atom":
        return False
    left_key = comparison_complement_key(str(lhs.value))
    right_key = comparison_complement_key(str(rhs.value))
    if left_key is None or right_key is None:
        return False
    if left_key[0] != right_key[0] or left_key[2] != right_key[2]:
        return False
    op_pair = {left_key[1], right_key[1]}
    return op_pair in ({"==", "!="}, {"<", ">="}, {">", "<="})


def collect_bool_atoms(expr: BoolExpr, atoms: set[str]) -> None:
    if expr.kind == "atom":
        atoms.add(str(expr.value))
        return
    for child in expr.children:
        collect_bool_atoms(child, atoms)


@lru_cache(maxsize=8192)
def parse_numeric_comparison_atom(text: str) -> tuple[str, str, int] | None:
    match = re.fullmatch(
        r"(.+?)\s*(==|!=|<=|>=|<|>)\s*(-?0x[0-9A-Fa-f]+|-?\d+)",
        strip_balanced_outer_parens(text),
    )
    if not match:
        return None
    lhs = match.group(1).strip()
    op = match.group(2)
    try:
        rhs = int(match.group(3), 0)
    except ValueError:
        return None
    return lhs, op, rhs


def eval_bool_expr_with_assignments(
    expr: BoolExpr,
    numeric_values: dict[str, int],
    bool_values: dict[str, bool],
) -> bool | None:
    if expr.kind == "const":
        return bool(expr.value)
    if expr.kind == "atom":
        text = str(expr.value)
        numeric_atom = parse_numeric_comparison_atom(text)
        if numeric_atom is not None:
            lhs, op, rhs = numeric_atom
            current = numeric_values.get(lhs)
            if current is None:
                return None
            if op == "==":
                return current == rhs
            if op == "!=":
                return current != rhs
            if op == "<":
                return current < rhs
            if op == "<=":
                return current <= rhs
            if op == ">":
                return current > rhs
            if op == ">=":
                return current >= rhs
            return None
        if text not in bool_values:
            return None
        return bool_values[text]
    if expr.kind == "not":
        child = eval_bool_expr_with_assignments(expr.children[0], numeric_values, bool_values)
        return None if child is None else not child
    if expr.kind == "and":
        seen_none = False
        for child in expr.children:
            value = eval_bool_expr_with_assignments(child, numeric_values, bool_values)
            if value is False:
                return False
            if value is None:
                seen_none = True
        return None if seen_none else True
    if expr.kind == "or":
        seen_none = False
        for child in expr.children:
            value = eval_bool_expr_with_assignments(child, numeric_values, bool_values)
            if value is True:
                return True
            if value is None:
                seen_none = True
        return None if seen_none else False
    return None


def build_numeric_sample_regions(constants: list[int]) -> list[tuple[int | None, int | None, int]]:
    ordered = sorted(set(constants))
    if not ordered:
        return []

    regions: list[tuple[int | None, int | None, int]] = []
    first = ordered[0]
    regions.append((None, first - 1, first - 1))
    for index, current in enumerate(ordered):
        regions.append((current, current, current))
        if index + 1 < len(ordered):
            next_value = ordered[index + 1]
            if current + 1 <= next_value - 1:
                regions.append((current + 1, next_value - 1, current + 1))
    last = ordered[-1]
    regions.append((last + 1, None, last + 1))
    return regions


def intervals_touch_or_overlap(
    left: tuple[int | None, int | None],
    right: tuple[int | None, int | None],
) -> bool:
    left_lo, left_hi = left
    right_lo, right_hi = right
    if left_hi is None or right_lo is None:
        return True
    return left_hi + 1 >= right_lo


def append_merged_interval(
    intervals: list[tuple[int | None, int | None]],
    current: tuple[int | None, int | None],
) -> None:
    if intervals and intervals_touch_or_overlap(intervals[-1], current):
        prev_lower, prev_upper = intervals[-1]
        _, current_upper = current
        merged_upper = None if prev_upper is None or current_upper is None else max(prev_upper, current_upper)
        intervals[-1] = (prev_lower, merged_upper)
        return
    intervals.append(current)


def render_numeric_interval_condition(
    lhs: str,
    lower: int | None,
    upper: int | None,
    cut_constants: set[int],
) -> str | None:
    if lower is None and upper is None:
        return "true"
    if lower is not None and upper is not None and lower > upper:
        return None
    if lower is not None and upper is not None and lower == upper:
        return f"{lhs} == {lower}"

    parts: list[str] = []
    if lower is not None:
        parts.append(f"{lhs} >= {lower}")
    if upper is not None:
        if (upper + 1) in cut_constants:
            parts.append(f"{lhs} < {upper + 1}")
        else:
            parts.append(f"{lhs} <= {upper}")
    if not parts:
        return "true"
    if len(parts) == 1:
        return parts[0]
    return " && ".join(parts)


def render_bool_assignment_condition(assignments: list[tuple[str, bool]]) -> str | None:
    parts: list[str] = []
    for atom, value in assignments:
        parts.append(atom if value else negate_expr(atom))
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    return " && ".join(parts)


@lru_cache(maxsize=8192)
def synthesize_numeric_partition_condition(expr: BoolExpr, path_expr: BoolExpr | None = None) -> str | None:
    atoms: set[str] = set()
    collect_bool_atoms(expr, atoms)
    if path_expr is not None:
        collect_bool_atoms(path_expr, atoms)
    if not atoms:
        return None

    numeric_by_lhs: dict[str, list[int]] = {}
    bool_atoms: list[str] = []
    for atom in sorted(atoms):
        numeric_atom = parse_numeric_comparison_atom(atom)
        if numeric_atom is None:
            bool_atoms.append(atom)
            continue
        lhs, _, rhs = numeric_atom
        numeric_by_lhs.setdefault(lhs, []).append(rhs)

    if len(numeric_by_lhs) != 1:
        return None
    if len(bool_atoms) > 3:
        return None

    numeric_lhs, cut_list = next(iter(numeric_by_lhs.items()))
    if len(set(cut_list)) > 16:
        return None

    regions = build_numeric_sample_regions(cut_list)
    if not regions:
        return None

    cut_constants = set(cut_list)
    rendered_terms: list[str] = []
    for bool_values_tuple in itertools.product([False, True], repeat=len(bool_atoms)):
        bool_assignment = dict(zip(bool_atoms, bool_values_tuple))
        truth_intervals: list[tuple[int | None, int | None]] = []
        saw_path_region = False
        all_path_regions_true = True
        previous_filtered_truth = False
        for lower, upper, sample in regions:
            if path_expr is not None:
                path_value = eval_bool_expr_with_assignments(path_expr, {numeric_lhs: sample}, bool_assignment)
                if path_value is not True:
                    continue
                saw_path_region = True
            value = eval_bool_expr_with_assignments(expr, {numeric_lhs: sample}, bool_assignment)
            if value is not True:
                if path_expr is not None:
                    all_path_regions_true = False
                    previous_filtered_truth = False
                continue
            current_interval = (lower, upper)
            if path_expr is not None:
                if truth_intervals and previous_filtered_truth:
                    prev_lower, _ = truth_intervals[-1]
                    truth_intervals[-1] = (prev_lower, upper)
                else:
                    truth_intervals.append(current_interval)
                previous_filtered_truth = True
            else:
                append_merged_interval(truth_intervals, current_interval)

        if not truth_intervals:
            continue

        numeric_parts: list[str] = []
        if path_expr is not None and saw_path_region and all_path_regions_true:
            numeric_parts.append("true")
        else:
            for lower, upper in truth_intervals:
                rendered = render_numeric_interval_condition(numeric_lhs, lower, upper, cut_constants)
                if rendered is None:
                    continue
                numeric_parts.append(rendered)

        if not numeric_parts:
            continue

        numeric_condition = " || ".join(
            item if item == "true" else f"({item})" for item in numeric_parts
        )
        if len(numeric_parts) == 1:
            numeric_condition = numeric_parts[0]

        bool_condition = render_bool_assignment_condition(list(zip(bool_atoms, bool_values_tuple)))
        if bool_condition and numeric_condition != "true":
            rendered_terms.append(f"({bool_condition}) && ({numeric_condition})")
        elif bool_condition:
            rendered_terms.append(bool_condition)
        else:
            rendered_terms.append(numeric_condition)

    if not rendered_terms:
        return None
    if len(rendered_terms) == 1:
        return rendered_terms[0]
    return " || ".join(f"({item})" for item in rendered_terms)


def extract_conjunctive_literals(expr: BoolExpr) -> list[BoolExpr] | None:
    if expr.kind == "atom":
        return [expr]
    if expr.kind == "not" and expr.children and expr.children[0].kind == "atom":
        return [expr]
    if expr.kind != "and":
        return None
    flattened: list[BoolExpr] = []
    for child in expr.children:
        child_literals = extract_conjunctive_literals(child)
        if child_literals is None:
            return None
        flattened.extend(child_literals)
    return flattened


def remove_known_literals(expr: BoolExpr, literals: list[BoolExpr]) -> BoolExpr:
    if expr.kind == "const":
        return expr

    for literal in literals:
        if expr == literal:
            return BoolExpr(kind="const", value=True)
        if are_complementary_atoms(expr, literal):
            return BoolExpr(kind="const", value=False)

    if expr.kind == "atom":
        return expr
    if expr.kind == "not":
        child = remove_known_literals(expr.children[0], literals)
        if child.kind == "const":
            return BoolExpr(kind="const", value=not bool(child.value))
        return BoolExpr(kind="not", children=(child,))

    return BoolExpr(kind=expr.kind, children=tuple(remove_known_literals(child, literals) for child in expr.children))


def remove_known_expr(expr: BoolExpr, known_expr: BoolExpr) -> BoolExpr:
    if expr == known_expr:
        return BoolExpr(kind="const", value=True)
    if expr.kind == "not" and expr.children and expr.children[0] == known_expr:
        return BoolExpr(kind="const", value=False)
    if known_expr.kind == "not" and known_expr.children and known_expr.children[0] == expr:
        return BoolExpr(kind="const", value=False)
    if expr.kind == "and":
        known_children = known_expr.children if known_expr.kind == "and" else (known_expr,)
        remaining: list[BoolExpr] = []
        for child in expr.children:
            matched = False
            for known_child in known_children:
                if child == known_child:
                    matched = True
                    break
                if are_complementary_atoms(child, known_child):
                    return BoolExpr(kind="const", value=False)
            if not matched:
                remaining.append(remove_known_expr(child, known_expr))
        return make_and_expr(remaining)
    if expr.kind in {"atom", "const"}:
        return expr
    if expr.kind == "not":
        child = remove_known_expr(expr.children[0], known_expr)
        if child.kind == "const":
            return BoolExpr(kind="const", value=not bool(child.value))
        return BoolExpr(kind="not", children=(child,))
    return BoolExpr(kind=expr.kind, children=tuple(remove_known_expr(child, known_expr) for child in expr.children))


@lru_cache(maxsize=8192)
def simplify_condition_text_basic(text: str | None) -> str | None:
    if text is None:
        return None
    normalized_text, _ = rewrite_script_bool_condition_text(text)
    simplified = simplify_bool_expr(parse_bool_expr(normalized_text))
    pruned_hidden = prune_hidden_global_imm_expr(simplified)
    if pruned_hidden is not None:
        simplified = simplify_bool_expr(pruned_hidden)
    rendered = render_bool_expr(simplified)
    normalized_rendered, _ = rewrite_script_bool_condition_text(rendered)
    return normalized_rendered


def bool_expr_sort_key(expr: BoolExpr) -> str:
    return render_bool_expr(expr)


def make_and_expr(children: list[BoolExpr]) -> BoolExpr:
    if not children:
        return BoolExpr(kind="const", value=True)
    if len(children) == 1:
        return children[0]
    ordered = tuple(sorted(children, key=bool_expr_sort_key))
    return BoolExpr(kind="and", children=ordered)


def make_or_expr(children: list[BoolExpr]) -> BoolExpr:
    if not children:
        return BoolExpr(kind="const", value=False)
    if len(children) == 1:
        return children[0]
    ordered = tuple(sorted(children, key=bool_expr_sort_key))
    return BoolExpr(kind="or", children=ordered)


@lru_cache(maxsize=8192)
def simplify_bool_expr(expr: BoolExpr) -> BoolExpr:
    if expr.kind in {"atom", "const"}:
        return expr
    if expr.kind == "not":
        child = simplify_bool_expr(expr.children[0])
        if child.kind == "const":
            return BoolExpr(kind="const", value=not bool(child.value))
        if child.kind == "not":
            return simplify_bool_expr(child.children[0])
        if child.kind == "atom":
            negated = negate_comparison_text(str(child.value))
            if negated is not None:
                return BoolExpr(kind="atom", value=negated)
        return BoolExpr(kind="not", children=(child,))

    simplified_children = [simplify_bool_expr(child) for child in expr.children]
    flattened: list[BoolExpr] = []
    for child in simplified_children:
        if child.kind == expr.kind:
            flattened.extend(child.children)
        else:
            flattened.append(child)

    if expr.kind == "and":
        if any(child.kind == "const" and child.value is False for child in flattened):
            return BoolExpr(kind="const", value=False)
        flattened = [child for child in flattened if not (child.kind == "const" and child.value is True)]
    else:
        if any(child.kind == "const" and child.value is True for child in flattened):
            return BoolExpr(kind="const", value=True)
        flattened = [child for child in flattened if not (child.kind == "const" and child.value is False)]

    unique: list[BoolExpr] = []
    for child in flattened:
        if child not in unique:
            unique.append(child)

    for index, left in enumerate(unique):
        for right in unique[index + 1 :]:
            if are_complementary_atoms(left, right):
                return BoolExpr(kind="const", value=(expr.kind == "or"))

    if expr.kind == "or":
        atom_children = [child for child in unique if child.kind != "and"]
        pruned: list[BoolExpr] = []
        for child in unique:
            if child.kind == "and":
                if any(atom in child.children for atom in atom_children):
                    continue
                reduced_children = [
                    grandchild
                    for grandchild in child.children
                    if not any(are_complementary_atoms(grandchild, atom) for atom in atom_children)
                ]
                child = simplify_bool_expr(make_and_expr(reduced_children))
                if child.kind == "const" and child.value is False:
                    continue
            pruned.append(child)
        unique = pruned
    else:
        atom_children = [child for child in unique if child.kind != "or"]
        pruned = []
        for child in unique:
            if child.kind == "or":
                if any(atom in child.children for atom in atom_children):
                    continue
                reduced_children = [
                    grandchild
                    for grandchild in child.children
                    if not any(are_complementary_atoms(grandchild, atom) for atom in atom_children)
                ]
                child = simplify_bool_expr(make_or_expr(reduced_children))
                if child.kind == "const" and child.value is True:
                    continue
            pruned.append(child)
        unique = pruned

    if expr.kind == "and":
        return make_and_expr(unique)
    return make_or_expr(unique)


@lru_cache(maxsize=8192)
def render_bool_expr(expr: BoolExpr, parent_prec: int = 0) -> str:
    precedence = {"or": 1, "and": 2, "not": 3, "atom": 4, "const": 4}
    if expr.kind == "const":
        return "true" if expr.value else "false"
    if expr.kind == "atom":
        atom_text = str(expr.value)
        compare_text = render_truthy_compare_call_atom(atom_text)
        return compare_text if compare_text is not None else atom_text
    if expr.kind == "not":
        inner = render_bool_expr(expr.children[0], precedence["not"])
        text = negate_expr(inner)
    else:
        op = " && " if expr.kind == "and" else " || "
        text = op.join(render_bool_expr(child, precedence[expr.kind]) for child in expr.children)
    if precedence[expr.kind] < parent_prec:
        return f"({text})"
    return text


@lru_cache(maxsize=8192)
def simplify_condition_text(text: str | None) -> str | None:
    if text is None:
        return None
    simplified_text = simplify_condition_text_basic(text)
    if simplified_text is None:
        return None
    if not is_condition_tractable(simplified_text, allow_unknown=False, max_len=320, max_ops=16):
        return simplified_text
    partition_text = synthesize_numeric_partition_condition(parse_bool_expr(simplified_text))
    if partition_text is not None:
        partition_simplified = simplify_condition_text_basic(partition_text)
        if partition_simplified is not None and len(partition_simplified) <= len(simplified_text):
            simplified_text = partition_simplified
    return simplified_text


@lru_cache(maxsize=8192)
def simplify_condition_under_path(text: str | None, path_condition: str | None) -> str | None:
    simplified_text = simplify_condition_text(text)
    if simplified_text is None or path_condition in (None, ""):
        return simplified_text
    path_text = simplify_condition_text(path_condition)
    if path_text in (None, ""):
        return simplified_text
    if not is_condition_tractable(simplified_text, allow_unknown=False, max_len=320, max_ops=16):
        return simplified_text
    if not is_condition_tractable(path_text, allow_unknown=False, max_len=192, max_ops=10):
        return simplified_text
    partition_text = synthesize_numeric_partition_condition(
        parse_bool_expr(simplified_text),
        parse_bool_expr(path_text),
    )
    if partition_text is not None:
        partition_simplified = simplify_condition_text_basic(partition_text)
        if partition_simplified is not None and len(partition_simplified) <= len(simplified_text):
            simplified_text = partition_simplified
    parsed_text = simplify_bool_expr(parse_bool_expr(simplified_text))
    parsed_path = simplify_bool_expr(parse_bool_expr(path_text))
    reduced_expr = simplify_bool_expr(remove_known_expr(parsed_text, parsed_path))
    reduced_text = render_bool_expr(reduced_expr)
    if len(reduced_text) <= len(simplified_text):
        simplified_text = reduced_text
        parsed_text = reduced_expr
    path_literals = extract_conjunctive_literals(parsed_path)
    if not path_literals:
        return simplified_text
    reduced = simplify_bool_expr(remove_known_literals(parsed_text, path_literals))
    return render_bool_expr(reduced)


def condition_and_known(base: tuple[bool, str | None], edge_cond: str | None) -> tuple[bool, str | None]:
    known, text = base
    if not known:
        return False, None
    normalized = simplify_condition_conjunction(text, edge_cond)
    if not is_condition_tractable(
        normalized,
        allow_unknown=False,
        max_len=DERIVED_CONDITION_MAX_LEN,
        max_ops=DERIVED_CONDITION_MAX_OPS,
    ):
        return False, None
    return True, normalized


def condition_or_known(terms: list[tuple[bool, str | None]]) -> tuple[bool, str | None]:
    usable = [(known, text) for known, text in terms if known]
    if not usable:
        return False, None
    if any(text in (None, "") for _, text in usable):
        return True, None
    combined = simplify_condition_text(combine_condition_or([text for _, text in usable if text]))
    if not is_condition_tractable(
        combined,
        allow_unknown=False,
        max_len=DERIVED_CONDITION_MAX_LEN,
        max_ops=DERIVED_CONDITION_MAX_OPS,
    ):
        # Large predecessor joins can still be useful as "path known" even when
        # the exact OR text is too bulky to carry forward. Keeping the path as
        # known-but-unrendered lets downstream joins recover smaller conditions
        # instead of cutting the whole chain.
        if len(usable) >= DERIVED_CONDITION_COMPLEX_OR_FALLBACK_MIN_TERMS:
            return True, None
        return False, None
    return True, combined


def derive_block_entry_condition(
    block_offset: int,
    block_map: dict[int, BasicBlock],
    candidate_by_header: dict[int, ControlFlowCandidate],
    memo: dict[int, tuple[bool, str | None]],
    visiting: set[int],
) -> tuple[bool, str | None]:
    cached = memo.get(block_offset)
    if cached is not None:
        return cached
    if block_offset in visiting:
        return False, None

    block = block_map.get(block_offset)
    if block is None:
        return False, None
    if not block.predecessor_offsets:
        memo[block_offset] = (True, None)
        return memo[block_offset]

    visiting.add(block_offset)
    terms: list[tuple[bool, str | None]] = []
    for pred_offset in block.predecessor_offsets:
        pred_block = block_map.get(pred_offset)
        if pred_block is None:
            continue

        edge_cond: str | None
        pred_candidate = candidate_by_header.get(pred_offset)
        if pred_candidate is not None and pred_candidate.target_offset == block_offset:
            edge_cond = pred_candidate.target_condition
            if edge_cond is None:
                continue
        elif pred_candidate is not None and pred_candidate.fallthrough_offset == block_offset:
            edge_cond = pred_candidate.fallthrough_condition
            if edge_cond is None:
                continue
        elif pred_block.successor_offsets == [block_offset]:
            edge_cond = None
        else:
            continue

        pred_entry = derive_block_entry_condition(pred_offset, block_map, candidate_by_header, memo, visiting)
        if pred_candidate is not None and pred_candidate.conditions_are_path_scoped:
            # Join-derived conditions already include the predecessor path, so
            # re-applying pred_entry here would only duplicate the condition and
            # often push it over the tractability threshold.
            combined = condition_and_known((True, None), edge_cond)
        else:
            combined = condition_and_known(pred_entry, edge_cond)
        if combined[0]:
            terms.append(combined)

    visiting.remove(block_offset)
    result = condition_or_known(terms)
    memo[block_offset] = result
    return result


def derive_immediate_block_entry_condition(
    block_offset: int,
    block_map: dict[int, BasicBlock],
    candidate_by_header: dict[int, ControlFlowCandidate],
) -> tuple[bool, str | None]:
    block = block_map.get(block_offset)
    if block is None:
        return False, None
    if not block.predecessor_offsets:
        return True, None

    terms: list[tuple[bool, str | None]] = []
    for pred_offset in block.predecessor_offsets:
        pred_block = block_map.get(pred_offset)
        if pred_block is None:
            continue

        pred_candidate = candidate_by_header.get(pred_offset)
        if pred_candidate is not None and pred_candidate.target_offset == block_offset:
            terms.append((True, pred_candidate.target_condition))
            continue
        if pred_candidate is not None and pred_candidate.fallthrough_offset == block_offset:
            terms.append((True, pred_candidate.fallthrough_condition))
            continue
        if pred_block.successor_offsets == [block_offset]:
            terms.append((True, None))
            continue
        return False, None

    result = condition_or_known(terms)
    if not result[0] and any(known for known, _ in terms):
        # Direct predecessor edge conditions are still useful as "path known"
        # even when the exact text is too large to carry. Join recovery can
        # often combine that known-ness with a much smaller feeder expression.
        return True, None
    return result


def derive_join_branch_conditions(
    candidate: ControlFlowCandidate,
    block_map: dict[int, BasicBlock],
    candidate_by_header: dict[int, ControlFlowCandidate],
    instructions: list[Instruction],
    native_signatures: dict[int, NativeSignature],
    runtime_strings: list[str],
) -> tuple[str | None, str | None] | None:
    block = block_map.get(candidate.header_offset)
    if block is None or not block.predecessor_offsets:
        return None

    terminator = instructions and {inst.offset: inst for inst in instructions}.get(candidate.branch_offset)
    if terminator is None or terminator.opcode not in BRANCH_OPS:
        return None

    target_terms: list[str] = []
    fall_terms: list[str] = []
    memo: dict[int, tuple[bool, str | None]] = {}

    for pred_offset in block.predecessor_offsets:
        pred_block = block_map.get(pred_offset)
        if pred_block is None or pred_block.successor_offsets != [candidate.header_offset]:
            return None

        path_known, path_cond = derive_block_entry_condition(pred_offset, block_map, candidate_by_header, memo, set())
        if not path_known:
            path_known, path_cond = derive_immediate_block_entry_condition(pred_offset, block_map, candidate_by_header)
        if not path_known:
            return None
        incoming_expr = reconstruct_branch_condition_for_block(pred_block, instructions, native_signatures, runtime_strings)
        truth = expr_truth_value(incoming_expr)
        if truth is not None:
            term = combine_condition_and(path_cond, None)
            if terminator.opcode == 0x0F:
                if truth:
                    if term is not None:
                        fall_terms.append(term)
                else:
                    if term is not None:
                        target_terms.append(term)
                continue
            if terminator.opcode == 0x10:
                if truth:
                    if term is not None:
                        target_terms.append(term)
                else:
                    if term is not None:
                        fall_terms.append(term)
                continue

        pred_target_cond, pred_fall_cond = branch_condition_from_expr(terminator.opcode, incoming_expr)
        combined_target = combine_condition_and(path_cond, pred_target_cond)
        combined_fall = combine_condition_and(path_cond, pred_fall_cond)
        if combined_target is not None:
            target_terms.append(combined_target)
        if combined_fall is not None:
            fall_terms.append(combined_fall)

    return combine_condition_or(target_terms), combine_condition_or(fall_terms)


def build_basic_blocks(instructions: list[Instruction]) -> list[BasicBlock]:
    if not instructions:
        return []

    next_map = next_instruction_map(instructions)
    leaders: set[int] = {instructions[0].offset}

    for inst in instructions:
        next_offset = next_map[inst.offset]
        if inst.target_offset is not None:
            leaders.add(inst.target_offset)
        if inst.opcode in BRANCH_OPS or inst.opcode == 0x0E or inst.opcode == 0x0D:
            if next_offset is not None:
                leaders.add(next_offset)

    sorted_leaders = sorted(leaders)
    leader_index = {offset: idx for idx, offset in enumerate(sorted_leaders)}
    offset_to_inst_index = {inst.offset: idx for idx, inst in enumerate(instructions)}
    blocks: list[BasicBlock] = []

    for idx, start in enumerate(sorted_leaders):
        start_inst_idx = offset_to_inst_index[start]
        end_inst_idx = len(instructions) - 1
        if idx + 1 < len(sorted_leaders):
            next_leader = sorted_leaders[idx + 1]
            end_inst_idx = offset_to_inst_index[next_leader] - 1
        block_insts = instructions[start_inst_idx : end_inst_idx + 1]
        terminator = block_insts[-1]
        successors: list[int] = []

        if terminator.opcode == 0x0E:
            if terminator.target_offset is not None:
                successors.append(terminator.target_offset)
        elif terminator.opcode in BRANCH_OPS:
            if terminator.target_offset is not None:
                successors.append(terminator.target_offset)
            next_offset = next_map[terminator.offset]
            if next_offset is not None:
                successors.append(next_offset)
        elif terminator.opcode == 0x0D:
            successors = []
        else:
            next_offset = next_map[terminator.offset]
            if next_offset is not None:
                successors.append(next_offset)

        blocks.append(
            BasicBlock(
                block_id=idx,
                start_offset=start,
                end_offset=terminator.offset,
                instruction_offsets=[inst.offset for inst in block_insts],
                successor_offsets=successors,
                predecessor_offsets=[],
            )
        )

    block_map = {block.start_offset: block for block in blocks}
    for block in blocks:
        for succ in block.successor_offsets:
            if succ in block_map:
                block_map[succ].predecessor_offsets.append(block.start_offset)

    for block in blocks:
        block.predecessor_offsets.sort()
        block.successor_offsets = list(dict.fromkeys(block.successor_offsets))

    return blocks


def reachable_blocks(block_map: dict[int, BasicBlock], start_offset: int) -> set[int]:
    seen: set[int] = set()
    stack = [start_offset]
    while stack:
        cur = stack.pop()
        if cur in seen or cur not in block_map:
            continue
        seen.add(cur)
        stack.extend(block_map[cur].successor_offsets)
    return seen


def compute_postdominators(blocks: list[BasicBlock]) -> dict[int, set[int]]:
    block_map = {block.start_offset: block for block in blocks}
    exits = [block.start_offset for block in blocks if not block.successor_offsets]
    if not blocks:
        return {}
    if not exits:
        exits = [blocks[-1].start_offset]

    universe = {block.start_offset for block in blocks}
    postdom: dict[int, set[int]] = {}
    for block in blocks:
        if block.start_offset in exits:
            postdom[block.start_offset] = {block.start_offset}
        else:
            postdom[block.start_offset] = set(universe)

    changed = True
    while changed:
        changed = False
        for block in reversed(blocks):
            if block.start_offset in exits:
                continue
            succ_sets = [postdom[succ] for succ in block.successor_offsets if succ in postdom]
            if not succ_sets:
                new_set = {block.start_offset}
            else:
                new_set = {block.start_offset}.union(set.intersection(*succ_sets))
            if new_set != postdom[block.start_offset]:
                postdom[block.start_offset] = new_set
                changed = True

    return postdom


def immediate_postdominator(block_offset: int, postdom: dict[int, set[int]]) -> int | None:
    candidates = postdom.get(block_offset, set()) - {block_offset}
    if not candidates:
        return None
    for candidate in sorted(candidates):
        others = candidates - {candidate}
        if all(candidate not in postdom.get(other, set()) for other in others):
            return candidate
    return min(candidates)


def natural_loop_members(block_map: dict[int, BasicBlock], header_offset: int, latch_offset: int) -> list[int]:
    members: set[int] = {header_offset, latch_offset}
    stack = [latch_offset]
    while stack:
        cur = stack.pop()
        block = block_map.get(cur)
        if block is None:
            continue
        for pred in block.predecessor_offsets:
            if pred not in members:
                members.add(pred)
                stack.append(pred)
    return sorted(members)


def detect_control_flow_candidates(
    blocks: list[BasicBlock],
    instructions: list[Instruction],
    native_signatures: dict[int, NativeSignature],
    runtime_strings: list[str],
) -> list[ControlFlowCandidate]:
    block_map = {block.start_offset: block for block in blocks}
    inst_map = {inst.offset: inst for inst in instructions}
    postdom = compute_postdominators(blocks)
    next_map = next_instruction_map(instructions)
    candidates: list[ControlFlowCandidate] = []

    for block in blocks:
        terminator = inst_map[block.end_offset]
        if terminator.opcode in BRANCH_OPS and len(block.successor_offsets) == 2:
            target = terminator.target_offset
            fallthrough = next_map.get(terminator.offset)
            join = immediate_postdominator(block.start_offset, postdom)
            cond_expr = reconstruct_branch_condition_for_block(block, instructions, native_signatures, runtime_strings)
            target_cond, fall_cond = branch_condition_from_expr(terminator.opcode, cond_expr)
            kind = "branch"
            if join is not None:
                if target == join or fallthrough == join:
                    kind = "if"
                else:
                    kind = "if_else"
            candidates.append(
                ControlFlowCandidate(
                    kind=kind,
                    header_offset=block.start_offset,
                    branch_offset=terminator.offset,
                    target_offset=target,
                    fallthrough_offset=fallthrough,
                    target_condition=target_cond,
                    fallthrough_condition=fall_cond,
                    join_offset=join,
                )
            )

        for succ in block.successor_offsets:
            if succ <= block.start_offset and succ in block_map:
                members = natural_loop_members(block_map, succ, block.start_offset)
                candidates.append(
                    ControlFlowCandidate(
                        kind="loop",
                        header_offset=succ,
                        branch_offset=block.end_offset,
                        target_offset=succ,
                        fallthrough_offset=next_map.get(block.end_offset),
                        latch_offset=block.start_offset,
                        member_offsets=members,
                    )
                )

    unique: list[ControlFlowCandidate] = []
    seen_keys: set[tuple[Any, ...]] = set()
    for item in candidates:
        key = (
            item.kind,
            item.header_offset,
            item.branch_offset,
            item.target_offset,
            item.fallthrough_offset,
            item.join_offset,
            item.latch_offset,
        )
        if key in seen_keys:
            continue
        seen_keys.add(key)
        unique.append(item)

    candidate_by_header = {item.header_offset: item for item in unique}
    changed = True
    while changed:
        changed = False
        for item in unique:
            if item.kind not in {"branch", "if", "if_else"}:
                continue
            if item.target_condition is not None or item.fallthrough_condition is not None:
                continue
            derived = derive_join_branch_conditions(
                item,
                block_map,
                candidate_by_header,
                instructions,
                native_signatures,
                runtime_strings,
            )
            if derived is None:
                continue
            if derived[0] is None and derived[1] is None:
                continue
            item.target_condition, item.fallthrough_condition = derived
            item.conditions_are_path_scoped = True
            changed = True
    return unique


def parse_switch_compare(candidate: ControlFlowCandidate) -> tuple[str, int, int, int] | None:
    if candidate.kind != "if_else" or candidate.join_offset is None:
        return None
    target = candidate.target_condition or ""
    fall = candidate.fallthrough_condition or ""

    match_target_neq = re.fullmatch(r"([^ ]+) != (\d+)", target)
    match_fall_eq = re.fullmatch(r"([^ ]+) == (\d+)", fall)
    if match_target_neq and match_fall_eq and match_target_neq.group(1) == match_fall_eq.group(1) and match_target_neq.group(2) == match_fall_eq.group(2):
        lhs = match_target_neq.group(1)
        value = int(match_target_neq.group(2))
        return lhs, value, candidate.fallthrough_offset or 0, candidate.target_offset or 0

    match_target_eq = re.fullmatch(r"([^ ]+) == (\d+)", target)
    match_fall_neq = re.fullmatch(r"([^ ]+) != (\d+)", fall)
    if match_target_eq and match_fall_neq and match_target_eq.group(1) == match_fall_neq.group(1) and match_target_eq.group(2) == match_fall_neq.group(2):
        lhs = match_target_eq.group(1)
        value = int(match_target_eq.group(2))
        return lhs, value, candidate.target_offset or 0, candidate.fallthrough_offset or 0

    return None


def detect_switch_candidates(candidates: list[ControlFlowCandidate]) -> list[SwitchCandidate]:
    if_map = {c.header_offset: c for c in candidates if c.kind == "if_else"}
    switches: list[SwitchCandidate] = []
    seen_headers: set[int] = set()

    for header, candidate in sorted(if_map.items()):
        if header in seen_headers:
            continue
        parsed = parse_switch_compare(candidate)
        if parsed is None:
            continue
        lhs, value, body_offset, next_offset = parsed
        join = candidate.join_offset
        if body_offset == 0 or next_offset == 0 or join is None:
            continue

        has_same_chain_predecessor = False
        for other in if_map.values():
            if other.header_offset == header:
                continue
            parsed_other = parse_switch_compare(other)
            if parsed_other is None:
                continue
            lhs_other, _, _, next_other = parsed_other
            if lhs_other == lhs and other.join_offset == join and next_other == header:
                has_same_chain_predecessor = True
                break
        if has_same_chain_predecessor:
            continue

        case_entries = [SwitchCaseEntry(value=value, body_offset=body_offset)]
        compare_offsets = [header]
        chain_headers = {header}
        current_next = next_offset

        while current_next in if_map:
            next_candidate = if_map[current_next]
            parsed_next = parse_switch_compare(next_candidate)
            if parsed_next is None:
                break
            lhs2, value2, body2, next2 = parsed_next
            if lhs2 != lhs or next_candidate.join_offset != join or body2 == 0 or next2 == 0 or value2 in {entry.value for entry in case_entries}:
                break
            case_entries.append(SwitchCaseEntry(value=value2, body_offset=body2))
            compare_offsets.append(current_next)
            chain_headers.add(current_next)
            current_next = next2

        default_offset = current_next if current_next != join else None
        if len(case_entries) >= 3:
            switches.append(
                SwitchCandidate(
                    header_offset=header,
                    lhs=lhs,
                    join_offset=join,
                    cases=case_entries,
                    default_offset=default_offset,
                    compare_offsets=compare_offsets,
                )
            )
            seen_headers.update(chain_headers)

    return switches


def generate_pal4_outline(
    csb_path: Path,
    functions: list[FunctionInfo],
    all_functions: list[FunctionInfo],
    instructions_by_name: dict[str, list[Instruction]],
    api_names: dict[int, str],
    native_signatures: dict[int, NativeSignature],
    native_semantics: dict[str, NativeSemantics],
    story_labels: dict[int, StoryCodeInfo],
    runtime_strings: list[str],
    traces: dict[str, dict[int, dict[str, Any]]],
) -> str:
    function_by_id = {fn.function_id: fn for fn in all_functions}
    lines: list[str] = []
    lines.append(f"# PAL4 Outline for {csb_path.name}")
    lines.append("")
    lines.append("This is a conservative decompilation aid.")
    lines.append("`stack_snapshot` is runtime trace evidence, not confirmed source-level argument reconstruction.")
    lines.append("")

    for fn in functions:
        lines.append(render_function_signature(fn))
        lines.append("{")
        lines.append(
            f"    // function_id={fn.function_id} entry_offset=0x{fn.entry_offset:08X} compact_size=0x{fn.bytecode_compact_size:08X} vm_size=0x{fn.bytecode_vm_bytes:08X}"
        )
        hint = typed_typeinfo_hint(fn)
        if hint is not None:
            lines.append(f"    // typed_typeinfo_hints: {hint}")
            proto = typed_prototype_hint(fn)
            if proto is not None:
                lines.append(f"    // prototype_hint: {proto}")
        instructions = instructions_by_name[fn.name]
        trace_events = traces.get(fn.name, {})
        annotations, reconstructed_calls, reconstructed_script_calls = reconstruct_symbolic_state(
            instructions, fn, function_by_id, api_names, native_signatures, native_semantics, runtime_strings, trace_events, story_labels
        )
        blocks = build_basic_blocks(instructions)
        branch_candidates = {
            item.branch_offset: item
            for item in detect_control_flow_candidates(blocks, instructions, native_signatures, runtime_strings)
        }
        has_control_flow = any(inst.opcode in BRANCH_OPS for inst in instructions)
        if has_control_flow:
            lines.append("    // contains branch opcodes; exact high-level control-flow reconstruction is still pending")
        body_start_index = len(lines)

        for inst in instructions:
            for note_line in annotations.get(inst.offset, []):
                lines.append(note_line)
            trace_event = trace_events.get(inst.offset)
            if inst.opcode == 0x61 and inst.imm_i32 is not None:
                api_name = api_names.get(inst.imm_i32, f"api_{inst.imm_i32}")
                lines.append(f"    // native_call @0x{inst.offset:08X}: {api_name} (api_id={inst.imm_i32})")
                reconstructed = reconstructed_calls.get(inst.offset)
                if reconstructed and reconstructed.signature is not None:
                    lines.append(f"    // signature: {reconstructed.signature.signature}")
                if reconstructed and reconstructed.source_line:
                    lines.append(f"    {reconstructed.source_line}")
                if reconstructed and reconstructed.notes:
                    for note in reconstructed.notes:
                        lines.append(f"    // note: {note}")
                strings = extract_string_evidence(trace_event)
                show_string_evidence = inst.imm_i32 == -19 or not (reconstructed and reconstructed.source_line)
                if strings:
                    rendered = ", ".join(markdown_quote(item) for item in strings)
                    if show_string_evidence:
                        lines.append(f"    // string_evidence: {rendered}")
                snapshot = event_stack_snapshot(trace_event)
                if snapshot:
                    lines.append(f"    // stack_snapshot: {', '.join(snapshot)}")
                continue

            if inst.opcode == 0x0C and inst.imm_u32 is not None:
                target = function_by_id.get(inst.imm_u32)
                target_name = target.name if target else f"func_{inst.imm_u32}"
                lines.append(
                    f"    // call_script @0x{inst.offset:08X}: {target_name} (function_id=0x{inst.imm_u32:08X})"
                )
                reconstructed_script = reconstructed_script_calls.get(inst.offset)
                if reconstructed_script and reconstructed_script.rendered_args:
                    lines.append(f"    // typed_call_preview: {reconstructed_script.source_line}")
                continue

            if inst.opcode == 0x62 and inst.imm_u32 is not None:
                dispatch_idx = inst.imm_u32 & 0xFFFF
                lines.append(
                    f"    // call_dispatch @0x{inst.offset:08X}: dispatch_index=0x{dispatch_idx:04X} raw=0x{inst.imm_u32:08X}"
                )
                continue

            if inst.opcode in BRANCH_OPS and inst.target_offset is not None:
                comment = control_flow_comment(inst, branch_candidates.get(inst.offset), story_labels)
                lines.append(f"    {comment}")
                continue

            if inst.opcode == 0x0D:
                lines.append(f"    // INIT_SCRIPT @0x{inst.offset:08X}")

        if can_render_typed_void_signature(fn):
            for idx in range(body_start_index, len(lines)):
                lines[idx] = apply_typed_param_aliases_text(lines[idx], fn)
        lines.append("}")
        lines.append("")

    return "\n".join(lines)


def generate_pal4_near_source(
    csb_path: Path,
    functions: list[FunctionInfo],
    all_functions: list[FunctionInfo],
    instructions_by_name: dict[str, list[Instruction]],
    api_names: dict[int, str],
    native_signatures: dict[int, NativeSignature],
    native_semantics: dict[str, NativeSemantics],
    story_labels: dict[int, StoryCodeInfo],
    runtime_strings: list[str],
    traces: dict[str, dict[int, dict[str, Any]]],
) -> str:
    function_by_id = {fn.function_id: fn for fn in all_functions}
    native_signatures_by_name = {signature.api_name: signature for signature in native_signatures.values()}
    script_return_types_by_name, script_param_types_by_name = build_script_signature_maps(all_functions)
    lines: list[str] = []
    lines.append(f"// Near-source PAL4 reconstruction for {csb_path.name}")
    lines.append("// Lowering-only helper ops are folded when a higher-level statement can be recovered.")
    lines.append("")

    for fn in functions:
        lines.append(render_function_signature(fn))
        lines.append("{")
        hint = typed_typeinfo_hint(fn)
        if hint is not None:
            lines.append(f"    // typed_typeinfo_hints: {hint}")
            proto = typed_prototype_hint(fn)
            if proto is not None:
                lines.append(f"    // prototype_hint: {proto}")
        instructions = instructions_by_name[fn.name]
        stable_aliases = {}
        if has_typed_params(fn):
            stable_aliases = normalize_stable_aliases_for_function(
                infer_stable_local_aliases(instructions, native_signatures, runtime_strings),
                fn,
            )
        trace_events = traces.get(fn.name, {})
        annotations, reconstructed_calls, reconstructed_script_calls = reconstruct_symbolic_state(
            instructions, fn, function_by_id, api_names, native_signatures, native_semantics, runtime_strings, trace_events, story_labels
        )
        blocks = build_basic_blocks(instructions)
        branch_candidates = {
            item.branch_offset: item
            for item in detect_control_flow_candidates(blocks, instructions, native_signatures, runtime_strings)
        }
        body_start_index = len(lines)

        emitted = 0
        for inst in instructions:
            if inst.opcode == 0x61 and inst.imm_i32 == -19:
                continue

            reconstructed = reconstructed_calls.get(inst.offset)
            if reconstructed and reconstructed.source_line:
                lines.append(f"    {reconstructed.source_line}")
                emitted += 1
                continue

            for note_line in annotations.get(inst.offset, []):
                if is_local_only_comment(note_line):
                    continue
                lines.append(note_line)
                emitted += 1

            if inst.opcode == 0x0C and inst.imm_u32 is not None:
                reconstructed_script = reconstructed_script_calls.get(inst.offset)
                target = function_by_id.get(inst.imm_u32)
                if target is not None and target.primary_type_summary and target.primary_type_summary != "void":
                    continue
                if reconstructed_script and reconstructed_script.source_line and can_render_typed_void_signature(target):
                    lines.append(f"    {render_typed_script_call_source_line(reconstructed_script)}")
                else:
                    lines.append(f"    // unresolved call_script function_id=0x{inst.imm_u32:08X}")
                emitted += 1
                continue

            if inst.opcode in BRANCH_OPS and inst.target_offset is not None:
                lines.append(f"    {control_flow_comment(inst, branch_candidates.get(inst.offset), story_labels)}")
                emitted += 1
                continue

        if emitted == 0 and not is_effectively_empty_function(instructions):
            lines.append("    // unresolved function body")
        body_slice = lines[body_start_index:]
        body_slice = apply_typed_param_aliases_lines(body_slice, fn)
        body_slice = apply_stable_local_aliases_lines(body_slice, stable_aliases)
        body_slice = normalize_compile_back_body_lines(body_slice)
        semantic_aliases = infer_semantic_local_aliases(body_slice, fn, native_signatures_by_name)
        declaration_lines = infer_local_declaration_lines(
            body_slice,
            fn,
            native_signatures_by_name,
            script_return_types_by_name,
            script_param_types_by_name,
        )
        body_slice = declaration_lines + body_slice
        body_slice = apply_semantic_local_aliases_lines(body_slice, semantic_aliases)
        body_slice = normalize_compile_back_body_lines(body_slice)
        lines[body_start_index:] = body_slice
        lines.append("}")
        lines.append("")

    return "\n".join(lines)


def generate_pal4_cfg_report(
    csb_path: Path,
    functions: list[FunctionInfo],
    instructions_by_name: dict[str, list[Instruction]],
    native_signatures: dict[int, NativeSignature],
    runtime_strings: list[str],
    story_labels: dict[int, StoryCodeInfo],
) -> str:
    lines: list[str] = []
    lines.append(f"# PAL4 CFG Report for {csb_path.name}")
    lines.append("")
    lines.append("This report focuses on block boundaries and structure candidates.")
    lines.append("")

    for fn in functions:
        instructions = instructions_by_name[fn.name]
        blocks = build_basic_blocks(instructions)
        candidates = detect_control_flow_candidates(blocks, instructions, native_signatures, runtime_strings)
        switches = detect_switch_candidates(candidates)

        lines.append(render_function_signature(fn))
        lines.append("{")
        lines.append(
            f"    // function_id={fn.function_id} entry_offset=0x{fn.entry_offset:08X} block_count={len(blocks)} candidate_count={len(candidates)}"
        )
        lines.append("    // blocks:")
        for block in blocks:
            succ_text = ", ".join(f"0x{item:08X}" for item in block.successor_offsets) if block.successor_offsets else "-"
            pred_text = ", ".join(f"0x{item:08X}" for item in block.predecessor_offsets) if block.predecessor_offsets else "-"
            lines.append(
                f"    //   B{block.block_id}: 0x{block.start_offset:08X} -> 0x{block.end_offset:08X} preds=[{pred_text}] succs=[{succ_text}]"
            )
        if candidates:
            lines.append("    // structure candidates:")
            for item in candidates:
                if item.kind == "loop":
                    members = ", ".join(f"0x{member:08X}" for member in (item.member_offsets or []))
                    lines.append(
                        f"    //   loop header=0x{item.header_offset:08X} latch=0x{item.latch_offset:08X} members=[{members}]"
                    )
                else:
                    join_text = f"0x{item.join_offset:08X}" if item.join_offset is not None else "-"
                    target_text = f"0x{item.target_offset:08X}" if item.target_offset is not None else "-"
                    fall_text = f"0x{item.fallthrough_offset:08X}" if item.fallthrough_offset is not None else "-"
                    target_cond = annotate_global_mvar_condition(item.target_condition or "-", story_labels)
                    fall_cond = annotate_global_mvar_condition(item.fallthrough_condition or "-", story_labels)
                    lines.append(
                        f"    //   {item.kind} branch=0x{item.branch_offset:08X} target={target_text} fallthrough={fall_text} join={join_text} cond_target=({target_cond}) cond_fallthrough=({fall_cond})"
                    )
            for sw in switches:
                cases = ", ".join(f"{entry.value}->0x{entry.body_offset:08X}" for entry in sw.cases)
                default_text = f"0x{sw.default_offset:08X}" if sw.default_offset is not None else "-"
                lines.append(
                    f"    //   switch header=0x{sw.header_offset:08X} lhs={sw.lhs} join=0x{sw.join_offset:08X} cases=[{cases}] default={default_text}"
                )
        else:
            lines.append("    // structure candidates: none")
        lines.append("}")
        lines.append("")

    return "\n".join(lines)


def control_flow_comment(inst: Instruction, candidate: ControlFlowCandidate | None, story_labels: dict[int, StoryCodeInfo]) -> str:
    if candidate is None:
        if inst.target_offset is not None:
            return f"// unresolved control flow: {BRANCH_OPS[inst.opcode][0]} -> 0x{inst.target_offset:08X}"
        return f"// unresolved control flow: {BRANCH_OPS[inst.opcode][0]}"

    target_text = f"0x{candidate.target_offset:08X}" if candidate.target_offset is not None else "?"
    fall_text = f"0x{candidate.fallthrough_offset:08X}" if candidate.fallthrough_offset is not None else "?"
    target_cond = annotate_global_mvar_condition(candidate.target_condition or "?", story_labels)
    fall_cond = annotate_global_mvar_condition(candidate.fallthrough_condition or "?", story_labels)
    if candidate.kind == "if_else":
        return f"// unresolved control flow: if ({target_cond}) goto {target_text} else goto {fall_text}"
    if candidate.kind == "if":
        return f"// unresolved control flow: if ({target_cond}) goto {target_text} else fallthrough ({fall_cond})"
    if candidate.kind == "loop":
        return f"// unresolved control flow: loop header=0x{candidate.header_offset:08X} latch=0x{candidate.latch_offset:08X}"
    return f"// unresolved control flow: if ({target_cond}) goto {target_text}"


def build_block_statement_map(
    blocks: list[BasicBlock],
    instructions: list[Instruction],
    current_function: FunctionInfo,
    function_by_id: dict[int, FunctionInfo],
    api_names: dict[int, str],
    native_signatures: dict[int, NativeSignature],
    native_semantics: dict[str, NativeSemantics],
    story_labels: dict[int, StoryCodeInfo],
    runtime_strings: list[str],
    trace_events: dict[int, dict[str, Any]],
) -> dict[int, list[str]]:
    inst_map = {inst.offset: inst for inst in instructions}
    statement_map: dict[int, list[str]] = {}
    use_block_local_reconstruction = bool(current_function.primary_type_summary and current_function.primary_type_summary != "void")

    global_annotations: dict[int, list[str]] | None = None
    global_reconstructed_calls: dict[int, ReconstructedCall] | None = None
    global_reconstructed_script_calls: dict[int, ReconstructedScriptCall] | None = None
    if not use_block_local_reconstruction:
        global_annotations, global_reconstructed_calls, global_reconstructed_script_calls = reconstruct_symbolic_state(
            instructions, current_function, function_by_id, api_names, native_signatures, native_semantics, runtime_strings, trace_events, story_labels
        )

    for block in blocks:
        if use_block_local_reconstruction:
            block_instructions = [inst_map[offset] for offset in block.instruction_offsets]
            annotations, reconstructed_calls, reconstructed_script_calls = reconstruct_symbolic_state(
                block_instructions,
                current_function,
                function_by_id,
                api_names,
                native_signatures,
                native_semantics,
                runtime_strings,
                {offset: trace_events[offset] for offset in block.instruction_offsets if offset in trace_events},
                story_labels,
            )
        else:
            annotations = global_annotations or {}
            reconstructed_calls = global_reconstructed_calls or {}
            reconstructed_script_calls = global_reconstructed_script_calls or {}

        lines: list[str] = []
        for offset in block.instruction_offsets:
            inst = inst_map[offset]
            if inst.opcode == 0x61 and inst.imm_i32 == -19:
                continue

            reconstructed = reconstructed_calls.get(offset)
            if reconstructed and reconstructed.source_line:
                lines.append(reconstructed.source_line)
                continue

            for note_line in annotations.get(offset, []):
                if is_local_only_comment(note_line):
                    continue
                if note_line.startswith("    "):
                    lines.append(note_line.strip())
                else:
                    lines.append(note_line)

            if inst.opcode == 0x0C and inst.imm_u32 is not None:
                target = function_by_id.get(inst.imm_u32)
                if can_render_direct_script_call(target):
                    lines.append(f"{target.name}();")
                elif target is not None and can_render_typed_void_signature(target):
                    reconstructed_script = reconstructed_script_calls.get(offset)
                    if reconstructed_script and reconstructed_script.source_line:
                        lines.append(render_typed_script_call_source_line(reconstructed_script))
                    else:
                        detail = f"{target.name}, typeinfo_count={target.typeinfo_count}"
                        hint = typed_typeinfo_hint(target)
                        if hint is not None:
                            detail += f", {hint}"
                        lines.append(f"// unresolved call_script function_id=0x{inst.imm_u32:08X} ({detail})")
                elif target is not None:
                    if target.primary_type_summary and target.primary_type_summary != "void":
                        continue
                    detail = f"{target.name}, typeinfo_count={target.typeinfo_count}"
                    hint = typed_typeinfo_hint(target)
                    if hint is not None:
                        detail += f", {hint}"
                    lines.append(f"// unresolved call_script function_id=0x{inst.imm_u32:08X} ({detail})")
                    reconstructed_script = reconstructed_script_calls.get(offset)
                    if reconstructed_script and reconstructed_script.source_line:
                        lines.append(f"// typed_call_preview: {reconstructed_script.source_line}")
                else:
                    lines.append(f"// unresolved call_script function_id=0x{inst.imm_u32:08X}")
                continue

            if inst.opcode == 0x62 and inst.imm_u32 is not None:
                lines.append(f"// unresolved call_dispatch raw=0x{inst.imm_u32:08X}")
                continue

            if inst.opcode == 0x0D:
                continue

            if inst.opcode == 0x0E:
                continue

            if inst.opcode in BRANCH_OPS:
                continue

        statement_map[block.start_offset] = lines

    return statement_map


def indent_lines(lines: list[str], indent: int) -> list[str]:
    prefix = "    " * indent
    return [prefix + line if line else "" for line in lines]


def prune_condition_consumed_lines(lines: list[str], candidate: ControlFlowCandidate | None) -> list[str]:
    if candidate is None or not lines:
        return lines
    cond_texts = [text for text in [candidate.target_condition, candidate.fallthrough_condition] if text]
    if not cond_texts:
        return lines

    pruned: list[str] = []
    for line in lines:
        call_text = line.split("//", 1)[0].rstrip()
        call_text = call_text.rstrip(";").rstrip()
        if call_text and any(call_text in cond for cond in cond_texts):
            continue
        pruned.append(line)
    return pruned


def prune_dead_local_assignments_before_return(lines: list[str]) -> list[str]:
    if not lines or not any(line.strip().startswith("return ") for line in lines):
        return lines

    kept_reversed: list[str] = []
    live_locals: set[str] = set()

    for line in reversed(lines):
        stripped = line.split("//", 1)[0].strip()
        if not stripped:
            kept_reversed.append(line)
            continue

        match = re.fullmatch(r"(local_\d+)\s*=\s*(.+);", stripped)
        if match:
            local_name, rhs = match.groups()
            local_uses = set(re.findall(r"\blocal_\d+\b", rhs))
            if "(" not in rhs and local_name not in live_locals:
                live_locals.update(local_uses)
                continue
            live_locals.discard(local_name)
            live_locals.update(local_uses)
            kept_reversed.append(line)
            continue

        live_locals.update(re.findall(r"\blocal_\d+\b", stripped))
        kept_reversed.append(line)

    kept_reversed.reverse()
    return kept_reversed


def should_skip_condition_feeder_candidate(
    candidate: ControlFlowCandidate | None,
    block_map: dict[int, BasicBlock],
    if_candidate_map: dict[int, ControlFlowCandidate],
    statement_map: dict[int, list[str]],
) -> bool:
    if candidate is None or candidate.kind != "if_else":
        return False
    if candidate.join_offset is None or candidate.target_offset is None or candidate.fallthrough_offset is None:
        return False

    downstream = if_candidate_map.get(candidate.join_offset)
    if downstream is None or (downstream.target_condition is None and downstream.fallthrough_condition is None):
        return False

    if statement_map.get(candidate.header_offset):
        return False

    for offset in (candidate.target_offset, candidate.fallthrough_offset):
        block = block_map.get(offset)
        if block is None or block.successor_offsets != [candidate.join_offset]:
            return False
        if statement_map.get(offset):
            return False
        if if_candidate_map.get(offset) is not None:
            return False

    return True


def render_structured_region(
    start_offset: int | None,
    stop_offset: int | None,
    indent: int,
    block_map: dict[int, BasicBlock],
    if_candidate_map: dict[int, ControlFlowCandidate],
    loop_candidate_map: dict[int, ControlFlowCandidate],
    switch_candidate_map: dict[int, SwitchCandidate],
    statement_map: dict[int, list[str]],
    native_semantics: dict[str, NativeSemantics],
    story_labels: dict[int, StoryCodeInfo],
    rendered: set[int],
    path_condition: str | None = None,
) -> list[str]:
    lines: list[str] = []
    current = start_offset

    while current is not None and current != stop_offset and current in block_map and current not in rendered:
        block = block_map[current]
        switch_candidate = switch_candidate_map.get(current)
        if switch_candidate is not None:
            rendered.add(current)
            lines.append("    " * indent + f"switch ({switch_candidate.lhs})")
            lines.append("    " * indent + "{")
            for entry in switch_candidate.cases:
                lines.append("    " * (indent + 1) + f"case {entry.value}:")
                case_lines = render_structured_region(
                    entry.body_offset,
                    switch_candidate.join_offset,
                    indent + 2,
                    block_map,
                    if_candidate_map,
                    loop_candidate_map,
                    switch_candidate_map,
                    statement_map,
                    native_semantics,
                    story_labels,
                    rendered,
                    path_condition,
                )
                if case_lines:
                    lines.extend(case_lines)
                lines.append("    " * (indent + 2) + "break;")
            if switch_candidate.default_offset is not None:
                lines.append("    " * (indent + 1) + "default:")
                default_lines = render_structured_region(
                    switch_candidate.default_offset,
                    switch_candidate.join_offset,
                    indent + 2,
                    block_map,
                    if_candidate_map,
                    loop_candidate_map,
                    switch_candidate_map,
                    statement_map,
                    native_semantics,
                    story_labels,
                    rendered,
                    path_condition,
                )
                if default_lines:
                    lines.extend(default_lines)
                lines.append("    " * (indent + 2) + "break;")
            lines.append("    " * indent + "}")
            current = switch_candidate.join_offset
            continue

        loop_candidate = loop_candidate_map.get(current)
        branch_candidate = if_candidate_map.get(current)

        if should_skip_condition_feeder_candidate(branch_candidate, block_map, if_candidate_map, statement_map):
            rendered.add(current)
            if branch_candidate is not None:
                if branch_candidate.target_offset is not None:
                    rendered.add(branch_candidate.target_offset)
                if branch_candidate.fallthrough_offset is not None:
                    rendered.add(branch_candidate.fallthrough_offset)
                current = branch_candidate.join_offset
                continue

        if loop_candidate is not None and branch_candidate is not None and loop_candidate.member_offsets:
            rendered.add(current)
            member_set = set(loop_candidate.member_offsets)
            target = branch_candidate.target_offset
            fallthrough = branch_candidate.fallthrough_offset
            exit_offset: int | None = None
            body_start: int | None = None
            break_condition: str | None = None
            continue_condition: str | None = None

            if target is not None and target not in member_set:
                exit_offset = target
                body_start = fallthrough
                break_condition = branch_candidate.target_condition
                continue_condition = branch_candidate.fallthrough_condition
            elif fallthrough is not None and fallthrough not in member_set:
                exit_offset = fallthrough
                body_start = target
                break_condition = branch_candidate.fallthrough_condition
                continue_condition = branch_candidate.target_condition

            if exit_offset is not None and body_start is not None and break_condition is not None:
                pure_header = False
                loop_header_cond = None
                if continue_condition is not None:
                    loop_header_cond = annotate_global_mvar_condition(continue_condition, story_labels)
                # rebuild from current block using the same instruction source available in statement_map
                # pure-header loops can be rendered directly as while(cond)
                if current in block_map:
                    # `instructions` isn't directly available here, infer purity from absence of header statements.
                    # For blocks that only compute the condition, statement_map[current] will be empty.
                    pure_header = not statement_map.get(current)
                header_lines = statement_map.get(current, [])
                call_header_cond = False
                if len(header_lines) == 1 and loop_header_cond:
                    call_text = header_lines[0].split("//", 1)[0].rstrip()
                    call_text = call_text.rstrip(";").rstrip()
                    if call_text and call_text in loop_header_cond:
                        call_header_cond = True
                if pure_header and loop_header_cond:
                    lines.append(
                        append_semantic_comment("    " * indent + f"while ({loop_header_cond})", native_semantics)
                    )
                elif call_header_cond and loop_header_cond:
                    lines.append(
                        append_semantic_comment("    " * indent + f"while ({loop_header_cond})", native_semantics)
                    )
                else:
                    lines.append("    " * indent + "while (true)")
                lines.append("    " * indent + "{")
                if header_lines and not call_header_cond:
                    lines.extend(indent_lines(header_lines, indent + 1))
                if not ((pure_header and loop_header_cond) or (call_header_cond and loop_header_cond)):
                    lines.append(
                        "    " * (indent + 1)
                        + f"if ({annotate_global_mvar_condition(break_condition, story_labels)})"
                    )
                    lines.append("    " * (indent + 1) + "{")
                    lines.append("    " * (indent + 2) + "break;")
                    lines.append("    " * (indent + 1) + "}")
                lines.extend(
                    render_structured_region(
                        body_start,
                        current,
                        indent + 1,
                        block_map,
                        if_candidate_map,
                        loop_candidate_map,
                        switch_candidate_map,
                        statement_map,
                        native_semantics,
                        story_labels,
                        rendered,
                        None,
                    )
                )
                lines.append("    " * indent + "}")
                current = exit_offset
                continue

        rendered.add(current)
        block_lines = prune_condition_consumed_lines(statement_map.get(current, []), branch_candidate)
        block_lines = prune_dead_local_assignments_before_return(block_lines)
        if block_lines:
            lines.extend(indent_lines(block_lines, indent))

        candidate = branch_candidate
        if candidate is not None:
            if candidate.kind == "if" and candidate.join_offset is not None:
                body_start: int | None = None
                cond_text: str | None = None
                if candidate.target_offset == candidate.join_offset and candidate.fallthrough_offset not in (None, candidate.join_offset):
                    body_start = candidate.fallthrough_offset
                    cond_text = candidate.fallthrough_condition
                elif candidate.fallthrough_offset == candidate.join_offset and candidate.target_offset not in (None, candidate.join_offset):
                    body_start = candidate.target_offset
                    cond_text = candidate.target_condition
                if body_start is not None and cond_text is not None:
                    local_body_condition = simplify_condition_under_path(cond_text, path_condition)
                    rendered_cond = annotate_global_mvar_condition(local_body_condition or "true", story_labels)
                    nested_path_condition = simplify_condition_conjunction(path_condition, local_body_condition)
                    body_lines = render_structured_region(
                        body_start,
                        candidate.join_offset,
                        indent + 1,
                        block_map,
                        if_candidate_map,
                        loop_candidate_map,
                        switch_candidate_map,
                        statement_map,
                        native_semantics,
                        story_labels,
                        rendered,
                        nested_path_condition,
                    )
                    if not body_lines:
                        current = candidate.join_offset
                        continue
                    if rendered_cond == "true":
                        lines.extend(body_lines)
                        current = candidate.join_offset
                        continue
                    lines.append(
                        append_semantic_comment("    " * indent + f"if ({rendered_cond})", native_semantics)
                    )
                    lines.append("    " * indent + "{")
                    lines.extend(body_lines)
                    lines.append("    " * indent + "}")
                    current = candidate.join_offset
                    continue

            if (
                candidate.kind == "if_else"
                and candidate.join_offset is not None
                and candidate.target_offset is not None
                and candidate.fallthrough_offset is not None
            ):
                local_target_condition = simplify_condition_under_path(candidate.target_condition, path_condition)
                cond_text = annotate_global_mvar_condition(local_target_condition or "/* cond */", story_labels)
                local_fall_condition = simplify_condition_under_path(candidate.fallthrough_condition, path_condition)
                then_path_condition = simplify_condition_conjunction(path_condition, local_target_condition)
                else_path_condition = simplify_condition_conjunction(path_condition, local_fall_condition)
                then_lines = render_structured_region(
                    candidate.target_offset,
                    candidate.join_offset,
                    indent + 1,
                    block_map,
                    if_candidate_map,
                    loop_candidate_map,
                    switch_candidate_map,
                    statement_map,
                    native_semantics,
                    story_labels,
                    rendered,
                    then_path_condition,
                )
                else_lines = render_structured_region(
                    candidate.fallthrough_offset,
                    candidate.join_offset,
                    indent + 1,
                    block_map,
                    if_candidate_map,
                    loop_candidate_map,
                    switch_candidate_map,
                    statement_map,
                    native_semantics,
                    story_labels,
                    rendered,
                    else_path_condition,
                )
                if not then_lines and not else_lines:
                    current = candidate.join_offset
                    continue
                if cond_text == "true":
                    lines.extend(then_lines)
                    current = candidate.join_offset
                    continue
                if cond_text == "false":
                    lines.extend(else_lines)
                    current = candidate.join_offset
                    continue
                fall_cond_text = annotate_global_mvar_condition(local_fall_condition or "/* cond */", story_labels)
                if then_lines and not else_lines and cond_text != "/* cond */":
                    lines.append(append_semantic_comment("    " * indent + f"if ({cond_text})", native_semantics))
                    lines.append("    " * indent + "{")
                    lines.extend(then_lines)
                    lines.append("    " * indent + "}")
                    current = candidate.join_offset
                    continue
                if not then_lines and else_lines and fall_cond_text != "/* cond */":
                    if fall_cond_text == "true":
                        lines.extend(else_lines)
                        current = candidate.join_offset
                        continue
                    if fall_cond_text != "false":
                        lines.append(append_semantic_comment("    " * indent + f"if ({fall_cond_text})", native_semantics))
                        lines.append("    " * indent + "{")
                        lines.extend(else_lines)
                        lines.append("    " * indent + "}")
                        current = candidate.join_offset
                        continue
                lines.append(append_semantic_comment("    " * indent + f"if ({cond_text})", native_semantics))
                lines.append("    " * indent + "{")
                lines.extend(then_lines)
                lines.append("    " * indent + "}")
                lines.append("    " * indent + "else")
                lines.append("    " * indent + "{")
                lines.extend(else_lines)
                lines.append("    " * indent + "}")
                current = candidate.join_offset
                continue

        if not block.successor_offsets:
            break
        if len(block.successor_offsets) != 1:
            break
        next_offset = block.successor_offsets[0]
        if next_offset == stop_offset:
            break
        current = next_offset

    return lines


def is_pure_condition_block(block: BasicBlock, instructions: list[Instruction]) -> bool:
    allowed = {
        0x02,  # PUSH_U32
        0x04,  # LOAD_LOCAL
        0x11,  # LOGICAL_NOT
        0x12,  # TO_BOOL
        0x13,  # IS_NEGATIVE
        0x14,  # IS_NONNEGATIVE
        0x15,  # IS_POSITIVE
        0x16,  # IS_NONPOSITIVE
        0x1D,  # INT_CMP
        0x27,  # FLOAT_CMP
        0x34,  # PTR_CMP
        0x35,  # LOAD_I8
        0x36,  # LOAD_I16
        0x37,  # LOAD_U8
        0x38,  # LOAD_U16
        0x3F,  # PUSH_ZERO
        0x5F,  # CMP_IMM_U32
        0x60,  # CMP_IMM_I32
        0x63,  # LOAD_GLOBAL
        0x67,  # FCMP_IMM
    }
    inst_map = {inst.offset: inst for inst in instructions}
    for offset in block.instruction_offsets[:-1]:
        inst = inst_map[offset]
        if inst.opcode not in allowed:
            return False
    return True


def generate_pal4_structured(
    csb_path: Path,
    functions: list[FunctionInfo],
    all_functions: list[FunctionInfo],
    instructions_by_name: dict[str, list[Instruction]],
    api_names: dict[int, str],
    native_signatures: dict[int, NativeSignature],
    native_semantics: dict[str, NativeSemantics],
    story_labels: dict[int, StoryCodeInfo],
    runtime_strings: list[str],
    traces: dict[str, dict[int, dict[str, Any]]],
) -> str:
    function_by_id = {fn.function_id: fn for fn in all_functions}
    native_signatures_by_name = {signature.api_name: signature for signature in native_signatures.values()}
    script_return_types_by_name, script_param_types_by_name = build_script_signature_maps(all_functions)
    lines: list[str] = []
    lines.append(f"// Structured PAL4 reconstruction for {csb_path.name}")
    lines.append("// Only simple if / if-else candidates backed by CFG evidence are folded.")
    lines.append("")

    for fn in functions:
        instructions = instructions_by_name[fn.name]
        blocks = build_basic_blocks(instructions)
        all_candidates = detect_control_flow_candidates(blocks, instructions, native_signatures, runtime_strings)
        switch_candidates = detect_switch_candidates(all_candidates)
        if_candidate_map = {
            item.header_offset: item
            for item in all_candidates
            if item.kind in {"if", "if_else"}
        }
        loop_candidate_map = {
            item.header_offset: item
            for item in all_candidates
            if item.kind == "loop"
        }
        switch_candidate_map = {item.header_offset: item for item in switch_candidates}
        statement_map = build_block_statement_map(
            blocks,
            instructions,
            fn,
            function_by_id,
            api_names,
            native_signatures,
            native_semantics,
            story_labels,
            runtime_strings,
            traces.get(fn.name, {}),
        )
        stable_aliases = {}
        if has_typed_params(fn):
            stable_aliases = normalize_stable_aliases_for_function(
                infer_stable_local_aliases(instructions, native_signatures, runtime_strings),
                fn,
            )

        lines.append(render_function_signature(fn))
        lines.append("{")
        hint = typed_typeinfo_hint(fn)
        if hint is not None:
            lines.append(f"    // typed_typeinfo_hints: {hint}")
            proto = typed_prototype_hint(fn)
            if proto is not None:
                lines.append(f"    // prototype_hint: {proto}")
        rendered: set[int] = set()
        body_lines = render_structured_region(
            blocks[0].start_offset if blocks else None,
            None,
            1,
            {block.start_offset: block for block in blocks},
            if_candidate_map,
            loop_candidate_map,
            switch_candidate_map,
            statement_map,
            native_semantics,
            story_labels,
            rendered,
        )
        body_lines = apply_typed_param_aliases_lines(body_lines, fn)
        body_lines = apply_stable_local_aliases_lines(body_lines, stable_aliases)
        body_lines = normalize_compile_back_body_lines(body_lines)
        semantic_aliases = infer_semantic_local_aliases(body_lines, fn, native_signatures_by_name)
        declaration_lines = infer_local_declaration_lines(
            body_lines,
            fn,
            native_signatures_by_name,
            script_return_types_by_name,
            script_param_types_by_name,
        )
        body_lines = declaration_lines + body_lines
        body_lines = apply_semantic_local_aliases_lines(body_lines, semantic_aliases)
        body_lines = normalize_compile_back_body_lines(body_lines)
        body_lines = flatten_implied_if_else_lines(body_lines)
        body_lines = normalize_compile_back_body_lines(body_lines)
        if body_lines:
            lines.extend(body_lines)
        elif not is_effectively_empty_function(instructions):
            lines.append("    // unresolved function body")
        lines.append("}")
        lines.append("")

    return "\n".join(lines)


def generate_pal4_stateflow(
    csb_path: Path,
    functions: list[FunctionInfo],
    instructions_by_name: dict[str, list[Instruction]],
    api_names: dict[int, str],
    native_signatures: dict[int, NativeSignature],
    native_semantics: dict[str, NativeSemantics],
    story_labels: dict[int, StoryCodeInfo],
    runtime_strings: list[str],
    traces: dict[str, dict[int, dict[str, Any]]],
) -> str:
    lines: list[str] = []
    lines.append(f"# PAL4 State Flow for {csb_path.name}")
    lines.append("")
    lines.append("This report focuses on named global state usage that is already evidence-backed.")
    lines.append("")

    global_mvar_conditions: list[str] = []
    global_mvar_assignments: list[str] = []
    seen_conditions: set[str] = set()
    seen_assignments: set[str] = set()

    for fn in functions:
        instructions = instructions_by_name[fn.name]
        blocks = build_basic_blocks(instructions)
        candidates = detect_control_flow_candidates(blocks, instructions, native_signatures, runtime_strings)
        annotations, _, _ = reconstruct_symbolic_state(
            instructions,
            fn,
            {},
            api_names,
            native_signatures,
            native_semantics,
            runtime_strings,
            traces.get(fn.name, {}),
            story_labels,
        )

        for candidate in candidates:
            for cond in [candidate.target_condition, candidate.fallthrough_condition]:
                if cond and "global_mvar" in cond:
                    line = f"- {fn.name} @0x{candidate.branch_offset:08X}: {annotate_global_mvar_condition(cond, story_labels)}"
                    if line not in seen_conditions:
                        seen_conditions.add(line)
                        global_mvar_conditions.append(line)

        for offset, note_lines in annotations.items():
            for note in note_lines:
                stripped = note.strip()
                if stripped.startswith("global_mvar = "):
                    line = f"- {fn.name} @0x{offset:08X}: {stripped}"
                    if line not in seen_assignments:
                        seen_assignments.add(line)
                        global_mvar_assignments.append(line)

    lines.append("[global_mvar]")
    lines.append("{")
    lines.append("    // conditions:")
    if global_mvar_conditions:
        for item in global_mvar_conditions:
            lines.append(f"    {item}")
    else:
        lines.append("    // none")
    lines.append("    // assignments:")
    if global_mvar_assignments:
        for item in global_mvar_assignments:
            lines.append(f"    {item}")
    else:
        lines.append("    // none")
    lines.append("}")
    lines.append("")

    return "\n".join(lines)


def emit_instruction(inst: Instruction, function_by_id: dict[int, FunctionInfo], api_names: dict[int, str], trace_event: dict[str, Any] | None) -> str:
    if inst.opcode == 0x61 and inst.imm_i32 is not None:
        api_name = api_names.get(inst.imm_i32, f"api_{inst.imm_i32}")
        return f"        vm.CallNative({csharp_int(inst.imm_i32)}, {csharp_string(api_name)}, {format_trace_snapshot(trace_event)});"
    if inst.opcode == 0x0C and inst.imm_u32 is not None:
        target = function_by_id.get(inst.imm_u32)
        target_name = target.name if target else ""
        return f"        vm.CallScript({csharp_uint(inst.imm_u32)}, {csharp_string(target_name)});"
    if inst.opcode == 0x62 and inst.imm_u32 is not None:
        dispatch_idx = inst.imm_u32 & 0xFFFF
        return f"        vm.CallDispatch({csharp_uint(dispatch_idx)}, {csharp_uint(inst.imm_u32)});"
    if inst.opcode in BRANCH_OPS and inst.target_offset is not None:
        jump_name = BRANCH_OPS[inst.opcode][0]
        return f"        vm.{jump_name}({csharp_string(f'L_{inst.target_offset:06d}')});"
    if inst.opcode == 0x5A and inst.imm_u16 is not None:
        return f"        vm.Emit({csharp_string(inst.name)}, {csharp_uint(inst.imm_u16)});"
    if inst.opcode == 0x55 and inst.imm_u32 is not None:
        return f"        vm.Emit({csharp_string(inst.name)}, {csharp_uint(inst.imm_u32)});"

    args: list[str] = []
    if inst.imm_u16 is not None:
        args.append(csharp_uint(inst.imm_u16))
    if inst.imm_u32 is not None:
        args.append(csharp_uint(inst.imm_u32))
    if inst.extra_u32 is not None:
        args.append(csharp_uint(inst.extra_u32))

    if args:
        return f"        vm.Emit({csharp_string(inst.name)}, {', '.join(args)});"
    return f"        vm.Emit({csharp_string(inst.name)});"


def generate_csharp(
    csb_path: Path,
    functions: list[FunctionInfo],
    all_functions: list[FunctionInfo],
    instructions_by_name: dict[str, list[Instruction]],
    api_names: dict[int, str],
    traces: dict[str, dict[int, dict[str, Any]]],
) -> str:
    class_name = f"Decompiled_{safe_identifier(csb_path.stem)}"
    function_by_id = {fn.function_id: fn for fn in all_functions}
    lines: list[str] = []
    lines.append("// Auto-generated approximate source from CSB bytecode.")
    lines.append("// This is execution-informed, structure-correct pseudocode in a compileable C# DSL.")
    lines.append("// Any CallNative string array is a runtime stack snapshot, not confirmed source-level arguments.")
    lines.append("using System;")
    lines.append("")
    lines.append("public static class Pal4ScriptVmDsl")
    lines.append("{")
    lines.append("    public sealed class ScriptVm")
    lines.append("    {")
    lines.append("        public void BeginFile(string name) { }")
    lines.append("        public void EndFile() { }")
    lines.append("        public void BeginFunction(string name, uint functionId, uint entryOffset, uint compactSize, uint vmSize) { }")
    lines.append("        public void EndFunction() { }")
    lines.append("        public void Label(string name) { }")
    lines.append("        public void Emit(string opcode, params object[] args) { }")
    lines.append("        public void CallNative(int apiId, string apiName, params string[] traceSnapshot) { }")
    lines.append("        public void CallScript(uint functionId, string functionName) { }")
    lines.append("        public void CallDispatch(uint dispatchIndex, uint rawValue) { }")
    lines.append("        public void Jump(string label) { }")
    lines.append("        public void JumpIfFalse(string label) { }")
    lines.append("        public void JumpIfTrue(string label) { }")
    lines.append("        public void JumpIfNegative(string label) { }")
    lines.append("        public void JumpIfNonNegative(string label) { }")
    lines.append("        public void JumpIfPositive(string label) { }")
    lines.append("        public void JumpIfNonPositive(string label) { }")
    lines.append("    }")
    lines.append("}")
    lines.append("")
    lines.append(f"public static class {class_name}")
    lines.append("{")
    lines.append("    public static void BuildAll(Pal4ScriptVmDsl.ScriptVm vm)")
    lines.append("    {")
    lines.append(f"        vm.BeginFile({csharp_string(csb_path.name)});")
    for fn in functions:
        lines.append(f"        {safe_identifier(fn.name)}(vm);")
    lines.append("        vm.EndFile();")
    lines.append("    }")
    lines.append("")

    for fn in functions:
        lines.append(f"    public static void {safe_identifier(fn.name)}(Pal4ScriptVmDsl.ScriptVm vm)")
        lines.append("    {")
        lines.append(
            f"        vm.BeginFunction({csharp_string(fn.name)}, {csharp_uint(fn.function_id)}, {csharp_uint(fn.entry_offset)}, {csharp_uint(fn.bytecode_compact_size)}, {csharp_uint(fn.bytecode_vm_bytes)});"
        )
        instructions = instructions_by_name[fn.name]
        label_offsets = {inst.target_offset for inst in instructions if inst.target_offset is not None}
        for inst in instructions:
            if inst.offset in label_offsets:
                lines.append(f"        vm.Label({csharp_string(f'L_{inst.offset:06d}')});")
            trace_event = traces.get(fn.name, {}).get(inst.offset)
            lines.append(emit_instruction(inst, function_by_id, api_names, trace_event))
        lines.append("        vm.EndFunction();")
        lines.append("    }")
        lines.append("")

    lines.append("}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate decompilation artifacts from CSB")
    parser.add_argument("csb", type=Path)
    parser.add_argument("--function-name")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--format", choices=("csharp-ir", "pal4-outline", "pal4-near-source", "pal4-cfg", "pal4-structured", "pal4-stateflow"), default="csharp-ir")
    parser.add_argument("--trace-max-steps", type=int, default=4000)
    parser.add_argument("--trace-all", action="store_true")
    args = parser.parse_args()

    csb_path = args.csb.resolve()
    if not csb_path.exists():
        raise SystemExit(f"csb file not found: {csb_path}")

    all_functions = load_function_table(csb_path)
    functions = all_functions
    if args.function_name:
        functions = [fn for fn in functions if fn.name == args.function_name]
        if not functions:
            raise SystemExit(f"function not found: {args.function_name}")

    data = csb_path.read_bytes()
    vm_lengths = load_vm_lengths()
    api_names = load_native_api_names()
    native_signatures = load_native_signatures()
    native_semantics = complete_native_semantics(load_native_semantics(), native_signatures)
    story_labels = load_story_code_labels()
    runtime_strings = load_runtime_strings(csb_path)
    instructions_by_name = {fn.name: parse_instructions(data, fn, vm_lengths) for fn in functions}

    traces: dict[str, dict[int, dict[str, Any]]] = {}
    if args.trace_all or args.function_name:
        for fn in functions:
            try:
                traces[fn.name] = load_trace_events(csb_path, fn.name, args.trace_max_steps)
            except Exception:
                traces[fn.name] = {}

    if args.out:
        output_path = args.out
    elif args.format == "pal4-outline":
        output_path = REPO_ROOT / ".test_tmp" / "decompiled" / f"{csb_path.stem}.pal4.md"
    elif args.format == "pal4-near-source":
        output_path = REPO_ROOT / ".test_tmp" / "decompiled" / f"{csb_path.stem}.near.cs"
    elif args.format == "pal4-cfg":
        output_path = REPO_ROOT / ".test_tmp" / "decompiled" / f"{csb_path.stem}.cfg.md"
    elif args.format == "pal4-structured":
        output_path = REPO_ROOT / ".test_tmp" / "decompiled" / f"{csb_path.stem}.structured.cs"
    elif args.format == "pal4-stateflow":
        output_path = REPO_ROOT / ".test_tmp" / "decompiled" / f"{csb_path.stem}.stateflow.md"
    else:
        output_path = REPO_ROOT / ".test_tmp" / "decompiled" / f"{csb_path.stem}.approx.cs"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if args.format == "pal4-outline":
        content = generate_pal4_outline(
            csb_path,
            functions,
            all_functions,
            instructions_by_name,
            api_names,
            native_signatures,
            native_semantics,
            story_labels,
            runtime_strings,
            traces,
        )
    elif args.format == "pal4-near-source":
        content = generate_pal4_near_source(
            csb_path,
            functions,
            all_functions,
            instructions_by_name,
            api_names,
            native_signatures,
            native_semantics,
            story_labels,
            runtime_strings,
            traces,
        )
    elif args.format == "pal4-cfg":
        content = generate_pal4_cfg_report(
            csb_path,
            functions,
            instructions_by_name,
            native_signatures,
            runtime_strings,
            story_labels,
        )
    elif args.format == "pal4-structured":
        content = generate_pal4_structured(
            csb_path,
            functions,
            all_functions,
            instructions_by_name,
            api_names,
            native_signatures,
            native_semantics,
            story_labels,
            runtime_strings,
            traces,
        )
    elif args.format == "pal4-stateflow":
        content = generate_pal4_stateflow(
            csb_path,
            functions,
            instructions_by_name,
            api_names,
            native_signatures,
            native_semantics,
            story_labels,
            runtime_strings,
            traces,
        )
    else:
        content = generate_csharp(csb_path, functions, all_functions, instructions_by_name, api_names, traces)
    output_path.write_text(content, encoding="utf-8")

    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
