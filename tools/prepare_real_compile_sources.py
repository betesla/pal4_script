from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.real_compile_function_bisect import FunctionBlock, parse_function_blocks
from tools.script_condition_rewrites import rewrite_script_bool_condition_text


KNOWN_SUFFIXES = (
    ".structured.cs",
    ".near.cs",
    ".outline.md",
    ".cfg.md",
    ".stateflow.md",
    ".approx.cs",
    ".cs",
)

DEFAULT_STAGING_OVERRIDES = REPO_ROOT / "spec" / "compile_back_staging_overrides.json"

GITALK_LINE_RE = re.compile(r"(?m)^[ \t]*giTalk\(.*$")
GITALK_LITERAL_LINE_RE = re.compile(
    r'(?m)^(?P<indent>[ \t]*)giTalk\("(?P<text>(?:[^"\\]|\\.)*)",\s*"(?P<voice>(?:[^"\\]|\\.)*)"\);(?:\s*//.*)?$'
)

def read_text_fallback(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("prepare_real_compile_sources", b"", 0, 1, f"unable to decode {path}")


def normalize_output_name(path: Path) -> str:
    name = path.name
    for suffix in KNOWN_SUFFIXES:
        if name.endswith(suffix):
            base = name[: -len(suffix)]
            return f"{base}.cs"
    return f"{path.stem}.cs"


def normalize_output_stem(path: Path) -> str:
    return normalize_output_name(path)[: -len(".cs")]


def encoded_len(text: str, encoding: str) -> int:
    return len(text.encode(encoding))


def split_talk_heavy_segment(segment: str, encoding: str, talk_threshold: int, max_bytes: int) -> list[str]:
    talk_matches = list(GITALK_LINE_RE.finditer(segment))
    if len(talk_matches) < 2:
        return [segment]
    if len(talk_matches) < talk_threshold and encoded_len(segment, encoding) <= max_bytes:
        return [segment]

    cut_match = talk_matches[len(talk_matches) // 2]
    cut_pos = segment.rfind("\n", 0, cut_match.start())
    if cut_pos < 0:
        return [segment]

    prefix = segment[:cut_pos].rstrip("\r\n")
    suffix = segment[cut_pos + 1 :].lstrip("\r\n")
    if not prefix.strip() or not suffix.strip():
        return [segment]

    return (
        split_talk_heavy_segment(prefix, encoding, talk_threshold, max_bytes)
        + split_talk_heavy_segment(suffix, encoding, talk_threshold, max_bytes)
    )


def unique_helper_name(base_name: str, existing_names: set[str], part_index: int) -> str:
    candidate = f"{base_name}_part{part_index}"
    suffix = 2
    while candidate in existing_names:
        candidate = f"{base_name}_part{part_index}_{suffix}"
        suffix += 1
    existing_names.add(candidate)
    return candidate


def unique_named_helper(base_name: str, suffix_name: str, existing_names: set[str]) -> str:
    candidate = f"{base_name}_{suffix_name}"
    suffix = 2
    while candidate in existing_names:
        candidate = f"{base_name}_{suffix_name}_{suffix}"
        suffix += 1
    existing_names.add(candidate)
    return candidate


def transform_literal_gitalk_calls(
    function: FunctionBlock,
    existing_names: set[str],
    min_talk_count: int,
) -> tuple[str, list[str]]:
    body_start = function.source.find("{")
    body_end = function.source.rfind("}")
    if body_start < 0 or body_end < 0 or body_end <= body_start:
        return function.source, []

    body_segment = function.source[body_start + 1 : body_end]
    matches = list(GITALK_LITERAL_LINE_RE.finditer(body_segment))
    if len(matches) < min_talk_count:
        return function.source, []

    helper_names: list[str] = []
    rebuilt_body_parts: list[str] = []
    cursor = 0
    helper_blocks: list[str] = []
    for index, match in enumerate(matches, 1):
        helper_name = unique_helper_name(function.name, existing_names, index)
        helper_names.append(helper_name)
        rebuilt_body_parts.append(body_segment[cursor : match.start()])
        indent = match.group("indent")
        rebuilt_body_parts.append(f"{indent}{helper_name}();\n")
        helper_blocks.append(
            f"void {helper_name}()\n{{\n"
            f"    giTalk(\"{match.group('text')}\", \"{match.group('voice')}\");\n"
            f"}}\n"
        )
        cursor = match.end()
        if cursor < len(body_segment) and body_segment[cursor] == "\n":
            cursor += 1
    rebuilt_body_parts.append(body_segment[cursor:])

    rewritten = (
        f"{function.signature}\n{{\n"
        + "".join(rebuilt_body_parts).rstrip("\n")
        + "\n}\n\n"
        + "\n".join(helper_blocks)
    )
    return rewritten, helper_names


def transform_all_gitalks_to_single_helper(
    function: FunctionBlock,
    existing_names: set[str],
    min_talk_count: int,
) -> tuple[str, list[str]]:
    body_start = function.source.find("{")
    body_end = function.source.rfind("}")
    if body_start < 0 or body_end < 0 or body_end <= body_start:
        return function.source, []

    body_segment = function.source[body_start + 1 : body_end]
    matches = list(GITALK_LITERAL_LINE_RE.finditer(body_segment))
    if len(matches) < min_talk_count:
        return function.source, []

    helper_name = unique_named_helper(function.name, "dialogs", existing_names)
    rebuilt_body_parts: list[str] = []
    helper_lines: list[str] = []
    cursor = 0
    inserted = False
    for match in matches:
        rebuilt_body_parts.append(body_segment[cursor : match.start()])
        if not inserted:
            rebuilt_body_parts.append(f"{match.group('indent')}{helper_name}();\n")
            inserted = True
        helper_lines.append(f'    giTalk("{match.group("text")}", "{match.group("voice")}");')
        cursor = match.end()
        if cursor < len(body_segment) and body_segment[cursor] == "\n":
            cursor += 1
    rebuilt_body_parts.append(body_segment[cursor:])

    rewritten = (
        f"{function.signature}\n{{\n"
        + "".join(rebuilt_body_parts).rstrip("\n")
        + "\n}\n\n"
        + f"void {helper_name}()\n{{\n"
        + "\n".join(helper_lines)
        + "\n}\n"
    )
    return rewritten, [helper_name]


def render_body_with_helper_call(body_segment: str, helper_name: str | None) -> str:
    body_core = body_segment.strip("\r\n")
    lines: list[str] = []
    if body_core:
        lines.append(body_core)
    if helper_name is not None:
        lines.append(f"    {helper_name}();")
    if not lines:
        return ""
    return "\n".join(lines) + "\n"


def transform_talk_heavy_function(
    function: FunctionBlock,
    encoding: str,
    talk_threshold: int,
    max_bytes: int,
    existing_names: set[str],
) -> tuple[str, list[str]]:
    if function.return_type.strip() != "void":
        return function.source, []

    body_start = function.source.find("{")
    body_end = function.source.rfind("}")
    if body_start < 0 or body_end < 0 or body_end <= body_start:
        return function.source, []

    body_segment = function.source[body_start + 1 : body_end]
    split_segments = split_talk_heavy_segment(body_segment, encoding, talk_threshold, max_bytes)
    if len(split_segments) <= 1:
        return function.source, []

    helper_names = [
        unique_helper_name(function.name, existing_names, index)
        for index in range(2, len(split_segments) + 1)
    ]

    rendered_parts = [f"{function.signature}\n{{\n"]
    rendered_parts.append(render_body_with_helper_call(split_segments[0], helper_names[0] if helper_names else None))
    rendered_parts.append("}\n")

    for index, helper_name in enumerate(helper_names):
        next_helper = helper_names[index + 1] if index + 1 < len(helper_names) else None
        rendered_parts.append("\n")
        rendered_parts.append(f"void {helper_name}()\n{{\n")
        rendered_parts.append(render_body_with_helper_call(split_segments[index + 1], next_helper))
        rendered_parts.append("}\n")

    return "".join(rendered_parts), helper_names

def apply_compile_back_transforms(
    text: str,
    encoding: str,
    talk_threshold: int,
    max_bytes: int,
    extract_gitalk_threshold: int,
) -> tuple[str, dict[str, list[str]], dict[str, int]]:
    rewritten_text, rewrite_stats = rewrite_script_bool_condition_text(text)
    text = rewritten_text
    functions = parse_function_blocks(text)
    if not functions:
        return text, {}, rewrite_stats

    existing_names = {function.name for function in functions}
    transformed: list[str] = []
    helper_map: dict[str, list[str]] = {}
    cursor = 0
    for function in functions:
        transformed.append(text[cursor : function.start])
        body_start = function.source.find("{")
        body_end = function.source.rfind("}")
        talk_count = 0
        if body_start >= 0 and body_end > body_start:
            talk_count = len(GITALK_LITERAL_LINE_RE.findall(function.source[body_start + 1 : body_end]))

        helper_names: list[str] = []
        if talk_count >= max(1, extract_gitalk_threshold) and talk_count < talk_threshold:
            rewritten, helper_names = transform_literal_gitalk_calls(
                function,
                existing_names,
                max(1, extract_gitalk_threshold),
            )
        else:
            rewritten, helper_names = transform_talk_heavy_function(
                function,
                encoding,
                talk_threshold,
                max_bytes,
                existing_names,
            )
        transformed.append(rewritten)
        if helper_names:
            helper_map.setdefault(function.name, []).extend(helper_names)
        cursor = function.end
    transformed.append(text[cursor:])
    return "".join(transformed), helper_map, rewrite_stats


def load_staging_overrides(path: Path | None) -> dict[str, object]:
    if path is None or not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_module_transform_settings(
    module_name: str,
    args: argparse.Namespace,
    overrides: dict[str, object],
) -> tuple[int, int, int]:
    default_settings = overrides.get("default", {}) if isinstance(overrides, dict) else {}
    module_settings = {}
    modules = overrides.get("modules", {}) if isinstance(overrides, dict) else {}
    if isinstance(modules, dict):
        module_settings = modules.get(module_name, {}) or {}

    def pick(key: str, fallback: int) -> int:
        if getattr(args, key) is not None:
            return int(getattr(args, key))
        if isinstance(module_settings, dict) and key in module_settings:
            return int(module_settings[key])
        if isinstance(default_settings, dict) and key in default_settings:
            return int(default_settings[key])
        return fallback

    return (
        pick("talk_helper_threshold", 10**9),
        pick("talk_helper_max_bytes", 10**9),
        pick("extract_gitalk_threshold", 10**9),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare PAL4 real-compile source files with normalized module names and target encoding.")
    parser.add_argument("--source-dir", type=Path, required=True, help="directory containing generated source files")
    parser.add_argument("--out-dir", type=Path, required=True, help="directory to write normalized compile-ready sources")
    parser.add_argument("--pattern", default="*.cs", help="glob pattern for source files")
    parser.add_argument("--encoding", default="gbk", help="output file encoding for compile-ready sources")
    parser.add_argument("--overrides", type=Path, help="optional JSON file describing per-module staging transforms")
    parser.add_argument("--talk-helper-threshold", type=int, help="override minimum giTalk line count before whole-function helper splitting is considered")
    parser.add_argument("--talk-helper-max-bytes", type=int, help="override maximum encoded body size before helper splitting is forced")
    parser.add_argument("--extract-gitalk-threshold", type=int, help="override minimum giTalk line count before literal giTalk calls are extracted into a single dialog helper")
    args = parser.parse_args()

    source_dir = args.source_dir.resolve()
    out_dir = args.out_dir.resolve()
    if not source_dir.exists():
        raise SystemExit(f"source dir not found: {source_dir}")

    files = sorted(path for path in source_dir.glob(args.pattern) if path.is_file())
    if not files:
        raise SystemExit(f"no source files matched {args.pattern} under {source_dir}")

    overrides_path = args.overrides.resolve() if args.overrides else DEFAULT_STAGING_OVERRIDES
    overrides = load_staging_overrides(overrides_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    for source_path in files:
        target_name = normalize_output_name(source_path)
        target_path = out_dir / target_name
        text = read_text_fallback(source_path)
        module_name = normalize_output_stem(source_path)
        talk_helper_threshold, talk_helper_max_bytes, extract_gitalk_threshold = resolve_module_transform_settings(
            module_name,
            args,
            overrides,
        )
        transformed_text, helper_map, rewrite_stats = apply_compile_back_transforms(
            text,
            args.encoding,
            max(2, talk_helper_threshold),
            max(256, talk_helper_max_bytes),
            max(1, extract_gitalk_threshold),
        )
        target_path.write_text(transformed_text, encoding=args.encoding)
        rows.append(
            {
                "input": str(source_path),
                "output": str(target_path),
                "encoding": args.encoding,
                "module_name": module_name,
                "resolved_thresholds": {
                    "talk_helper_threshold": talk_helper_threshold,
                    "talk_helper_max_bytes": talk_helper_max_bytes,
                    "extract_gitalk_threshold": extract_gitalk_threshold,
                },
                "rewrite_stats": rewrite_stats,
                "helper_split_functions": helper_map,
            }
        )

    summary_path = out_dir / "SUMMARY.json"
    summary_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out_dir)
    print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
