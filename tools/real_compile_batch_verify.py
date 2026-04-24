from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from real_compile_common import DEFAULT_GAME_EXE, REPO_ROOT, build_bridge
from real_compile_session import RealCompileSession


def write_summary_md(path: Path, results: list[dict]) -> None:
    success = sum(1 for item in results if item.get("compile_success"))
    failed = len(results) - success
    unstable = sum(1 for item in results if item.get("compile_unstable"))
    lines = [
        "# Real Compile Batch Summary",
        "",
        f"- files: {len(results)}",
        f"- success: {success}",
        f"- failed: {failed}",
        f"- unstable: {unstable}",
        "",
    ]
    if unstable:
        lines.append("## Unstable")
        lines.append("")
        for item in results:
            if not item.get("compile_unstable"):
                continue
            name = item.get("source_name", "<unknown>")
            success_count = item.get("compile_success_count", 0)
            failure_count = item.get("compile_failure_count", 0)
            lines.append(f"- `{name}`: success_attempts={success_count}, failure_attempts={failure_count}")
        lines.append("")
    if failed:
        lines.append("## Failed")
        lines.append("")
        for item in results:
            if item.get("compile_success"):
                continue
            name = item.get("source_name", "<unknown>")
            status = item.get("status", "error")
            message = item.get("error_message", "")
            lines.append(f"- `{name}`: `{status}` {message}".rstrip())
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def emit_json(data: dict) -> None:
    text = json.dumps(data, ensure_ascii=True, indent=2) + "\n"
    sys.stdout.write(text)


def should_retry_transient_failure(data: dict, completed: subprocess.CompletedProcess[str]) -> bool:
    if data.get("compile_success"):
        return False
    if completed.returncode == 0:
        return False

    error_text = " ".join(
        str(part)
        for part in (
            data.get("error_message", ""),
            completed.stderr or "",
            completed.stdout or "",
        )
        if part
    )
    lowered = error_text.lower()
    transient_markers = (
        "dll injection failed",
        "getremotemodulebase(kernel32)",
        "returned non-zero exit status 7",
    )
    return any(marker in lowered for marker in transient_markers)


def run_compile_once(
    session: RealCompileSession,
    source_path: Path,
    module_name: str,
    out_path: Path,
    script_name: str | None,
    retry_count: int,
) -> tuple[dict, int]:
    data: dict | None = None
    process_returncode = 0
    subattempts = max(1, retry_count + 1)

    for subattempt in range(1, subattempts + 1):
        try:
            data = session.execute(
                {
                    "command": "compile_cs_module",
                    "force_cs_mode": "1",
                    "call_pal_script_exe_get_instance": "1",
                    "call_script_initialize": "1",
                    "cleanup_scripts": "1",
                    "file_path": str(source_path.resolve()),
                    "module_name": module_name,
                    **({"script_name": script_name} if script_name else {}),
                }
            )
            out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            process_returncode = 0
        except Exception as exc:
            data = {"status": "error", "compile_success": False, "error_message": str(exc)}
            process_returncode = 1

        data["transient_attempt"] = subattempt
        data["transient_attempts_allowed"] = subattempts
        fake_completed = subprocess.CompletedProcess(args=["session"], returncode=process_returncode, stdout="", stderr=data.get("error_message", ""))
        if subattempt >= subattempts or not should_retry_transient_failure(data, fake_completed):
            break

    assert data is not None
    return data, process_returncode


def build_attempt_signature(data: dict) -> tuple:
    return (
        bool(data.get("compile_success")),
        bool(data.get("add_source_ok")),
        bool(data.get("execute_module_ok")),
        int(data.get("execute_module_seh", 0) or 0),
        bool(data.get("direct_compile_ok")),
        int(data.get("direct_compile_seh", 0) or 0),
        int(data.get("function_count_module_name", 0) or 0),
    )


def session_requires_restart(data: dict) -> bool:
    seh_fields = (
        "add_source_seh",
        "execute_module_seh",
        "direct_compile_seh",
    )
    for field in seh_fields:
        if int(data.get(field, 0) or 0) != 0:
            return True
    function_count = int(data.get("function_count_module_name", 0) or 0)
    if function_count < 0:
        return True
    if not bool(data.get("compile_success")) and int(data.get("script_data_processed_flag_after", 0) or 0) == 0:
        return True
    return False


def start_session(game_exe: Path, out_dir: Path) -> RealCompileSession:
    session = RealCompileSession(
        game_exe=game_exe,
        session_dir=out_dir / "session",
        skip_build=True,
    )
    session.start()
    return session


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch-verify PAL4 source modules through the real launch.exe compile path.")
    parser.add_argument("--source-dir", type=Path, required=True, help="directory containing source .cs files")
    parser.add_argument("--pattern", default="*.cs", help="glob pattern under source-dir")
    parser.add_argument("--game-exe", type=Path, default=DEFAULT_GAME_EXE)
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / ".test_tmp" / "real_compile_batch")
    parser.add_argument("--script-name", help="optional function name to verify in every module")
    parser.add_argument("--limit", type=int, default=0, help="optional max file count")
    parser.add_argument("--offset", type=int, default=0, help="optional file offset before applying --limit")
    parser.add_argument("--skip-build", action="store_true", help="reuse existing bridge binaries instead of rebuilding")
    parser.add_argument("--retry-count", type=int, default=2, help="retry count for transient bridge/injection failures")
    parser.add_argument("--attempt-count", type=int, default=1, help="number of real compile samples to collect per file")
    args = parser.parse_args()

    source_dir = args.source_dir.resolve()
    game_exe = args.game_exe.resolve()
    out_dir = args.out_dir.resolve()

    if not source_dir.exists():
        raise SystemExit(f"source dir not found: {source_dir}")
    if not game_exe.exists():
        raise SystemExit(f"launch.exe not found: {game_exe}")

    if not args.skip_build:
        build_bridge()

    files = sorted(path for path in source_dir.glob(args.pattern) if path.is_file())
    if args.offset > 0:
        files = files[args.offset :]
    if args.limit > 0:
        files = files[: args.limit]
    if not files:
        raise SystemExit(
            f"no files matched {args.pattern} under {source_dir} after offset={args.offset} limit={args.limit}"
        )

    result_dir = out_dir / "results"
    result_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict] = []
    session = start_session(game_exe, out_dir)
    try:
        for source_path in files:
            module_name = source_path.stem
            out_path = result_dir / f"{module_name}.json"
            semantic_attempts = max(1, args.attempt_count)
            attempt_history: list[dict] = []
            final_data: dict | None = None
            final_returncode: int | None = None

            for attempt in range(1, semantic_attempts + 1):
                data, process_returncode = run_compile_once(
                    session,
                    source_path,
                    module_name,
                    out_path,
                    args.script_name,
                    args.retry_count,
                )
                data["attempt"] = attempt
                data["attempts_allowed"] = semantic_attempts
                attempt_history.append(
                    {
                        "attempt": attempt,
                        "compile_success": bool(data.get("compile_success")),
                        "status": data.get("status", "error"),
                        "add_source_ok": bool(data.get("add_source_ok")),
                        "execute_module_ok": bool(data.get("execute_module_ok")),
                        "execute_module_seh": int(data.get("execute_module_seh", 0) or 0),
                        "direct_compile_ok": bool(data.get("direct_compile_ok")),
                        "direct_compile_seh": int(data.get("direct_compile_seh", 0) or 0),
                        "function_count_module_name": int(data.get("function_count_module_name", 0) or 0),
                        "process_returncode": process_returncode,
                        "session_requires_restart": session_requires_restart(data),
                    }
                )
                if final_data is None or (not final_data.get("compile_success") and data.get("compile_success")):
                    final_data = data
                    final_returncode = process_returncode

                if session_requires_restart(data):
                    data["session_restarted_after_attempt"] = True
                    session.close()
                    session = start_session(game_exe, out_dir)
                else:
                    data["session_restarted_after_attempt"] = False

            assert final_data is not None
            assert final_returncode is not None
            signatures = {build_attempt_signature(item) for item in attempt_history}
            success_count = sum(1 for item in attempt_history if item["compile_success"])
            final_data["source_name"] = source_path.name
            final_data["module_name"] = module_name
            final_data["process_returncode"] = final_returncode
            final_data["attempt_history"] = attempt_history
            final_data["attempts_run"] = semantic_attempts
            final_data["compile_success_count"] = success_count
            final_data["compile_failure_count"] = semantic_attempts - success_count
            final_data["compile_unstable"] = len(signatures) > 1
            results.append(final_data)
    finally:
        session.close()

    summary = {
        "source_dir": str(source_dir),
        "pattern": args.pattern,
        "offset": args.offset,
        "limit": args.limit,
        "files": len(results),
        "success": sum(1 for item in results if item.get("compile_success")),
        "failed": sum(1 for item in results if not item.get("compile_success")),
        "unstable": sum(1 for item in results if item.get("compile_unstable")),
        "selected_files": [item["source_name"] for item in results],
        "results": results,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    summary_json = out_dir / "summary.json"
    summary_md = out_dir / "SUMMARY.md"
    summary_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_summary_md(summary_md, results)

    print(f"SUMMARY_JSON={summary_json}")
    print(f"SUMMARY_MD={summary_md}")
    emit_json(summary)

    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
