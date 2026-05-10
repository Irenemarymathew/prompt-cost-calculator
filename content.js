// Content script - injects agent panel

let panelInjected = false;
let panelVisible  = false;

function injectPanel() {
  if (panelInjected) return;
  const panel = document.createElement("div");
  panel.id    = "lra-panel";
  panel.innerHTML = getPanelHTML();
  document.body.appendChild(panel);
  panelInjected = true;

  document.getElementById("lra-close").addEventListener("click", hidePanel);
  document.getElementById("lra-run").addEventListener("click", runAgent);
  document.getElementById("lra-clear").addEventListener("click", clearPanel);
  document.getElementById("lra-copy").addEventListener("click", copyLogs);
  document.getElementById("lra-open-dashboard").addEventListener("click", () => {
    window.open("http://127.0.0.1:5175", "_blank");
  });
  document.getElementById("lra-query").addEventListener("keydown", e => {
    if (e.key === "Enter" && e.ctrlKey) runAgent();
  });
}

function showPanel() {
  if (!panelInjected) injectPanel();
  document.getElementById("lra-panel").classList.add("lra-visible");
  panelVisible = true;
}

function hidePanel() {
  const p = document.getElementById("lra-panel");
  if (p) p.classList.remove("lra-visible");
  panelVisible = false;
}

async function runAgent() {
  const query = document.getElementById("lra-query").value.trim();
  if (!query) { showToast("Please enter a topic to learn"); return; }
  document.getElementById("lra-chain").innerHTML = "";
  document.getElementById("lra-logs-box").value  = "";
  document.getElementById("lra-logs-section").style.display = "none";
  document.getElementById("lra-open-dashboard").style.display = "none";
  document.getElementById("lra-run").disabled    = true;
  document.getElementById("lra-run").textContent = "⏳ Agent Running...";
  addStep({ type: "THINKING", data: { iteration: 1 } });
  try {
    const res = await Promise.race([
      chrome.runtime.sendMessage({ type: "RUN_AGENT", query }),
      new Promise((_, reject) => setTimeout(() => reject(new Error("Background worker did not respond. Reload the extension and try again.")), 7000))
    ]);
    if (!res?.started) {
      throw new Error(res?.error || "Agent did not start");
    }
  } catch (err) {
    showToast(err?.message || "Could not start agent");
    document.getElementById("lra-run").disabled    = false;
    document.getElementById("lra-run").textContent = "🚀 Analyze Pricing";
  }
}

function clearPanel() {
  document.getElementById("lra-query").value     = "";
  document.getElementById("lra-chain").innerHTML = "";
  document.getElementById("lra-logs-section").style.display   = "none";
  document.getElementById("lra-open-dashboard").style.display  = "none";
  document.getElementById("lra-run").disabled    = false;
  document.getElementById("lra-run").textContent = "🚀 Analyze Pricing";
}

function copyLogs() {
  navigator.clipboard.writeText(document.getElementById("lra-logs-box").value)
    .then(() => showToast("Logs copied!"));
}

function showToast(msg) {
  const t = document.createElement("div");
  t.className = "lra-toast";
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 2500);
}

function addStep(step) {
  const chain = document.getElementById("lra-chain");
  const el    = document.createElement("div");
  el.className = "lra-step";

  switch (step.type) {
    case "START":
      el.className += " lra-step-start";
      el.innerHTML = `<div class="lra-step-icon">🎯</div>
        <div class="lra-step-body">
          <div class="lra-step-title">Query Received</div>
          <div class="lra-step-content">${escHtml(step.data.query)}</div>
        </div>`;
      break;

    case "THINKING":
      el.className += " lra-step-thinking";
      el.innerHTML = `<div class="lra-step-icon lra-spin">⚙️</div>
        <div class="lra-step-body">
          <div class="lra-step-title">Iteration ${step.data.iteration} — Thinking...</div>
        </div>`;
      break;

    case "LLM_RESPONSE":
      el.className += " lra-step-llm";
      el.innerHTML = `<div class="lra-step-icon">🧠</div>
        <div class="lra-step-body">
          <div class="lra-step-title">LLM Response (Iteration ${step.data.iteration})</div>
          <div class="lra-step-code">${escHtml(step.data.raw)}</div>
        </div>`;
      break;

    case "TOOL_CALL":
      el.className += " lra-step-tool-call";
      el.innerHTML = `<div class="lra-step-icon">🔧</div>
        <div class="lra-step-body">
          <div class="lra-step-title">Tool Call → <span class="lra-tool-name">${escHtml(step.data.tool)}</span></div>
          <div class="lra-step-reasoning">💭 ${escHtml(step.data.reasoning)}</div>
          <div class="lra-step-code">${escHtml(JSON.stringify(step.data.args, null, 2))}</div>
        </div>`;
      break;

    case "TOOL_RESULT":
      el.className += " lra-step-tool-result";
      let res = step.data.result;
      try { res = JSON.stringify(JSON.parse(step.data.result), null, 2); } catch {}
      el.innerHTML = `<div class="lra-step-icon">📦</div>
        <div class="lra-step-body">
          <div class="lra-step-title">Result ← <span class="lra-tool-name">${escHtml(step.data.tool)}</span></div>
          <div class="lra-step-code">${escHtml(res)}</div>
        </div>`;
      break;

    case "PREFAB_READY":
      el.className += " lra-step-prefab";
      el.innerHTML = `<div class="lra-step-icon">🎨</div>
        <div class="lra-step-body">
          <div class="lra-step-title">Prefab Dashboard Ready!</div>
          <div class="lra-step-content">${escHtml(step.data.message)}</div>
        </div>`;
      document.getElementById("lra-open-dashboard").style.display = "block";
      break;

    case "FINAL_ANSWER":
      el.className += " lra-step-final";
      el.innerHTML = `<div class="lra-step-icon">✅</div>
        <div class="lra-step-body">
          <div class="lra-step-title">Analysis Complete!</div>
          <div class="lra-step-content">${escHtml(step.data.answer)}</div>
        </div>`;
      document.getElementById("lra-run").disabled    = false;
      document.getElementById("lra-run").textContent = "🚀 Analyze Pricing";
      break;

    case "LOGS":
      const logText = formatLogs(step.data);
      document.getElementById("lra-logs-box").value  = logText;
      document.getElementById("lra-logs-section").style.display = "block";
      return;

    case "ERROR":
      el.className += " lra-step-error";
      el.innerHTML = `<div class="lra-step-icon">⚠️</div>
        <div class="lra-step-body">
          <div class="lra-step-title">Error</div>
          <div class="lra-step-content">${escHtml(step.data.message)}</div>
        </div>`;
      document.getElementById("lra-run").disabled    = false;
      document.getElementById("lra-run").textContent = "🚀 Analyze Pricing";
      break;
  }

  chain.appendChild(el);
  chain.scrollTop = chain.scrollHeight;
}

function formatLogs(data) {
  let log = "=".repeat(60) + "\n";
  log += "LEARNING ROADMAP AGENT — FULL LLM LOGS\n";
  log += `Generated: ${new Date().toLocaleString()}\n`;
  log += "=".repeat(60) + "\n\n";
  for (const entry of data.logs) {
    log += `[${entry.ts}] ${entry.type}\n`;
    log += JSON.stringify(entry.data, null, 2) + "\n";
    log += "-".repeat(40) + "\n";
  }
  log += "\n" + "=".repeat(60) + "\n";
  log += "FULL CONVERSATION MEMORY\n";
  log += "=".repeat(60) + "\n\n";
  for (const msg of data.conversation) {
    if (msg.role === "system") continue;
    log += `[${msg.role.toUpperCase()}]\n${msg.content}\n\n`;
  }
  return log;
}

function escHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function getPanelHTML() {
  return `
    <div class="lra-header">
      <div class="lra-header-left">
        <span class="lra-logo">📚</span>
        <div>
          <div class="lra-title">AI Pricing Agent</div>
          <div class="lra-subtitle">MCP + Prefab · EAG v3 A4</div>
        </div>
      </div>
      <button id="lra-close" class="lra-icon-btn">✕</button>
    </div>
    <div class="lra-body">
      <textarea id="lra-query" class="lra-textarea" rows="2"
        placeholder='e.g. "Fetch AI model pricing and compare costs for a 500-token prompt"'></textarea>
      <div class="lra-btn-row">
        <button id="lra-run" class="lra-btn lra-btn-primary">🚀 Analyze Pricing</button>
        <button id="lra-clear" class="lra-btn lra-btn-ghost">Clear</button>
      </div>
      <div class="lra-hint">Ctrl+Enter to run · Calls 3 MCP tools · Shows Prefab dashboard</div>
      <button id="lra-open-dashboard" class="lra-dashboard-link" style="display:none">
        🎨 Open Prefab Dashboard →
      </button>
      <div class="lra-chain-header">
        <span>🔗 Agent Reasoning Chain</span>
        <span class="lra-chain-sub">Real time</span>
      </div>
      <div id="lra-chain" class="lra-chain"></div>
      <div id="lra-logs-section" style="display:none" class="lra-logs-section">
        <div class="lra-logs-header">
          <span>📋 LLM Logs (for submission)</span>
          <button id="lra-copy" class="lra-btn lra-btn-ghost lra-btn-sm">Copy</button>
        </div>
        <textarea id="lra-logs-box" class="lra-logs-box" readonly></textarea>
      </div>
    </div>`;
}

chrome.runtime.onMessage.addListener((message) => {
  if (message.type === "AGENT_STEP") addStep(message.step);
  if (message.type === "TOGGLE_PANEL") {
    if (panelVisible) hidePanel();
    else showPanel();
  }
});

injectPanel();
