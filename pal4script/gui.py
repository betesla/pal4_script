import json
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import List, Dict, Any, Optional

from .functions import resolve_function_entry
from .parser import parse_file
from .vm import run_dynamic_trace
from .script_simulator import ScriptSimulator, ExecutionMode


class PAL4ScriptGUI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("PAL4 Script Runner")
        self.root.geometry("1280x820")
        self.current_file: Optional[str] = None
        self.functions: List[Dict[str, Any]] = []
        self.parsed_payload: Optional[Dict[str, Any]] = None
        self.instruction_row_by_offset: Dict[int, str] = {}
        self.current_instr_offset: Optional[int] = None
        self.visited_instr_offsets: set = set()
        self.sim: Optional[ScriptSimulator] = None
        self.script_id: int = 1
        self.pending_entry: Optional[int] = None
        self.seen_ext = 0
        self.seen_script = 0
        self.seen_dispatch = 0
        self.seen_resource = 0
        self._build()

    def _build(self):
        top = ttk.Frame(self.root)
        top.pack(fill=tk.X, padx=10, pady=8)

        ttk.Button(top, text="Open CSB", command=self.open_file).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Run Selected Function", command=self.run_selected).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Run From Entry", command=self.run_default).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Start Session", command=self.start_session_selected).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Step", command=self.step_session).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Continue", command=self.continue_session).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Reset Session", command=self.reset_session).pack(side=tk.LEFT, padx=4)

        self.max_steps = tk.StringVar(value="50000")
        ttk.Label(top, text="Max Steps").pack(side=tk.LEFT, padx=(14, 2))
        ttk.Entry(top, textvariable=self.max_steps, width=8).pack(side=tk.LEFT)

        self.file_label = tk.StringVar(value="No file")
        ttk.Label(top, textvariable=self.file_label).pack(side=tk.LEFT, padx=12)

        main = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

        left = ttk.LabelFrame(main, text="Functions")
        main.add(left, weight=1)
        self.func_list = tk.Listbox(left, font=("Consolas", 9))
        self.func_list.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        right = ttk.LabelFrame(main, text="Inspector")
        main.add(right, weight=2)
        notebook = ttk.Notebook(right)
        notebook.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        trace_tab = ttk.Frame(notebook)
        structure_tab = ttk.Frame(notebook)
        instr_tab = ttk.Frame(notebook)
        notebook.add(trace_tab, text="Trace")
        notebook.add(structure_tab, text="Structure")
        notebook.add(instr_tab, text="Instructions")

        self.log = scrolledtext.ScrolledText(trace_tab, font=("Consolas", 9))
        self.log.pack(fill=tk.BOTH, expand=True)

        self.structure_text = scrolledtext.ScrolledText(structure_tab, font=("Consolas", 9))
        self.structure_text.pack(fill=tk.BOTH, expand=True)

        columns = ("exec", "offset", "opcode", "name", "params", "desc")
        self.instr_tree = ttk.Treeview(instr_tab, columns=columns, show="headings")
        self.instr_tree.heading("exec", text="")
        self.instr_tree.heading("offset", text="Offset")
        self.instr_tree.heading("opcode", text="Opcode")
        self.instr_tree.heading("name", text="Instruction")
        self.instr_tree.heading("params", text="Params")
        self.instr_tree.heading("desc", text="Description")
        self.instr_tree.column("exec", width=36, anchor=tk.CENTER, stretch=False)
        self.instr_tree.column("offset", width=88, anchor=tk.W, stretch=False)
        self.instr_tree.column("opcode", width=72, anchor=tk.W, stretch=False)
        self.instr_tree.column("name", width=180, anchor=tk.W, stretch=False)
        self.instr_tree.column("params", width=240, anchor=tk.W, stretch=True)
        self.instr_tree.column("desc", width=540, anchor=tk.W, stretch=True)
        yscroll = ttk.Scrollbar(instr_tab, orient=tk.VERTICAL, command=self.instr_tree.yview)
        xscroll = ttk.Scrollbar(instr_tab, orient=tk.HORIZONTAL, command=self.instr_tree.xview)
        self.instr_tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.instr_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        xscroll.pack(side=tk.BOTTOM, fill=tk.X)

    def open_file(self):
        path = filedialog.askopenfilename(filetypes=[("CSB files", "*.csb"), ("All files", "*.*")])
        if not path:
            return
        self.current_file = path
        self.file_label.set(path)
        parsed = parse_file(path)
        self.parsed_payload = parsed
        self.functions = parsed["functions"]
        self.func_list.delete(0, tk.END)
        for f in self.functions:
            fid = f.get("function_id")
            fid_text = f"id={fid} " if isinstance(fid, int) else ""
            self.func_list.insert(tk.END, f"{f['name']} ({fid_text}@ 0x{(f['entry_offset'] or 0):X})")
        self._render_structure(parsed)
        self._render_instructions(parsed["result"].instructions)
        self._append(f"Loaded: {path}")
        self._append(f"Function count: {len(self.functions)}")

    def run_default(self):
        if not self.current_file:
            messagebox.showwarning("warning", "open a CSB file first")
            return
        self._run(entry_point=None, function_name="")

    def run_selected(self):
        if not self.current_file:
            messagebox.showwarning("warning", "open a CSB file first")
            return
        idxs = self.func_list.curselection()
        if not idxs:
            messagebox.showwarning("warning", "select a function first")
            return
        selected = self.functions[idxs[0]]["name"]
        entry = resolve_function_entry(self.functions, selected)
        self._run(entry_point=entry, function_name=selected)

    def start_session_selected(self):
        if not self.current_file:
            messagebox.showwarning("warning", "open a CSB file first")
            return
        idxs = self.func_list.curselection()
        if not idxs:
            messagebox.showwarning("warning", "select a function first")
            return
        selected = self.functions[idxs[0]]["name"]
        entry = resolve_function_entry(self.functions, selected)
        self._start_session(entry_point=entry, function_name=selected)

    def reset_session(self):
        self.sim = None
        self.pending_entry = None
        self.seen_ext = 0
        self.seen_script = 0
        self.seen_dispatch = 0
        self.seen_resource = 0
        self._reset_instruction_markers()
        self._append("Session reset.")

    def _start_session(self, entry_point: Optional[int], function_name: str):
        self.sim = ScriptSimulator()
        self.sim.max_instructions = int(self.max_steps.get())
        self.sim.load_script(self.script_id, self.current_file)
        self.pending_entry = entry_point
        self.seen_ext = 0
        self.seen_script = 0
        self.seen_dispatch = 0
        self.seen_resource = 0
        self._reset_instruction_markers()
        self._append("")
        self._append(f"Session started: {function_name} @ 0x{(entry_point or 0):X}")
        self._append("Use Step/Continue to execute.")

    def _log_step_result(self, rc: int):
        if not self.sim:
            return
        script = self.sim.scripts.get(self.script_id)
        state = script.state.name if script else "UNKNOWN"
        ins = self.sim.current_instruction
        if ins:
            params = " ".join(ins.params) if ins.params else ""
            self._append(
                f"[STEP] rc={rc} state={state} pc=0x{ins.offset:X} op=0x{ins.opcode:02X} {ins.name} {params}".rstrip()
            )
            self._mark_instruction(ins.offset)
        else:
            self._append(f"[STEP] rc={rc} state={state} (no instruction)")

        ext = self.sim.get_api_call_history()
        script_calls = self.sim.get_script_call_history()
        dispatch = self.sim.get_external_dispatch_history()
        resource = self.sim.get_resource_load_history()

        for e in ext[self.seen_ext:]:
            self._append(
                f"  [EXT] off=0x{e.offset:X} id={e.func_id} name={e.func_name} "
                f"impl={e.implemented} err={e.error} args={e.args_pretty}"
            )
        for e in script_calls[self.seen_script:]:
            self._append(
                f"  [SCRIPT] off=0x{e.offset:X} func_id={e.func_id} resolved={e.resolved} err={e.error}"
            )
        for e in dispatch[self.seen_dispatch:]:
            self._append(
                f"  [DISPATCH] off=0x{e.offset:X} encoded_id={e.encoded_id} dispatched={e.dispatched} "
                f"fallback_api={e.fallback_external_api} err={e.error}"
            )
        for e in resource[self.seen_resource:]:
            self._append(
                f"  [RES] off=0x{e.offset:X} resource={e.resource_id} cb={e.callback_func_id} "
                f"cb_invoked={e.callback_invoked} err={e.error}"
            )

        self.seen_ext = len(ext)
        self.seen_script = len(script_calls)
        self.seen_dispatch = len(dispatch)
        self.seen_resource = len(resource)

    def step_session(self):
        if not self.sim:
            messagebox.showwarning("warning", "start a session first")
            return
        entry = self.pending_entry
        rc = self.sim.execute_script(self.script_id, ExecutionMode.STEP, entry_point=entry)
        self.pending_entry = None
        self._log_step_result(rc)

    def continue_session(self):
        if not self.sim:
            messagebox.showwarning("warning", "start a session first")
            return
        budget = int(self.max_steps.get())
        steps = 0
        while steps < budget:
            script = self.sim.scripts.get(self.script_id)
            if not script or script.state.name in {"TERMINATED", "EXCEPTION"}:
                break
            entry = self.pending_entry if steps == 0 else None
            rc = self.sim.execute_script(self.script_id, ExecutionMode.STEP, entry_point=entry)
            self.pending_entry = None
            self._log_step_result(rc)
            steps += 1
            script = self.sim.scripts.get(self.script_id)
            if not script or script.state.name in {"TERMINATED", "EXCEPTION"}:
                break
        self._append(f"Continue finished after {steps} step(s).")

    def _run(self, entry_point: Optional[int], function_name: str):
        steps = int(self.max_steps.get())
        trace = run_dynamic_trace(self.current_file, max_steps=steps, entry_point=entry_point)
        self._mark_trace_events(trace.get("events", []))
        self._append("")
        if function_name:
            self._append(f"Run function: {function_name} @ 0x{(entry_point or 0):X}")
        else:
            self._append("Run default entry")
        self._append(f"Result: code={trace['result_code']} state={trace['state']}")
        self._append(f"Instruction count: {trace['stats']['instruction_count']}")
        self._append("API summary:")
        ext_summary = trace["summary"].get("external_api", [])
        script_summary = trace["summary"].get("script_function", [])
        dispatch_summary = trace["summary"].get("external_dispatch", [])
        resource_summary = trace["summary"].get("resource_load", [])
        self._append("  External API:")
        for s in ext_summary:
            fid = int(s.get("func_id", 0))
            self._append(
                f"    id={fid} (0x{(fid & 0xFFFFFFFF):08X}) {s['func_name']} count={s['count']} errors={s['error_count']}"
            )
        self._append("  Script Function:")
        for s in script_summary:
            self._append(
                f"    id={s['func_id']} count={s['count']} resolved={s['resolved_count']} errors={s['error_count']}"
            )
        self._append("  External Dispatch:")
        for s in dispatch_summary:
            self._append(
                f"    encoded_id={s['encoded_id']} count={s['count']} dispatched={s['dispatch_count']} "
                f"fallback_api={s['fallback_external_api_count']} errors={s['error_count']}"
            )
        self._append("  Resource Load:")
        for s in resource_summary:
            self._append(
                f"    resource_id={s['resource_id']} count={s['count']} callback_invoked={s['callback_invoked_count']} "
                f"errors={s['error_count']}"
            )
        self._append("Recent events:")
        for e in trace["events"][-20:]:
            args = ", ".join(f"0x{(int(v) & 0xFFFFFFFF):X}" for v in e["args_snapshot"]) if e["args_snapshot"] else "-"
            args_pretty = ", ".join(e.get("args_pretty", [])) if e.get("args_pretty") else "-"
            inferred = "; ".join(e.get("inferred_strings", [])) if e.get("inferred_strings") else "-"
            api_id = int(e.get("api_id", 0))
            opcode = int(e.get("opcode", 0))
            self._append(
                f"  #{e['step']:03d} pc=0x{e['offset']:X} op=0x{opcode:02X} type={e.get('call_type')} "
                f"api={api_id}(0x{(api_id & 0xFFFFFFFF):08X}) {e['api_name']} "
                f"implemented={e.get('implemented')} err={e.get('error')} "
                f"args=[{args}] args_pretty=[{args_pretty}] inferred=[{inferred}]"
            )
        self._append("Raw trace JSON (truncated to events):")
        self._append(json.dumps({"events": trace["events"][-10:]}, ensure_ascii=False, indent=2))

    def _append(self, text: str):
        self.log.insert(tk.END, text + "\n")
        self.log.see(tk.END)

    def _render_structure(self, parsed: Dict[str, Any]):
        result = parsed["result"]
        summary = parsed["summary"].to_dict()
        lines: List[str] = []
        lines.append("PAL4 Script Structure")
        lines.append("")
        lines.append(f"File: {summary.get('file_path')}")
        lines.append(f"Type: {summary.get('file_type')}")
        lines.append(f"Size: {summary.get('file_size')} bytes")
        lines.append(f"Instructions: {summary.get('instruction_count')}")
        lines.append(f"Functions: {summary.get('function_count')}")
        lines.append(f"Strings: {summary.get('string_count')}")
        lines.append("")

        header = getattr(result, "header", None)
        lines.append("Header")
        if header is None:
            lines.append("  (none)")
        else:
            lines.append(f"  signature: {getattr(header, 'signature', b'')}")
            lines.append(f"  version: {getattr(header, 'version', 0)}")
            lines.append(f"  file_size: {getattr(header, 'file_size', 0)}")
            lines.append(f"  code_section_offset: {getattr(header, 'code_section_offset', 0)}")
            lines.append(f"  data_section_offset: {getattr(header, 'data_section_offset', 0)}")
        lines.append("")

        lines.append(f"Sections ({len(result.sections)})")
        for sec in result.sections:
            lines.append(f"  - {sec.name}: type={sec.type} off=0x{sec.offset:X} size=0x{sec.size:X}")
        lines.append("")

        lines.append(f"Functions ({len(self.functions)})")
        for f in self.functions:
            lines.append(
                f"  - name={f['name']} id={f.get('function_id')} "
                f"entry=0x{(f.get('entry_offset') or 0):X} offset=0x{(f.get('offset') or 0):X}"
            )
        lines.append("")

        strings = getattr(result, "strings", []) or []
        lines.append(f"Strings Sample ({min(len(strings), 40)}/{len(strings)})")
        for s in strings[:40]:
            content = getattr(s, "content", "")
            lines.append(f"  - [{getattr(s, 'index', 0)}] off=0x{getattr(s, 'offset', 0):X} {content}")
        lines.append("")

        resources = getattr(result, "resources", []) or []
        lines.append(f"Resources ({len(resources)})")
        for r in resources[:60]:
            lines.append(
                f"  - id={getattr(r, 'resource_id', 0)} data_off=0x{getattr(r, 'resource_data_offset', 0):X} "
                f"size={getattr(r, 'size', 0)} flags=0x{getattr(r, 'flags', 0):X}"
            )
        self.structure_text.delete("1.0", tk.END)
        self.structure_text.insert(tk.END, "\n".join(lines))
        self.structure_text.see("1.0")

    def _render_instructions(self, instructions: List[Any]):
        self.instruction_row_by_offset = {}
        self.current_instr_offset = None
        self.visited_instr_offsets = set()
        for row in self.instr_tree.get_children():
            self.instr_tree.delete(row)
        for ins in instructions:
            params = " ".join(ins.params) if getattr(ins, "params", None) else ""
            row = self.instr_tree.insert(
                "",
                tk.END,
                values=(
                    "",
                    f"0x{ins.offset:X}",
                    f"0x{ins.opcode:02X}",
                    ins.name,
                    params,
                    ins.description,
                ),
            )
            self.instruction_row_by_offset[int(ins.offset)] = row

    def _set_row_exec_marker(self, offset: int, marker: str):
        row = self.instruction_row_by_offset.get(offset)
        if not row:
            return
        vals = list(self.instr_tree.item(row, "values"))
        if not vals:
            return
        vals[0] = marker
        self.instr_tree.item(row, values=vals)

    def _reset_instruction_markers(self):
        if not self.instruction_row_by_offset:
            return
        for off in list(self.instruction_row_by_offset.keys()):
            self._set_row_exec_marker(off, "")
        self.current_instr_offset = None
        self.visited_instr_offsets = set()

    def _mark_instruction(self, offset: int):
        if self.current_instr_offset is not None:
            prev = self.current_instr_offset
            if prev in self.visited_instr_offsets:
                self._set_row_exec_marker(prev, "✓")
            else:
                self._set_row_exec_marker(prev, "")
        self.visited_instr_offsets.add(offset)
        self._set_row_exec_marker(offset, "▶")
        self.current_instr_offset = offset
        row = self.instruction_row_by_offset.get(offset)
        if row:
            self.instr_tree.see(row)

    def _mark_trace_events(self, events: List[Dict[str, Any]]):
        self._reset_instruction_markers()
        if not events:
            return
        for e in events:
            off = int(e.get("offset", 0))
            if off in self.instruction_row_by_offset:
                self.visited_instr_offsets.add(off)
                self._set_row_exec_marker(off, "•")
        last_off = int(events[-1].get("offset", 0))
        if last_off in self.instruction_row_by_offset:
            self._set_row_exec_marker(last_off, "▶")
            self.current_instr_offset = last_off
            row = self.instruction_row_by_offset[last_off]
            self.instr_tree.see(row)

    def run(self):
        self.root.mainloop()


def launch_gui():
    PAL4ScriptGUI().run()
