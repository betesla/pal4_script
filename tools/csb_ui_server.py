from __future__ import annotations

import argparse
import json
import subprocess
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_ROOT = REPO_ROOT / "ui" / "csb_viewer"
DATA_ROOT = REPO_ROOT / "datas"
RUNTIME_EXE = REPO_ROOT / "pal4_runtime_gcc.exe"

_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple[str, ...], Any] = {}


def _list_csb_files() -> list[str]:
    return sorted(path.name for path in DATA_ROOT.glob("*.csb"))


def _resolve_csb(name: str) -> Path:
    path = (DATA_ROOT / name).resolve()
    if path.parent != DATA_ROOT.resolve() or path.suffix.lower() != ".csb" or not path.exists():
        raise FileNotFoundError(f"invalid csb file: {name}")
    return path


def _run_runtime_json(*args: str) -> Any:
    key = tuple(args)
    with _CACHE_LOCK:
        if key in _CACHE:
            return _CACHE[key]

    proc = subprocess.run(
        [str(RUNTIME_EXE), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or f"runtime exit code {proc.returncode}"
        raise RuntimeError(detail)

    payload = json.loads(proc.stdout)
    with _CACHE_LOCK:
        _CACHE[key] = payload
    return payload


def _run_runtime_text(*args: str) -> str:
    proc = subprocess.run(
        [str(RUNTIME_EXE), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or f"runtime exit code {proc.returncode}"
        raise RuntimeError(detail)
    return proc.stdout


class CsbViewerHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(UI_ROOT), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self._handle_api(parsed)
            return
        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

    def _handle_api(self, parsed: urllib.parse.ParseResult) -> None:
        try:
            query = urllib.parse.parse_qs(parsed.query)
            if parsed.path == "/api/status":
                payload = {
                    "repo_root": str(REPO_ROOT),
                    "runtime_exe": str(RUNTIME_EXE),
                    "runtime_exists": RUNTIME_EXE.exists(),
                    "data_dir": str(DATA_ROOT),
                    "file_count": len(_list_csb_files()),
                }
            elif parsed.path == "/api/files":
                payload = {"files": _list_csb_files()}
            elif parsed.path == "/api/probe":
                csb_path = _resolve_csb(query.get("file", [""])[0])
                payload = _run_runtime_json("probe", str(csb_path))
            elif parsed.path == "/api/functions":
                csb_path = _resolve_csb(query.get("file", [""])[0])
                payload = _run_runtime_json("list-functions", str(csb_path))
            elif parsed.path == "/api/disasm":
                csb_path = _resolve_csb(query.get("file", [""])[0])
                function_name = query.get("function", [""])[0]
                max_instructions = query.get("max_instructions", ["160"])[0]
                args = ["disasm", str(csb_path), "--max-instructions", max_instructions]
                if function_name:
                    args.extend(["--function-name", function_name])
                payload = {"text": _run_runtime_text(*args)}
            else:
                self._send_json({"error": f"unknown api route: {parsed.path}"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json(payload)
        except FileNotFoundError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except RuntimeError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
        except Exception as exc:  # pragma: no cover
            self._send_json({"error": f"unexpected server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _send_json(self, payload: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main() -> int:
    parser = argparse.ArgumentParser(description="Local CSB structure viewer server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()

    if not UI_ROOT.exists():
        raise SystemExit(f"ui root not found: {UI_ROOT}")
    if not RUNTIME_EXE.exists():
        raise SystemExit(f"runtime executable not found: {RUNTIME_EXE}")

    server = ThreadingHTTPServer((args.host, args.port), CsbViewerHandler)
    url = f"http://{args.host}:{args.port}"
    print(f"CSB viewer running at {url}")
    print(f"Serving UI from {UI_ROOT}")
    print(f"Reading CSB files from {DATA_ROOT}")
    if args.open_browser:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping CSB viewer...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
