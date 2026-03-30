from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


ASCII_PATTERN = re.compile(rb"[\x20-\x7E]{4,}")
FUNC_RE = re.compile(r"^func\d+$")
EVENT_RE = re.compile(r"^ev_[A-Za-z0-9_]+$")
SCENE_LABEL_RE = re.compile(r"^(?:wall\d+|camWall\d*|entrance\d+|item\d+|sound\d+|tip\d+|title\d+|effect\d+|Jeffect\d+)$")
NPC_ID_RE = re.compile(r"^[A-Z]{2}\d{3}$")
PATH_PREFIXES = ("gamedata\\",)
GOB_KEY_PREFIXES = ("PAL4-GameObject", "PAL4_GameObject", "PAL4-GOMTask", "PAL4_GOMTask")
CAM_KEY_PREFIXES = ("SCLD_",)
NOISE_EXACT = {
    "PAL4-GameObject",
    "PAL4-GameObject-Parameters",
    "PAL4_GameObject-effect",
    "PAL4_GameObject-action",
    "PAL4_GameObject-getItem",
    "PAL4_GameObject-machine",
    "NPCINFO_Behavior",
    "NPCINFO_BufferCache",
    "NPCINFO_BufferCache_Attr",
    "NPCINFO_BufferCache_Attr_defaultAct",
    "ScriptCameraLocalDataCache",
    "SCLD_Extend",
}


@dataclass
class StringHit:
    offset: int
    text: str


@dataclass
class EventRecord:
    event_name: str
    script_function: str | None = None
    nearby_labels: list[str] = field(default_factory=list)
    start_offset: int = 0
    end_offset: int = 0


@dataclass
class GameObjectRecord:
    object_name: str | None
    resource_path: str
    script_functions: list[str] = field(default_factory=list)
    config_keys: list[str] = field(default_factory=list)
    literal_strings: list[str] = field(default_factory=list)
    start_offset: int = 0
    end_offset: int = 0


@dataclass
class NpcRecord:
    npc_id: str
    behavior_keys: list[str] = field(default_factory=list)
    default_actions: list[str] = field(default_factory=list)


def extract_ascii_strings(data: bytes) -> list[StringHit]:
    return [
        StringHit(offset=m.start(), text=m.group().decode("ascii", "ignore"))
        for m in ASCII_PATTERN.finditer(data)
    ]


def dedupe_keep_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


def parse_evf(path: Path) -> dict:
    hits = extract_ascii_strings(path.read_bytes())
    interesting = [
        hit
        for hit in hits
        if EVENT_RE.match(hit.text) or FUNC_RE.match(hit.text) or SCENE_LABEL_RE.match(hit.text)
    ]
    records: list[EventRecord] = []
    current: EventRecord | None = None
    for idx, hit in enumerate(interesting):
        next_offset = interesting[idx + 1].offset if idx + 1 < len(interesting) else len(path.read_bytes())
        if EVENT_RE.match(hit.text):
            if current:
                current.end_offset = hit.offset
                records.append(current)
            current = EventRecord(event_name=hit.text, start_offset=hit.offset, end_offset=next_offset)
            continue
        if current is None:
            continue
        if FUNC_RE.match(hit.text) and current.script_function is None:
            current.script_function = hit.text
        elif SCENE_LABEL_RE.match(hit.text):
            current.nearby_labels.append(hit.text)
        current.end_offset = next_offset
    if current:
        records.append(current)
    return {
        "asset_path": str(path),
        "event_records": [
            {
                "event_name": record.event_name,
                "script_function": record.script_function,
                "nearby_labels": dedupe_keep_order(record.nearby_labels),
                "start_offset": record.start_offset,
                "end_offset": record.end_offset,
            }
            for record in records
        ],
    }


def is_candidate_object_name(text: str) -> bool:
    if text in NOISE_EXACT:
        return False
    if text.startswith(PATH_PREFIXES):
        return False
    if text.startswith(GOB_KEY_PREFIXES):
        return False
    if FUNC_RE.match(text):
        return False
    return bool(SCENE_LABEL_RE.match(text) or re.match(r"^[A-Za-z][A-Za-z0-9_]{2,}$", text))


def parse_gob(path: Path) -> dict:
    hits = extract_ascii_strings(path.read_bytes())
    path_indices = [idx for idx, hit in enumerate(hits) if hit.text.startswith(PATH_PREFIXES)]
    records: list[GameObjectRecord] = []
    for pos, hit_idx in enumerate(path_indices):
        start_hit = hits[hit_idx]
        next_hit_idx = path_indices[pos + 1] if pos + 1 < len(path_indices) else len(hits)
        window = hits[hit_idx:next_hit_idx]
        prev_text = hits[hit_idx - 1].text if hit_idx > 0 else None
        object_name = prev_text if prev_text and is_candidate_object_name(prev_text) else None
        record = GameObjectRecord(
            object_name=object_name,
            resource_path=start_hit.text,
            start_offset=start_hit.offset,
            end_offset=hits[next_hit_idx].offset if next_hit_idx < len(hits) else len(path.read_bytes()),
        )
        for item in window[1:]:
            text = item.text
            if FUNC_RE.match(text):
                record.script_functions.append(text)
            elif text.startswith(GOB_KEY_PREFIXES):
                record.config_keys.append(text)
            elif (
                text not in NOISE_EXACT
                and not text.startswith(PATH_PREFIXES)
                and not re.fullmatch(r"[@A-Za-z0-9\\'`~!#$%^&*()+,./:;<=>?\\[\\]{}|-]{4,}", text) is None
            ):
                if text.startswith("PAL4"):
                    continue
                if FUNC_RE.match(text):
                    continue
                record.literal_strings.append(text)
        record.script_functions = dedupe_keep_order(record.script_functions)
        record.config_keys = dedupe_keep_order(record.config_keys)
        filtered_literals = []
        for text in record.literal_strings:
            if text in NOISE_EXACT:
                continue
            if text.startswith(PATH_PREFIXES):
                continue
            if text.startswith(GOB_KEY_PREFIXES):
                continue
            filtered_literals.append(text)
        record.literal_strings = dedupe_keep_order(filtered_literals)
        records.append(record)
    return {
        "asset_path": str(path),
        "game_objects": [
            {
                "object_name": record.object_name,
                "resource_path": record.resource_path,
                "script_functions": record.script_functions,
                "config_keys": record.config_keys,
                "literal_strings": record.literal_strings[:12],
                "start_offset": record.start_offset,
                "end_offset": record.end_offset,
            }
            for record in records
        ],
    }


def parse_npc(path: Path) -> dict:
    hits = extract_ascii_strings(path.read_bytes())
    records: list[NpcRecord] = []
    current: NpcRecord | None = None
    for hit in hits:
        text = hit.text
        if NPC_ID_RE.match(text):
            if current:
                records.append(current)
            current = NpcRecord(npc_id=text)
            continue
        if current is None:
            continue
        if text.startswith("NPCINFO_"):
            current.behavior_keys.append(text)
        elif re.match(r"^[A-Z]\d{2}$", text):
            current.default_actions.append(text)
    if current:
        records.append(current)
    return {
        "asset_path": str(path),
        "npcs": [
            {
                "npc_id": record.npc_id,
                "behavior_keys": dedupe_keep_order(record.behavior_keys),
                "default_actions": dedupe_keep_order(record.default_actions),
            }
            for record in records
        ],
    }


def parse_cam(path: Path) -> dict:
    hits = extract_ascii_strings(path.read_bytes())
    cache_keys = [hit.text for hit in hits if hit.text == "ScriptCameraLocalDataCache" or hit.text.startswith(CAM_KEY_PREFIXES)]
    return {
        "asset_path": str(path),
        "camera_keys": dedupe_keep_order(cache_keys),
    }


def render_markdown(summary: dict) -> str:
    lines = ["# Scene Asset Links", ""]
    evf = summary["evf"]
    lines.append("## Event Volumes")
    for record in evf["event_records"]:
        nearby = ", ".join(record["nearby_labels"]) if record["nearby_labels"] else "-"
        lines.append(
            f"- `{record['event_name']}` -> `{record['script_function'] or 'UNKNOWN'}` "
            f"(nearby: {nearby}; offsets: 0x{record['start_offset']:X}-0x{record['end_offset']:X})"
        )
    lines.append("")
    gob = summary["gob"]
    lines.append("## Game Objects")
    for record in gob["game_objects"]:
        name = record["object_name"] or "(unnamed)"
        funcs = ", ".join(record["script_functions"]) if record["script_functions"] else "-"
        keys = ", ".join(record["config_keys"][:8]) if record["config_keys"] else "-"
        lines.append(f"- `{name}` @ `{record['resource_path']}`")
        lines.append(f"  script_functions: {funcs}")
        lines.append(f"  config_keys: {keys}")
    lines.append("")
    npc = summary["npc"]
    lines.append("## NPC Info")
    for record in npc["npcs"]:
        acts = ", ".join(record["default_actions"]) if record["default_actions"] else "-"
        keys = ", ".join(record["behavior_keys"]) if record["behavior_keys"] else "-"
        lines.append(f"- `{record['npc_id']}` default_actions: {acts}; keys: {keys}")
    lines.append("")
    cam = summary["cam"]
    lines.append("## Camera Cache")
    lines.append(f"- keys: {', '.join(cam['camera_keys'])}")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract script-related links from PAL4 scene assets.")
    parser.add_argument("scene_dir", type=Path, help="Directory containing Q01.evf / GameObjs.gob / npcInfo.npc / MC001.cam style files")
    parser.add_argument("--output-dir", type=Path, default=Path(".test_tmp/scene_asset_extract"))
    args = parser.parse_args()

    scene_dir = args.scene_dir
    output_dir = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    summary = {
        "scene_dir": str(scene_dir),
        "evf": parse_evf(scene_dir / f"{scene_dir.name}.evf"),
        "gob": parse_gob(scene_dir / "GameObjs.gob"),
        "npc": parse_npc(scene_dir / "npcInfo.npc"),
        "cam": parse_cam(scene_dir / "MC001.cam"),
    }

    json_path = output_dir / f"{scene_dir.name}.scene_links.json"
    md_path = output_dir / f"{scene_dir.name}.scene_links.md"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(summary), encoding="utf-8")
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")


if __name__ == "__main__":
    main()
