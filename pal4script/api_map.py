import json
from pathlib import Path
from typing import Any, Dict, List, Optional


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def default_native_api_map_path() -> Path:
    return _project_root() / "spec" / "native_api_map.json"


def default_gi_functions_path() -> Path:
    return _project_root() / "spec" / "gi_functions.json"


def _load_json_list(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    return []


def load_native_api_entries(path: Optional[str] = None) -> List[Dict[str, Any]]:
    p = Path(path) if path else default_native_api_map_path()
    return _load_json_list(p)


def load_gi_functions(path: Optional[str] = None) -> List[Dict[str, Any]]:
    p = Path(path) if path else default_gi_functions_path()
    return _load_json_list(p)


def load_native_api_name_map(path: Optional[str] = None) -> Dict[int, Dict[str, Any]]:
    entries = load_native_api_entries(path)
    out: Dict[int, Dict[str, Any]] = {}
    for item in entries:
        func_id = item.get("script_func_id")
        api_name = item.get("api_name")
        if isinstance(func_id, int) and isinstance(api_name, str) and api_name:
            out[func_id] = dict(item)
    return out


def sanitize_cs_identifier(name: str) -> str:
    raw = name or "NativeApi"
    out = []
    for ch in raw:
        if ch.isalnum() or ch == "_":
            out.append(ch)
        else:
            out.append("_")
    s = "".join(out).strip("_")
    if not s:
        s = "NativeApi"
    if s[0].isdigit():
        s = "_" + s
    return s


def resolve_native_api_name(
    func_id: int,
    *,
    mapping: Optional[Dict[int, Dict[str, Any]]] = None,
    fallback: str = "",
) -> str:
    name = ""
    src = mapping if mapping is not None else load_native_api_name_map()
    if func_id in src:
        candidate = src[func_id].get("api_name")
        if isinstance(candidate, str):
            name = candidate
    if not name:
        name = fallback or f"native_api_{func_id}"
    return name


def build_api_map_report(
    native_path: Optional[str] = None,
    gi_path: Optional[str] = None,
) -> Dict[str, Any]:
    native_entries = load_native_api_entries(native_path)
    gi_entries = load_gi_functions(gi_path)
    confidence_count: Dict[str, int] = {}
    for item in native_entries:
        conf = str(item.get("confidence", "unknown"))
        confidence_count[conf] = confidence_count.get(conf, 0) + 1
    return {
        "native_api_map_path": str(Path(native_path) if native_path else default_native_api_map_path()),
        "gi_functions_path": str(Path(gi_path) if gi_path else default_gi_functions_path()),
        "native_api_count": len(native_entries),
        "gi_function_count": len(gi_entries),
        "confidence_summary": confidence_count,
        "native_api_sample": native_entries[:20],
        "gi_function_sample": gi_entries[:20],
    }
