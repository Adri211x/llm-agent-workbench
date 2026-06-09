const API_BASE = window.location.origin;

const messagesEl = document.getElementById("messages");
const chatForm = document.getElementById("chat-form");
const errorSlot = document.getElementById("error-slot");
const messageInput = document.getElementById("message-input");
const sendBtn = document.getElementById("send-btn");
const clearBtn = document.getElementById("clear-btn");
const statusDot = document.getElementById("status-dot");
const statusText = document.getElementById("status-text");
const statusModel = document.getElementById("status-model");
const toolsList = document.getElementById("tools-list");
const documentsList = document.getElementById("documents-list");
const pdfInput = document.getElementById("pdf-input");
const API_KEY_STORAGE_KEY = "llm_agent_api_key";

const WELCOME_MESSAGE = "Hola, ¿en qué te puedo ayudar?";

/** @type {Array<{ role: string, content: string, tool_calls?: object[], tool_call_id?: string, name?: string }>} */
let history = [];

let lastServerBootId = null;

function reportFrontendLog(level, message, details = {}) {
  if (window.location.protocol === "file:") return;
  fetch(`${API_BASE}/api/frontend/logs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      level,
      message,
      details: {
        ...details,
        url: window.location.href,
        userAgent: navigator.userAgent,
      },
    }),
  }).catch(() => {});
}

window.addEventListener("error", (event) => {
  reportFrontendLog("ERROR", event.message || "Frontend error", {
    filename: event.filename,
    line: event.lineno,
    column: event.colno,
  });
});

window.addEventListener("unhandledrejection", (event) => {
  reportFrontendLog("ERROR", "Unhandled frontend promise rejection", {
    reason: String(event.reason || ""),
  });
});

function lockChatLayout() {
  const shell = document.querySelector(".app-shell");
  const panelChat = document.querySelector(".panel-chat");
  const header = document.querySelector(".chat-header");
  const composerBar = document.querySelector(".composer-bar");
  const scroll = document.getElementById("messages");

  document.documentElement.style.overflow = "hidden";
  document.body.style.overflow = "hidden";

  const apply = () => {
    const vh = window.innerHeight;
    if (shell) {
      shell.style.height = `${vh}px`;
      shell.style.maxHeight = `${vh}px`;
      shell.style.overflow = "hidden";
    }
    if (panelChat) {
      panelChat.style.height = `${vh}px`;
      panelChat.style.maxHeight = `${vh}px`;
      panelChat.style.overflow = "hidden";
    }
    if (scroll && header && composerBar) {
      const used = header.offsetHeight + composerBar.offsetHeight;
      scroll.style.maxHeight = `${Math.max(vh - used, 120)}px`;
      scroll.style.overflowY = "auto";
    }
  };

  apply();
  window.addEventListener("resize", apply);
  if (window.ResizeObserver && composerBar) {
    new ResizeObserver(apply).observe(composerBar);
  }
}

function warnIfOpenedAsFile() {
  if (window.location.protocol !== "file:") return;

  const banner = document.createElement("div");
  banner.className = "error-banner";
  banner.style.margin = "1rem";
  banner.textContent =
    "Abre el chat en http://localhost:8000 (ejecuta start.bat). No abras el HTML directamente.";
  document.body.prepend(banner);
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

function formatMarkdownLite(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\n/g, "<br>");
}

function parseErrorDetail(detail) {
  if (Array.isArray(detail)) {
    return detail.map((d) => d.msg || d).join(", ");
  }
  return detail;
}

function buildHeaders(extra = {}) {
  const headers = { ...extra };
  const apiKey = localStorage.getItem(API_KEY_STORAGE_KEY);
  if (apiKey) headers["X-API-Key"] = apiKey;
  return headers;
}

async function fetchWithAuth(url, options = {}, retry = true) {
  const res = await fetch(url, {
    ...options,
    headers: buildHeaders(options.headers || {}),
  });

  if (retry && (res.status === 401 || res.status === 403)) {
    const apiKey = prompt("Introduce la API key local");
    if (apiKey) {
      localStorage.setItem(API_KEY_STORAGE_KEY, apiKey.trim());
      return fetchWithAuth(url, options, false);
    }
  }

  return res;
}

function appendMessage(role, content) {
  const wrapper = document.createElement("div");
  wrapper.className = `message ${role}`;

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = role === "user" ? "👤" : "🤖";

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = `<p>${formatMarkdownLite(content)}</p>`;

  wrapper.appendChild(avatar);
  wrapper.appendChild(bubble);
  messagesEl.appendChild(wrapper);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return wrapper;
}

function showTyping() {
  const wrapper = document.createElement("div");
  wrapper.className = "message assistant typing";
  wrapper.id = "typing-indicator";
  wrapper.innerHTML = `
    <div class="avatar">🤖</div>
    <div class="bubble"><span></span><span></span><span></span></div>
  `;
  messagesEl.appendChild(wrapper);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function hideTyping() {
  document.getElementById("typing-indicator")?.remove();
}

function showError(message) {
  if (!errorSlot) return;
  errorSlot.innerHTML = "";

  const banner = document.createElement("div");
  banner.className = "error-banner";
  banner.textContent = message;
  errorSlot.appendChild(banner);
}

function clearError() {
  if (errorSlot) errorSlot.innerHTML = "";
}

function buildHistoryEntry(role, content, toolCalls = null) {
  const entry = { role, content };
  if (role === "assistant" && toolCalls?.length) {
    entry.tool_calls = toolCalls.map((call, index) => ({
      id: call.id || `call_${history.length}_${index}`,
      name: call.name,
      arguments: call.arguments || {},
      result: call.result || "",
    }));
  }
  return entry;
}

async function loadHealth() {
  try {
    const res = await fetch(`${API_BASE}/api/health`);
    const data = await res.json();

    if (
      data.server_boot_id &&
      lastServerBootId &&
      data.server_boot_id !== lastServerBootId
    ) {
      await loadDocuments();
    }
    lastServerBootId = data.server_boot_id || lastServerBootId;

    statusDot.className = "status-dot " + (data.llm_reachable ? "ok" : "warn");
    statusText.textContent = data.llm_reachable ? "LLM conectado" : "LLM no disponible";
    statusModel.textContent = `Modelo: ${data.llm_model} · agent v${data.agent_version || "?"} · ${data.tools_count} tools`;
  } catch {
    statusDot.className = "status-dot error";
    statusText.textContent = "API no disponible";
    statusModel.textContent = "Inicia el servidor backend";
  }
}

async function loadDocuments() {
  try {
    const res = await fetch(`${API_BASE}/api/documents`);
    if (res.status === 404) {
      documentsList.innerHTML =
        '<li class="documents-empty">Reinicia el servidor (start.bat) para activar PDFs</li>';
      return;
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const docs = await res.json();
    if (!docs.length) {
      documentsList.innerHTML = '<li class="documents-empty">Sin PDFs subidos</li>';
      return;
    }
    documentsList.innerHTML = docs
      .map(
        (doc) => `
        <li>
          <div class="doc-item-info">
            <strong>${escapeHtml(doc.filename)}</strong>
            <small>${doc.pages} pág. · ${formatBytes(doc.size_bytes)}</small>
          </div>
          <button type="button" class="btn-doc-delete" data-filename="${escapeHtml(doc.filename)}" title="Eliminar">×</button>
        </li>`
      )
      .join("");

    documentsList.querySelectorAll(".btn-doc-delete").forEach((btn) => {
      btn.addEventListener("click", () => deleteDocument(btn.dataset.filename));
    });
  } catch {
    documentsList.innerHTML = '<li class="documents-empty">No se pudieron cargar los PDFs</li>';
  }
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

async function uploadPdf(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    showError("Solo se permiten archivos PDF.");
    return;
  }

  const formData = new FormData();
  formData.append("file", file);

  sendBtn.disabled = true;

  try {
    const res = await fetchWithAuth(`${API_BASE}/api/documents/upload`, {
      method: "POST",
      body: formData,
    });
    const data = await res.json().catch(() => ({}));

    if (res.status === 404) {
      throw new Error("El servidor no tiene la API de PDFs. Reinicia con start.bat.");
    }
    if (!res.ok) {
      throw new Error(parseErrorDetail(data.detail) || `Error HTTP ${res.status}`);
    }

    await loadDocuments();
    clearError();
    const filename = data.document.filename;
    const pages = data.document.pages;
    const userNote = `He subido el PDF "${filename}" (${pages} páginas).`;
    appendMessage("user", userNote);
    history.push({ role: "user", content: userNote });
  } catch (err) {
    showError(err.message || "Error al subir el PDF");
  } finally {
    sendBtn.disabled = false;
    pdfInput.value = "";
  }
}

async function deleteDocument(filename) {
  if (!confirm(`¿Eliminar ${filename}?`)) return;
  try {
    const res = await fetchWithAuth(`${API_BASE}/api/documents/${encodeURIComponent(filename)}`, {
      method: "DELETE",
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(parseErrorDetail(data.detail) || `Error HTTP ${res.status}`);
    await loadDocuments();
    clearError();
  } catch (err) {
    showError(err.message || "Error al eliminar el PDF");
  }
}

async function loadTools() {
  try {
    const res = await fetch(`${API_BASE}/api/tools`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const tools = await res.json();
    toolsList.innerHTML = tools
      .map(
        (t) =>
          `<li><strong>${escapeHtml(t.name)}</strong><span>${escapeHtml(t.description)}</span></li>`
      )
      .join("");
  } catch {
    toolsList.innerHTML = "<li>No se pudieron cargar las herramientas</li>";
  }
}

async function sendMessage(text) {
  appendMessage("user", text);
  history.push({ role: "user", content: text });

  sendBtn.disabled = true;
  showTyping();

  try {
    const res = await fetchWithAuth(`${API_BASE}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, history: history.slice(0, -1) }),
    });

    hideTyping();

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(parseErrorDetail(err.detail) || `Error HTTP ${res.status}`);
    }

    const data = await res.json();
    appendMessage("assistant", data.reply);
    history.push(buildHistoryEntry("assistant", data.reply, data.tool_calls));
    clearError();
  } catch (err) {
    hideTyping();
    showError(err.message || "Error al enviar el mensaje");
  } finally {
    sendBtn.disabled = false;
    messageInput.focus();
  }
}

chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = messageInput.value.trim();
  if (!text) return;
  messageInput.value = "";
  messageInput.style.height = "auto";
  sendMessage(text);
});

messageInput.addEventListener("input", () => {
  messageInput.style.height = "auto";
  messageInput.style.height = `${Math.min(messageInput.scrollHeight, 160)}px`;
});

messageInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    chatForm.requestSubmit();
  }
});

clearBtn.addEventListener("click", () => {
  history = [];
  messagesEl.innerHTML = "";
  clearError();
  appendMessage("assistant", WELCOME_MESSAGE);
});

pdfInput.addEventListener("change", (e) => uploadPdf(e.target.files[0]));

warnIfOpenedAsFile();
lockChatLayout();
loadHealth();
loadDocuments();
loadTools();
setInterval(loadHealth, 30000);
