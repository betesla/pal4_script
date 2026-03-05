import json
import shutil
import unittest
import uuid
from pathlib import Path

from pal4script.trace_compare import diff_traces, replay_trace


def _workspace_temp_dir() -> Path:
    root = Path(".test_tmp")
    root.mkdir(exist_ok=True)
    path = root / f"trace_{uuid.uuid4().hex}"
    path.mkdir()
    return path


class TestTraceCompare(unittest.TestCase):
    def test_ida_capture_template_exists(self):
        p = Path("tools/ida_trace_capture.py")
        self.assertTrue(p.exists())
        text = p.read_text(encoding="utf-8")
        self.assertIn("start_trace_capture()", text)
        self.assertIn("export_trace", text)

    def test_replay_trace_generates_step_snapshots(self):
        payload = replay_trace(
            "samples/script.csb",
            function_name="NewGame",
            max_steps=300,
            stack_top=6,
        )
        self.assertIn("events", payload)
        self.assertGreater(len(payload["events"]), 0)
        first = payload["events"][0]
        self.assertIn("opcode", first)
        self.assertIn("pc_before", first)
        self.assertIn("after", first)

    def test_diff_traces_detects_and_reports_changes(self):
        left = replay_trace("samples/script.csb", function_name="NewGame", max_steps=80, stack_top=4)
        right = json.loads(json.dumps(left))
        right["events"][0]["opcode"] = 0x7A
        d = diff_traces(left, right)
        self.assertFalse(d["match"])
        self.assertGreater(d["summary"]["diff_count"], 0)
        self.assertEqual(d["diffs"][0]["field"], "opcode")

    def test_cli_trace_replay_and_diff(self):
        import subprocess
        import sys

        td = _workspace_temp_dir()
        try:
            left = td / "left.json"
            right = td / "right.json"

            p1 = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pal4script",
                    "trace-replay",
                    "samples/script.csb",
                    "--function-name",
                    "NewGame",
                    "--max-steps",
                    "120",
                    "--out",
                    str(left),
                ],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            self.assertTrue(left.exists())

            payload = json.loads(left.read_text(encoding="utf-8"))
            payload["events"][0]["pc_after"] = 0xDEADBEEF
            right.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

            p2 = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pal4script",
                    "trace-diff",
                    str(left),
                    str(right),
                    "--fail-on-diff",
                ],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(p2.returncode, 1)
            out = json.loads(p2.stdout)
            self.assertFalse(out["match"])
        finally:
            shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
