import json
import io
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict, List, Optional

from .functions import resolve_function_entry
from .parser import parse_file
from .script_simulator import ExecutionMode, ScriptSimulator


def _stack_snapshot(stack: Any, count: int) -> List[int]:
    depth = max(0, stack.size - stack.pointer)
    n = min(count, depth)
    return [stack.peek(i) & 0xFFFFFFFF for i in range(n)]


def _ctx_snapshot(ctx: Any, stack_top: int) -> Dict[str, Any]:
    return {
        "pc": int(ctx.code_ptr) & 0xFFFFFFFF,
        "sp": int(ctx.stack.pointer) & 0xFFFFFFFF,
        "bp": int(ctx.stack.base_pointer) & 0xFFFFFFFF,
        "stack_top": _stack_snapshot(ctx.stack, stack_top),
    }


def replay_trace(
    csb_path: str,
    function_name: str = "",
    entry_offset: Optional[int] = None,
    max_steps: int = 50000,
    stack_top: int = 8,
    script_id: int = 1,
) -> Dict[str, Any]:
    parsed = parse_file(csb_path)
    entry = entry_offset
    if function_name:
        resolved = resolve_function_entry(parsed["functions"], function_name)
        if resolved is None:
            raise ValueError(f"function not found: {function_name}")
        entry = resolved

    sim = ScriptSimulator()
    sim.max_instructions = max_steps
    with redirect_stdout(io.StringIO()):
        sim.load_script(script_id, csb_path)

    events: List[Dict[str, Any]] = []
    result_code: Optional[int] = None
    state = "UNKNOWN"

    for step in range(1, max_steps + 1):
        pre_ctx = sim.current_contexts.get(script_id)
        before = _ctx_snapshot(pre_ctx, stack_top) if pre_ctx else None
        with redirect_stdout(io.StringIO()):
            rc = sim.execute_script(script_id, ExecutionMode.STEP, entry_point=entry)
        entry = None
        result_code = rc
        script = sim.scripts.get(script_id)
        state = script.state.name if script else "UNKNOWN"
        ins = sim.current_instruction
        post_ctx = sim.current_contexts.get(script_id)
        after = _ctx_snapshot(post_ctx, stack_top) if post_ctx else None

        if ins is not None:
            events.append(
                {
                    "step": step,
                    "opcode": ins.opcode,
                    "opcode_name": ins.name,
                    "pc_before": int(ins.offset) & 0xFFFFFFFF,
                    "pc_after": int(after["pc"]) if after else None,
                    "before": before,
                    "after": after,
                }
            )

        if rc in (1, 2, 3, -1):
            break

    return {
        "meta": {
            "source": "pal4script-replay",
            "csb_path": csb_path,
            "function_name": function_name,
            "entry_offset": entry_offset,
            "max_steps": max_steps,
            "stack_top": stack_top,
        },
        "result": {"result_code": result_code, "state": state, "steps": len(events)},
        "events": events,
    }


def load_trace(path: str) -> Dict[str, Any]:
    text = Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def save_trace(payload: Dict[str, Any], out_path: str) -> None:
    Path(out_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def diff_traces(left: Dict[str, Any], right: Dict[str, Any], max_diffs: int = 200) -> Dict[str, Any]:
    l_events = left.get("events", [])
    r_events = right.get("events", [])
    count = min(len(l_events), len(r_events))
    diffs: List[Dict[str, Any]] = []

    def _cmp(step: int, field: str, lv: Any, rv: Any):
        if lv != rv and len(diffs) < max_diffs:
            diffs.append({"step": step, "field": field, "left": lv, "right": rv})

    for i in range(count):
        le = l_events[i]
        re = r_events[i]
        step = i + 1
        _cmp(step, "opcode", le.get("opcode"), re.get("opcode"))
        _cmp(step, "pc_before", le.get("pc_before"), re.get("pc_before"))
        _cmp(step, "pc_after", le.get("pc_after"), re.get("pc_after"))
        l_after = le.get("after") or {}
        r_after = re.get("after") or {}
        _cmp(step, "after.sp", l_after.get("sp"), r_after.get("sp"))
        _cmp(step, "after.bp", l_after.get("bp"), r_after.get("bp"))
        _cmp(step, "after.stack_top", l_after.get("stack_top"), r_after.get("stack_top"))

    if len(l_events) != len(r_events) and len(diffs) < max_diffs:
        diffs.append(
            {
                "step": count + 1,
                "field": "event_count",
                "left": len(l_events),
                "right": len(r_events),
            }
        )

    return {
        "match": len(diffs) == 0,
        "summary": {
            "left_steps": len(l_events),
            "right_steps": len(r_events),
            "compared_steps": count,
            "diff_count": len(diffs),
        },
        "diffs": diffs,
    }
