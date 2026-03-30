const state = { files: [], currentFile: "", currentProbe: null, currentFunctions: [] };
const $ = (id) => document.getElementById(id);

async function fetchJson(url) {
  const response = await fetch(url);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `request failed: ${response.status}`);
  return payload;
}

function setStatus(message, isError = false) {
  const box = $("status-box");
  box.textContent = message;
  box.classList.toggle("error", isError);
}

function setLoading(loading) {
  $("loading-banner").classList.toggle("hidden", !loading);
  $("reload-current").disabled = loading || !state.currentFile;
}

function renderFileList() {
  const filter = $("file-filter").value.trim().toLowerCase();
  const list = $("file-list");
  list.innerHTML = "";
  for (const name of state.files.filter((item) => item.toLowerCase().includes(filter))) {
    const button = document.createElement("button");
    button.className = "file-button";
    if (name === state.currentFile) button.classList.add("active");
    button.textContent = name;
    button.addEventListener("click", () => loadFile(name));
    list.appendChild(button);
  }
}

function renderSummaryGrid(targetId, items) {
  const root = $(targetId);
  root.innerHTML = "";
  for (const [label, value] of items) {
    const row = document.createElement("div");
    row.className = "summary-item";
    row.innerHTML = `<div class="summary-label">${label}</div><div class="summary-value">${value}</div>`;
    root.appendChild(row);
  }
}

function renderChipGroup(targetId, values) {
  const root = $(targetId);
  root.innerHTML = "";
  if (!values || values.length === 0) {
    root.innerHTML = `<span class="empty-note">(none)</span>`;
    return;
  }
  for (const value of values) {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = String(value);
    root.appendChild(chip);
  }
}

function renderBlocks(blocks) {
  const tbody = $("blocks-body");
  tbody.innerHTML = "";
  for (const block of blocks) {
    const size = Number(block.end) - Number(block.start);
    const tr = document.createElement("tr");
    for (const value of [block.name, block.start, block.end, size, block.count]) {
      const td = document.createElement("td");
      td.textContent = String(value);
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
}

function renderFunctions(functions) {
  const tbody = $("functions-body");
  const select = $("function-select");
  tbody.innerHTML = "";
  select.innerHTML = "";
  for (const fn of functions) {
    const tr = document.createElement("tr");
    for (const value of [fn.function_id, fn.name, fn.entry_offset, fn.bytecode_vm_bytes, fn.offset]) {
      const td = document.createElement("td");
      td.textContent = String(value);
      tr.appendChild(td);
    }
    tbody.appendChild(tr);

    const option = document.createElement("option");
    option.value = fn.name;
    option.textContent = `${fn.function_id}: ${fn.name}`;
    select.appendChild(option);
  }
  $("load-disasm").disabled = functions.length === 0;
}

function renderComplex(records) {
  const tbody = $("complex-body");
  tbody.innerHTML = "";
  for (const record of records) {
    const tr = document.createElement("tr");
    for (const value of [
      record.offset,
      record.name,
      record.bytecode_compact_offset,
      record.field_38_value,
      record.typeinfo_count,
      record.bytecode_vm_bytes,
      record.pair_count,
      record.tail_count,
    ]) {
      const td = document.createElement("td");
      td.textContent = String(value);
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
}

function renderProbe(probe) {
  const layout = probe.layout_probe;
  state.currentProbe = probe;
  $("hero-title").textContent = state.currentFile;
  $("hero-subtitle").textContent = layout.ok
    ? "结构读取成功。下方数据来自本地运行时的实时 probe。"
    : `结构读取失败：${layout.error}`;

  $("metric-source").textContent = probe.function_table_source;
  $("metric-functions").textContent = String(probe.function_count);
  $("metric-complex").textContent = String(layout.section_complex_func_count);
  $("metric-typeinfo").textContent = String(layout.total_typeinfo_count);
  $("metric-size").textContent = `${probe.file_size} bytes`;
  $("metric-layout").textContent = layout.ok ? "PASS" : "FAIL";
  $("metric-layout").classList.toggle("good", Boolean(layout.ok));

  renderSummaryGrid("summary-grid", [
    ["Header Size - 4", probe.header_size_minus_4],
    ["Header Word 1", probe.header_word_1],
    ["Header Check", probe.header_size_check],
    ["Parse End", layout.parse_end_offset],
    ["Trailing Bytes", layout.trailing_bytes],
    ["Section Method Count", layout.section_method_count],
    ["Section String Lookup Count", layout.section_string_lookup_count],
    ["Section Simple Type Count", layout.section_simple_type_count],
    ["Section Complex Func Count", layout.section_complex_func_count],
    ["Section Blob Count", layout.section_blob_count],
    ["Section Module Count", layout.section_module_count],
    ["First Function", probe.first_function || "-"],
  ]);

  renderSummaryGrid("typeinfo-grid", [
    ["Total TypeInfo", layout.total_typeinfo_count],
    ["Complex Branch", layout.total_typeinfo_complex_branch_count],
    ["Basic Branch", layout.total_typeinfo_basic_branch_count],
    ["Array Basic", layout.total_typeinfo_array_basic_count],
    ["Optional Wrapper", layout.total_typeinfo_optional_wrapper_count],
    ["Reference Flag", layout.total_typeinfo_reference_flag_count],
    ["Basic String Lookup", layout.total_typeinfo_basic_string_lookup_count],
    ["Total Strings Read", layout.total_string_reads],
    ["Bytecode VM Bytes", layout.total_bytecode_vm_bytes],
    ["Bytecode Compact Bytes", layout.total_bytecode_compact_bytes],
    ["Instruction Count", layout.total_bytecode_instruction_count],
    ["Debug First Bytecode Len", layout.debug_first_complex_bytecode_len],
  ]);

  renderBlocks(layout.blocks || []);
  renderComplex(layout.complex_records || []);
  renderChipGroup("runtime-strings", probe.runtime_strings || []);
  renderChipGroup("string-identifiers", layout.string_identifiers || []);
  renderChipGroup("raw-identifiers", layout.string_identifiers_from_csb || []);
  renderChipGroup("blob-sizes", layout.blob_sizes || []);
  renderChipGroup("module-values", layout.module_tail_values || []);
  renderChipGroup("method-names", layout.method_names || []);
  $("raw-json").textContent = JSON.stringify(probe, null, 2);
}

async function loadDisasm() {
  if (!state.currentFile) return;
  const functionName = $("function-select").value;
  if (!functionName) return;
  $("disasm-output").textContent = "正在加载反汇编…";
  try {
    const payload = await fetchJson(`/api/disasm?file=${encodeURIComponent(state.currentFile)}&function=${encodeURIComponent(functionName)}&max_instructions=180`);
    $("disasm-output").textContent = payload.text;
  } catch (error) {
    $("disasm-output").textContent = `反汇编加载失败：${error.message}`;
  }
}

async function loadFile(fileName) {
  state.currentFile = fileName;
  renderFileList();
  setLoading(true);
  setStatus(`正在解析 ${fileName} …`);
  try {
    const [probe, functions] = await Promise.all([
      fetchJson(`/api/probe?file=${encodeURIComponent(fileName)}`),
      fetchJson(`/api/functions?file=${encodeURIComponent(fileName)}`),
    ]);
    state.currentFunctions = functions.functions || [];
    renderProbe(probe);
    renderFunctions(state.currentFunctions);
    $("disasm-output").textContent = "选择函数后点击“查看反汇编”。";
    setStatus(`已加载 ${fileName}`);
  } catch (error) {
    setStatus(`加载失败：${error.message}`, true);
    $("raw-json").textContent = error.message;
  } finally {
    setLoading(false);
  }
}

async function loadFiles() {
  setStatus("正在读取文件列表…");
  try {
    const [status, files] = await Promise.all([fetchJson("/api/status"), fetchJson("/api/files")]);
    state.files = files.files || [];
    setStatus(`本地运行时已连接，发现 ${status.file_count} 个 CSB 文件。`);
    renderFileList();
    if (state.files.length > 0 && !state.currentFile) await loadFile(state.files[0]);
  } catch (error) {
    setStatus(`初始化失败：${error.message}`, true);
  }
}

$("refresh-files").addEventListener("click", loadFiles);
$("reload-current").addEventListener("click", () => state.currentFile && loadFile(state.currentFile));
$("load-disasm").addEventListener("click", loadDisasm);
$("file-filter").addEventListener("input", renderFileList);
loadFiles();
