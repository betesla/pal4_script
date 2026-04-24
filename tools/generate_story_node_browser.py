from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.decompile_csb import StoryCodeInfo, load_story_code_labels


DEFAULT_SOURCE_DIR = REPO_ROOT / ".test_tmp" / "all_decompiled" / "pal4-structured"
DEFAULT_OUT = REPO_ROOT / "pal4_story_node_browser.html"
UI_TEMPLATE = REPO_ROOT / "ui" / "story_node_browser" / "template.html"
UI_STYLE = REPO_ROOT / "ui" / "story_node_browser" / "styles.css"
UI_SCRIPT = REPO_ROOT / "ui" / "story_node_browser" / "app.js"
ASSIGN_RE = re.compile(r"\bglobal_mvar\s*=\s*(?P<code>\d+)\s*;")
COND_RE = re.compile(r"^(?:if|else if|while)\s*\((?P<cond>.+)\)\s*(?://.*)?$")
FUNC_RE = re.compile(r"^(?P<ret>[A-Za-z_]\w*(?:<[^>]+>)?)\s+(?P<name>[A-Za-z_]\w*)\([^;]*\)$")


def leading_indent_units(line: str) -> int:
    count = 0
    while line.startswith("    " * (count + 1)):
        count += 1
    return count


def short_story_label(info: StoryCodeInfo | None) -> str:
    if info is None:
        return ""
    return info.short_label()


def normalize_module_name(path: Path) -> str:
    name = path.name
    if name.endswith(".structured.cs"):
        return name[: -len(".structured.cs")]
    if name.endswith(".cs"):
        return name[: -len(".cs")]
    return path.stem


def parse_story_codes_in_text(text: str, story_labels: dict[int, StoryCodeInfo]) -> list[int]:
    codes: list[int] = []
    for match in re.finditer(r"\b(\d{4,6})\b", text):
        value = int(match.group(1))
        if value in story_labels and value not in codes:
            codes.append(value)
    return codes


def build_snippet(lines: list[str], line_no: int, radius: int = 2) -> list[dict[str, Any]]:
    start = max(1, line_no - radius)
    end = min(len(lines), line_no + radius)
    return [
        {
            "line": current,
            "text": lines[current - 1],
            "highlight": current == line_no,
        }
        for current in range(start, end + 1)
    ]


def parse_story_script(path: Path, story_labels: dict[int, StoryCodeInfo]) -> dict[str, Any]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    module_name = normalize_module_name(path)
    current_function: str | None = None
    pending_function: str | None = None
    pending_block: dict[str, Any] | None = None
    block_stack: list[dict[str, Any]] = []
    last_if_by_indent: dict[int, str] = {}
    assignments: list[dict[str, Any]] = []
    condition_refs: list[dict[str, Any]] = []

    def current_conditions() -> list[str]:
        result: list[str] = []
        for frame in block_stack:
            condition = frame.get("condition")
            if frame.get("kind") in {"if", "while", "else"} and condition:
                result.append(condition)
        return result

    def current_condition_codes() -> list[int]:
        codes: list[int] = []
        for condition in current_conditions():
            for code in parse_story_codes_in_text(condition, story_labels):
                if code not in codes:
                    codes.append(code)
        return codes

    for line_no, raw_line in enumerate(lines, 1):
        stripped = raw_line.strip()
        indent = leading_indent_units(raw_line)

        if pending_function is None:
            func_match = FUNC_RE.match(stripped)
            if func_match and func_match.group("name") not in {"if", "while", "switch", "else"}:
                pending_function = func_match.group("name")
                continue

        cond_match = COND_RE.match(stripped)
        if cond_match:
            condition_text = cond_match.group("cond").strip()
            pending_block = {"kind": "if" if stripped.startswith(("if", "else if")) else "while", "condition": condition_text}
            referenced_codes = parse_story_codes_in_text(condition_text, story_labels)
            condition_refs.append(
                {
                    "module": module_name,
                    "file": path.name,
                    "function": current_function or pending_function or "<global>",
                    "line": line_no,
                    "condition": condition_text,
                    "referenced_codes": referenced_codes,
                    "referenced_labels": [short_story_label(story_labels.get(code)) for code in referenced_codes],
                    "snippet": build_snippet(lines, line_no),
                }
            )
            continue

        if stripped == "else":
            pending_block = {
                "kind": "else",
                "condition": f"ELSE of ({last_if_by_indent.get(indent, '?')})",
            }
            continue

        if stripped == "{":
            if pending_function is not None:
                current_function = pending_function
                block_stack.append({"kind": "function", "name": current_function})
                pending_function = None
                continue
            if pending_block is not None:
                block_stack.append(pending_block)
                pending_block = None
                continue
            block_stack.append({"kind": "block"})
            continue

        if stripped == "}":
            if block_stack:
                popped = block_stack.pop()
                if popped.get("kind") == "function":
                    current_function = next((frame["name"] for frame in reversed(block_stack) if frame.get("kind") == "function"), None)
                if popped.get("kind") == "if":
                    last_if_by_indent[indent] = popped.get("condition", "")
            continue

        assign_match = ASSIGN_RE.search(stripped)
        if assign_match:
            code = int(assign_match.group("code"))
            info = story_labels.get(code)
            condition_stack = current_conditions()
            condition_codes = current_condition_codes()
            assignments.append(
                {
                    "module": module_name,
                    "file": path.name,
                    "function": current_function or pending_function or "<global>",
                    "line": line_no,
                    "target_code": code,
                    "target_hex": f"0x{code:08X}",
                    "target_label": short_story_label(info),
                    "condition_stack": condition_stack,
                    "condition_codes": condition_codes,
                    "condition_labels": [short_story_label(story_labels.get(item)) for item in condition_codes],
                    "snippet": build_snippet(lines, line_no),
                    "source_line": stripped,
                }
            )

    return {
        "module": module_name,
        "file": path.name,
        "assignments": assignments,
        "condition_refs": condition_refs,
    }


def build_dataset(source_dir: Path) -> dict[str, Any]:
    story_labels = load_story_code_labels()
    files = sorted(source_dir.glob("*.structured.cs"))
    if not files:
        raise SystemExit(f"no .structured.cs files found under {source_dir}")

    parsed_files = [parse_story_script(path, story_labels) for path in files]
    assignments = [item for parsed in parsed_files for item in parsed["assignments"]]
    condition_refs = [item for parsed in parsed_files for item in parsed["condition_refs"] if item["referenced_codes"]]
    edge_map: dict[tuple[int, int], dict[str, Any]] = {}

    nodes: dict[int, dict[str, Any]] = {}
    for code, info in sorted(story_labels.items()):
        nodes[code] = {
            "code": code,
            "hex": f"0x{code:08X}",
            "label": short_story_label(info),
            "chapter": info.chapter,
            "story_desc": info.story_desc,
            "mission_name": info.mission_name,
            "story_name": info.story_name,
            "assignments": [],
            "condition_refs": [],
        }

    for entry in assignments:
        nodes.setdefault(
            entry["target_code"],
            {
                "code": entry["target_code"],
                "hex": entry["target_hex"],
                "label": entry["target_label"],
                "chapter": None,
                "story_desc": None,
                "mission_name": None,
                "story_name": None,
                "assignments": [],
                "condition_refs": [],
            },
        )["assignments"].append(entry)
        for source_code in entry["condition_codes"]:
            if source_code == entry["target_code"]:
                continue
            key = (source_code, entry["target_code"])
            edge = edge_map.setdefault(
                key,
                {
                    "source_code": source_code,
                    "target_code": entry["target_code"],
                    "source_label": short_story_label(story_labels.get(source_code)),
                    "target_label": entry["target_label"],
                    "count": 0,
                    "modules": set(),
                    "functions": set(),
                    "sample_lines": [],
                },
            )
            edge["count"] += 1
            edge["modules"].add(entry["module"])
            edge["functions"].add(entry["function"])
            if len(edge["sample_lines"]) < 5:
                edge["sample_lines"].append(
                    {
                        "module": entry["module"],
                        "function": entry["function"],
                        "line": entry["line"],
                        "source_line": entry["source_line"],
                    }
                )

    for ref in condition_refs:
        for code in ref["referenced_codes"]:
            nodes.setdefault(
                code,
                {
                    "code": code,
                    "hex": f"0x{code:08X}",
                    "label": short_story_label(story_labels.get(code)),
                    "chapter": None,
                    "story_desc": None,
                    "mission_name": None,
                    "story_name": None,
                    "assignments": [],
                    "condition_refs": [],
                },
            )["condition_refs"].append(ref)

    node_list = sorted(nodes.values(), key=lambda item: item["code"])
    edges = sorted(
        [
            {
                "source_code": item["source_code"],
                "target_code": item["target_code"],
                "source_label": item["source_label"],
                "target_label": item["target_label"],
                "count": item["count"],
                "modules": sorted(item["modules"]),
                "functions": sorted(item["functions"]),
                "sample_lines": item["sample_lines"],
            }
            for item in edge_map.values()
        ],
        key=lambda entry: (-entry["count"], entry["source_code"], entry["target_code"]),
    )
    module_counts = [
        {
            "module": parsed["module"],
            "assignment_count": len(parsed["assignments"]),
            "condition_ref_count": len(parsed["condition_refs"]),
        }
        for parsed in parsed_files
    ]

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_dir": str(source_dir),
        "file_count": len(parsed_files),
        "assignment_count": len(assignments),
        "condition_ref_count": len(condition_refs),
        "nodes": node_list,
        "edges": edges,
        "modules": module_counts,
    }


def build_html(dataset: dict[str, Any], title: str) -> str:
    if not UI_TEMPLATE.exists() or not UI_STYLE.exists() or not UI_SCRIPT.exists():
        missing = [str(path) for path in [UI_TEMPLATE, UI_STYLE, UI_SCRIPT] if not path.exists()]
        raise SystemExit(f"story node browser UI source missing: {', '.join(missing)}")

    template = UI_TEMPLATE.read_text(encoding="utf-8")
    style = UI_STYLE.read_text(encoding="utf-8")
    script = UI_SCRIPT.read_text(encoding="utf-8")
    data_json = (
        json.dumps(dataset, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return (
        template.replace("__TITLE__", escape(title))
        .replace("__STYLE__", style)
        .replace("__DATA__", data_json)
        .replace("__SCRIPT__", script)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a single-file PAL4 story node browser HTML.")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--title", default="PAL4 剧情节点浏览器")
    args = parser.parse_args()

    source_dir = args.source_dir.resolve()
    out_path = args.out.resolve()
    if not source_dir.exists():
        raise SystemExit(f"source dir not found: {source_dir}")

    dataset = build_dataset(source_dir)
    html = build_html(dataset, args.title)
    out_path.write_text(html, encoding="utf-8")
    print(out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
