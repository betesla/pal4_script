from __future__ import annotations

import json
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GAME_EXE = Path(r"I:\Games\PAL4_game\launch.exe")
DEFAULT_OUT_DIR = REPO_ROOT / ".test_tmp" / "real_compile_bridge"
DEFAULT_BIN_DIR = DEFAULT_OUT_DIR / "bin"
DEFAULT_SMOKE_SOURCE = REPO_ROOT / "spec" / "real_compile_smoke.cs"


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

