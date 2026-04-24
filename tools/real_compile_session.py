from __future__ import annotations

import json
import subprocess
import time
import uuid
from pathlib import Path

from real_compile_common import (
    DEFAULT_BIN_DIR,
    DEFAULT_GAME_EXE,
    DEFAULT_OUT_DIR,
    DEFAULT_SMOKE_SOURCE,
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
        startup_settle_ms: int = 1000,
        enable_warmup: bool = True,
        warmup_source: Path = DEFAULT_SMOKE_SOURCE,
        warmup_script_name: str = "NewGame",
        warmup_round_count: int = 2,
        start_retry_count: int = 3,
    ) -> None:
        self.game_exe = game_exe.resolve()
        self.session_dir = session_dir.resolve()
        self.timeout_ms = timeout_ms
        self.startup_delay_ms = startup_delay_ms
        self.startup_settle_ms = startup_settle_ms
        self.enable_warmup = enable_warmup
        self.warmup_source = warmup_source.resolve()
        self.warmup_script_name = warmup_script_name
        self.warmup_round_count = max(1, warmup_round_count)
        self.start_retry_count = max(1, start_retry_count)
        if skip_build:
            self.host_exe, self.bridge_dll = resolve_bridge_binaries(True)
        else:
            self.host_exe, self.bridge_dll = build_bridge()
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.session_token = uuid.uuid4().hex[:12]
        self.request_path = self.session_dir / f"session.{self.session_token}.request.txt"
        self.response_path = self.session_dir / f"session.{self.session_token}.response.json"
        self.request_id = 0
        self.pid: int | None = None
        self._bootstrapped = False

    def start(self) -> dict:
        if self._bootstrapped:
            raise RuntimeError("session already started")
        if self.enable_warmup and not self.warmup_source.exists():
            raise FileNotFoundError(f"warmup source not found: {self.warmup_source}")

        completed: subprocess.CompletedProcess[str] | None = None
        last_error: Exception | None = None
        for attempt in range(1, self.start_retry_count + 1):
            self._cleanup_session_files()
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
            try:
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
                if self.startup_settle_ms > 0:
                    time.sleep(self.startup_settle_ms / 1000.0)
                if self.enable_warmup:
                    data["startup_warmup"] = self._run_startup_warmup()
                data["session_stdout"] = completed.stdout
                data["session_stderr"] = completed.stderr
                data["startup_attempt"] = attempt
                data["startup_attempts_allowed"] = self.start_retry_count
                return data
            except Exception as exc:
                last_error = exc
                self._bootstrapped = False
                self._terminate_pid()
                self.pid = None
                self._cleanup_session_files()
                time.sleep(0.5)

        assert last_error is not None
        raise last_error

    def execute(self, values: dict[str, str], *, timeout_ms: int | None = None) -> dict:
        if not self._bootstrapped:
            raise RuntimeError("session not started")
        self.request_id += 1
        request = {"request_id": str(self.request_id), "delay_ms": "0", **values}
        self._clear_response_path()
        self._write_request_atomic(request)
        return self._wait_for_response(self.request_id, timeout_ms or self.timeout_ms)

    def close(self) -> None:
        if not self._bootstrapped and not self.pid:
            return
        try:
            if self._bootstrapped:
                self.execute({"command": "shutdown"}, timeout_ms=5000)
        except Exception:
            pass
        self._terminate_pid()
        self.pid = None
        self._bootstrapped = False
        self._cleanup_session_files()

    def _run_startup_warmup(self) -> dict:
        rounds: list[dict] = []
        for round_index in range(1, self.warmup_round_count + 1):
            warmup_module_name = f"__codex_warmup_{self.session_token}_{round_index}"
            data = self.execute(
                {
                    "command": "compile_cs_module",
                    "force_cs_mode": "1",
                    "call_pal_script_exe_get_instance": "1",
                    "call_script_initialize": "1",
                    "cleanup_scripts": "1",
                    "file_path": str(self.warmup_source),
                    "module_name": warmup_module_name,
                    "script_name": self.warmup_script_name,
                },
                timeout_ms=self.timeout_ms,
            )
            if not bool(data.get("compile_success")):
                raise RuntimeError(
                    f"startup warmup compile round {round_index} failed: "
                    f"status={data.get('status')} "
                    f"add_source_ok={data.get('add_source_ok')} "
                    f"execute_module_ok={data.get('execute_module_ok')} "
                    f"execute_module_seh={data.get('execute_module_seh')} "
                    f"direct_compile_ok={data.get('direct_compile_ok')} "
                    f"direct_compile_seh={data.get('direct_compile_seh')}"
                )
            rounds.append(
                {
                    "round": round_index,
                    "module_name": warmup_module_name,
                    "pid": data.get("pid"),
                    "function_count_module_name": data.get("function_count_module_name"),
                }
            )
        return {
            "round_count": self.warmup_round_count,
            "rounds": rounds,
            "source_path": str(self.warmup_source),
            "script_name": self.warmup_script_name,
            "compile_success": True,
            "pid": rounds[-1]["pid"],
            "function_count_module_name": rounds[-1]["function_count_module_name"],
        }

    def _write_request_atomic(self, values: dict[str, str]) -> None:
        temp_path = self.request_path.with_suffix(".tmp")
        write_request(temp_path, values)
        temp_path.replace(self.request_path)

    def _clear_response_path(self) -> None:
        if self.response_path.exists():
            try:
                self.response_path.unlink()
            except OSError:
                pass

    def _cleanup_session_files(self) -> None:
        for path in (self.request_path, self.response_path):
            if path.exists():
                try:
                    path.unlink()
                except OSError:
                    pass

    def _terminate_pid(self) -> None:
        if not self.pid:
            return
        subprocess.run(
            ["taskkill", "/PID", str(self.pid), "/T", "/F"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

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
