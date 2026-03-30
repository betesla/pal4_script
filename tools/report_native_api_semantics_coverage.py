from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SIGNATURES_PATH = REPO_ROOT / "spec" / "native_api_signatures.json"
SEMANTICS_PATH = REPO_ROOT / "spec" / "native_api_semantics.json"
DEFAULT_USAGE_ROOT = REPO_ROOT / ".test_tmp" / "all_decompiled" / "pal4-structured"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.decompile_csb import complete_native_semantics, load_native_semantics, load_native_signatures


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def collect_used_gi_names(root: Path) -> Counter[str]:
    pattern = re.compile(r"\b(gi[A-Za-z0-9_]+)\s*\(")
    counter: Counter[str] = Counter()
    if not root.exists():
        return counter
    for path in root.glob("*.structured.cs"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in pattern.finditer(text):
            counter[match.group(1)] += 1
    return counter


def main() -> int:
    signatures = load_json(SIGNATURES_PATH)
    semantics = load_json(SEMANTICS_PATH)
    completed_semantics = complete_native_semantics(load_native_semantics(), load_native_signatures())

    signature_names = {
        str(entry["api_name"])
        for entry in signatures
        if isinstance(entry, dict) and str(entry.get("api_name", "")).startswith("gi")
    }
    signature_param_counts = {
        str(entry["api_name"]): len(entry.get("params") or [])
        for entry in signatures
        if isinstance(entry, dict) and str(entry.get("api_name", "")).startswith("gi")
    }
    semantics_names = {
        str(entry["api_name"])
        for entry in semantics
        if isinstance(entry, dict) and str(entry.get("api_name", "")).startswith("gi")
    }
    raw_full_param_names = {
        str(entry["api_name"])
        for entry in semantics
        if isinstance(entry, dict)
        and str(entry.get("api_name", "")).startswith("gi")
        and len(entry.get("param_notes") or []) >= signature_param_counts.get(str(entry.get("api_name", "")), 0)
    }
    completed_full_param_names = {
        name
        for name, item in completed_semantics.items()
        if len(item.param_notes) >= signature_param_counts.get(name, 0)
    }

    used = collect_used_gi_names(DEFAULT_USAGE_ROOT)
    used_missing = [(name, count) for name, count in used.most_common() if name not in semantics_names]
    used_incomplete = [
        (name, count)
        for name, count in used.most_common()
        if signature_param_counts.get(name, 0) > 0 and name not in completed_full_param_names
    ]

    print(f"signature_gi_total={len(signature_names)}")
    print(f"semantics_gi_total={len(signature_names & semantics_names)}")
    print(f"signature_missing_total={len(signature_names - semantics_names)}")
    print(f"raw_full_param_notes_total={len(raw_full_param_names)}")
    print(f"completed_full_param_notes_total={len(completed_full_param_names)}")
    print(
        f"completed_param_notes_missing_total={sum(1 for name, count in signature_param_counts.items() if count > 0 and name not in completed_full_param_names)}"
    )
    print(f"used_missing_total={len(used_missing)}")
    print(f"used_incomplete_param_notes_total={len(used_incomplete)}")
    print()
    print("Top used GI functions still missing semantics:")
    for name, count in used_missing[:80]:
        print(f"{count:5} {name}")
    print()
    print("Top used GI functions still missing full parameter notes after completion:")
    for name, count in used_incomplete[:80]:
        print(f"{count:5} {name}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
