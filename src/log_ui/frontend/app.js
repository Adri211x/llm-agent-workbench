const logList = document.getElementById("log-list");
const statusEl = document.getElementById("status");
const pauseBtn = document.getElementById("pause-btn");
const clearBtn = document.getElementById("clear-btn");
const filterLevel = document.getElementById("filter-level");
const filterCategory = document.getElementById("filter-category");
const filterText = document.getElementById("filter-text");

let paused = false;
let allEntries = [];
let ws = null;

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

function formatTime(iso) {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

function renderLogs() {
  const level = filterLevel.value;
  const category = filterCategory.value;
  const query = filterText.value.trim().toLowerCase();

  const filtered = allEntries.filter((entry) => {
    if (level && entry.level !== level) return false;
    if (category && entry.category !== category) return false;
    if (query) {
      const haystack = `${entry.message} ${JSON.stringify(entry.details || {})}`.toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    return true;
  });

  if (!filtered.length) {
    logList.innerHTML = '<div class="empty">Sin logs para mostrar</div>';
    return;
  }

  logList.innerHTML = filtered
    .slice()
    .reverse()
    .map(
      (entry) => `
      <article class="log-entry">
        <div class="log-meta">
          <span>${escapeHtml(formatTime(entry.timestamp))}</span>
          <span class="badge ${escapeHtml(entry.level)}">${escapeHtml(entry.level)}</span>
          <span class="badge">${escapeHtml(entry.category)}</span>
        </div>
        <div class="log-message">${escapeHtml(entry.message)}</div>
        ${
          entry.details && Object.keys(entry.details).length
            ? `<pre class="log-details">${escapeHtml(JSON.stringify(entry.details, null, 2))}</pre>`
            : ""
        }
      </article>`
    )
    .join("");
}

function connect() {
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${protocol}://${location.host}/ws/logs`);

  ws.onopen = () => {
    statusEl.textContent = "Conectado · actualización en tiempo real";
  };

  ws.onmessage = (event) => {
    if (paused) return;
    const data = JSON.parse(event.data);
    if (data.type === "logs") {
      allEntries = data.entries || [];
      statusEl.textContent = `Conectado · ${allEntries.length} eventos`;
      renderLogs();
    }
  };

  ws.onclose = () => {
    statusEl.textContent = "Desconectado · reintentando en 3s...";
    setTimeout(connect, 3000);
  };
}

pauseBtn.addEventListener("click", () => {
  paused = !paused;
  pauseBtn.textContent = paused ? "Reanudar" : "Pausar";
});

clearBtn.addEventListener("click", async () => {
  if (!confirm("¿Limpiar todos los logs?")) return;
  try {
    const res = await fetch("/api/logs/clear", { method: "POST" });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      alert(body.detail || "No se pudieron limpiar los logs.");
      return;
    }
    allEntries = [];
    renderLogs();
    statusEl.textContent = "Conectado · 0 eventos";
  } catch {
    alert("Error de red al limpiar logs.");
  }
});

filterLevel.addEventListener("change", renderLogs);
filterCategory.addEventListener("change", renderLogs);
filterText.addEventListener("input", renderLogs);

connect();
