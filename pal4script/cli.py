import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

from .decompile import decompile_result, render_cs_source, render_decompile_text
from .api_map import build_api_map_report
from .functions import resolve_function_entry
from .gui import launch_gui
from .parser import parse_file
from .report import build_report, dump_report
from .static_scan import scan_static_api_calls
from .trace_compare import diff_traces, load_trace, replay_trace, save_trace
from .vm import run_dynamic_trace


def _print_or_write(payload: Dict[str, Any], out: str = "") -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if out:
        Path(out).write_text(text, encoding="utf-8")
    else:
        print(text)


def _print_text_safe(text: str) -> None:
    enc = sys.stdout.encoding or "utf-8"
    sys.stdout.buffer.write(text.encode(enc, errors="replace"))


def _format_trace_human(
    csb_path: str,
    function_name: str,
    entry_offset: Any,
    trace: Dict[str, Any],
) -> str:
    lines = []
    lines.append("PAL4 Script Trace")
    lines.append(f"File: {csb_path}")
    if function_name:
        lines.append(f"Function: {function_name}")
    if entry_offset is not None:
        lines.append(f"Entry Offset: 0x{int(entry_offset):X}")
    lines.append(f"Result: code={trace.get('result_code')} state={trace.get('state')}")
    lines.append("")

    summary = trace.get("summary", {})
    ext_summary = summary.get("external_api", [])
    script_summary = summary.get("script_function", [])
    dispatch_summary = summary.get("external_dispatch", [])
    resource_summary = summary.get("resource_load", [])

    lines.append("Summary")
    lines.append(f"- External API calls: {sum(int(i.get('count', 0)) for i in ext_summary)}")
    lines.append(f"- Script function calls: {sum(int(i.get('count', 0)) for i in script_summary)}")
    lines.append(f"- External dispatch calls: {sum(int(i.get('count', 0)) for i in dispatch_summary)}")
    lines.append(f"- Resource load calls: {sum(int(i.get('count', 0)) for i in resource_summary)}")
    lines.append("")

    if ext_summary:
        lines.append("External API")
        for item in ext_summary:
            lines.append(
                f"- id={item.get('func_id')} name={item.get('func_name')} "
                f"count={item.get('count')} implemented={item.get('implemented')}"
            )
        lines.append("")

    events = trace.get("events", [])
    lines.append("Events")
    if not events:
        lines.append("- (none)")
    else:
        for ev in events:
            args_pretty = ev.get("args_pretty") or []
            args_text = ", ".join(str(x) for x in args_pretty) if args_pretty else "-"
            inferred = ev.get("inferred_strings") or []
            inferred_text = "; ".join(str(x) for x in inferred) if inferred else "-"
            lines.append(
                f"- step={ev.get('step')} off=0x{int(ev.get('offset', 0)):X} "
                f"op=0x{int(ev.get('opcode', 0)):X} type={ev.get('call_type')} "
                f"id={ev.get('api_id')} name={ev.get('api_name')} "
                f"implemented={ev.get('implemented')} err={ev.get('error')} "
                f"args=[{args_text}] inferred_strings=[{inferred_text}]"
            )
    return "\n".join(lines)


def cmd_inspect(args: argparse.Namespace) -> int:
    parsed = parse_file(args.csb_path)
    payload = {"parse": parsed["summary"].to_dict(), "functions": parsed["functions"]}
    _print_or_write(payload, args.out)
    return 0


def cmd_scan_api(args: argparse.Namespace) -> int:
    parsed = parse_file(args.csb_path)
    payload = {"api_static": scan_static_api_calls(parsed["result"])}
    _print_or_write(payload, args.out)
    return 0


def cmd_run_trace(args: argparse.Namespace) -> int:
    parsed = parse_file(args.csb_path)
    entry = args.entry_offset
    if args.function_name:
        resolved = resolve_function_entry(parsed["functions"], args.function_name)
        if resolved is None:
            raise SystemExit(f"function not found: {args.function_name}")
        entry = resolved
    trace = run_dynamic_trace(args.csb_path, max_steps=args.max_steps, entry_point=entry)
    if args.human:
        text = _format_trace_human(args.csb_path, args.function_name, entry, trace)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
        else:
            _print_text_safe(text + "\n")
    else:
        payload = {"api_dynamic": trace}
        _print_or_write(payload, args.out)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    payload = build_report(args.csb_path, max_steps=args.max_steps)
    if args.out:
        dump_report(payload, args.out)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_decompile(args: argparse.Namespace) -> int:
    parsed = parse_file(args.csb_path)
    payload = decompile_result(parsed, function_name=args.function_name)
    if args.format == "text":
        text = render_decompile_text(payload)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
        else:
            _print_text_safe(text)
    else:
        _print_or_write({"decompile": payload}, args.out)
    return 0


def cmd_decompile_cs(args: argparse.Namespace) -> int:
    parsed = parse_file(args.csb_path)
    text = render_cs_source(
        parsed,
        function_name=args.function_name,
        class_name=args.class_name,
        source_name=args.csb_path,
    )
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        _print_text_safe(text)
    return 0


def cmd_list_functions(args: argparse.Namespace) -> int:
    parsed = parse_file(args.csb_path)
    payload = {"functions": parsed["functions"]}
    _print_or_write(payload, args.out)
    return 0


def cmd_dump_api_map(args: argparse.Namespace) -> int:
    payload = {"api_map": build_api_map_report(args.native_map, args.gi_map)}
    _print_or_write(payload, args.out)
    return 0


def cmd_gui(_: argparse.Namespace) -> int:
    launch_gui()
    return 0


def cmd_trace_replay(args: argparse.Namespace) -> int:
    payload = replay_trace(
        args.csb_path,
        function_name=args.function_name,
        entry_offset=args.entry_offset,
        max_steps=args.max_steps,
        stack_top=args.stack_top,
    )
    if args.out:
        save_trace(payload, args.out)
    else:
        _print_or_write(payload)
    return 0


def cmd_trace_diff(args: argparse.Namespace) -> int:
    left = load_trace(args.left_trace)
    right = load_trace(args.right_trace)
    payload = diff_traces(left, right, max_diffs=args.max_diffs)
    if args.out:
        _print_or_write(payload, args.out)
    else:
        _print_or_write(payload)
    if args.fail_on_diff and not payload.get("match", False):
        return 1
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pal4script", description="PAL4 script research CLI")
    sub = p.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="inspect parse summary")
    p_inspect.add_argument("csb_path")
    p_inspect.add_argument("--out", default="")
    p_inspect.set_defaults(func=cmd_inspect)

    p_scan = sub.add_parser("scan-api", help="scan static API calls")
    p_scan.add_argument("csb_path")
    p_scan.add_argument("--out", default="")
    p_scan.set_defaults(func=cmd_scan_api)

    p_trace = sub.add_parser("run-trace", help="execute and collect dynamic trace")
    p_trace.add_argument("csb_path")
    p_trace.add_argument("--max-steps", type=int, default=50000)
    p_trace.add_argument("--entry-offset", type=lambda x: int(x, 0), default=None)
    p_trace.add_argument("--function-name", default="")
    p_trace.add_argument("--human", action="store_true", help="print human-readable trace")
    p_trace.add_argument("--out", default="")
    p_trace.set_defaults(func=cmd_run_trace)

    p_report = sub.add_parser("report", help="build merged report")
    p_report.add_argument("csb_path")
    p_report.add_argument("--max-steps", type=int, default=50000)
    p_report.add_argument("--out", default="")
    p_report.set_defaults(func=cmd_report)

    p_decompile = sub.add_parser("decompile", help="decompile by function (asm + pseudo)")
    p_decompile.add_argument("csb_path")
    p_decompile.add_argument("--function-name", default="")
    p_decompile.add_argument("--format", choices=["text", "json"], default="text")
    p_decompile.add_argument("--out", default="")
    p_decompile.set_defaults(func=cmd_decompile)

    p_decompile_cs = sub.add_parser("decompile-cs", help="decompile .csb into .cs-like source")
    p_decompile_cs.add_argument("csb_path")
    p_decompile_cs.add_argument("--function-name", default="")
    p_decompile_cs.add_argument("--class-name", default="")
    p_decompile_cs.add_argument("--out", default="")
    p_decompile_cs.set_defaults(func=cmd_decompile_cs)

    p_funcs = sub.add_parser("list-functions", help="list function names and entry offsets")
    p_funcs.add_argument("csb_path")
    p_funcs.add_argument("--out", default="")
    p_funcs.set_defaults(func=cmd_list_functions)

    p_map = sub.add_parser("dump-api-map", help="dump native API mapping and gi function table summary")
    p_map.add_argument("--native-map", default="")
    p_map.add_argument("--gi-map", default="")
    p_map.add_argument("--out", default="")
    p_map.set_defaults(func=cmd_dump_api_map)

    p_gui = sub.add_parser("gui", help="launch GUI")
    p_gui.set_defaults(func=cmd_gui)

    p_replay = sub.add_parser("trace-replay", help="step replay and export execution snapshots")
    p_replay.add_argument("csb_path")
    p_replay.add_argument("--function-name", default="")
    p_replay.add_argument("--entry-offset", type=lambda x: int(x, 0), default=None)
    p_replay.add_argument("--max-steps", type=int, default=50000)
    p_replay.add_argument("--stack-top", type=int, default=8)
    p_replay.add_argument("--out", default="")
    p_replay.set_defaults(func=cmd_trace_replay)

    p_diff = sub.add_parser("trace-diff", help="diff two replay/captured trace json files")
    p_diff.add_argument("left_trace")
    p_diff.add_argument("right_trace")
    p_diff.add_argument("--max-diffs", type=int, default=200)
    p_diff.add_argument("--fail-on-diff", action="store_true")
    p_diff.add_argument("--out", default="")
    p_diff.set_defaults(func=cmd_trace_diff)
    return p


def main(argv: Any = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return args.func(args)
