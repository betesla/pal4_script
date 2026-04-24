param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$sampleRoot = "I:\PAL4\projects\GodotGame\decompressedData\scenedata"
if (!(Test-Path $sampleRoot)) {
    throw "external scene sample root missing: $sampleRoot"
}

$script = @'
import json
import sys
from pathlib import Path

repo_root = Path(sys.argv[1])
sample_root = Path(sys.argv[2])
sys.path.insert(0, str(repo_root))

from tools.extract_scene_asset_links import parse_evf


def find_record(path: Path, event_name: str):
    info = parse_evf(path)
    for record in info["event_records"]:
        if record["event_name"] == event_name:
            return record
    raise AssertionError(f"{event_name} missing from {path}")


checks = [
    {
        "path": sample_root / "M03" / "1" / "1.evf",
        "event_name": "leaping_area0",
        "expect": {
            "type0": 1,
            "field1": 2,
            "record_kind": "non_script_field1_2",
            "geometry_builder": "generate_geometry2",
            "handler_label": "actor_control_toggle_handler",
            "script_function": "",
            "post_clump_reported_overrun": 32,
            "post_clump_total_chunk_overrun": 44,
            "post_clump_atomic_visible_total": 112,
            "post_clump_extension_visible_total": 72,
        },
    },
    {
        "path": sample_root / "Q06" / "Q06Q" / "Q06Q.evf",
        "event_name": "ignwall01",
        "expect": {
            "type0": 1,
            "field1": 3,
            "record_kind": "non_script_field1_3",
            "geometry_builder": "generate_geometry2",
            "handler_label": "movement_adapter_toggle_handler",
            "script_function": "",
            "post_clump_reported_overrun": 32,
            "post_clump_total_chunk_overrun": 44,
            "post_clump_atomic_visible_total": 112,
            "post_clump_extension_visible_total": 72,
        },
    },
    {
        "path": sample_root / "M14" / "1" / "1.evf",
        "event_name": "jump01",
        "expect": {
            "type0": 1,
            "field1": 2,
            "record_kind": "non_script_field1_2",
            "geometry_builder": "generate_geometry2",
            "handler_label": "actor_control_toggle_handler",
            "script_function": "",
            "post_clump_reported_overrun": 32,
            "post_clump_total_chunk_overrun": 44,
            "post_clump_atomic_visible_total": 112,
            "post_clump_extension_visible_total": 72,
        },
    },
    {
        "path": sample_root / "M08" / "2" / "2.evf",
        "event_name": "ctrl01",
        "expect": {
            "type0": 2,
            "field1": 5,
            "record_kind": "script_event",
            "geometry_builder": "generate_geometry3",
            "handler_label": "special_script_control_handler",
            "script_function": "func7002",
            "post_clump_reported_overrun": 32,
            "post_clump_total_chunk_overrun": 44,
            "post_clump_atomic_visible_total": 112,
            "post_clump_extension_visible_total": 72,
        },
    },
    {
        "path": sample_root / "Q05" / "Q05" / "Q05.evf",
        "event_name": "camWall01",
        "expect": {
            "type0": 1,
            "field1": 4,
            "record_kind": "camera_wall",
            "geometry_builder": "generate_geometry2",
            "handler_label": "passive_camera_region_handler",
            "script_function": "",
            "post_clump_reported_overrun": 32,
            "post_clump_total_chunk_overrun": 44,
            "post_clump_atomic_visible_total": 112,
            "post_clump_extension_visible_total": 72,
        },
    },
    {
        "path": sample_root / "Q08" / "Q08" / "Q08.evf",
        "event_name": "camWall",
        "expect": {
            "type0": 1,
            "field1": 4,
            "record_kind": "camera_wall",
            "geometry_builder": "generate_geometry2",
            "handler_label": "passive_camera_region_handler",
            "script_function": "",
            "post_clump_reported_overrun": 32,
            "post_clump_total_chunk_overrun": 44,
            "post_clump_atomic_visible_total": 112,
            "post_clump_extension_visible_total": 72,
        },
    },
    {
        "path": sample_root / "Q14" / "Q14W" / "Q14W.evf",
        "event_name": "camWall01",
        "expect": {
            "type0": 0,
            "field1": 4,
            "record_kind": "camera_wall",
            "geometry_builder": "generate_geometry",
            "handler_label": "passive_camera_region_handler",
            "script_function": "",
            "post_clump_reported_overrun": 32,
            "post_clump_total_chunk_overrun": 44,
            "post_clump_atomic_visible_total": 112,
            "post_clump_extension_visible_total": 72,
            "geometry_double_sided": True,
            "geometry_closed_loop": True,
        },
    },
]

for check in checks:
    path = check["path"]
    if not path.exists():
        raise AssertionError(f"sample missing: {path}")
    record = find_record(path, check["event_name"])
    for key, expected in check["expect"].items():
        actual = record.get(key)
        if actual != expected:
            raise AssertionError(
                f"{path}::{check['event_name']} expected {key}={expected!r}, got {actual!r}"
            )

print("External scene asset sample smoke passed.")
'@

$output = @"
$script
"@ | python - $repoRoot $sampleRoot 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "external sample smoke failed: $($output | Out-String)"
}

Write-Host ($output | Out-String).Trim()
