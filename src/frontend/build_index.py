#!/usr/bin/env python3
"""Genera index.html con CSS embebido."""
from pathlib import Path

DIR = Path(__file__).parent
css = (DIR / "style.css").read_text(encoding="utf-8")

body = """
<body>
  <div class="app-shell">
    <aside class="panel-tools">
      <div class="brand">
        <div class="brand-icon">⚡</div>
        <div>
          <h1>LLM Agent</h1>
          <p>API local con herramientas</p>
        </div>
      </div>
      <div class="status-card" id="status-card">
        <span class="status-dot" id="status-dot"></span>
        <div>
          <strong id="status-text">Comprobando...</strong>
          <small id="status-model"></small>
        </div>
      </div>
      <section class="documents-panel">
        <div class="panel-header">
          <h2>Documentos PDF</h2>
          <label class="btn-upload" for="pdf-input">Subir PDF</label>
          <input type="file" id="pdf-input" accept=".pdf,application/pdf" hidden />
        </div>
        <ul id="documents-list" class="documents-list"></ul>
      </section>
      <section class="tools-panel">
        <h2>Herramientas disponibles</h2>
        <p class="tools-intro">El agente puede usar estas tools durante la conversación:</p>
        <ul id="tools-list"></ul>
      </section>
      <footer class="sidebar-footer">
        <p>Conectado a tu LLM local</p>
      </footer>
    </aside>
    <section class="panel-chat">
      <header class="chat-header">
        <h2>Conversación</h2>
        <button type="button" id="clear-btn" class="btn-secondary">Limpiar chat</button>
      </header>
      <div class="conversation-scroll" id="messages">
        <div class="message assistant welcome">
          <div class="avatar">🤖</div>
          <div class="bubble">
            <p>Hola, ¿en qué te puedo ayudar?</p>
          </div>
        </div>
      </div>
      <footer class="composer-bar">
        <div id="error-slot"></div>
        <form class="composer" id="chat-form">
          <textarea id="message-input" rows="1" placeholder="Escribe tu mensaje..." autocomplete="off"></textarea>
          <button type="submit" id="send-btn" class="btn-primary"><span>Enviar</span></button>
        </form>
      </footer>
    </section>
  </div>
"""

html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" />
  <title>LLM Agent — Chat Local</title>
  <style>
    html, body {{
      height: 100% !important;
      margin: 0 !important;
      padding: 0 !important;
      overflow: hidden !important;
    }}
{css}
  </style>
</head>
{body}
  <script src="/static/app.js?v=10"></script>
</body>
</html>
"""

(DIR / "index.html").write_text(html, encoding="utf-8")
print(f"index.html generado ({len(html)} bytes)")
