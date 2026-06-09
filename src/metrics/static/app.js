const COLORS = {
  blue: "rgba(82, 123, 255, 0.88)",
  teal: "rgba(45, 212, 191, 0.88)",
  green: "rgba(74, 222, 128, 0.88)",
  amber: "rgba(251, 191, 36, 0.9)",
  red: "rgba(248, 113, 113, 0.9)",
  violet: "rgba(167, 139, 250, 0.88)",
  grid: "rgba(42, 49, 68, 0.72)",
  text: "#97a3b8",
};

let charts = {};
let refreshInterval = 30;
let hoursBack = 24;

const rangeLabels = {
  1: "Ultima hora",
  6: "Ultimas 6 horas",
  24: "Ultimas 24 horas",
  168: "Ultimos 7 dias",
};

Chart.defaults.color = COLORS.text;
Chart.defaults.font.family = '"Segoe UI", system-ui, sans-serif';

function fmtNumber(value) {
  return new Intl.NumberFormat("es-ES").format(value ?? 0);
}

function fmtMs(value) {
  return `${Number(value || 0).toFixed(1)} ms`;
}

function fmtPct(value) {
  return `${Number(value || 0).toFixed(1)}%`;
}

function fmtTime(value) {
  if (!value) return "-";
  return new Date(value.replace(" ", "T") + "Z").toLocaleString("es-ES", {
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
  });
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = String(value ?? "");
  return div.innerHTML;
}

function setStatus(ok) {
  const dot = document.getElementById("status-dot");
  const label = document.getElementById("status-label");
  const pill = document.getElementById("health-pill");
  if (dot) dot.className = `status-dot ${ok ? "ok" : "error"}`;
  if (label) label.textContent = ok ? "Conectado" : "Error de conexion";
  if (pill) {
    pill.textContent = ok ? "API activa" : "Sin conexion";
    pill.className = `pill ${ok ? "" : "danger"}`;
  }
}

function showError(message) {
  document.getElementById("error-container").innerHTML =
    `<div class="error-banner">${escapeHtml(message)}</div>`;
  setStatus(false);
}

function clearError() {
  document.getElementById("error-container").innerHTML = "";
  setStatus(true);
}

function severityClass(value, warning, error) {
  if (value >= error) return "danger";
  if (value >= warning) return "warning";
  return "good";
}

function chartOptions(extra = {}) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { labels: { boxWidth: 10, usePointStyle: true } },
      tooltip: { backgroundColor: "#111827", borderColor: "#334155", borderWidth: 1 },
    },
    scales: {
      x: { grid: { color: "transparent" }, ticks: { maxRotation: 0 } },
      y: { beginAtZero: true, grid: { color: COLORS.grid } },
    },
    ...extra,
  };
}

function upsertChart(key, config) {
  if (charts[key]) {
    charts[key].data = config.data;
    charts[key].options = config.options;
    charts[key].update();
    return;
  }
  charts[key] = new Chart(document.getElementById(key), config);
}

function updateSystemMetrics(system) {
  const cpu = system.cpu_usage_percent?.value ?? null;
  const mem = system.memory_usage_percent?.value ?? null;
  const disk = system.system_disk_usage_percent?.value ?? null;
  const pdfs = system.pdf_count?.value ?? null;
  const logs = system.logs_disk_usage_mb?.value ?? null;

  setText("sys-cpu", cpu !== null ? fmtPct(cpu) : "-");
  setText("sys-memory", mem !== null ? fmtPct(mem) : "-");
  setText("sys-disk", disk !== null ? fmtPct(disk) : "-");
  setText("sys-logs", logs !== null ? `${logs} MB` : "-");
  setText("sys-pdfs", pdfs !== null ? fmtNumber(pdfs) : "-");

  [
    ["sys-cpu", cpu, 70, 90],
    ["sys-memory", mem, 75, 90],
    ["sys-disk", disk, 80, 95],
  ].forEach(([id, value, warn, err]) => {
    const el = document.getElementById(id);
    if (el && value !== null) el.className = severityClass(value, warn, err);
  });
}

function updateKpis(data) {
  const req = data.requests.overall;
  const agent = data.agent;
  const llmProviders = data.llm.providers || [];
  const llmAvg = llmProviders.length
    ? llmProviders.reduce((sum, p) => sum + (p.avg_latency_ms || 0), 0) / llmProviders.length
    : agent.avg_llm_latency_ms;

  setText("total-requests", fmtNumber(req.total_requests));
  setText("request-detail", `${req.client_error_count} errores 4xx, ${req.server_error_count} errores 5xx`);
  setText("avg-latency", fmtMs(req.avg_latency_ms));
  setText("max-latency", `max ${fmtMs(req.max_latency_ms)}`);
  setText("server-error-rate", `${fmtPct(req.error_rate)}`);
  setText("client-error-count", `4xx ${fmtNumber(req.client_error_count)}`);
  setText("total-iterations", fmtNumber(agent.total_iterations));
  setText("avg-iterations", `${Number(agent.avg_iterations_per_request || 0).toFixed(2)} iter/request`);
  setText("avg-tool-latency", fmtMs(agent.avg_tool_latency_ms));
  setText("success-rate", `exito ${fmtPct(agent.success_rate)}`);
  setText("avg-llm-latency", fmtMs(llmAvg));
  setText("llm-summary", llmProviders.length ? `${llmProviders.length} proveedor(es)` : "sin checks");
}

function updateTrafficChart(timeseries) {
  const labels = timeseries.map((row) => fmtTime(row.bucket));
  upsertChart("traffic-chart", {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Requests",
          data: timeseries.map((row) => row.request_count),
          borderColor: COLORS.blue,
          backgroundColor: "rgba(82, 123, 255, 0.12)",
          fill: true,
          tension: 0.28,
          yAxisID: "y",
        },
        {
          label: "Latencia ms",
          data: timeseries.map((row) => row.avg_latency_ms),
          borderColor: COLORS.teal,
          backgroundColor: "rgba(45, 212, 191, 0.08)",
          tension: 0.28,
          yAxisID: "y1",
        },
        {
          label: "Errores",
          data: timeseries.map((row) => row.client_errors + row.server_errors),
          borderColor: COLORS.red,
          backgroundColor: "rgba(248, 113, 113, 0.1)",
          tension: 0.2,
          yAxisID: "y",
        },
      ],
    },
    options: chartOptions({
      scales: {
        x: { grid: { color: "transparent" }, ticks: { maxRotation: 0, autoSkip: true } },
        y: { beginAtZero: true, grid: { color: COLORS.grid }, title: { display: true, text: "requests" } },
        y1: {
          beginAtZero: true,
          position: "right",
          grid: { drawOnChartArea: false },
          title: { display: true, text: "ms" },
        },
      },
    }),
  });
}

function updateSystemChart(history) {
  const cpu = history.cpu_usage_percent || [];
  const labels = cpu.map((row) => fmtTime(row.timestamp));
  const valuesFor = (key) => (history[key] || []).map((row) => row.value);
  upsertChart("system-chart", {
    type: "line",
    data: {
      labels,
      datasets: [
        { label: "CPU", data: valuesFor("cpu_usage_percent"), borderColor: COLORS.amber, tension: 0.25 },
        { label: "Memoria", data: valuesFor("memory_usage_percent"), borderColor: COLORS.violet, tension: 0.25 },
        { label: "Disco", data: valuesFor("system_disk_usage_percent"), borderColor: COLORS.green, tension: 0.25 },
      ],
    },
    options: chartOptions({ plugins: { legend: { position: "bottom" } } }),
  });
}

function updateEndpointChart(endpoints) {
  const top = (endpoints || []).slice(0, 8);
  upsertChart("endpoint-chart", {
    type: "bar",
    data: {
      labels: top.map((e) => e.endpoint),
      datasets: [{ label: "Requests", data: top.map((e) => e.request_count), backgroundColor: COLORS.blue }],
    },
    options: chartOptions({ indexAxis: "y", plugins: { legend: { display: false } } }),
  });
}

function updateToolsChart(tools) {
  const top = (tools || []).slice(0, 8);
  upsertChart("tools-chart", {
    type: "bar",
    data: {
      labels: top.map((tool) => tool.tool_name),
      datasets: [{ label: "Calls", data: top.map((tool) => tool.usage_count), backgroundColor: COLORS.teal }],
    },
    options: chartOptions({ indexAxis: "y", plugins: { legend: { display: false } } }),
  });
}

function renderEndpoints(endpoints) {
  const container = document.getElementById("endpoints-summary");
  if (!endpoints?.length) {
    container.innerHTML = '<p class="empty-state">Sin datos de endpoints</p>';
    return;
  }
  container.innerHTML = endpoints.slice(0, 10).map((endpoint) => `
    <div class="list-item">
      <span class="list-item-name">${escapeHtml(endpoint.endpoint)}</span>
      <div class="list-item-meta">
        <span>${fmtNumber(endpoint.request_count)} req</span>
        <span>${fmtMs(endpoint.avg_latency_ms)}</span>
        <span class="${endpoint.server_error_count ? "danger" : "good"}">${endpoint.server_error_count} 5xx</span>
      </div>
    </div>
  `).join("");
}

function renderTools(tools) {
  const container = document.getElementById("tools-summary");
  if (!tools?.length) {
    container.innerHTML = '<p class="empty-state">Sin uso de herramientas</p>';
    return;
  }
  container.innerHTML = tools.slice(0, 10).map((tool) => `
    <div class="list-item">
      <span class="list-item-name">${escapeHtml(tool.tool_name)}</span>
      <div class="list-item-meta">
        <span>${fmtNumber(tool.usage_count)} calls</span>
        <span>${fmtMs(tool.avg_latency_ms)}</span>
      </div>
    </div>
  `).join("");
}

function renderSecurity(securityData) {
  const container = document.getElementById("security-events");
  const entries = Object.entries(securityData || {});
  if (!entries.length) {
    container.innerHTML = '<p class="empty-state good">Sin eventos de seguridad</p>';
    return;
  }
  container.innerHTML = entries.map(([event, count]) => `
    <div class="list-item">
      <span class="list-item-name">${escapeHtml(event)}</span>
      <span class="count-badge">${fmtNumber(count)}</span>
    </div>
  `).join("");
}

function renderPdfs(pdfData) {
  const container = document.getElementById("pdf-summary");
  if (!pdfData || pdfData.total_extractions === 0) {
    container.innerHTML = '<p class="empty-state">Sin extracciones registradas</p>';
    return;
  }
  container.innerHTML = `
    <div class="metric-row"><span>Extracciones</span><strong>${fmtNumber(pdfData.total_extractions)}</strong></div>
    <div class="metric-row"><span>Exito</span><strong>${fmtPct(pdfData.success_rate)}</strong></div>
    <div class="metric-row"><span>Tiempo medio</span><strong>${fmtMs(pdfData.avg_extraction_time_ms)}</strong></div>
    <div class="metric-row"><span>Paginas medias</span><strong>${Number(pdfData.avg_page_count || 0).toFixed(1)}</strong></div>
  `;
}

function renderRecentErrors(errors) {
  const container = document.getElementById("recent-errors");
  if (!errors?.length) {
    container.innerHTML = '<p class="empty-state good">Sin errores recientes</p>';
    return;
  }
  container.innerHTML = errors.map((error) => `
    <div class="list-item">
      <span class="list-item-name">${escapeHtml(error.method)} ${escapeHtml(error.endpoint)}</span>
      <div class="list-item-meta">
        <span>${fmtTime(error.timestamp)}</span>
        <span class="${error.status_code >= 500 ? "danger" : "warning"}">${error.status_code}</span>
        <span>${fmtMs(error.latency_ms)}</span>
      </div>
    </div>
  `).join("");
}

function renderLLMProviders(llmData) {
  const container = document.getElementById("llm-providers");
  if (!llmData.providers?.length) {
    container.innerHTML = '<p class="empty-state">Sin datos de LLM</p>';
    return;
  }
  container.innerHTML = llmData.providers.map((provider) => {
    const cls = provider.uptime >= 95 ? "good" : provider.uptime >= 80 ? "warning" : "danger";
    return `
      <div class="list-item">
        <span class="list-item-name">${escapeHtml(provider.provider)}</span>
        <div class="list-item-meta">
          <span class="${cls}">${fmtPct(provider.uptime)}</span>
          <span>${fmtMs(provider.avg_latency_ms)}</span>
          <span>${fmtNumber(provider.total_checks)} checks</span>
        </div>
      </div>
    `;
  }).join("");
}

async function refreshData() {
  try {
    const response = await fetch(`/api/dashboard-data?hours_back=${hoursBack}`);
    const data = await response.json();
    if (!response.ok || data.error) {
      showError(data.error || `HTTP ${response.status}`);
      return;
    }

    clearError();
    setText("last-update", `Actualizado: ${new Date().toLocaleTimeString("es-ES")}`);
    setText("range-label", rangeLabels[hoursBack] || `Ultimas ${hoursBack} horas`);

    updateKpis(data);
    updateSystemMetrics(data.system || {});
    updateTrafficChart(data.requests.timeseries || []);
    updateSystemChart(data.system_history || {});
    updateEndpointChart(data.requests.by_endpoint || []);
    updateToolsChart(data.agent.top_tools || []);
    renderEndpoints(data.requests.by_endpoint || []);
    renderTools(data.agent.top_tools || []);
    renderSecurity(data.security || {});
    renderPdfs(data.pdfs || {});
    renderRecentErrors(data.requests.recent_errors || []);
    renderLLMProviders(data.llm || {});
  } catch (error) {
    showError(`No se pudieron cargar las metricas: ${error.message}`);
  }
}

function startAutoRefresh() {
  clearInterval(window.autoRefresh);
  window.autoRefresh = setInterval(refreshData, refreshInterval * 1000);
}

document.getElementById("refresh-select").addEventListener("change", (event) => {
  refreshInterval = parseInt(event.target.value, 10);
  startAutoRefresh();
});

document.getElementById("refresh-btn").addEventListener("click", refreshData);

document.querySelectorAll("#range-tabs button").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll("#range-tabs button").forEach((item) => item.classList.remove("active"));
    button.classList.add("active");
    hoursBack = parseInt(button.dataset.hours, 10);
    refreshData();
  });
});

refreshData();
startAutoRefresh();
