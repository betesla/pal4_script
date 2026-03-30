from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GAME_EXE = Path(r"I:\Games\PAL4_game\launch.exe")
DEFAULT_OUT_DIR = REPO_ROOT / ".test_tmp" / "real_compile_bridge"
DEFAULT_BIN_DIR = DEFAULT_OUT_DIR / "bin"


def build_bridge() -> tuple[Path, Path]:
    build_script = REPO_ROOT / "tools" / "build_real_compile_bridge.ps1"
    subprocess.run(
        [
            "powershell",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(build_script),
            "-OutDir",
            str(Path(".test_tmp") / "real_compile_bridge" / "bin"),
        ],
        cwd=REPO_ROOT,
        check=True,
    )
    out_dir = DEFAULT_BIN_DIR
    return out_dir / "pal4_real_compile_host.exe", out_dir / "pal4_real_compile_bridge.dll"


def resolve_bridge_binaries(skip_build: bool) -> tuple[Path, Path]:
    if not skip_build:
        return build_bridge()

    host_exe = DEFAULT_BIN_DIR / "pal4_real_compile_host.exe"
    bridge_dll = DEFAULT_BIN_DIR / "pal4_real_compile_bridge.dll"
    if not host_exe.exists() or not bridge_dll.exists():
        raise SystemExit(
            f"--skip-build requested but bridge binaries are missing under {DEFAULT_BIN_DIR}"
        )
    return host_exe, bridge_dll


def write_request(path: Path, values: dict[str, str]) -> None:
    lines = [f"{key}={value}" for key, value in values.items()]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def load_response_json(path: Path) -> dict:
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    return json.loads(text)


def emit_json(data: dict) -> None:
    text = json.dumps(data, ensure_ascii=True, indent=2) + "\n"
    sys.stdout.write(text)


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe original PAL4 launch.exe through an injected x86 bridge DLL.")
    parser.add_argument(
        "--command",
        choices=["probe", "compile-cs-entry", "compile-cs-module", "diagnose-cs-module"],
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

    host_exe, bridge_dll = resolve_bridge_binaries(args.skip_build)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    request_path = (args.out.parent / f"{args.out.stem}.request.txt").resolve()
    response_path = args.out.resolve()
    if response_path.exists():
        response_path.unlink()

    request_values: dict[str, str] = {
        "command": (
            "probe"
            if args.command == "probe"
            else (
                "compile_cs_entry"
                if args.command == "compile-cs-entry"
                else ("compile_cs_module" if args.command == "compile-cs-module" else "diagnose_cs_module")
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

    subprocess.run(command, cwd=REPO_ROOT, check=True)

    data = load_response_json(response_path)
    print(f"RESULT_FILE={response_path}")
    emit_json(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
