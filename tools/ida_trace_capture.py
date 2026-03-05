"""
IDA Python trace capture template for PAL4 CSB VM.

Output schema is aligned with:
  python -m pal4script trace-diff <ida_trace.json> <replay_trace.json>

Usage (inside IDA, debugger attached):
  1) Edit CONFIG below (addresses/stack pointer expression/limits).
  2) Run this script from IDA Python console.
  3) It sets 2 breakpoints and records before/after snapshots.
  4) Call export_trace() in IDA Python console after enough steps.
"""

import json
import os
from typing import Any, Dict, List, Optional

import ida_dbg
import ida_idaapi
import ida_kernwin
import idaapi
import idc


CONFIG: Dict[str, Any] = {
    # capture mode:
    # - "single": one breakpoint per opcode-step (recommended)
    # - "pair": before/after breakpoints
    "mode": "single",
    # single-step breakpoint address (recommended to use VM dispatch point)
    "bp_step": 0x007EE7DB,
    # VM dispatch "before execute current opcode" address.
    # Set this to the address where current opcode/pc is already known.
    "bp_before": 0x007EE7DB,
    # VM "after single opcode executed" address.
    # Set this to a point that runs once per opcode after effects are applied.
    "bp_after": 0x007EE7E7,
    # Register names in current debug target.
    "reg_pc": "EIP",
    "reg_sp": "ESP",
    "reg_bp": "EBP",
    # Expression (IDC) to read VM context pointer.
    # Example: "dword([ebp+0x14])"
    "ctx_expr": "esi",
    # Offset of VM PC/SP/BP fields relative to context pointer.
    # If unknown, leave as None and fallback to CPU registers.
    "ctx_off_pc": 28,
    "ctx_off_sp": 80,
    "ctx_off_bp": 36,
    # How many dwords to dump from stack top.
    "stack_top_count": 8,
    # Max steps to keep in memory.
    "max_steps": 200000,
    # Auto continue when breakpoint is hit.
    "auto_continue": True,
    # Output path.
    "out_json": r"I:\PAL4\projects\pal4_script_parser\.test_tmp\ida_capture_trace.json",
}


_trace_events: List[Dict[str, Any]] = []
_pending_before: Optional[Dict[str, Any]] = None
_step = 0
_hit_step = 0
_hit_before = 0
_hit_after = 0
_opcode_mismatch = 0


def _read_dword(ea: int) -> int:
    v = idaapi.get_wide_dword(ea)
    return int(v) & 0xFFFFFFFF


def _eval_expr(expr: str) -> Optional[int]:
    if not expr:
        return None
    try:
        v = idc.eval_idc(expr)
    except Exception:
        return None
    if v is None:
        return None
    try:
        return int(v) & 0xFFFFFFFF
    except Exception:
        return None


def _get_reg(name: str) -> int:
    v = idc.get_reg_value(name)
    return int(v) & 0xFFFFFFFF


def _read_stack_top(sp: int, n: int) -> List[int]:
    out: List[int] = []
    for i in range(n):
        ea = (sp + i * 4) & 0xFFFFFFFF
        try:
            out.append(_read_dword(ea))
        except Exception:
            out.append(0)
    return out


def _snapshot() -> Dict[str, Any]:
    cpu_pc = _get_reg(CONFIG["reg_pc"])
    cpu_sp = _get_reg(CONFIG["reg_sp"])
    cpu_bp = _get_reg(CONFIG["reg_bp"])

    ctx_ptr = _eval_expr(CONFIG.get("ctx_expr", ""))
    vm_pc = cpu_pc
    vm_sp = cpu_sp
    vm_bp = cpu_bp

    script_data = None
    state = None
    if ctx_ptr is not None:
        try:
            script_data = _read_dword(ctx_ptr + 16)
            state = _read_dword(ctx_ptr + 20)
        except Exception:
            script_data = None
            state = None
        off_pc = CONFIG.get("ctx_off_pc")
        off_sp = CONFIG.get("ctx_off_sp")
        off_bp = CONFIG.get("ctx_off_bp")
        if isinstance(off_pc, int):
            vm_pc = _read_dword(ctx_ptr + off_pc)
        if isinstance(off_sp, int):
            vm_sp = _read_dword(ctx_ptr + off_sp)
        if isinstance(off_bp, int):
            vm_bp = _read_dword(ctx_ptr + off_bp)

    ebx = _get_reg("EBX")
    op_ctx = _read_opcode_from_addr(vm_pc)
    op_ebx = _read_opcode_from_addr(ebx)
    return {
        "ctx_ptr": ctx_ptr,
        "script_data": script_data,
        "state": state,
        "pc": vm_pc,
        "sp": vm_sp,
        "bp": vm_bp,
        "ebx": ebx,
        "opcode_ctx_pc": op_ctx,
        "opcode_ebx": op_ebx,
        "stack_top": _read_stack_top(vm_sp, int(CONFIG["stack_top_count"])),
    }


class _TraceHooks(ida_dbg.DBG_Hooks):
    @staticmethod
    def _request_continue() -> None:
        if hasattr(ida_dbg, "request_continue_process"):
            ida_dbg.request_continue_process()
            return
        if hasattr(ida_dbg, "continue_process"):
            ida_dbg.continue_process()
            return
        if hasattr(idaapi, "request_continue_process"):
            idaapi.request_continue_process()
            return
        # final fallback
        ida_kernwin.process_ui_action("DebuggerContinueProcess")

    def dbg_bpt(self, tid, ea):
        global _pending_before, _step, _hit_step, _hit_before, _hit_after
        if CONFIG.get("mode", "single") == "single" and ea == int(CONFIG["bp_step"]):
            snap = _snapshot()
            _step += 1
            _hit_step += 1
            _trace_events.append(
                {
                    "step": _step,
                    "opcode": (int(snap.get("opcode_ebx", _read_opcode_from_before(snap))) & 0xFF),
                    "pc_before": int(snap["pc"]),
                    "pc_after": int(snap["pc"]),
                    "before": snap,
                    "after": snap,
                }
            )
            if len(_trace_events) >= int(CONFIG["max_steps"]):
                ida_kernwin.msg("[ida_trace_capture] max_steps reached, unhooking.\n")
                unhook_trace_capture()
                return 0
            if CONFIG.get("auto_continue", True):
                self._request_continue()
            return 0

        if ea == int(CONFIG["bp_before"]):
            _hit_before += 1
            _pending_before = _snapshot()
            if CONFIG.get("auto_continue", True):
                self._request_continue()
            return 0
        if ea == int(CONFIG["bp_after"]):
            _hit_after += 1
            if _pending_before is None:
                if CONFIG.get("auto_continue", True):
                    self._request_continue()
                return 0
            after = _snapshot()
            _step += 1
            event = {
                "step": _step,
                "opcode": _read_opcode_from_before(_pending_before),
                "pc_before": int(_pending_before["pc"]),
                "pc_after": int(after["pc"]),
                "before": _pending_before,
                "after": after,
            }
            _trace_events.append(event)
            _pending_before = None
            if len(_trace_events) >= int(CONFIG["max_steps"]):
                ida_kernwin.msg("[ida_trace_capture] max_steps reached, unhooking.\n")
                unhook_trace_capture()
                return 0
            if CONFIG.get("auto_continue", True):
                self._request_continue()
            return 0
        return 0


_hooks: Optional[_TraceHooks] = None


def _read_opcode_from_before(before: Dict[str, Any]) -> int:
    op = before.get("opcode_ctx_pc")
    if isinstance(op, int):
        return op & 0xFF
    pc = int(before["pc"]) & 0xFFFFFFFF
    return _read_opcode_from_addr(pc)


def _read_opcode_from_addr(addr: int) -> int:
    try:
        b = idaapi.get_wide_byte(int(addr) & 0xFFFFFFFF)
        return int(b) & 0xFF
    except Exception:
        return 0


def start_trace_capture() -> None:
    global _hooks, _trace_events, _pending_before, _step, _hit_step, _hit_before, _hit_after, _opcode_mismatch
    _trace_events = []
    _pending_before = None
    _step = 0
    _hit_step = 0
    _hit_before = 0
    _hit_after = 0
    _opcode_mismatch = 0
    _hooks = _TraceHooks()
    _hooks.hook()
    mode = CONFIG.get("mode", "single")
    if mode == "single":
        ida_dbg.add_bpt(int(CONFIG["bp_step"]))
        ida_dbg.enable_bpt(int(CONFIG["bp_step"]), True)
        ida_kernwin.msg(f"[ida_trace_capture] mode=single bp=0x{int(CONFIG['bp_step']):X}\n")
    else:
        ida_dbg.add_bpt(int(CONFIG["bp_before"]))
        ida_dbg.enable_bpt(int(CONFIG["bp_before"]), True)
        ida_dbg.add_bpt(int(CONFIG["bp_after"]))
        ida_dbg.enable_bpt(int(CONFIG["bp_after"]), True)
        ida_kernwin.msg(
            f"[ida_trace_capture] mode=pair before=0x{int(CONFIG['bp_before']):X} after=0x{int(CONFIG['bp_after']):X}\n"
        )
    ida_kernwin.msg("[ida_trace_capture] started.\n")


def unhook_trace_capture() -> None:
    global _hooks
    if _hooks is not None:
        _hooks.unhook()
        _hooks = None
    ida_kernwin.msg("[ida_trace_capture] stopped.\n")


def export_trace(path: str = "") -> None:
    out = path or str(CONFIG["out_json"])
    global _opcode_mismatch
    for e in _trace_events:
        b = e.get("before", {}) or {}
        if isinstance(b.get("opcode_ctx_pc"), int) and isinstance(b.get("opcode_ebx"), int):
            if (b["opcode_ctx_pc"] & 0xFF) != (b["opcode_ebx"] & 0xFF):
                _opcode_mismatch += 1
    payload = {
        "meta": {
            "source": "ida-capture",
            "mode": CONFIG.get("mode", "single"),
            "bp_step": int(CONFIG["bp_step"]),
            "bp_before": int(CONFIG["bp_before"]),
            "bp_after": int(CONFIG["bp_after"]),
            "stack_top_count": int(CONFIG["stack_top_count"]),
            "hit_step": _hit_step,
            "hit_before": _hit_before,
            "hit_after": _hit_after,
            "opcode_mismatch": _opcode_mismatch,
        },
        "result": {
            "steps": len(_trace_events),
        },
        "events": _trace_events,
    }
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    ida_kernwin.msg(f"[ida_trace_capture] exported: {out}\n")


def reset_trace_capture() -> None:
    global _trace_events, _pending_before, _step
    _trace_events = []
    _pending_before = None
    _step = 0
    ida_kernwin.msg("[ida_trace_capture] reset done.\n")


start_trace_capture()
