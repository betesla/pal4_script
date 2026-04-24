from __future__ import annotations

import argparse
import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path

import pefile


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GAME_EXE = Path(r"I:\Games\PAL4_game\launch.exe")
DEFAULT_OUT_DIR = REPO_ROOT / ".test_tmp" / "launch_console_patch"
IMAGE_BASE = 0x400000
KNOWN_MD5 = "19164b74d74c916bd3d9cd3eb71319bb"


@dataclass(frozen=True)
class BinaryPatch:
    va: int
    original_hex: str
    patched_hex: str
    description: str

    @property
    def original(self) -> bytes:
        return bytes.fromhex(self.original_hex)

    @property
    def patched(self) -> bytes:
        return bytes.fromhex(self.patched_hex)


PATCHES: tuple[BinaryPatch, ...] = (
    BinaryPatch(
        va=0x418F5A,
        original_hex="8b4c240464890d0000000083c410c3",
        patched_hex="e97537310090909090909090909090",
        description="Jump from CreatePalConsoleInstance epilogue to console-activate helper",
    ),
    BinaryPatch(
        va=0x72C6D4,
        original_hex="00cccccccccccccccccccccccccccccccccccccccccccccc",
        patched_hex="c700010000008b4c240464890d0000000083c410c3909090",
        description="Helper in code cave: force palConsole.active=1 and return through original epilogue",
    ),
    BinaryPatch(
        va=0x58AC76,
        original_hex="c70000000000",
        patched_hex="c70001000000",
        description="Keep console active in script_InitializeUIAndConsole",
    ),
    BinaryPatch(
        va=0x58ADDE,
        original_hex="c70000000000",
        patched_hex="c70001000000",
        description="Keep console active in script_GameSceneManager entry path",
    ),
    BinaryPatch(
        va=0x58AE2D,
        original_hex="c70000000000",
        patched_hex="c70001000000",
        description="Keep console active in script_GameSceneManager combat path",
    ),
    BinaryPatch(
        va=0x58FD53,
        original_hex="c70000000000",
        patched_hex="c70001000000",
        description="Keep console active in UI_ConfigAndEventProcessor",
    ),
    BinaryPatch(
        va=0x58FE70,
        original_hex="c70000000000",
        patched_hex="c70001000000",
        description="Keep console active in UIFrame_InitializeFromConfig",
    ),
    BinaryPatch(
        va=0x58FF56,
        original_hex="c70000000000",
        patched_hex="c70001000000",
        description="Keep console active in UI_SetupAndProcessEvents",
    ),
    BinaryPatch(
        va=0x5901AC,
        original_hex="8918",
        patched_hex="9090",
        description="Do not clear console in PALSmithEntry",
    ),
    BinaryPatch(
        va=0x59035E,
        original_hex="8930",
        patched_hex="9090",
        description="Do not clear console in PALSystemEntry",
    ),
    BinaryPatch(
        va=0x590583,
        original_hex="c70000000000",
        patched_hex="c70001000000",
        description="Keep console active in PALTradeEntry",
    ),
    BinaryPatch(
        va=0x590625,
        original_hex="8918",
        patched_hex="9090",
        description="Do not clear console in UI_Console_Music_Initialization",
    ),
    BinaryPatch(
        va=0x5BCB3C,
        original_hex="8918",
        patched_hex="9090",
        description="Do not clear console in start_puzzle",
    ),
    BinaryPatch(
        va=0x5BCDA0,
        original_hex="8918",
        patched_hex="9090",
        description="Do not clear console in start_jigsaw",
    ),
)


def file_md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def get_file_offset(pe: pefile.PE, va: int) -> int:
    rva = va - IMAGE_BASE
    if rva < 0:
        raise ValueError(f"invalid VA below image base: 0x{va:X}")
    return pe.get_offset_from_rva(rva)


def classify_patch_state(data: bytes, pe: pefile.PE, patch: BinaryPatch) -> str:
    offset = get_file_offset(pe, patch.va)
    current = data[offset : offset + len(patch.original)]
    if current == patch.original:
        return "original"
    if current == patch.patched:
        return "patched"
    return "mismatch"


def summarize_states(path: Path) -> tuple[str, list[dict[str, object]]]:
    data = path.read_bytes()
    pe = pefile.PE(str(path), fast_load=True)
    details: list[dict[str, object]] = []
    states: set[str] = set()
    for patch in PATCHES:
        state = classify_patch_state(data, pe, patch)
        states.add(state)
        details.append(
            {
                "va": f"0x{patch.va:X}",
                "state": state,
                "description": patch.description,
            }
        )
    if states == {"original"}:
        overall = "original"
    elif states == {"patched"}:
        overall = "patched"
    else:
        overall = "mixed"
    return overall, details


def apply_patches(input_path: Path, output_path: Path) -> None:
    data = bytearray(input_path.read_bytes())
    pe = pefile.PE(str(input_path), fast_load=True)
    for patch in PATCHES:
        offset = get_file_offset(pe, patch.va)
        current = bytes(data[offset : offset + len(patch.original)])
        if current == patch.patched:
            continue
        if current != patch.original:
            raise SystemExit(
                "unexpected bytes at "
                f"0x{patch.va:X}: expected {patch.original_hex}, got {current.hex()}"
            )
        data[offset : offset + len(patch.original)] = patch.patched
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(data)


def default_output_path(game_exe: Path) -> Path:
    stem = game_exe.stem
    suffix = game_exe.suffix or ".exe"
    return DEFAULT_OUT_DIR / f"{stem}.console_visible{suffix}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Patch PAL4 launch.exe so palConsole starts active and known state-entry "
            "clear sites stop turning it off."
        )
    )
    parser.add_argument(
        "--game-exe",
        type=Path,
        default=DEFAULT_GAME_EXE,
        help="input launch.exe path",
    )
    parser.add_argument(
        "--output-exe",
        type=Path,
        help="patched output path; defaults under .test_tmp/launch_console_patch",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="only classify the file as original / patched / mixed",
    )
    parser.add_argument(
        "--expect",
        choices=("original", "patched", "mixed"),
        help="expected overall state for --check-only",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing output file",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    game_exe = args.game_exe.resolve()
    if not game_exe.exists():
        raise SystemExit(f"launch.exe not found: {game_exe}")

    md5 = file_md5(game_exe)
    overall, details = summarize_states(game_exe)
    print(f"input={game_exe}")
    print(f"md5={md5}")
    if md5 == KNOWN_MD5:
        print("build=known")
    else:
        print("build=unknown")
    print(f"state={overall}")
    for item in details:
        print(f"{item['va']} {item['state']} {item['description']}")

    if args.check_only:
        if args.expect and overall != args.expect:
            raise SystemExit(f"expected state {args.expect}, got {overall}")
        return

    output_exe = args.output_exe.resolve() if args.output_exe else default_output_path(game_exe)
    if output_exe.exists() and not args.force:
        raise SystemExit(f"output already exists: {output_exe} (pass --force to overwrite)")

    output_exe.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(game_exe, output_exe)
    apply_patches(game_exe, output_exe)

    patched_state, _ = summarize_states(output_exe)
    if patched_state != "patched":
        raise SystemExit(f"patch verification failed for {output_exe}: state={patched_state}")

    print(f"patched_output={output_exe}")


if __name__ == "__main__":
    main()
