import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from .parser import parse_file
from .static_scan import scan_static_api_calls
from .vm import run_dynamic_trace


def _file_sha256(path: str) -> str:
    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()


def build_report(file_path: str, max_steps: int = 50000) -> Dict[str, Any]:
    parsed = parse_file(file_path)
    parse_result = parsed["result"]
    summary = parsed["summary"]
    static_part = scan_static_api_calls(parse_result)
    dynamic_part = run_dynamic_trace(file_path, max_steps=max_steps)
    return {
        "meta": {
            "file_path": str(Path(file_path).resolve()),
            "sha256": _file_sha256(file_path),
            "tool": "pal4script",
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
        "parse": summary.to_dict(),
        "api_static": static_part,
        "api_dynamic": {
            "result_code": dynamic_part["result_code"],
            "state": dynamic_part["state"],
            "events": dynamic_part["events"],
            "summary": dynamic_part["summary"],
        },
        "warnings": summary.warnings,
    }


def dump_report(report: Dict[str, Any], out_path: str) -> None:
    Path(out_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
