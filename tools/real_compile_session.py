from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from real_compile_verify import (
    DEFAULT_BIN_DIR,
    DEFAULT_GAME_EXE,
    DEFAULT_OUT_DIR,
    REPO_ROOT,
    build_bridge,
    load_response_json,
    resolve_bridge_binaries,
    write_request,
)


class RealCompileSession:
    def __init__(
        self,
        game_exe: Path = DEFAULT_GAME_EXE,
        session_dir: Path = DEFAULT_OUT_DIR / "session",
        *,
        skip_build: bool = False,
        timeout_ms: int = 25000,
        startup_delay_ms: int = 2000,
    ) -> None:
        self.game_exe = game_exe.resolve()
        self.session_dir = session_dir.resolve()
        self.timeout_ms = timeout_ms
        self.startup_delay_ms = startup_delay_ms
        if skip_build:
            self.host_exe, self.bridge_dll = resolve_bridge_binaries(True)
        else:
            self.host_exe, self.bridge_dll = build_bridge()
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.request_path = self.session_dir / "session.request.txt"
        self.response_path = self.session_dir / "session.response.json"
        self.request_id = 0
        self.pid: int | None = None
        self._bootstrapped = False

    def start(self) -> dict:
        if self._bootstrapped:
            raise RuntimeError("session already started")
        if self.response_path.exists():
            self.response_path.unlink()
        self.request_id = 1
        write_request(
            self.request_path,
            {
                "request_id": str(self.request_id),
                "command": "probe",
                "delay_ms": str(self.startup_delay_ms),
                "force_cs_mode": "1",
                "call_pal_script_exe_get_instance": "1",
                "call_script_initialize": "1",
                "cleanup_scripts": "1",
            },
        )
        command = [
            str(self.host_exe),
            str(self.game_exe),
            str(self.bridge_dll),
            str(self.request_path),
            str(self.response_path),
            "--timeout-ms",
            str(self.timeout_ms),
            "--session",
        ]
        completed = subprocess.run(
            command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        data = self._wait_for_response(self.request_id, self.timeout_ms)
        self.pid = int(data.get("pid", 0) or 0)
        self._bootstrapped = True
        data["session_stdout"] = completed.stdout
        data["session_stderr"] = completed.stderr
        return data

    def execute(self, values: dict[str, str], *, timeout_ms: int | None = None) -> dict:
        if not self._bootstrapped:
            raise RuntimeError("session not started")
        self.request_id += 1
        request = {"request_id": str(self.request_id), "delay_ms": "0", **values}
        self._write_request_atomic(request)
        return self._wait_for_response(self.request_id, timeout_ms or self.timeout_ms)

    def close(self) -> None:
        if not self._bootstrapped:
            return
        try:
            self.execute({"command": "shutdown"}, timeout_ms=5000)
        except Exception:
            pass
        if self.pid:
            subprocess.run(
                ["taskkill", "/PID", str(self.pid), "/T", "/F"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        self._bootstrapped = False

    def _write_request_atomic(self, values: dict[str, str]) -> None:
        temp_path = self.request_path.with_suffix(".tmp")
        write_request(temp_path, values)
        temp_path.replace(self.request_path)

    def _wait_for_response(self, request_id: int, timeout_ms: int) -> dict:
        deadline = time.time() + (timeout_ms / 1000.0)
        while time.time() < deadline:
            if self.response_path.exists():
                try:
                    data = load_response_json(self.response_path)
                except (json.JSONDecodeError, OSError):
                    time.sleep(0.05)
                    continue
                if int(data.get("request_id", -1) or -1) == request_id:
                    return data
            time.sleep(0.05)
        raise TimeoutError(f"timed out waiting for response request_id={request_id} at {self.response_path}")


__all__ = ["RealCompileSession", "DEFAULT_BIN_DIR"]
