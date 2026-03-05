import io
from contextlib import redirect_stdout
from typing import Any, Dict, Optional

from .script_simulator import ExecutionMode, ScriptSimulator

from .models import APICallEvent


def run_dynamic_trace(
    file_path: str,
    max_steps: int = 50000,
    script_id: int = 1,
    entry_point: Optional[int] = None,
) -> Dict[str, Any]:
    sim = ScriptSimulator()
    sim.max_instructions = max_steps
    with redirect_stdout(io.StringIO()):
        sim.load_script(script_id, file_path)
        result_code = sim.execute_script(script_id, ExecutionMode.FULL, entry_point=entry_point)
    external_history = sim.get_api_call_history()
    script_history = sim.get_script_call_history()
    dispatch_history = sim.get_external_dispatch_history()
    resource_history = sim.get_resource_load_history()
    external_events = [
        APICallEvent(
            step=i + 1,
            offset=call.offset,
            opcode=getattr(call, "source_opcode", 0x62),
            api_id=call.func_id,
            api_name=call.func_name,
            args_snapshot=call.args_snapshot,
            args_pretty=getattr(call, "args_pretty", []),
            inferred_strings=getattr(call, "inferred_strings", []),
            implemented=call.implemented,
            error=call.error,
        ).to_dict()
        for i, call in enumerate(external_history)
    ]
    script_events = [
        {
            "step": i + 1,
            "offset": call.offset,
            "opcode": 0x61,
            "api_id": call.func_id,
            "api_name": f"script_func_{call.func_id}",
            "args_snapshot": call.args_snapshot,
            "implemented": call.resolved,
            "error": call.error,
            "call_type": "script_function",
        }
        for i, call in enumerate(script_history)
    ]
    dispatch_events = [
        {
            "step": i + 1,
            "offset": call.offset,
            "opcode": 0x62,
            "api_id": call.encoded_id,
            "api_name": f"external_dispatch_{call.encoded_id}",
            "args_snapshot": [],
            "implemented": call.dispatched or call.fallback_external_api,
            "error": call.error,
            "call_type": "external_dispatch",
            "dispatched": call.dispatched,
            "fallback_external_api": call.fallback_external_api,
        }
        for i, call in enumerate(dispatch_history)
    ]
    resource_events = [
        {
            "step": i + 1,
            "offset": call.offset,
            "opcode": 0x6D,
            "api_id": call.resource_id,
            "api_name": f"resource_{call.resource_id}",
            "args_snapshot": [call.callback_func_id, call.resource_ptr],
            "implemented": True,
            "error": call.error,
            "call_type": "resource_load",
            "callback_func_id": call.callback_func_id,
            "resource_ptr": call.resource_ptr,
            "callback_invoked": call.callback_invoked,
        }
        for i, call in enumerate(resource_history)
    ]
    events = sorted(
        [dict(e, call_type="external_api") for e in external_events]
        + script_events
        + dispatch_events
        + resource_events,
        key=lambda x: (x["offset"], x["step"]),
    )
    return {
        "result_code": result_code,
        "state": sim.scripts[script_id].state.name if script_id in sim.scripts else "UNKNOWN",
        "events": events,
        "summary": {
            "external_api": sim.get_api_call_summary(),
            "script_function": sim.get_script_call_summary(),
            "external_dispatch": sim.get_external_dispatch_summary(),
            "resource_load": sim.get_resource_load_summary(),
        },
        "stats": sim.get_execution_stats(),
    }
