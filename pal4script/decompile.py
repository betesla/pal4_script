from pathlib import Path
from typing import Any, Dict, List, Optional

from .api_map import load_native_api_name_map, resolve_native_api_name, sanitize_cs_identifier


def _parse_param_int(token: Optional[str]) -> Optional[int]:
    if not token:
        return None
    head = str(token).split()[0]
    try:
        return int(head, 16) if head.startswith("0x") else int(head)
    except ValueError:
        return None


def _to_signed_32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def _render_pseudo(instr: Any) -> str:
    p0 = _parse_param_int(instr.params[0]) if instr.params else None
    p1 = _parse_param_int(instr.params[1]) if len(instr.params) > 1 else None
    if instr.opcode == 0x5A:
        return f"push_string({p0})"
    if instr.opcode == 0x61:
        if p0 is None:
            return "call(?)"
        signed = _to_signed_32(p0)
        if signed < 0:
            return f"engine_api({signed})"
        return f"call_script({signed})"
    if instr.opcode == 0x62:
        return f"dispatch_external({p0})"
    if instr.opcode == 0x6D:
        return f"load_resource({p0}, callback={p1})"
    if instr.opcode == 0x0C:
        return f"call_sub_script({p0})"
    if instr.opcode in {0x50, 0x51, 0x52, 0x53, 0x54, 0x55}:
        return f"jump({p0})"
    return f"op_0x{instr.opcode:02X}({', '.join(instr.params)})"


def _resolve_string_table(parse_result: Any) -> List[str]:
    strings = list(getattr(parse_result, "strings", []) or [])
    if strings:
        return [getattr(s, "content", str(s)) for s in strings]
    info = getattr(parse_result, "info_file_analysis", None)
    if info and getattr(info, "is_valid", False):
        return [getattr(s, "content", "") for s in getattr(info, "strings", [])]
    return []


def _string_literal(string_table: List[str], idx: int) -> str:
    if 0 <= idx < len(string_table):
        return '"' + string_table[idx].replace("\\", "\\\\").replace('"', '\\"') + '"'
    return f"/*str[{idx}]*/ null"


def _safe_ident(name: str) -> str:
    if not name:
        return "Function"
    out = []
    for i, ch in enumerate(name):
        if ch.isalnum() or ch == "_":
            out.append(ch)
        else:
            out.append("_")
    ident = "".join(out)
    if ident and ident[0].isdigit():
        ident = "_" + ident
    return ident or "Function"


def _build_function_ranges(functions: List[Dict[str, Any]], instructions: List[Any]) -> List[Dict[str, Any]]:
    if not instructions:
        return []
    sorted_instr = sorted(instructions, key=lambda x: x.offset)
    offsets = [i.offset for i in sorted_instr]
    valid_functions = [f for f in functions if isinstance(f.get("entry_offset"), int)]

    if not valid_functions:
        return [
            {
                "name": "function_0",
                "entry_offset": offsets[0],
                "end_offset": offsets[-1] + sorted_instr[-1].length,
                "raw_name": "function_0",
            }
        ]

    valid_functions = sorted(valid_functions, key=lambda x: (x["entry_offset"], x["name"]))
    ranges: List[Dict[str, Any]] = []
    for idx, func in enumerate(valid_functions):
        start = func["entry_offset"]
        next_start = (
            valid_functions[idx + 1]["entry_offset"] if idx + 1 < len(valid_functions) else offsets[-1] + sorted_instr[-1].length
        )
        if next_start <= start:
            next_start = start + 1
        ranges.append(
            {
                "name": func["name"],
                "raw_name": func.get("raw_name", func["name"]),
                "entry_offset": start,
                "end_offset": next_start,
            }
        )
    return ranges


def decompile_result(parsed: Dict[str, Any], function_name: str = "") -> Dict[str, Any]:
    result = parsed["result"]
    functions = parsed["functions"]
    instructions = sorted(result.instructions, key=lambda x: x.offset)
    ranges = _build_function_ranges(functions, instructions)

    if function_name:
        ranges = [r for r in ranges if r["name"] == function_name]

    output_funcs: List[Dict[str, Any]] = []
    for r in ranges:
        body = [i for i in instructions if r["entry_offset"] <= i.offset < r["end_offset"]]
        asm = []
        pseudo = []
        for i in body:
            asm.append(
                {
                    "offset": i.offset,
                    "opcode": i.opcode,
                    "mnemonic": i.name,
                    "params": list(i.params),
                }
            )
            pseudo.append(
                {
                    "offset": i.offset,
                    "code": _render_pseudo(i),
                    "comment": f"{i.name} {' '.join(i.params)}".strip(),
                }
            )
        output_funcs.append(
            {
                "name": r["name"],
                "raw_name": r["raw_name"],
                "entry_offset": r["entry_offset"],
                "end_offset": r["end_offset"],
                "instruction_count": len(body),
                "asm": asm,
                "pseudo": pseudo,
            }
        )

    return {
        "file": result.file_path,
        "function_count": len(output_funcs),
        "functions": output_funcs,
    }


def render_decompile_text(payload: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("PAL4 Script Decompile")
    lines.append(f"File: {payload.get('file')}")
    lines.append(f"Functions: {payload.get('function_count')}")
    lines.append("")
    for fn in payload.get("functions", []):
        lines.append(
            f"function {fn['name']} @0x{int(fn['entry_offset']):X} -> 0x{int(fn['end_offset']):X} "
            f"({fn['instruction_count']} instr)"
        )
        lines.append("  asm:")
        for ins in fn.get("asm", []):
            params = ", ".join(ins.get("params", []))
            lines.append(
                f"    0x{int(ins['offset']):04X}: 0x{int(ins['opcode']):02X} {ins.get('mnemonic')} {params}".rstrip()
            )
        lines.append("  pseudo:")
        for ps in fn.get("pseudo", []):
            lines.append(f"    L_{int(ps['offset']):04X}: {ps.get('code')};  // {ps.get('comment')}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_cs_source(
    parsed: Dict[str, Any],
    function_name: str = "",
    class_name: str = "",
    source_name: str = "",
) -> str:
    payload = decompile_result(parsed, function_name=function_name)
    parse_result = parsed["result"]
    string_table = _resolve_string_table(parse_result)
    api_map = load_native_api_name_map()
    used_engine_api_names: List[str] = []
    class_id = _safe_ident(class_name or Path(parse_result.file_path).stem.title() or "ScriptModule")
    source_tag = source_name or parse_result.file_path

    lines: List[str] = []
    lines.append("// Decompiled from .csb (best effort)")
    lines.append("// Opcode semantics referenced from cs_csb.c")
    lines.append(f"// Source: {source_tag}")
    lines.append("using System;")
    lines.append("")
    lines.append(f"public class {class_id}")
    lines.append("{")

    for fn in payload.get("functions", []):
        method = _safe_ident(fn["name"])
        lines.append(f"    public void {method}()")
        lines.append("    {")
        lines.append(f"        // entry=0x{int(fn['entry_offset']):X}, instructions={fn['instruction_count']}")
        lines.append("        var stack = new System.Collections.Generic.List<object>();")
        for ins in fn.get("asm", []):
            op = int(ins.get("opcode", 0))
            offset = int(ins.get("offset", 0))
            params = ins.get("params", [])
            p0 = _parse_param_int(params[0]) if params else None
            p1 = _parse_param_int(params[1]) if len(params) > 1 else None
            comment = f"// 0x{offset:04X}: 0x{op:02X} {ins.get('mnemonic', '')} {' '.join(params)}".rstrip()
            lines.append(f"        {comment}")
            if op == 0x02 and p0 is not None:
                lines.append(f"        stack.Add(0x{p0 & 0xFFFFFFFF:X});")
                continue
            if op == 0x5A and p0 is not None:
                lines.append(f"        stack.Add({_string_literal(string_table, p0)});")
                continue
            if op == 0x61 and p0 is not None:
                sid = _to_signed_32(p0)
                if sid < 0:
                    raw_api_name = resolve_native_api_name(sid, mapping=api_map, fallback=f"NativeApi{abs(sid)}")
                    api_name = sanitize_cs_identifier(raw_api_name)
                    if api_name not in used_engine_api_names:
                        used_engine_api_names.append(api_name)
                    lines.append(f"        EngineApi.{api_name}(stack.ToArray());")
                else:
                    lines.append(f"        CallScriptFunction({sid}, stack.ToArray());")
                lines.append("        stack.Clear();")
                continue
            if op == 0x62 and p0 is not None:
                lines.append(f"        DispatchExternal({p0});")
                continue
            if op == 0x6D and p0 is not None:
                cb = p1 if p1 is not None else 0
                lines.append(f"        LoadResource({p0}, callbackFuncId: {cb});")
                continue
            if op in {0x50, 0x51, 0x52, 0x53, 0x54, 0x55} and p0 is not None:
                lines.append(f"        // jump target: 0x{p0:X}")
                continue
            lines.append(f"        // TODO: op_0x{op:02X}({', '.join(params)})")
        lines.append("    }")
        lines.append("")

    lines.append("    // Engine bindings to implement in your runtime")
    lines.append("    private static class EngineApi")
    lines.append("    {")
    if used_engine_api_names:
        for api_name in sorted(set(used_engine_api_names)):
            lines.append(f"        public static void {api_name}(params object[] args) {{ }}")
    else:
        lines.append("        public static void NativeApi(params object[] args) { }")
    lines.append("    }")
    lines.append("")
    lines.append("    private static void CallScriptFunction(int id, params object[] args) { }")
    lines.append("    private static void DispatchExternal(int encodedId) { }")
    lines.append("    private static void LoadResource(int resourceId, int callbackFuncId) { }")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)
