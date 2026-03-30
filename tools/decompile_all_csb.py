from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.decompile_csb import (
    complete_native_semantics,
    generate_csharp,
    generate_pal4_cfg_report,
    generate_pal4_near_source,
    generate_pal4_outline,
    generate_pal4_stateflow,
    generate_pal4_structured,
    load_function_table,
    load_native_api_names,
    load_native_semantics,
    load_native_signatures,
    load_runtime_strings,
    load_story_code_labels,
    load_trace_events,
    load_vm_lengths,
    parse_instructions,
)


def default_suffix(fmt: str) -> str:
    return {
        "csharp-ir": ".approx.cs",
        "pal4-outline": ".outline.md",
        "pal4-near-source": ".near.cs",
        "pal4-cfg": ".cfg.md",
        "pal4-structured": ".structured.cs",
        "pal4-stateflow": ".stateflow.md",
    }[fmt]


def render_one(csb_path: Path, fmt: str, trace_max_steps: int, trace_all: bool) -> str:
    all_functions = load_function_table(csb_path)
    functions = all_functions
    data = csb_path.read_bytes()
    vm_lengths = load_vm_lengths()
    api_names = load_native_api_names()
    native_signatures = load_native_signatures()
    native_semantics = complete_native_semantics(load_native_semantics(), native_signatures)
    story_labels = load_story_code_labels()
    runtime_strings = load_runtime_strings(csb_path)
    instructions_by_name = {fn.name: parse_instructions(data, fn, vm_lengths) for fn in functions}

    traces: dict[str, dict[int, dict[str, object]]] = {}
    if trace_all:
        for fn in functions:
            try:
                traces[fn.name] = load_trace_events(csb_path, fn.name, trace_max_steps)
            except Exception:
                traces[fn.name] = {}

    if fmt == "csharp-ir":
        return generate_csharp(csb_path, functions, all_functions, instructions_by_name, api_names, traces)
    if fmt == "pal4-outline":
        return generate_pal4_outline(
            csb_path,
            functions,
            all_functions,
            instructions_by_name,
            api_names,
            native_signatures,
            native_semantics,
            story_labels,
            runtime_strings,
            traces,
        )
    if fmt == "pal4-near-source":
        return generate_pal4_near_source(
            csb_path,
            functions,
            all_functions,
            instructions_by_name,
            api_names,
            native_signatures,
            native_semantics,
            story_labels,
            runtime_strings,
            traces,
        )
    if fmt == "pal4-cfg":
        return generate_pal4_cfg_report(
            csb_path,
            functions,
            instructions_by_name,
            native_signatures,
            runtime_strings,
            story_labels,
        )
    if fmt == "pal4-structured":
        return generate_pal4_structured(
            csb_path,
            functions,
            all_functions,
            instructions_by_name,
            api_names,
            native_signatures,
            native_semantics,
            story_labels,
            runtime_strings,
            traces,
        )
    if fmt == "pal4-stateflow":
        return generate_pal4_stateflow(
            csb_path,
            functions,
            instructions_by_name,
            api_names,
            native_signatures,
            native_semantics,
            story_labels,
            runtime_strings,
            traces,
        )
    raise ValueError(f"unsupported format: {fmt}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch decompile all datas/*.csb outputs")
    parser.add_argument(
        "--format",
        choices=("csharp-ir", "pal4-outline", "pal4-near-source", "pal4-cfg", "pal4-structured", "pal4-stateflow"),
        default="pal4-near-source",
    )
    parser.add_argument("--data-dir", type=Path, default=REPO_ROOT / "datas")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--trace-max-steps", type=int, default=4000)
    parser.add_argument("--trace-all", action="store_true")
    args = parser.parse_args()

    data_dir = args.data_dir.resolve()
    if not data_dir.exists():
        raise SystemExit(f"data dir not found: {data_dir}")

    out_dir = args.out_dir or (REPO_ROOT / ".test_tmp" / "all_decompiled" / args.format)
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    csb_files = sorted(data_dir.glob("*.csb"))
    if not csb_files:
        raise SystemExit(f"no .csb files found under: {data_dir}")

    suffix = default_suffix(args.format)
    summary_rows: list[dict[str, object]] = []

    for csb_path in csb_files:
        target = out_dir / f"{csb_path.stem}{suffix}"
        row: dict[str, object] = {
            "input": str(csb_path),
            "output": str(target),
            "format": args.format,
            "ok": False,
        }
        try:
            content = render_one(csb_path, args.format, args.trace_max_steps, args.trace_all)
            target.write_text(content, encoding="utf-8")
            row["ok"] = True
            row["size"] = target.stat().st_size
        except Exception as exc:
            row["error"] = str(exc)
            row["traceback"] = traceback.format_exc()
        summary_rows.append(row)

    summary_json = out_dir / "SUMMARY.json"
    summary_json.write_text(json.dumps(summary_rows, ensure_ascii=False, indent=2), encoding="utf-8")

    summary_md = out_dir / "SUMMARY.md"
    lines = [f"# Batch Decompile Summary ({args.format})", ""]
    ok_count = sum(1 for row in summary_rows if row["ok"])
    lines.append(f"- files: {len(summary_rows)}")
    lines.append(f"- success: {ok_count}")
    lines.append(f"- failed: {len(summary_rows) - ok_count}")
    lines.append("")
    for row in summary_rows:
        status = "OK" if row["ok"] else "FAIL"
        rel_out = Path(str(row["output"])).name
        lines.append(f"- {status}: {Path(str(row['input'])).name} -> {rel_out}")
        if not row["ok"]:
            lines.append(f"  error: {row['error']}")
    summary_md.write_text("\n".join(lines), encoding="utf-8")

    print(out_dir)
    print(summary_md)
    return 0 if ok_count == len(summary_rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
