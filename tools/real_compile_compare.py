from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from real_compile_verify import DEFAULT_GAME_EXE, REPO_ROOT, build_bridge


def load_summary(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def run_batch(
    source_dir: Path,
    out_dir: Path,
    game_exe: Path,
    script_name: str | None,
    pattern: str,
    limit: int,
    skip_build: bool,
    attempt_count: int,
) -> dict:
    command = [
        sys.executable,
        str(REPO_ROOT / "tools" / "real_compile_batch_verify.py"),
        "--skip-build",
        "--game-exe",
        str(game_exe),
        "--source-dir",
        str(source_dir),
        "--out-dir",
        str(out_dir),
        "--pattern",
        pattern,
    ]
    if skip_build:
        command.append("--skip-build")
    if script_name:
        command.extend(["--script-name", script_name])
    if limit > 0:
        command.extend(["--limit", str(limit)])
    if attempt_count > 1:
        command.extend(["--attempt-count", str(attempt_count)])

    subprocess.run(
        command,
        cwd=REPO_ROOT,
        check=False,
        encoding="utf-8",
        errors="replace",
        text=True,
    )
    return load_summary(out_dir / "summary.json")


def write_summary_md(path: Path, comparison: dict) -> None:
    lines = [
        "# Real Compile Compare Summary",
        "",
        f"- compared_files: {comparison['compared_files']}",
        f"- regressions: {comparison['regressions']}",
        f"- improvements: {comparison['improvements']}",
        f"- matched_pass: {comparison['matched_pass']}",
        f"- matched_fail: {comparison['matched_fail']}",
        f"- unstable_candidate: {comparison['unstable_candidate']}",
        f"- unstable_baseline: {comparison['unstable_baseline']}",
        f"- unstable_either: {comparison['unstable_either']}",
        f"- candidate_only: {comparison['candidate_only']}",
        f"- baseline_only: {comparison['baseline_only']}",
        "",
    ]

    if comparison["regression_items"]:
        lines.append("## Regressions")
        lines.append("")
        for item in comparison["regression_items"]:
            lines.append(f"- `{item['module_name']}`")
        lines.append("")

    if comparison["improvement_items"]:
        lines.append("## Improvements")
        lines.append("")
        for item in comparison["improvement_items"]:
            lines.append(f"- `{item['module_name']}`")
        lines.append("")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare real compile results between a candidate source set and a baseline source set.")
    parser.add_argument("--candidate-dir", type=Path, required=True)
    parser.add_argument("--baseline-dir", type=Path, required=True)
    parser.add_argument("--game-exe", type=Path, default=DEFAULT_GAME_EXE)
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / ".test_tmp" / "real_compile_compare")
    parser.add_argument("--script-name")
    parser.add_argument("--pattern", default="*.cs")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--skip-build", action="store_true", help="reuse existing bridge binaries instead of rebuilding")
    parser.add_argument("--attempt-count", type=int, default=1, help="number of real compile samples to collect per file")
    args = parser.parse_args()

    candidate_dir = args.candidate_dir.resolve()
    baseline_dir = args.baseline_dir.resolve()
    game_exe = args.game_exe.resolve()
    out_dir = args.out_dir.resolve()

    if not candidate_dir.exists():
        raise SystemExit(f"candidate dir not found: {candidate_dir}")
    if not baseline_dir.exists():
        raise SystemExit(f"baseline dir not found: {baseline_dir}")
    if not game_exe.exists():
        raise SystemExit(f"launch.exe not found: {game_exe}")

    if not args.skip_build:
        build_bridge()

    candidate_summary = run_batch(
        candidate_dir,
        out_dir / "candidate",
        game_exe,
        args.script_name,
        args.pattern,
        args.limit,
        args.skip_build,
        args.attempt_count,
    )
    baseline_summary = run_batch(
        baseline_dir,
        out_dir / "baseline",
        game_exe,
        args.script_name,
        args.pattern,
        args.limit,
        args.skip_build,
        args.attempt_count,
    )

    candidate_map = {item["module_name"]: item for item in candidate_summary["results"]}
    baseline_map = {item["module_name"]: item for item in baseline_summary["results"]}
    all_modules = sorted(set(candidate_map) | set(baseline_map))

    regression_items: list[dict] = []
    improvement_items: list[dict] = []
    matched_pass = 0
    matched_fail = 0
    unstable_candidate = 0
    unstable_baseline = 0
    unstable_either = 0
    candidate_only = 0
    baseline_only = 0

    for module_name in all_modules:
        candidate = candidate_map.get(module_name)
        baseline = baseline_map.get(module_name)
        if candidate is None:
            baseline_only += 1
            continue
        if baseline is None:
            candidate_only += 1
            continue

        candidate_ok = bool(candidate.get("compile_success"))
        baseline_ok = bool(baseline.get("compile_success"))
        candidate_unstable = bool(candidate.get("compile_unstable"))
        baseline_unstable = bool(baseline.get("compile_unstable"))
        unstable_candidate += 1 if candidate_unstable else 0
        unstable_baseline += 1 if baseline_unstable else 0
        unstable_either += 1 if (candidate_unstable or baseline_unstable) else 0
        if candidate_ok and baseline_ok:
            matched_pass += 1
        elif (not candidate_ok) and (not baseline_ok):
            matched_fail += 1
        elif baseline_ok and not candidate_ok:
            regression_items.append(
                {
                    "module_name": module_name,
                    "candidate": candidate,
                    "baseline": baseline,
                }
            )
        elif candidate_ok and not baseline_ok:
            improvement_items.append(
                {
                    "module_name": module_name,
                    "candidate": candidate,
                    "baseline": baseline,
                }
            )

    comparison = {
        "candidate_dir": str(candidate_dir),
        "baseline_dir": str(baseline_dir),
        "compared_files": len(all_modules) - candidate_only - baseline_only,
        "regressions": len(regression_items),
        "improvements": len(improvement_items),
        "matched_pass": matched_pass,
        "matched_fail": matched_fail,
        "unstable_candidate": unstable_candidate,
        "unstable_baseline": unstable_baseline,
        "unstable_either": unstable_either,
        "candidate_only": candidate_only,
        "baseline_only": baseline_only,
        "regression_items": regression_items,
        "improvement_items": improvement_items,
        "candidate_summary": candidate_summary,
        "baseline_summary": baseline_summary,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    summary_json = out_dir / "summary.json"
    summary_md = out_dir / "SUMMARY.md"
    summary_json.write_text(json.dumps(comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_summary_md(summary_md, comparison)

    print(f"SUMMARY_JSON={summary_json}")
    print(f"SUMMARY_MD={summary_md}")
    print(json.dumps(comparison, ensure_ascii=True, indent=2))
    return 0 if comparison["regressions"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
