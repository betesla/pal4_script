import json
from pathlib import Path
from typing import Any, Dict


def load_opcode_spec(spec_path: str = "spec/opcodes.yml") -> Dict[int, Dict[str, Any]]:
    """
    Load opcode spec.

    The repository stores JSON content in a .yml file to avoid extra dependencies.
    JSON is a valid YAML subset.
    """
    path = Path(spec_path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    opcodes = raw.get("opcodes", {})
    parsed: Dict[int, Dict[str, Any]] = {}
    for key, value in opcodes.items():
        if isinstance(key, str) and key.startswith("0x"):
            opcode = int(key, 16)
        else:
            opcode = int(key)
        parsed[opcode] = value
    return parsed
