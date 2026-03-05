import re
from typing import Any, Dict, List, Optional


def _extract_name_tokens(raw_name: str) -> List[str]:
    if not raw_name:
        return []
    return re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", raw_name)


def _choose_best_name(tokens: List[str]) -> Optional[str]:
    if not tokens:
        return None
    for t in tokens:
        if "_init" in t or t.startswith("func"):
            return t
    return tokens[0]


def build_function_index(parse_result: Any) -> List[Dict[str, Any]]:
    instruction_offsets = sorted(i.offset for i in parse_result.instructions)
    file_size = parse_result.file_size
    index: List[Dict[str, Any]] = []

    for i, func in enumerate(parse_result.functions):
        raw_name = getattr(func, "name", "") or ""
        tokens = _extract_name_tokens(raw_name)
        name = _choose_best_name(tokens) or f"function_{i}"
        base_offset = getattr(func, "offset", 0) or 0
        descriptor = getattr(func, "descriptor", None)
        code_offset = getattr(func, "code_offset", None)
        descriptor_ptr = getattr(descriptor, "function_ptr", None) if descriptor else None

        candidates = []
        if isinstance(code_offset, int):
            candidates.append(code_offset)
        if isinstance(descriptor_ptr, int):
            candidates.append(descriptor_ptr)
        candidates.append(base_offset)

        entry_offset = None
        for c in candidates:
            if not isinstance(c, int):
                continue
            if c < 0 or c >= file_size:
                continue
            if c in instruction_offsets:
                entry_offset = c
                break
        if entry_offset is None and instruction_offsets:
            # fallback: choose first instruction at/after base_offset
            entry_offset = next((o for o in instruction_offsets if o >= base_offset), instruction_offsets[0])

        index.append(
            {
                "id": i,
                "function_id": getattr(func, "function_id", None),
                "name": name,
                "raw_name": raw_name,
                "offset": base_offset,
                "entry_offset": entry_offset,
            }
        )

    dedup: Dict[str, Dict[str, Any]] = {}
    for item in index:
        key = f"{item['name']}@{item['entry_offset']}"
        if key not in dedup:
            dedup[key] = item
    return sorted(dedup.values(), key=lambda x: (x["entry_offset"] if x["entry_offset"] is not None else 0, x["name"]))


def resolve_function_entry(functions: List[Dict[str, Any]], name: str) -> Optional[int]:
    for f in functions:
        if f["name"] == name:
            return f["entry_offset"]
    return None
