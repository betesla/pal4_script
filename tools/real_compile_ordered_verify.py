from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from real_compile_common import DEFAULT_GAME_EXE, REPO_ROOT


MODULE_INDEX_RE = re.compile(r"^(?P<prefix>[MQ])(?P<index>\d{2})\.cs$", re.IGNORECASE)


def emit_json(data: dict) -> None:
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def build_paired_mq_order(files: list[Path]) -> list[Path]:
    indexed: dict[tuple[str, int], Path] = {}
    remainder: list[Path] = []
    for path in files:
        match = MODULE_INDEX_RE.match(path.name)
        if match is None:
            remainder.append(path)
            continue
        prefix = match.group("prefix").upper()
        index = int(match.group("index"))
        indexed[(prefix, index)] = path

    ordered: list[Path] = []
    indices = sorted({index for _, index in indexed})
    for index in indices:
        for prefix in ("M", "Q"):
            path = indexed.get((prefix, index))
            if path is not None:
                ordered.append(path)

    ordered.extend(sorted(remainder, key=lambda item: item.name.lower()))
    return ordered


def write_summary_md(path: Path, results: list[dict]) -> None:
    success = sum(1 for item in results if item.get("compile_success"))
    failed = len(results) - success
    lines = [
        "# Ordered Real Compile Summary",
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify real compile in an explicit file order using isolated one-file runs.")
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--game-exe", type=Path, default=DEFAULT_GAME_EXE)
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / ".test_tmp" / "real_compile_ordered")
    parser.add_argument("--order", choices=("paired-mq", "name"), default="paired-mq")
    parser.add_argument("--attempt-count", type=int, default=1)
    parser.add_argument("--retry-count", type=int, default=2)
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()

    source_dir = args.source_dir.resolve()
    game_exe = args.game_exe.resolve()
    out_dir = args.out_dir.resolve()
    if not source_dir.exists():
        raise SystemExit(f"source dir not found: {source_dir}")
    if not game_exe.exists():
        raise SystemExit(f"launch.exe not found: {game_exe}")

    files = sorted(path for path in source_dir.glob("*.cs") if path.is_file())
    if not files:
        raise SystemExit(f"no .cs files found under {source_dir}")

    ordered_files = build_paired_mq_order(files) if args.order == "paired-mq" else files
    results: list[dict] = []

    out_dir.mkdir(parents=True, exist_ok=True)
    for index, source_path in enumerate(ordered_files, 1):
        module_name = source_path.stem
        run_dir = out_dir / f"{index:02d}_{module_name}"
        run_dir.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable,
            str(REPO_ROOT / "tools" / "real_compile_batch_verify.py"),
            "--source-dir",
            str(source_dir),
            "--pattern",
            source_path.name,
            "--game-exe",
            str(game_exe),
            "--out-dir",
            str(run_dir),
            "--attempt-count",
            str(max(1, args.attempt_count)),
            "--retry-count",
            str(max(0, args.retry_count)),
        ]
        if args.skip_build:
            command.append("--skip-build")

        completed = subprocess.run(
            command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        summary_path = run_dir / "summary.json"
        if not summary_path.exists():
            result = {
                "index": index,
                "source_name": source_path.name,
                "module_name": module_name,
                "compile_success": False,
                "status": "error",
                "error_message": completed.stderr.strip() or completed.stdout.strip() or "summary.json missing",
                "run_dir": str(run_dir),
            }
        else:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            result = dict(summary["results"][0])
            result["index"] = index
            result["run_dir"] = str(run_dir)
            result["ordered_source_name"] = source_path.name
        results.append(result)

    summary = {
        "source_dir": str(source_dir),
        "order": args.order,
        "files": len(results),
        "success": sum(1 for item in results if item.get("compile_success")),
        "failed": sum(1 for item in results if not item.get("compile_success")),
        "selected_files": [path.name for path in ordered_files],
        "results": results,
    }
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
