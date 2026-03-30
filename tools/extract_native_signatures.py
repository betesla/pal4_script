from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
NATIVE_API_MAP = REPO_ROOT / "spec" / "native_api_map.json"

SIGNATURE_RE = re.compile(
    r"(void|bool|int|float|double|string|uint|bits)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)"
)


def normalize_param_type(raw: str) -> str:
    text = " ".join(raw.replace("\t", " ").split())
    if not text:
        return ""
    lowered = text.lower()
    for token in ("string", "double", "float", "bool", "uint", "bits", "int", "void"):
        if token in lowered:
            return token
    return text


def parse_params(raw: str) -> list[dict[str, str]]:
    raw = raw.strip()
    if not raw or raw == "void":
        return []

    params: list[dict[str, str]] = []
    for part in raw.split(","):
        item = part.strip()
        params.append(
            {
                "raw": item,
                "type": normalize_param_type(item),
            }
        )
    return params


def load_api_ids() -> dict[str, int]:
    payload = json.loads(NATIVE_API_MAP.read_text(encoding="utf-8"))
    result: dict[str, int] = {}
    for entry in payload:
        name = str(entry.get("api_name", ""))
        api_id = int(entry.get("script_func_id", 0))
        if name and name not in result:
            result[name] = api_id
    return result


def extract_signatures(launch_exe: Path, api_name_filter: str | None = None) -> list[dict[str, object]]:
    text = launch_exe.read_bytes().decode("latin1", errors="ignore")
    api_ids = load_api_ids()
    seen: set[str] = set()
    entries: list[dict[str, object]] = []

    for match in SIGNATURE_RE.finditer(text):
        return_type, api_name, raw_params = match.groups()
        if api_name_filter and not api_name.startswith(api_name_filter):
            continue
        if api_name in seen:
            continue
        seen.add(api_name)
        params = parse_params(raw_params)
        entries.append(
            {
                "api_name": api_name,
                "script_func_id": api_ids.get(api_name),
                "signature": f"{return_type} {api_name}({raw_params})",
                "return_type": return_type,
                "param_count": len(params),
                "params": params,
                "source": "launch.exe-string-scan",
            }
        )

    entries.sort(key=lambda item: (item["script_func_id"] is None, item["script_func_id"], item["api_name"]))
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract PAL4 native API signatures from launch.exe strings")
    parser.add_argument("launch_exe", type=Path)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "spec" / "native_api_signatures.json")
    parser.add_argument("--prefix", default="gi", help="Only keep API names with this prefix; pass empty string to keep all")
    args = parser.parse_args()

    launch_exe = args.launch_exe.resolve()
    if not launch_exe.exists():
        raise SystemExit(f"launch.exe not found: {launch_exe}")

    prefix = args.prefix or None
    entries = extract_signatures(launch_exe, prefix)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.out)
    print(f"count={len(entries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
