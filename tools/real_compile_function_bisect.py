from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from real_compile_common import DEFAULT_GAME_EXE, REPO_ROOT


FUNCTION_HEADER_RE = re.compile(
    r"(?m)^(?P<indent>[ \t]*)(?P<signature>(?P<return_type>[A-Za-z_][\w<>\[\]& \t]*)\s+(?P<name>[A-Za-z_]\w*)\s*\([^)]*\))\s*\{"
)


@dataclass
class FunctionBlock:
    index: int
    name: str
    return_type: str
    signature: str
    start: int
    body_start: int
    end: int
    source: str


def parse_function_blocks(text: str) -> list[FunctionBlock]:
    if text.startswith("\ufeff"):
        text = text[1:]
    functions: list[FunctionBlock] = []
    position = 0
    while True:
        match = FUNCTION_HEADER_RE.search(text, position)
        if not match:
            break
        brace_open = text.find("{", match.start())
        if brace_open < 0:
            raise ValueError(f"could not find body open brace for function near offset {match.start()}")
        depth = 0
        index = brace_open
        while index < len(text):
            char = text[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
            index += 1
        else:
            raise ValueError(f"unterminated function body for {match.group('name')}")

        functions.append(
            FunctionBlock(
                index=len(functions),
                name=match.group("name"),
                return_type=" ".join(match.group("return_type").split()),
                signature=" ".join(match.group("signature").split()),
                start=match.start(),
                body_start=brace_open,
                end=end,
                source=text[match.start() : end],
            )
        )
        position = end
    return functions


def make_stub(function: FunctionBlock) -> str:
    return_type = function.return_type.strip()
    if return_type == "void":
        return_stmt = "return;"
    elif "bool" in return_type:
        return_stmt = "return false;"
    elif "float" in return_type or "double" in return_type:
        return_stmt = "return 0.0;"
    elif "string" in return_type:
        return_stmt = 'return "";'
    else:
        return_stmt = "return 0;"
    return f"{function.signature}\n{{\n    {return_stmt}\n}}"


def is_generated_stub(function: FunctionBlock) -> bool:
    body = function.source[function.source.find("{") + 1 : function.source.rfind("}")]
    normalized = " ".join(body.split())
    return normalized in {
        "return;",
        "return false;",
        "return 0;",
        'return "";',
        "return 0.0;",
    }


def build_variant_source(
    original_text: str,
    functions: list[FunctionBlock],
    active_indexes: set[int],
    keep_indexes: set[int],
) -> str:
    if not functions:
        return original_text
    parts: list[str] = []
    parts.append(original_text[: functions[0].start])
    for index, function in enumerate(functions):
        if index > 0:
            parts.append(original_text[functions[index - 1].end : function.start])
        if function.index not in active_indexes or function.index in keep_indexes:
            parts.append(function.source)
        else:
            parts.append(make_stub(function))
    parts.append(original_text[functions[-1].end :])
    return "".join(parts)


def read_text_fallback(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("real_compile_function_bisect", b"", 0, 1, f"unable to decode {path}")


def write_variant(path: Path, text: str, encoding: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding=encoding)


def run_verify(
    source_dir: Path,
    out_dir: Path,
    *,
    game_exe: Path,
    attempt_count: int,
    skip_build: bool,
) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        str(REPO_ROOT / "tools" / "real_compile_batch_verify.py"),
        "--source-dir",
        str(source_dir),
        "--out-dir",
        str(out_dir),
        "--game-exe",
        str(game_exe),
        "--attempt-count",
        str(attempt_count),
    ]
    if skip_build:
        command.append("--skip-build")
    return subprocess.run(
        command,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def emit_json(data: dict) -> None:
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate function-level split/stub variants and optionally real-compile them.")
    parser.add_argument("--source-file", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--game-exe", type=Path, default=DEFAULT_GAME_EXE)
    parser.add_argument("--attempt-count", type=int, default=1)
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--skip-verify", action="store_true")
    parser.add_argument("--output-encoding", help="encoding used for generated variant source files")
    parser.add_argument(
        "--keep-function",
        action="append",
        default=[],
        help="explicit function name to keep real while stubbing all other active functions; may be repeated",
    )
    args = parser.parse_args()

    source_file = args.source_file.resolve()
    out_dir = args.out_dir.resolve()
    game_exe = args.game_exe.resolve()
    if not source_file.exists():
        raise SystemExit(f"source file not found: {source_file}")
    if not args.skip_verify and not game_exe.exists():
        raise SystemExit(f"launch.exe not found: {game_exe}")

    output_encoding = args.output_encoding or ("gbk" if not args.skip_verify else "utf-8")
    text = read_text_fallback(source_file)
    functions = parse_function_blocks(text)
    if len(functions) < 2:
        raise SystemExit(f"expected at least 2 functions in {source_file}")

    active_functions = [function for function in functions if not is_generated_stub(function)]
    if len(active_functions) < 2:
        raise SystemExit(f"expected at least 2 non-stub functions in {source_file}")
    active_indexes = {function.index for function in active_functions}
    source_out_dir = out_dir / "source"
    metadata = {
        "source_file": str(source_file),
        "function_count": len(functions),
        "active_function_count": len(active_functions),
        "functions": [
            {
                "index": function.index,
                "name": function.name,
                "return_type": function.return_type,
                "signature": function.signature,
                "generated_stub": is_generated_stub(function),
            }
            for function in functions
        ],
        "variants": {},
    }

    if args.keep_function:
        requested_names = list(dict.fromkeys(args.keep_function))
        active_by_name = {function.name: function for function in active_functions}
        missing = [name for name in requested_names if name not in active_by_name]
        if missing:
            raise SystemExit(f"requested keep-function names not found among active functions: {', '.join(missing)}")
        keep_indexes = {active_by_name[name].index for name in requested_names}
        variant_name = f"{source_file.stem}_keep_selected.cs"
        variant_path = source_out_dir / variant_name
        write_variant(variant_path, build_variant_source(text, functions, active_indexes, keep_indexes), output_encoding)
        metadata["selected_keep_functions"] = requested_names
        metadata["variants"] = {
            "selected": {
                "file": str(variant_path),
                "real_functions": requested_names,
                "stubbed_functions": [function.name for function in active_functions if function.name not in requested_names],
            }
        }
    else:
        midpoint = len(active_functions) // 2
        first_keep = {function.index for function in active_functions[:midpoint]}
        second_keep = {function.index for function in active_functions[midpoint:]}
        first_path = source_out_dir / f"{source_file.stem}_first_half.cs"
        second_path = source_out_dir / f"{source_file.stem}_second_half.cs"
        write_variant(first_path, build_variant_source(text, functions, active_indexes, first_keep), output_encoding)
        write_variant(second_path, build_variant_source(text, functions, active_indexes, second_keep), output_encoding)
        metadata["midpoint"] = midpoint
        metadata["variants"] = {
            "first_half": {
                "file": str(first_path),
                "real_functions": [function.name for function in active_functions[:midpoint]],
                "stubbed_functions": [function.name for function in active_functions[midpoint:]],
            },
            "second_half": {
                "file": str(second_path),
                "real_functions": [function.name for function in active_functions[midpoint:]],
                "stubbed_functions": [function.name for function in active_functions[:midpoint]],
            },
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = out_dir / "metadata.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result: dict = {
        "metadata_file": str(metadata_path),
        "source_dir": str(source_out_dir),
        "verified": False,
    }
    if not args.skip_verify:
        verify_dir = out_dir / "verify"
        completed = run_verify(
            source_out_dir,
            verify_dir,
            game_exe=game_exe,
            attempt_count=max(1, args.attempt_count),
            skip_build=args.skip_build,
        )
        result.update(
            {
                "verified": True,
                "verify_returncode": completed.returncode,
                "verify_stdout": completed.stdout,
                "verify_stderr": completed.stderr,
                "verify_summary": str(verify_dir / "summary.json"),
            }
        )

    emit_json(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
