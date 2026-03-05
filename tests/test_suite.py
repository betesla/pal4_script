import json
import re
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

from pal4script.csb_parser import InstructionDecoder
from pal4script.opcode_spec import load_opcode_spec
from pal4script.parser import parse_file
from pal4script.report import build_report
from pal4script.static_scan import scan_static_api_calls
from pal4script.vm import run_dynamic_trace
from pal4script.script_generator import ScriptAssembler


def _run_cli(*args: str):
    return subprocess.run(
        [sys.executable, "-m", "pal4script", *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _make_generated_api_fixture(tmp_dir: Path) -> Path:
    csb_path = tmp_dir / "api_fixture.csb"
    asm = ScriptAssembler()
    asm.emit("CALL_EXT", 1)
    asm.emit("CALL_EXT", 2)
    asm.emit("CALL_EXT", 9)
    asm.generate_csb(str(csb_path))
    return csb_path


def _workspace_temp_dir() -> Path:
    root = Path(".test_tmp")
    root.mkdir(exist_ok=True)
    path = root / f"run_{uuid.uuid4().hex}"
    path.mkdir()
    return path


class TestPAL4ScriptToolkit(unittest.TestCase):
    def test_legacy_root_modules_removed(self):
        self.assertFalse(Path("csb_parser.py").exists())
        self.assertFalse(Path("script_simulator.py").exists())
        self.assertFalse(Path("script_generator.py").exists())

    def test_package_uses_package_level_parser_and_vm_exports(self):
        package_files = sorted(Path("pal4script").glob("*.py"))
        forbidden = (
            "from csb_parser import",
            "from script_simulator import",
            "from script_generator import",
        )
        for file in package_files:
            content = file.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(token, content, f"{file} contains legacy import: {token}")

    def test_opcode_matrix_matches_csb_cpp_switch_and_vm_handlers(self):
        cpp_text = Path("csb.cpp").read_text(encoding="utf-8", errors="replace")
        cpp_cases = {
            int(m.group(1), 0)
            for m in re.finditer(r"case\s+(0x[0-9A-Fa-f]+|\d+)\s*:", cpp_text)
        }
        self.assertEqual(cpp_cases, set(range(0x7B)))

        parser_ops = set(InstructionDecoder.INSTRUCTIONS.keys())
        self.assertEqual(parser_ops, set(range(0x7B)))

        sim_text = Path("pal4script/script_simulator.py").read_text(encoding="utf-8", errors="replace")
        sim_ops = {
            int(m.group(1), 0)
            for m in re.finditer(r"(?:if|elif)\s+opcode\s*==\s*(0x[0-9A-Fa-f]+|\d+)", sim_text)
        }
        self.assertEqual(sim_ops, set(range(0x7B)))

    def test_parse_all_sample_csb_files(self):
        csb_files = sorted(Path("samples").glob("*.csb"))
        self.assertTrue(csb_files)
        for csb in csb_files:
            parsed = parse_file(str(csb))
            summary = parsed["summary"]
            self.assertGreater(summary.instruction_count, 0, csb.name)
            self.assertGreaterEqual(summary.analysis_confidence, 0.0)
            self.assertLessEqual(summary.analysis_confidence, 1.0)

    def test_info_file_binding_works_for_sample(self):
        parsed = parse_file("samples/worldMap.csb")
        result = parsed["result"]
        self.assertIsNotNone(result.info_file_analysis)
        self.assertTrue(result.info_file_analysis.is_valid)
        self.assertGreater(len(result.info_file_analysis.strings), 0)

    def test_opcode_spec_has_unique_and_valid_shape(self):
        spec = load_opcode_spec()
        self.assertEqual(len(spec), 123)
        self.assertIn(0x00, spec)
        self.assertIn(0x7A, spec)
        for opcode, item in spec.items():
            self.assertIsInstance(opcode, int)
            self.assertGreaterEqual(opcode, 0)
            self.assertLessEqual(opcode, 0x7A)
            self.assertIn("name", item)
            self.assertIn("param_format", item)
            self.assertIn("length", item)

    def test_parser_and_opcode_spec_are_aligned(self):
        spec = load_opcode_spec()
        self.assertEqual(set(InstructionDecoder.INSTRUCTIONS.keys()), set(spec.keys()))

    def test_static_api_scan_has_expected_schema(self):
        parsed = parse_file("samples/script.csb")
        result = scan_static_api_calls(parsed["result"])
        self.assertIn("calls", result)
        self.assertIn("summary", result)
        self.assertIsInstance(result["calls"], list)
        self.assertIsInstance(result["summary"], list)
        for item in result["calls"]:
            self.assertIn("offset", item)
            self.assertIn("opcode", item)
            self.assertIn("call_type", item)

    def test_dynamic_api_trace_has_expected_schema(self):
        td = _workspace_temp_dir()
        try:
            fixture = _make_generated_api_fixture(td)
            trace = run_dynamic_trace(str(fixture), max_steps=200)
        finally:
            shutil.rmtree(td, ignore_errors=True)
        self.assertIn("events", trace)
        self.assertIn("summary", trace)
        self.assertIsInstance(trace["events"], list)
        self.assertGreaterEqual(len(trace["events"]), 1)
        event = trace["events"][0]
        self.assertIn("offset", event)
        self.assertIn("api_id", event)
        self.assertIn("args_snapshot", event)
        self.assertIn("implemented", event)

    def test_report_contains_static_and_dynamic_parts(self):
        td = _workspace_temp_dir()
        try:
            fixture = _make_generated_api_fixture(td)
            report = build_report(str(fixture), max_steps=200)
        finally:
            shutil.rmtree(td, ignore_errors=True)
        self.assertIn("meta", report)
        self.assertIn("parse", report)
        self.assertIn("api_static", report)
        self.assertIn("api_dynamic", report)
        self.assertIn("calls", report["api_static"])
        self.assertIn("events", report["api_dynamic"])

    def test_vm_smoke_execution_finishes_or_stops_safely(self):
        trace = run_dynamic_trace("samples/worldMap.csb", max_steps=1000)
        self.assertIn(trace["result_code"], {0, 1, 2, 3, -1})
        self.assertIsInstance(trace["state"], str)
        self.assertLessEqual(trace["stats"]["instruction_count"], 1000)

    def test_vm_registers_script_functions_and_runs(self):
        from pal4script.script_simulator import ScriptSimulator

        sim = ScriptSimulator()
        sim.load_script(1, "samples/script/Q14.csb")
        func_map = sim.script_functions_by_script.get(1, {})
        self.assertGreater(len(func_map), 0)

        trace = run_dynamic_trace("samples/script/Q14.csb", max_steps=5000)
        self.assertIn(trace["result_code"], {0, 1, 2, 3, -1})

    def test_cli_inspect_works(self):
        proc = _run_cli("inspect", "samples/worldMap.csb")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIn("parse", payload)

    def test_cli_scan_api_works(self):
        proc = _run_cli("scan-api", "samples/worldMap.csb")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIn("api_static", payload)

    def test_cli_list_functions_works(self):
        proc = _run_cli("list-functions", "samples/Q01.csb")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIn("functions", payload)
        self.assertGreater(len(payload["functions"]), 0)
        self.assertIn("name", payload["functions"][0])
        self.assertIn("entry_offset", payload["functions"][0])

    def test_script_csb_exposes_newgame_function(self):
        parsed = parse_file("samples/script.csb")
        names = {f["name"] for f in parsed["functions"]}
        self.assertIn("NewGame", names)
        newgame = next(f for f in parsed["functions"] if f["name"] == "NewGame")
        self.assertIsInstance(newgame.get("function_id"), int)
        self.assertGreater(newgame["function_id"], 0)

    def test_cli_run_trace_works(self):
        td = _workspace_temp_dir()
        try:
            fixture = _make_generated_api_fixture(td)
            proc = _run_cli("run-trace", str(fixture), "--max-steps", "200")
        finally:
            shutil.rmtree(td, ignore_errors=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIn("api_dynamic", payload)

    def test_cli_run_trace_by_function_name_works(self):
        proc = _run_cli("run-trace", "samples/Q01.csb", "--function-name", "func_1", "--max-steps", "500")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIn("api_dynamic", payload)
        self.assertIn("result_code", payload["api_dynamic"])
        self.assertIn("summary", payload["api_dynamic"])
        self.assertIn("script_function", payload["api_dynamic"]["summary"])

    def test_cli_run_trace_by_newgame_function_name_works(self):
        proc = _run_cli("run-trace", "samples/script.csb", "--function-name", "NewGame", "--max-steps", "2000")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIn("api_dynamic", payload)
        self.assertIn("events", payload["api_dynamic"])
        self.assertGreater(len(payload["api_dynamic"]["events"]), 0)
        summary = payload["api_dynamic"]["summary"]
        self.assertIn("external_api", summary)
        self.assertGreater(len(summary["external_api"]), 0)
        self.assertEqual(summary["external_api"][0]["func_id"], -19)

    def test_cli_run_trace_human_mode_works(self):
        proc = _run_cli(
            "run-trace",
            "samples/script.csb",
            "--function-name",
            "NewGame",
            "--max-steps",
            "500",
            "--human",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("PAL4 Script Trace", proc.stdout)
        self.assertIn("External API", proc.stdout)
        self.assertIn("id=-19", proc.stdout)
        self.assertIn("name=", proc.stdout)

    def test_cli_decompile_text_mode_works(self):
        proc = _run_cli("decompile", "samples/script.csb", "--function-name", "NewGame")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("PAL4 Script Decompile", proc.stdout)
        self.assertIn("function NewGame", proc.stdout)
        self.assertIn("pseudo:", proc.stdout)

    def test_cli_decompile_json_mode_works(self):
        proc = _run_cli("decompile", "samples/script.csb", "--function-name", "NewGame", "--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIn("decompile", payload)
        self.assertIn("functions", payload["decompile"])
        self.assertGreater(len(payload["decompile"]["functions"]), 0)

    def test_cli_decompile_cs_mode_works(self):
        proc = _run_cli("decompile-cs", "samples/script.csb", "--function-name", "NewGame", "--class-name", "ScriptMain")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("public class ScriptMain", proc.stdout)
        self.assertIn("public void NewGame()", proc.stdout)
        self.assertIn("EngineApi.", proc.stdout)

    def test_cli_report_writes_file(self):
        td = _workspace_temp_dir()
        try:
            out = td / "report.json"
            proc = _run_cli("report", "samples/worldMap.csb", "--out", str(out))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(out.exists())
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertIn("api_static", payload)
            self.assertIn("api_dynamic", payload)
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_cli_dump_api_map_works(self):
        proc = _run_cli("dump-api-map")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIn("api_map", payload)
        self.assertIn("native_api_count", payload["api_map"])
        self.assertIn("gi_function_count", payload["api_map"])


if __name__ == "__main__":
    unittest.main()
