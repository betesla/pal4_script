from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from real_compile_verify import DEFAULT_GAME_EXE, REPO_ROOT, build_bridge


def write_summary_md(path: Path, results: list[dict]) -> None:
    success = sum(1 for item in results if item.get("compile_success"))
    failed = len(results) - success
    lines = [
        "# Real Compile Batch Summary",
        "",
        f"- files: {len(results)}",
        f"- success: {success}",
        f"- failed: {failed}",
        "",
    ]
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch-verify PAL4 source modules through the real launch.exe compile path.")
    parser.add_argument("--source-dir", type=Path, required=True, help="directory containing source .cs files")
    parser.add_argument("--pattern", default="*.cs", help="glob pattern under source-dir")
    parser.add_argument("--game-exe", type=Path, default=DEFAULT_GAME_EXE)
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / ".test_tmp" / "real_compile_batch")
    parser.add_argument("--script-name", help="optional function name to verify in every module")
    parser.add_argument("--limit", type=int, default=0, help="optional max file count")
    args = parser.parse_args()

    source_dir = args.source_dir.resolve()
    game_exe = args.game_exe.resolve()
    out_dir = args.out_dir.resolve()

    if not source_dir.exists():
        raise SystemExit(f"source dir not found: {source_dir}")
    if not game_exe.exists():
        raise SystemExit(f"launch.exe not found: {game_exe}")

    build_bridge()

    files = sorted(path for path in source_dir.glob(args.pattern) if path.is_file())
    if args.limit > 0:
        files = files[: args.limit]
    if not files:
        raise SystemExit(f"no files matched {args.pattern} under {source_dir}")

    result_dir = out_dir / "results"
    result_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict] = []
    verify_script = REPO_ROOT / "tools" / "real_compile_verify.py"

    for source_path in files:
        module_name = source_path.stem
        out_path = result_dir / f"{module_name}.json"
        command = [
            sys.executable,
            str(verify_script),
            "--skip-build",
            "--command",
            "compile-cs-module",
            "--game-exe",
            str(game_exe),
            "--file-path",
            str(source_path),
            "--module-name",
            module_name,
            "--out",
            str(out_path),
        ]
        if args.script_name:
            command.extend(["--script-name", args.script_name])

        completed = subprocess.run(
            command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        if out_path.exists():
            try:
                data = json.loads(out_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {"status": "error", "compile_success": False, "error_message": "invalid json response"}
        else:
            data = {
                "status": "error",
                "compile_success": False,
                "error_message": completed.stderr.strip() or completed.stdout.strip() or "no response json produced",
            }

        data["source_name"] = source_path.name
        data["module_name"] = module_name
        data["process_returncode"] = completed.returncode
        results.append(data)

    summary = {
        "source_dir": str(source_dir),
        "pattern": args.pattern,
        "files": len(results),
        "success": sum(1 for item in results if item.get("compile_success")),
        "failed": sum(1 for item in results if not item.get("compile_success")),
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
