from typing import Any, Dict, List, Optional

from .models import APICallSite
from .opcode_spec import load_opcode_spec


def _parse_param_hex(param: Optional[str]) -> Optional[int]:
    if not param:
        return None
    token = str(param).split()[0]
    try:
        return int(token, 16) if token.startswith("0x") else int(token)
    except ValueError:
        return None


def _to_signed_32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def scan_static_api_calls(parse_result: Any) -> Dict[str, Any]:
    spec = load_opcode_spec()
    # Call-like opcodes:
    # 0x58 调用API函数, 0x62 调用外部函数(legacy simulator path), 0x61 为native/script混合调用, 0x0C 子脚本调用
    call_type_map = {
        0x58: "external_api",
        0x62: "external_api",
        0x0C: "sub_script",
    }
    calls: List[APICallSite] = []
    summary: Dict[str, Dict[str, Any]] = {}
    for instr in parse_result.instructions:
        if instr.opcode not in call_type_map and instr.opcode != 0x61:
            continue
        target_id = _parse_param_hex(instr.params[0]) if instr.params else None
        signed_id = _to_signed_32(target_id) if target_id is not None else None
        call_type = call_type_map.get(instr.opcode)
        if instr.opcode == 0x61:
            call_type = "external_api" if (signed_id is not None and signed_id < 0) else "script_function"
        target_name = spec.get(instr.opcode, {}).get("name", instr.name)
        site = APICallSite(
            offset=instr.offset,
            opcode=instr.opcode,
            call_type=call_type or "unknown",
            target_id=signed_id if signed_id is not None else target_id,
            target_name=target_name,
        )
        calls.append(site)
        key = f"{site.call_type}:{site.target_id}"
        if key not in summary:
            summary[key] = {
                "call_type": site.call_type,
                "target_id": site.target_id,
                "target_name": site.target_name,
                "count": 0,
            }
        summary[key]["count"] += 1
    return {
        "calls": [c.to_dict() for c in calls],
        "summary": sorted(summary.values(), key=lambda x: x["count"], reverse=True),
    }
