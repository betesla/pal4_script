from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from real_compile_common import (
    DEFAULT_GAME_EXE,
    DEFAULT_OUT_DIR,
    REPO_ROOT,
    load_response_json,
    resolve_bridge_binaries,
    write_request,
)
from real_compile_session import RealCompileSession


def emit_json(data: dict) -> None:
    text = json.dumps(data, ensure_ascii=True, indent=2) + "\n"
    sys.stdout.write(text)


def build_request_values(args: argparse.Namespace) -> dict[str, str]:
    request_values: dict[str, str] = {
        "command": (
            "probe"
            if args.command == "probe"
            else (
                "compile_cs_entry"
                if args.command == "compile-cs-entry"
                else (
                    "compile_cs_module"
                    if args.command == "compile-cs-module"
                    else ("diagnose_cs_module" if args.command == "diagnose-cs-module" else "hook_console_input")
                )
            )
        ),
        "delay_ms": str(args.delay_ms),
        "force_cs_mode": "1" if args.force_cs_mode else "0",
        "call_pal_script_exe_get_instance": "1",
        "call_script_initialize": "1" if args.call_script_initialize else "0",
        "cleanup_scripts": "1" if args.cleanup_scripts else "0",
    }
    if args.command == "compile-cs-entry":
        if not args.file_path or not args.script_path or not args.script_full_path or not args.script_name:
            raise SystemExit("--command compile-cs-entry requires --file-path, --script-path, --script-full-path, and --script-name")
        request_values["file_path"] = str(args.file_path.resolve())
        request_values["script_path"] = args.script_path
        request_values["script_full_path"] = args.script_full_path
        request_values["script_name"] = args.script_name
        if not args.force_cs_mode:
            request_values["force_cs_mode"] = "1"
        if not args.call_script_initialize:
            request_values["call_script_initialize"] = "1"
        if not args.cleanup_scripts:
            request_values["cleanup_scripts"] = "1"
    elif args.command in {"compile-cs-module", "diagnose-cs-module"}:
        if not args.file_path or not args.module_name:
            raise SystemExit(f"--command {args.command} requires --file-path and --module-name")
        request_values["file_path"] = str(args.file_path.resolve())
        request_values["module_name"] = args.module_name
        if args.script_name:
            request_values["script_name"] = args.script_name
        if not args.force_cs_mode:
            request_values["force_cs_mode"] = "1"
        if not args.call_script_initialize:
            request_values["call_script_initialize"] = "1"
        if not args.cleanup_scripts:
            request_values["cleanup_scripts"] = "1"
    return request_values


def run_direct_request(args: argparse.Namespace, request_values: dict[str, str]) -> dict:
    host_exe, bridge_dll = resolve_bridge_binaries(args.skip_build)
    request_path = (args.out.parent / f"{args.out.stem}.request.txt").resolve()
    response_path = args.out.resolve()
    if response_path.exists():
        response_path.unlink()

    write_request(request_path, request_values)

    command = [
        str(host_exe),
        str(args.game_exe),
        str(bridge_dll),
        str(request_path),
        str(response_path),
        "--timeout-ms",
        str(args.timeout_ms),
    ]
    if args.keep_process:
        command.append("--keep-process")

    import subprocess

    subprocess.run(command, cwd=REPO_ROOT, check=True)
    return load_response_json(response_path)


def run_session_request(args: argparse.Namespace, request_values: dict[str, str]) -> dict:
    session_dir = (args.out.parent / f"{args.out.stem}.session").resolve()
    session = RealCompileSession(
        game_exe=args.game_exe,
        session_dir=session_dir,
        skip_build=args.skip_build,
        timeout_ms=args.timeout_ms,
        startup_delay_ms=args.delay_ms,
    )
    try:
        startup = session.start()
        if request_values["command"] == "probe":
            return startup
        values = {key: value for key, value in request_values.items() if key not in {"request_id", "delay_ms"}}
        data = session.execute(values, timeout_ms=args.timeout_ms)
        data["session_start_pid"] = startup.get("pid")
        data["startup_attempt"] = startup.get("startup_attempt")
        data["startup_attempts_allowed"] = startup.get("startup_attempts_allowed")
        data["startup_warmup"] = startup.get("startup_warmup")
        return data
    finally:
        session.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe original PAL4 launch.exe through an injected x86 bridge DLL.")
    parser.add_argument(
        "--command",
        choices=["probe", "compile-cs-entry", "compile-cs-module", "diagnose-cs-module", "hook-console-input"],
        default="probe",
        help="bridge command to execute",
    )
    parser.add_argument("--game-exe", type=Path, default=DEFAULT_GAME_EXE)
    parser.add_argument("--delay-ms", type=int, default=2000)
    parser.add_argument("--timeout-ms", type=int, default=25000)
    parser.add_argument("--force-cs-mode", action="store_true")
    parser.add_argument("--call-script-initialize", action="store_true")
    parser.add_argument("--cleanup-scripts", action="store_true")
    parser.add_argument("--keep-process", action="store_true")
    parser.add_argument("--skip-build", action="store_true", help="reuse existing bridge binaries under .test_tmp/real_compile_bridge/bin")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR / "probe_result.json")
    parser.add_argument("--file-path", type=Path, help="path to the source .cs file to compile")
    parser.add_argument("--module-name", help="logical module name for compile-cs-module")
    parser.add_argument("--script-path", help="logical script path passed into CS_CreateScriptInterpreter")
    parser.add_argument("--script-full-path", help="logical full path passed into CS_CreateScriptInterpreter")
    parser.add_argument("--script-name", help="entry/function name passed into CS_CreateScriptInterpreter")
    args = parser.parse_args()

    args.game_exe = args.game_exe.resolve()
    args.out = args.out.resolve()

    if not args.game_exe.exists():
        raise SystemExit(f"launch.exe not found: {args.game_exe}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    request_values = build_request_values(args)
    use_session = not args.keep_process
    data = run_session_request(args, request_values) if use_session else run_direct_request(args, request_values)

    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"RESULT_FILE={args.out}")
    emit_json(data)
    return 0 if data.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
