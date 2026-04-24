from __future__ import annotations

import argparse
import ctypes
import json
import sys
import time
from ctypes import wintypes
from pathlib import Path

from real_compile_common import DEFAULT_GAME_EXE, DEFAULT_OUT_DIR
from real_compile_session import RealCompileSession


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
WM_CHAR = 0x0102


class WindowFinder:
    @staticmethod
    def find_for_pid(pid: int) -> tuple[int | None, str]:
        matches: list[tuple[int, str]] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def enum_proc(hwnd: int, _lparam: int) -> bool:
            proc_id = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
            if proc_id.value != pid or not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            matches.append((hwnd, buf.value))
            return True

        user32.EnumWindows(enum_proc, 0)
        return matches[0] if matches else (None, "")


class ProcessMemory:
    def __init__(self, pid: int) -> None:
        self.handle = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), f"OpenProcess failed for pid={pid}")

    def close(self) -> None:
        if self.handle:
            kernel32.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self) -> "ProcessMemory":
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        self.close()

    def read_u32(self, addr: int) -> int:
        buf = (ctypes.c_ubyte * 4)()
        read = ctypes.c_size_t()
        ok = kernel32.ReadProcessMemory(self.handle, addr, buf, 4, ctypes.byref(read))
        if not ok:
            raise OSError(ctypes.get_last_error(), f"ReadProcessMemory failed at 0x{addr:X}")
        return int.from_bytes(bytes(buf), "little")

    def read_bytes(self, addr: int, size: int) -> bytes:
        buf = (ctypes.c_ubyte * size)()
        read = ctypes.c_size_t()
        ok = kernel32.ReadProcessMemory(self.handle, addr, buf, size, ctypes.byref(read))
        if not ok:
            raise OSError(ctypes.get_last_error(), f"ReadProcessMemory failed at 0x{addr:X}")
        return bytes(buf)


def normalize_ascii_block(data: bytes) -> str:
    return data.replace(b"\x00", b".").decode("ascii", errors="replace")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Start a real compile bridge session, hook PAL4 console input, and verify WM_CHAR-driven typing."
    )
    parser.add_argument("--game-exe", type=Path, default=DEFAULT_GAME_EXE)
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--timeout-ms", type=int, default=30000)
    parser.add_argument("--delay-ms", type=int, default=2000)
    parser.add_argument("--text", default="foo", help="text to type into the hooked console")
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_DIR / "hook_console_input_verify.json",
        help="where to write the verification result JSON",
    )
    return parser.parse_args()


def post_text(hwnd: int, text: str) -> list[bool]:
    results: list[bool] = []
    for ch in text:
        results.append(bool(user32.PostMessageW(hwnd, WM_CHAR, ord(ch), 1)))
        time.sleep(0.08)
    return results


def main() -> int:
    args = parse_args()
    game_exe = args.game_exe.resolve()
    if not game_exe.exists():
        raise SystemExit(f"launch.exe not found: {game_exe}")

    session = RealCompileSession(
        game_exe=game_exe,
        session_dir=(args.out.parent / f"{args.out.stem}.session").resolve(),
        skip_build=args.skip_build,
        timeout_ms=args.timeout_ms,
        startup_delay_ms=args.delay_ms,
    )

    try:
        startup = session.start()
        hook = session.execute({"command": "hook_console_input"}, timeout_ms=args.timeout_ms)
        pid = int(hook["pid"])
        console_ptr = int(hook["console_ptr"], 16)
        hwnd, title = WindowFinder.find_for_pid(pid)
        if hwnd is None:
            raise RuntimeError(f"failed to find game window for pid={pid}")

        with ProcessMemory(pid) as memory:
            input_addr = console_ptr + 44
            output_addr = console_ptr + 1544
            before_buffer = normalize_ascii_block(memory.read_bytes(input_addr, 32))
            before_output = memory.read_bytes(output_addr, 64).split(b"\x00", 1)[0].decode("ascii", errors="replace")

            post_ok = post_text(hwnd, args.text)
            time.sleep(0.5)
            after_text_buffer = normalize_ascii_block(memory.read_bytes(input_addr, 32))

            enter_ok = bool(user32.PostMessageW(hwnd, WM_CHAR, 13, 1))
            time.sleep(0.8)
            after_submit_buffer = normalize_ascii_block(memory.read_bytes(input_addr, 32))
            after_output = memory.read_bytes(output_addr, 64).split(b"\x00", 1)[0].decode("ascii", errors="replace")
            active = memory.read_u32(console_ptr)

        result = {
            "status": "ok",
            "pid": pid,
            "window_title": title,
            "hwnd": hwnd,
            "console_ptr": f"0x{console_ptr:X}",
            "console_active": active,
            "text": args.text,
            "before_buffer": before_buffer,
            "after_text_buffer": after_text_buffer,
            "after_submit_buffer": after_submit_buffer,
            "before_output": before_output,
            "after_output": after_output,
            "post_ok": post_ok,
            "enter_ok": enter_ok,
            "hook_response": hook,
            "startup_response": startup,
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"RESULT_FILE={args.out}")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
