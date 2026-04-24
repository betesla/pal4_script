const data = JSON.parse(document.getElementById("story-data").textContent);

const state = {
  nodeFilter: "",
  assignmentFilter: "",
  moduleFilter: "ALL",
  sortMode: "code",
  detailMode: "all",
  selectedCode: null,
  selectedRecord: null,
};

const $ = (id) => document.getElementById(id);

function formatCount(value) {
  return new Intl.NumberFormat("zh-CN").format(value);
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function summarizeNode(node) {
  return node.label || "未命名剧情码";
}

function truncateLabel(text, limit = 18) {
  const value = text || "未命名";
  return value.length > limit ? `${value.slice(0, limit - 1)}…` : value;
}

function collectModules() {
  const modules = new Set(["ALL"]);
  for (const item of data.modules) {
    modules.add(item.module);
  }
  return Array.from(modules);
}

function activeNodes() {
  const q = state.nodeFilter.trim().toLowerCase();
  let nodes = data.nodes.slice();
  if (state.moduleFilter !== "ALL") {
    nodes = nodes.filter((node) =>
      node.assignments.some((item) => item.module === state.moduleFilter) ||
      node.condition_refs.some((item) => item.module === state.moduleFilter),
    );
  }
  if (q) {
    nodes = nodes.filter((node) => {
      const hay = [
        String(node.code),
        node.hex || "",
        node.label || "",
        node.chapter || "",
        node.story_desc || "",
        node.mission_name || "",
        node.story_name || "",
        ...node.assignments.map((item) => `${item.module} ${item.function} ${item.source_line}`),
        ...node.condition_refs.map((item) => `${item.module} ${item.function} ${item.condition}`),
      ].join("\n").toLowerCase();
      return hay.includes(q);
    });
  }
  if (state.sortMode === "assignments") {
    nodes.sort((a, b) => b.assignments.length - a.assignments.length || a.code - b.code);
  } else if (state.sortMode === "conditions") {
    nodes.sort((a, b) => b.condition_refs.length - a.condition_refs.length || a.code - b.code);
  } else {
    nodes.sort((a, b) => a.code - b.code);
  }
  return nodes;
}

function recordsForSelectedNode() {
  const node = data.nodes.find((item) => item.code === state.selectedCode);
  if (!node) {
    return { node: null, assignments: [], conditions: [] };
  }
  const q = state.assignmentFilter.trim().toLowerCase();
  const matchRecord = (item, extraText = "") => {
    if (state.moduleFilter !== "ALL" && item.module !== state.moduleFilter) {
      return false;
    }
    if (!q) {
      return true;
    }
    return `${item.module} ${item.function} ${item.source_line || ""} ${item.condition || ""} ${extraText}`
      .toLowerCase()
      .includes(q);
  };
  return {
    node,
    assignments: node.assignments.filter((item) => matchRecord(item, item.condition_stack.join(" "))),
    conditions: node.condition_refs.filter((item) => matchRecord(item, item.referenced_labels.join(" "))),
  };
}

function edgesForSelectedNode() {
  const code = state.selectedCode;
  const node = data.nodes.find((item) => item.code === code) || null;
  if (!node) {
    return { node: null, incoming: [], outgoing: [] };
  }
  const incoming = data.edges
    .filter((edge) => edge.target_code === code && (state.moduleFilter === "ALL" || edge.modules.includes(state.moduleFilter)))
    .sort((a, b) => b.count - a.count || a.source_code - b.source_code);
  const outgoing = data.edges
    .filter((edge) => edge.source_code === code && (state.moduleFilter === "ALL" || edge.modules.includes(state.moduleFilter)))
    .sort((a, b) => b.count - a.count || a.target_code - b.target_code);
  return { node, incoming, outgoing };
}

function renderHeader() {
  $("metric-files").textContent = formatCount(data.file_count);
  $("metric-nodes").textContent = formatCount(data.nodes.length);
  $("metric-assignments").textContent = formatCount(data.assignment_count);
  $("metric-conditions").textContent = formatCount(data.condition_ref_count);

  const current = data.nodes.find((item) => item.code === state.selectedCode);
  $("selected-title").textContent = current ? `${current.code}  ${summarizeNode(current)}` : "请选择一个剧情节点";
  $("selected-hex").textContent = current ? current.hex : "-";
  $("selected-sub").innerHTML = current
    ? `当前节点：<strong>${escapeHtml(current.label || "未命名剧情码")}</strong><br />数据源：<strong>${escapeHtml(
        data.source_dir,
      )}</strong>。生成时间：<strong>${escapeHtml(data.generated_at)}</strong>`
    : `当前数据源：<strong>${escapeHtml(data.source_dir)}</strong>。生成时间：<strong>${escapeHtml(data.generated_at)}</strong>`;
}

function renderSidebar() {
  const root = $("node-list");
  root.innerHTML = "";
  const nodes = activeNodes();
  if (nodes.length === 0) {
    root.innerHTML = '<div class="empty">没有匹配的剧情节点。</div>';
    return;
  }
  if (!nodes.some((item) => item.code === state.selectedCode)) {
    state.selectedCode = nodes[0].code;
  }
  for (const node of nodes) {
    const div = document.createElement("div");
    div.className = "node-item";
    if (node.code === state.selectedCode) {
      div.classList.add("active");
    }
    div.innerHTML = `
      <div class="node-code">${node.code} <span class="chip">${node.hex}</span></div>
      <div class="node-title">${escapeHtml(node.label || "未命名剧情码")}</div>
      <div class="node-meta">
        <span class="chip">赋值 ${node.assignments.length}</span>
        <span class="chip">条件 ${node.condition_refs.length}</span>
      </div>
    `;
    div.addEventListener("click", () => {
      state.selectedCode = node.code;
      state.selectedRecord = null;
      renderAll();
    });
    root.appendChild(div);
  }
}

function renderAssignments(assignments) {
  const tbody = $("assignments-body");
  tbody.innerHTML = "";
  if (assignments.length === 0) {
    tbody.innerHTML = '<tr><td colspan="5" class="empty">当前节点没有匹配的赋值记录。</td></tr>';
    return;
  }
  for (const item of assignments) {
    const tr = document.createElement("tr");
    if (state.selectedRecord && state.selectedRecord.kind === "assignment" && state.selectedRecord.item === item) {
      tr.classList.add("active-row");
    }
    tr.innerHTML = `
      <td>${item.module}</td>
      <td>${item.function}</td>
      <td>${item.line}</td>
      <td>${item.target_code}</td>
      <td>${escapeHtml(item.source_line)}</td>
    `;
    tr.addEventListener("click", () => {
      state.selectedRecord = { kind: "assignment", item };
      renderAll();
    });
    tbody.appendChild(tr);
  }
}

function renderConditions(conditions) {
  const tbody = $("conditions-body");
  tbody.innerHTML = "";
  if (conditions.length === 0) {
    tbody.innerHTML = '<tr><td colspan="4" class="empty">当前节点没有匹配的条件引用。</td></tr>';
    return;
  }
  for (const item of conditions) {
    const tr = document.createElement("tr");
    if (state.selectedRecord && state.selectedRecord.kind === "condition" && state.selectedRecord.item === item) {
      tr.classList.add("active-row");
    }
    tr.innerHTML = `
      <td>${item.module}</td>
      <td>${item.function}</td>
      <td>${item.line}</td>
      <td>${escapeHtml(item.condition)}</td>
    `;
    tr.addEventListener("click", () => {
      state.selectedRecord = { kind: "condition", item };
      renderAll();
    });
    tbody.appendChild(tr);
  }
}

function renderDetail() {
  const root = $("detail-pane");
  root.innerHTML = "";
  if (!state.selectedRecord) {
    root.innerHTML = '<div class="empty">点击右侧表格中的一条记录，查看它的源码片段和条件路径。</div>';
    return;
  }

  const selected = state.selectedRecord;
  const item = selected.item;
  const info = document.createElement("div");
  info.className = "detail-box";

  let targetHtml = "";
  if (selected.kind === "assignment") {
    targetHtml = `${item.target_code} / ${escapeHtml(item.target_label || "未命名")}`;
  } else {
    targetHtml = item.referenced_codes
      .map((code, index) => `${code} / ${escapeHtml(item.referenced_labels[index] || "未命名")}`)
      .join("<br />");
  }

  info.innerHTML = `
    <h4>${selected.kind === "assignment" ? "剧情码赋值点" : "剧情码条件引用"}</h4>
    <div class="kv">
      <div class="k">模块</div><div>${item.module}</div>
      <div class="k">函数</div><div>${item.function}</div>
      <div class="k">行号</div><div>${item.line}</div>
      <div class="k">${selected.kind === "assignment" ? "目标节点" : "引用节点"}</div>
      <div>${targetHtml}</div>
    </div>
  `;
  root.appendChild(info);

  if (selected.kind === "assignment") {
    const pathBox = document.createElement("div");
    pathBox.className = "detail-box";
    pathBox.innerHTML = "<h4>局部条件路径</h4>";
    if (item.condition_stack.length === 0) {
      pathBox.innerHTML += '<div class="empty">该赋值点没有显式的外层条件包裹。</div>';
    } else {
      const list = document.createElement("div");
      list.className = "path-list";
      for (const cond of item.condition_stack) {
        const div = document.createElement("div");
        div.className = "path-item";
        div.textContent = cond;
        list.appendChild(div);
      }
      pathBox.appendChild(list);
    }
    root.appendChild(pathBox);
  }

  const snippetBox = document.createElement("div");
  snippetBox.className = "detail-box";
  snippetBox.innerHTML = "<h4>源码片段</h4>";
  const pre = document.createElement("pre");
  pre.className = "snippet";
  pre.innerHTML = item.snippet
    .map((row) => {
      const line = `${String(row.line).padStart(4, "0")}: ${escapeHtml(row.text)}`;
      return row.highlight ? `<mark>${line}</mark>` : line;
    })
    .join("\n");
  snippetBox.appendChild(pre);
  root.appendChild(snippetBox);
}

function renderModules() {
  const root = $("module-grid");
  root.innerHTML = "";
  for (const item of data.modules.slice().sort((a, b) => b.assignment_count - a.assignment_count || a.module.localeCompare(b.module))) {
    const div = document.createElement("div");
    div.className = "module-card";
    div.innerHTML = `
      <div class="name">${item.module}</div>
      <div class="meta">赋值点：${item.assignment_count}<br />条件引用：${item.condition_ref_count}</div>
    `;
    root.appendChild(div);
  }
}

function renderGraph() {
  const svg = $("node-graph");
  const empty = $("graph-empty");
  const summary = $("graph-summary");
  const tbody = $("graph-edges-body");
  svg.innerHTML = "";
  tbody.innerHTML = "";

  const { node, incoming, outgoing } = edgesForSelectedNode();
  if (!node) {
    empty.classList.remove("hidden");
    summary.textContent = "未选择节点";
    return;
  }

  const allEdges = [...incoming.map((edge) => ({ ...edge, direction: "in" })), ...outgoing.map((edge) => ({ ...edge, direction: "out" }))];
  summary.innerHTML = `当前节点：<strong>${node.code}</strong><br />前置边：<strong>${incoming.length}</strong><br />后继边：<strong>${outgoing.length}</strong>`;

  if (allEdges.length === 0) {
    empty.classList.remove("hidden");
    tbody.innerHTML = '<tr><td colspan="3" class="empty">该节点当前没有解析到直接跳转边。</td></tr>';
    return;
  }

  empty.classList.add("hidden");
  const width = 1200;
  const height = 560;
  const centerX = width / 2;
  const centerY = height / 2;
  const leftX = 180;
  const rightX = width - 180;

  const incomingNodes = incoming.slice(0, 10);
  const outgoingNodes = outgoing.slice(0, 10);

  const positionNodes = (items, x, side) => {
    const gap = height / (items.length + 1);
    return items.map((edge, index) => ({
      code: side === "in" ? edge.source_code : edge.target_code,
      label: side === "in" ? edge.source_label : edge.target_label,
      x,
      y: gap * (index + 1),
      edge,
      side,
    }));
  };

  const leftNodes = positionNodes(incomingNodes, leftX, "in");
  const rightNodes = positionNodes(outgoingNodes, rightX, "out");

  const createSvg = (name) => document.createElementNS("http://www.w3.org/2000/svg", name);

  const marker = createSvg("defs");
  marker.innerHTML = `
    <marker id="arrow-head" orient="auto" markerWidth="8" markerHeight="8" refX="6.5" refY="3.5">
      <path d="M0,0 L7,3.5 L0,7 z" fill="#c09b7d"></path>
    </marker>
    <marker id="arrow-head-active" orient="auto" markerWidth="8" markerHeight="8" refX="6.5" refY="3.5">
      <path d="M0,0 L7,3.5 L0,7 z" fill="#8a3b12"></path>
    </marker>
  `;
  svg.appendChild(marker);

  const drawNode = (item, isCurrent = false) => {
    const group = createSvg("g");
    group.classList.add("graph-node");
    group.classList.add(isCurrent ? "current" : "related");
    group.setAttribute("transform", `translate(${item.x}, ${item.y})`);
    group.style.cursor = "pointer";

    const rect = createSvg("rect");
    rect.setAttribute("x", isCurrent ? -110 : -95);
    rect.setAttribute("y", isCurrent ? -42 : -34);
    rect.setAttribute("width", isCurrent ? 220 : 190);
    rect.setAttribute("height", isCurrent ? 84 : 68);
    group.appendChild(rect);

    const codeText = createSvg("text");
    codeText.setAttribute("class", "code");
    codeText.setAttribute("x", 0);
    codeText.setAttribute("y", -8);
    codeText.setAttribute("text-anchor", "middle");
    codeText.textContent = String(item.code);
    group.appendChild(codeText);

    const labelText = createSvg("text");
    labelText.setAttribute("class", "label");
    labelText.setAttribute("x", 0);
    labelText.setAttribute("y", 16);
    labelText.setAttribute("text-anchor", "middle");
    labelText.textContent = truncateLabel(item.label, isCurrent ? 24 : 18);
    group.appendChild(labelText);

    group.addEventListener("click", () => {
      state.selectedCode = item.code;
      state.selectedRecord = null;
      renderAll();
    });
    svg.appendChild(group);
  };

  const drawEdge = (fromX, fromY, toX, toY, count, active = false) => {
    const path = createSvg("path");
    path.setAttribute("class", active ? "graph-link active" : "graph-link");
    const dx = Math.abs(toX - fromX) * 0.45;
    path.setAttribute("d", `M ${fromX} ${fromY} C ${fromX + dx} ${fromY}, ${toX - dx} ${toY}, ${toX} ${toY}`);
    path.setAttribute("marker-end", `url(#${active ? "arrow-head-active" : "arrow-head"})`);
    svg.appendChild(path);

    const label = createSvg("text");
    label.setAttribute("class", "graph-link-label");
    label.setAttribute("x", String((fromX + toX) / 2));
    label.setAttribute("y", String((fromY + toY) / 2 - 6));
    label.setAttribute("text-anchor", "middle");
    label.textContent = String(count);
    svg.appendChild(label);
  };

  for (const item of leftNodes) {
    drawEdge(item.x + 95, item.y, centerX - 110, centerY, item.edge.count);
  }
  for (const item of rightNodes) {
    drawEdge(centerX + 110, centerY, item.x - 95, item.y, item.edge.count, true);
  }

  for (const item of leftNodes) {
    drawNode(item);
  }
  drawNode({ code: node.code, label: node.label, x: centerX, y: centerY }, true);
  for (const item of rightNodes) {
    drawNode(item);
  }

  const rows = allEdges.slice(0, 20);
  for (const edge of rows) {
    const tr = document.createElement("tr");
    const peerCode = edge.direction === "in" ? edge.source_code : edge.target_code;
    const peerLabel = edge.direction === "in" ? edge.source_label : edge.target_label;
    tr.innerHTML = `
      <td>${edge.direction === "in" ? "前置" : "后继"}</td>
      <td>${peerCode} / ${escapeHtml(peerLabel || "未命名")}</td>
      <td>${edge.count}</td>
    `;
    tr.addEventListener("click", () => {
      state.selectedCode = peerCode;
      state.selectedRecord = null;
      renderAll();
    });
    tbody.appendChild(tr);
  }
}

function renderSelectionStats() {
  const { node, assignments, conditions } = recordsForSelectedNode();
  if (!node) {
    $("selection-stats").textContent = "未选择节点";
    return;
  }
  $("selection-stats").innerHTML = `赋值 ${assignments.length} 条<br />条件 ${conditions.length} 条`;
}

function renderAll() {
  renderHeader();
  renderSidebar();
  const { assignments, conditions } = recordsForSelectedNode();
  renderAssignments(state.detailMode === "conditions" ? [] : assignments);
  renderConditions(state.detailMode === "assignments" ? [] : conditions);
  renderSelectionStats();
  renderGraph();
  renderModules();
  renderDetail();
}

function initFilters() {
  const moduleFilter = $("module-filter");
  moduleFilter.innerHTML = collectModules()
    .map((name) => `<option value="${name}">${name === "ALL" ? "全部模块" : name}</option>`)
    .join("");
  moduleFilter.value = state.moduleFilter;
  moduleFilter.addEventListener("change", (event) => {
    state.moduleFilter = event.target.value;
    state.selectedRecord = null;
    renderAll();
  });

  $("node-search").addEventListener("input", (event) => {
    state.nodeFilter = event.target.value;
    state.selectedRecord = null;
    renderAll();
  });

  $("assignment-filter").addEventListener("input", (event) => {
    state.assignmentFilter = event.target.value;
    state.selectedRecord = null;
    renderAll();
  });

  $("sort-select").addEventListener("change", (event) => {
    state.sortMode = event.target.value;
    renderAll();
  });

  $("detail-mode").addEventListener("change", (event) => {
    state.detailMode = event.target.value;
    state.selectedRecord = null;
    renderAll();
  });
}

function init() {
  if (data.nodes.length > 0) {
    state.selectedCode = data.nodes[0].code;
  }
  initFilters();
  renderAll();
}

init();
