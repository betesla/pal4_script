from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.decompile_csb import NativeSemantics, NativeSignature, complete_native_semantics

DEFAULT_SIGNATURES = REPO_ROOT / "spec" / "native_api_signatures.json"
DEFAULT_SEMANTICS = REPO_ROOT / "spec" / "native_api_semantics.json"
DEFAULT_GLOBALS = REPO_ROOT / "spec" / "global_variable_names.json"
DEFAULT_OUTPUT = REPO_ROOT / ".tested" / "pal4_script_api.h"

VALID_IDENT_RE = re.compile(r"^[A-Za-z_]\w*$")
TRAILING_IDENT_RE = re.compile(r"([A-Za-z_]\w*)\s*$")
GI_PREFIX = "gi"
TYPE_KEYWORDS = {"void", "bool", "int", "float", "double", "string"}

NOTE_NAME_RULES: list[tuple[str, str]] = [
    ("地图或关卡包名", "module_name"),
    ("场景名", "scene_name"),
    ("子区域或入口名", "area_name"),
    ("世界地图地点名", "map_node"),
    ("按钮可见性状态值", "state"),
    ("背景音乐资源名", "music_name"),
    ("BGM 区域名", "area_name"),
    ("区域标识字符串", "area_name"),
    ("镜头序列名", "sequence_name"),
    ("镜头资源或路径名", "camera_path"),
    ("视频资源名", "movie_name"),
    ("头像资源名", "portrait_name"),
    ("对白文本", "text"),
    ("语音或文本编号", "voice_id"),
    ("事件触发体名", "event_volume_name"),
    ("场景对象名", "object_name"),
    ("游戏对象名", "gob_name"),
    ("NPC 名称或编号", "npc_id"),
    ("目标 NPC 名称或编号", "target_npc_id"),
    ("玩家编号", "player_id"),
    ("领队玩家编号", "leader_player_id"),
    ("角色编号 A", "player_a"),
    ("角色编号 B", "player_b"),
    ("商店编号", "shop_id"),
    ("交易附加信息或业务脚本名", "trade_context"),
    ("回调函数名", "callback_name"),
    ("计时器保存数据", "timer_save_data"),
    ("特效资源名", "effect_name"),
    ("特效附加整型参数", "effect_arg"),
    ("音效资源名", "sound_name"),
    ("CG 特效编号", "cg_effect_id"),
    ("动作名", "action_name"),
    ("动作附加整型参数", "action_arg"),
    ("表情状态名", "emotion_name"),
    ("选项文本", "item_text"),
    ("默认选项索引", "default_index"),
    ("对话框文本", "dialog_text"),
    ("任务对话文本", "quest_text"),
    ("战斗配置或战斗脚本名", "combat_name"),
    ("战斗背景音乐资源名", "combat_music_name"),
    ("战斗镜头配置名", "camera_config"),
    ("物品或属性编号", "property_id"),
    ("装备编号", "equip_id"),
    ("怪物编号", "monster_id"),
    ("需求数量", "required_count"),
    ("数量变化值", "delta_count"),
    ("最小值", "min_value"),
    ("最大值", "max_value"),
    ("提示文本", "hint_text"),
    ("过场动画标志值", "movie_flag"),
    ("朝向角度", "angle"),
    ("方向角度", "direction"),
    ("偏航角 Y", "yaw"),
    ("俯仰角 P", "pitch"),
    ("滚转角 R", "roll"),
    ("距离 D", "distance"),
    ("目标 X 坐标", "target_x"),
    ("目标 Y 坐标", "target_y"),
    ("目标 Z 坐标", "target_z"),
    ("持续时长", "duration"),
    ("等待秒数", "seconds"),
    ("是否显示头像", "show_portrait"),
    ("是否可见", "visible"),
    ("是否隐藏", "hidden"),
    ("是否启用自动跟随", "enabled"),
    ("是否启用相机碰撞", "enabled"),
    ("是否启用距离优化", "enabled"),
    ("是否立即切换", "immediate"),
    ("是否显示获得提示", "show_gain_hint"),
    ("是否显示失去提示", "show_loss_hint"),
    ("是否显示入队提示", "show_join_hint"),
    ("是否显示离队提示", "show_leave_hint"),
    ("是否启用", "enabled"),
    ("主开关布尔值", "enabled"),
    ("附加布尔控制标志1", "flag1"),
    ("附加布尔控制标志2", "flag2"),
    ("附加布尔控制标志", "flag"),
    ("附加整型参数1", "value1"),
    ("附加整型参数2", "value2"),
    ("附加整型参数", "value"),
    ("附加浮点参数1", "value1"),
    ("附加浮点参数2", "value2"),
    ("附加浮点参数", "value"),
]


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def extract_param_name(raw: str, index: int) -> str:
    match = TRAILING_IDENT_RE.search(raw.strip())
    if match:
        candidate = match.group(1)
        if (
            candidate not in {"in", "out", "inout"}
            and candidate not in TYPE_KEYWORDS
            and VALID_IDENT_RE.match(candidate)
        ):
            return candidate
    return f"arg{index}"


def normalize_identifier(text: str) -> str:
    candidate = re.sub(r"[^A-Za-z0-9_]+", "_", text.strip())
    candidate = re.sub(r"_+", "_", candidate).strip("_")
    if not candidate:
        return "value"
    if candidate[0].isdigit():
        candidate = f"value_{candidate}"
    return candidate.lower()


def name_from_note(note: str, param_type: str, index: int) -> str:
    for pattern, name in NOTE_NAME_RULES:
        if pattern in note:
            return name
    if param_type == "bool":
        return "flag" if index == 0 else f"flag{index + 1}"
    if param_type == "float":
        return "value" if index == 0 else f"value{index + 1}"
    if param_type == "int":
        return "value" if index == 0 else f"value{index + 1}"
    if param_type == "string":
        return "text" if index == 0 else f"text{index + 1}"
    return f"arg{index}"


def choose_param_name(
    raw: str,
    param_type: str,
    note: str | None,
    index: int,
    used_names: set[str],
) -> str:
    raw_candidate = extract_param_name(raw, index)
    candidate = raw_candidate
    if raw_candidate == f"arg{index}" and note:
        candidate = name_from_note(note, param_type, index)
    candidate = normalize_identifier(candidate)
    if candidate in {"arg", "value"} and note:
        candidate = normalize_identifier(name_from_note(note, param_type, index))
    if not VALID_IDENT_RE.match(candidate):
        candidate = f"arg{index}"
    original = candidate
    suffix = 2
    while candidate in used_names:
        candidate = f"{original}_{suffix}"
        suffix += 1
    used_names.add(candidate)
    return candidate


def choose_explicit_param_name(
    explicit_name: str | None,
    raw: str,
    param_type: str,
    note: str | None,
    index: int,
    used_names: set[str],
) -> str:
    if explicit_name:
        candidate = normalize_identifier(explicit_name)
        if not VALID_IDENT_RE.match(candidate):
            candidate = ""
        if candidate:
            original = candidate
            suffix = 2
            while candidate in used_names:
                candidate = f"{original}_{suffix}"
                suffix += 1
            used_names.add(candidate)
            return candidate
    return choose_param_name(raw, param_type, note, index, used_names)


def normalize_type(type_name: str) -> str:
    normalized = type_name.strip()
    if normalized in {"void", "bool", "int", "float", "double", "string"}:
        return normalized
    raise ValueError(f"unsupported script type for header generation: {type_name}")


def build_signature_map(signatures: list[dict[str, object]]) -> dict[int, NativeSignature]:
    result: dict[int, NativeSignature] = {}
    for entry in signatures:
        api_id = entry.get("script_func_id")
        if api_id is None:
            continue
        result[int(api_id)] = NativeSignature(
            api_id=int(api_id),
            api_name=str(entry["api_name"]),
            signature=str(entry["signature"]),
            return_type=str(entry["return_type"]),
            param_types=[str(item["type"]) for item in entry.get("params", []) if isinstance(item, dict)],
        )
    return result


def build_semantics_map(semantics: list[dict[str, object]]) -> dict[str, NativeSemantics]:
    result: dict[str, NativeSemantics] = {}
    for entry in semantics:
        api_name = entry.get("api_name")
        summary = entry.get("summary")
        if not isinstance(api_name, str) or not isinstance(summary, str):
            continue
        result[api_name] = NativeSemantics(
            api_name=api_name,
            summary=summary,
            param_notes=[str(item) for item in entry.get("param_notes", []) if isinstance(item, str)],
            param_names=[str(item) for item in entry.get("param_names", []) if isinstance(item, str)],
            source=str(entry.get("source", "unknown")),
            confidence=str(entry.get("confidence", "unknown")),
        )
    return result


def render_global_declarations(global_entries: list[dict[str, object]]) -> list[str]:
    rendered: list[str] = []
    ordered = sorted(
        (entry for entry in global_entries if isinstance(entry, dict) and "name" in entry),
        key=lambda entry: int(entry.get("index", 0)),
        reverse=True,
    )
    for entry in ordered:
        declaration = str(entry.get("declaration", "")).strip()
        if not declaration:
            continue
        parts = declaration.split()
        if len(parts) != 2:
            raise ValueError(f"unsupported global declaration format: {declaration}")
        type_name, var_name = parts
        type_name = normalize_type(type_name)
        if not VALID_IDENT_RE.match(var_name):
            raise ValueError(f"unsupported global variable name: {var_name}")

        index = entry.get("index")
        address = str(entry.get("address", "")).strip()
        init_function = str(entry.get("init_function", "")).strip()

        meta_parts: list[str] = []
        if index is not None:
            meta_parts.append(f"index={index}")
        if address:
            meta_parts.append(f"addr={address}")
        if init_function:
            meta_parts.append(f"init={init_function}")
        if meta_parts:
            rendered.append(f"// {'; '.join(meta_parts)}")
        rendered.append(f"extern {type_name} {var_name};")
        rendered.append("")
    return rendered


def render_header(
    signatures: list[dict[str, object]],
    semantics_by_name: dict[str, NativeSemantics],
    global_entries: list[dict[str, object]],
) -> str:
    gi_entries = sorted(
        (entry for entry in signatures if str(entry.get("api_name", "")).startswith(GI_PREFIX)),
        key=lambda entry: str(entry["api_name"]).lower(),
    )

    lines: list[str] = [
        "#ifndef PAL4_SCRIPT_API_H",
        "#define PAL4_SCRIPT_API_H",
        "",
        "// Generated for editor navigation/completion against reconstructed PAL4 scripts.",
        "// Source of truth: spec/native_api_signatures.json and spec/native_api_semantics.json.",
        "// This header is for tooling only; it is not part of the original game build.",
        "",
        "#ifndef __cplusplus",
        "typedef int bool;",
        "#ifndef true",
        "#define true 1",
        "#endif",
        "#ifndef false",
        "#define false 0",
        "#endif",
        "#endif",
        "",
        "typedef const char* string;",
        "",
    ]

    global_lines = render_global_declarations(global_entries)
    if global_lines:
        lines.extend(
            [
                "// Script global variables recovered from registration order.",
                "",
            ]
        )
        lines.extend(global_lines)

    for entry in gi_entries:
        api_name = str(entry["api_name"])
        return_type = normalize_type(str(entry["return_type"]))
        params = entry.get("params", [])
        semantics = semantics_by_name.get(api_name)
        summary = semantics.summary.strip() if semantics is not None else ""
        param_notes = semantics.param_notes if semantics is not None else []
        explicit_param_names = semantics.param_names if semantics is not None else []

        if summary:
            lines.append(f"// {api_name}: {summary}")
        if semantics is not None:
            lines.append(f"// source: {semantics.source}; confidence: {semantics.confidence}")
        used_names: set[str] = set()
        param_names: list[str] = []
        for index, param in enumerate(params):
            param_type = normalize_type(str(param["type"]))
            note = str(param_notes[index]).strip() if index < len(param_notes) else None
            explicit_name = (
                str(explicit_param_names[index]).strip()
                if index < len(explicit_param_names) and str(explicit_param_names[index]).strip()
                else None
            )
            param_names.append(
                choose_explicit_param_name(
                    explicit_name,
                    str(param.get("raw", "")),
                    param_type,
                    note,
                    index,
                    used_names,
                )
            )
        if isinstance(param_notes, list) and param_notes:
            rendered_notes = "; ".join(
                f"{param_names[index]}={note}"
                for index, (param, note) in enumerate(zip(params, param_notes))
                if str(note).strip()
            )
            if rendered_notes:
                lines.append(f"// params: {rendered_notes}")

        rendered_params: list[str] = []
        for index, param in enumerate(params):
            param_type = normalize_type(str(param["type"]))
            param_name = param_names[index] if index < len(param_names) else f"arg{index}"
            rendered_params.append(f"{param_type} {param_name}")

        param_list = ", ".join(rendered_params) if rendered_params else "void"
        lines.append(f"{return_type} {api_name}({param_list});")
        lines.append("")

    if lines[-1] != "":
        lines.append("")
    lines.append("#endif")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a C-style helper header for PAL4 gi* script APIs.")
    parser.add_argument("--signatures", type=Path, default=DEFAULT_SIGNATURES)
    parser.add_argument("--semantics", type=Path, default=DEFAULT_SEMANTICS)
    parser.add_argument("--globals", type=Path, default=DEFAULT_GLOBALS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    signatures_path = args.signatures.resolve()
    semantics_path = args.semantics.resolve()
    globals_path = args.globals.resolve()
    out_path = args.out.resolve()

    if not signatures_path.exists():
        raise SystemExit(f"signatures file not found: {signatures_path}")
    if not semantics_path.exists():
        raise SystemExit(f"semantics file not found: {semantics_path}")
    if not globals_path.exists():
        raise SystemExit(f"globals file not found: {globals_path}")

    signatures_obj = load_json(signatures_path)
    semantics_obj = load_json(semantics_path)
    globals_obj = load_json(globals_path)
    if not isinstance(signatures_obj, list):
        raise SystemExit("signature spec must be a JSON array")
    if not isinstance(semantics_obj, list):
        raise SystemExit("semantics spec must be a JSON array")
    if not isinstance(globals_obj, list):
        raise SystemExit("global variable spec must be a JSON array")

    semantics_by_name = complete_native_semantics(
        build_semantics_map([entry for entry in semantics_obj if isinstance(entry, dict)]),
        build_signature_map([entry for entry in signatures_obj if isinstance(entry, dict)]),
    )
    text = render_header(
        [entry for entry in signatures_obj if isinstance(entry, dict)],
        semantics_by_name,
        [entry for entry in globals_obj if isinstance(entry, dict)],
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    print(out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
