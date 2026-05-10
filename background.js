// ============================================================
// Prompt Cost Calculator — LLM-Based Agent (Chrome Extension)
// Gemini decides which MCP tools to call, just like agent.py
// ============================================================

const GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent";
const MCP_BRIDGE_URL = "http://127.0.0.1:8765";
const MAX_ITERATIONS = 8;
const LLM_SLEEP_MS = 3000; // 3s between calls — free tier rate limit

// ── Helpers ───────────────────────────────────────────────────
function getKey(key) {
  return new Promise(resolve => chrome.storage.sync.get(key, r => resolve(r[key] || null)));
}

function simpleHash(text) {
  let hash = 0;
  for (let i = 0; i < text.length; i++) {
    hash = ((hash << 5) - hash + text.charCodeAt(i)) | 0;
  }
  return `p_${Math.abs(hash)}`;
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

async function checkBridgeHealth() {
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 2500);
    const resp = await fetch(`${MCP_BRIDGE_URL}/tool`, { method: "OPTIONS", signal: ctrl.signal });
    clearTimeout(timer);
    return resp.ok;
  } catch { return false; }
}

async function callMCPTool(toolName, args) {
  try {
    const resp = await fetch(`${MCP_BRIDGE_URL}/tool`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tool: toolName, args })
    });
    if (!resp.ok) throw new Error(`Bridge HTTP ${resp.status}`);
    return await resp.json();
  } catch (err) {
    return { error: `MCP bridge error: ${err.message}. Run: python bridge.py` };
  }
}

// ── Gemini LLM Call ───────────────────────────────────────────
async function callLLM(prompt) {
  const apiKey = await getKey("geminiApiKey");
  if (!apiKey) throw new Error("No Gemini API key. Set it in the extension popup.");

  const resp = await fetch(`${GEMINI_API_URL}?key=${apiKey}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      contents: [{ parts: [{ text: prompt }] }],
      generationConfig: { temperature: 0.1, maxOutputTokens: 800 }
    })
  });

  if (!resp.ok) {
    const err = await resp.json();
    throw new Error(err?.error?.message || `HTTP ${resp.status}`);
  }

  const data = await resp.json();
  const text = data?.candidates?.[0]?.content?.parts?.[0]?.text || "";
  // For FINAL_ANSWER take the full text, for FUNCTION_CALL take first line only
  const firstLine = text.trim().split("\n")[0].trim();
  if (firstLine.startsWith("FINAL_ANSWER:")) return text.trim(); // keep full answer
  return firstLine;
}

// ── Describe tools for system prompt ─────────────────────────
function describeTools() {
  return `1. estimate_tokens(prompt: string) — Fetches live AI model pricing from internet and estimates token count + cost for the prompt across all models
2. save_calculation(prompt_hash: string, results: object, operation: string) — CRUD on local calculations file. operation: create, read, delete
3. push_prefab_dashboard(current: object, history: array) — Renders live Prefab dashboard showing cost comparison and history`;
}

// ── Parse FUNCTION_CALL line — same as instructor ─────────────
function parseFunctionCall(text) {
  if (!text.startsWith("FUNCTION_CALL:")) return null;
  const call = text.split(":", 1)[1] === undefined
    ? text.slice("FUNCTION_CALL:".length)
    : text.slice("FUNCTION_CALL:".length);
  const parts = call.trim().split("|").map(p => p.trim());
  return { funcName: parts[0], rawArgs: parts.slice(1) };
}

// ── Execute tool based on name and raw args ───────────────────
async function executeTool(funcName, rawArgs) {
  if (funcName === "estimate_tokens") {
    const prompt = rawArgs[0] || "";
    return await callMCPTool("estimate_tokens", { prompt });
  }

  if (funcName === "save_calculation") {
    const operation = rawArgs[2] || rawArgs[0] || "create";
    const promptHash = rawArgs[0] || "";
    let results = {};
    try { results = JSON.parse(rawArgs[1] || "{}"); } catch { }

    if (operation === "read") {
      return await callMCPTool("save_calculation", { operation: "read" });
    }
    return await callMCPTool("save_calculation", {
      operation,
      prompt_hash: promptHash,
      results
    });
  }

  if (funcName === "push_prefab_dashboard") {
    let current = {}, history = [];
    try { current = JSON.parse(rawArgs[0] || "{}"); } catch { }
    try { history = JSON.parse(rawArgs[1] || "[]"); } catch { }
    return await callMCPTool("push_prefab_dashboard", { current, history });
  }

  return { error: `Unknown tool: ${funcName}` };
}

// ── Send step to panel UI ─────────────────────────────────────
function sendStep(tabId, type, data) {
  chrome.tabs.sendMessage(tabId, { type: "AGENT_STEP", step: { type, data } }, () => { void chrome.runtime.lastError; });
}

// ══════════════════════════════════════════════════════════════
// LLM-BASED AGENT LOOP — follows instructor's AgenticMCPUse.py
// ══════════════════════════════════════════════════════════════
async function runAgent(query, tabId) {
  const logs = [];

  function log(type, data) {
    console.log(`[Agent] ${type}:`, data);
    logs.push({ type, data, ts: new Date().toISOString() });
    sendStep(tabId, type, data);
  }

  // Check bridge
  const bridgeOk = await checkBridgeHealth();
  if (!bridgeOk) {
    log("ERROR", { message: "MCP bridge not running. Start with: python bridge.py" });
    return;
  }

  const promptHash = simpleHash(query);

  // Build task description for LLM
  const task = `The user wants to know the cost of this prompt across AI models:
"${query}"

Prompt hash: ${promptHash}

Complete these steps in order:
1. Call estimate_tokens with the prompt text to fetch live pricing and get token counts
2. Call save_calculation to save the results (operation=create)
3. Call save_calculation to read history (operation=read)
4. Call push_prefab_dashboard with current results and history
5. Give FINAL_ANSWER with cheapest model and cost`;

  // System prompt — same structure as instructor's
  const systemPrompt = `You are a Prompt Cost Calculator Agent.
You help users understand how much their AI prompts cost across different models.
You solve tasks by calling tools ONE AT A TIME and observing their results.

Available tools:
${describeTools()}

Respond with EXACTLY ONE line in one of these two formats:
  FUNCTION_CALL: tool_name|arg1|arg2|...
  FINAL_ANSWER: <short summary>

ARGUMENT FORMAT for each tool:
  estimate_tokens: prompt_text
  save_calculation (create): prompt_hash|results_json|create
  save_calculation (read):   ||read
  push_prefab_dashboard:     current_json|history_json

FINAL_ANSWER FORMAT — keep it SHORT and human readable:
  FINAL_ANSWER: Cheapest model is [model] at [cost in scientific notation e.g. $7.2e-6]. Full comparison on dashboard.

RULES:
- Call tools in order: estimate_tokens → save_calculation(create) → save_calculation(read) → push_prefab_dashboard
- After push_prefab_dashboard succeeds, emit FINAL_ANSWER immediately
- In FINAL_ANSWER: use scientific notation for costs e.g. $7.2e-6 NOT many zeros
- Keep FINAL_ANSWER under 30 words
- Do not invent tools not listed above`;

  log("START", { query, task });

  // ── Memory store — holds tool results between iterations ────
  // This fixes the core bug: LLM can't reliably pass large JSON
  // via pipe args, so we store results here and inject directly
  const memory = {
    estimateResult: null,   // result from estimate_tokens
    historyResult: null,   // result from save_calculation(read)
  };

  // ── History list — same as instructor's pattern ─────────────
  const history = [];

  for (let iteration = 1; iteration <= MAX_ITERATIONS; iteration++) {
    log("THINKING", { iteration });

    // Build full prompt with conversation history
    const context = history.length > 0 ? history.join("\n") : "(no prior steps)";
    const prompt = `${systemPrompt}\n\nTask: ${task}\n\nPrevious steps:\n${context}\n\nWhat is your next single action?`;

    // Sleep to respect rate limits
    console.log(`[Agent] Sleeping ${LLM_SLEEP_MS / 1000}s (rate limit)...`);
    await sleep(LLM_SLEEP_MS);

    // Call LLM
    let llmText;
    try {
      llmText = await callLLM(prompt);
    } catch (err) {
      log("ERROR", { message: `LLM error: ${err.message}` });
      return;
    }

    console.log(`[Agent] LLM (${iteration}): ${llmText}`);
    log("LLM_RESPONSE", { raw: llmText, iteration });

    // ── FINAL ANSWER ──────────────────────────────────────────
    if (llmText.startsWith("FINAL_ANSWER:")) {
      const answer = llmText.slice("FINAL_ANSWER:".length).trim();
      log("FINAL_ANSWER", { answer });
      log("LOGS", { logs, history });
      return;
    }

    // ── FUNCTION CALL ─────────────────────────────────────────
    // Take only first line for function calls
    const firstLine = llmText.split("\n")[0].trim();
    if (!firstLine.startsWith("FUNCTION_CALL:")) {
      log("WARNING", { message: `Unexpected format: ${firstLine}` });
      history.push(`Iteration ${iteration}: unexpected format — respond with FUNCTION_CALL or FINAL_ANSWER only`);
      continue;
    }

    const parsed = parseFunctionCall(firstLine);
    if (!parsed) {
      history.push(`Iteration ${iteration}: could not parse FUNCTION_CALL`);
      continue;
    }

    const { funcName, rawArgs } = parsed;
    log("TOOL_CALL", { tool: funcName, args: rawArgs, iteration });

    // ── Execute tool — inject stored results where needed ─────
    let result;
    try {
      if (funcName === "estimate_tokens") {
        // Tool 1 — always use the actual query text
        result = await callMCPTool("estimate_tokens", { prompt: query });
        // Store result in memory for next tools to use
        if (!result?.error) memory.estimateResult = result;

      } else if (funcName === "save_calculation") {
        // Detect operation from LLM's args
        const opArg = (rawArgs[2] || rawArgs[1] || rawArgs[0] || "create").toLowerCase();
        const isRead = opArg === "read" || rawArgs.length === 0;

        if (isRead) {
          // Tool 2b — read history
          result = await callMCPTool("save_calculation", { operation: "read" });
          if (!result?.error) memory.historyResult = result;
        } else {
          // Tool 2a — create: use memory.estimateResult directly
          // This is the key fix — don't rely on LLM passing JSON
          const resultsToSave = memory.estimateResult || {};
          result = await callMCPTool("save_calculation", {
            operation: "create",
            prompt_hash: promptHash,
            results: resultsToSave
          });
        }

      } else if (funcName === "push_prefab_dashboard") {
        // Tool 3 — use both stored results directly
        // Key fix: use memory instead of LLM's parsed JSON args
        const current = memory.estimateResult || {};
        const hist = memory.historyResult?.history || [];
        result = await callMCPTool("push_prefab_dashboard", {
          current,
          history: hist
        });

      } else {
        result = { error: `Unknown tool: ${funcName}` };
      }
    } catch (err) {
      result = { error: err.message };
    }

    const resultStr = JSON.stringify(result);
    console.log(`[Agent] Tool result: ${resultStr.slice(0, 200)}`);
    log("TOOL_RESULT", { tool: funcName, result: resultStr });

    // Show dashboard button when Prefab is ready
    if (funcName === "push_prefab_dashboard" && !result?.error) {
      log("PREFAB_READY", {
        url: result?.prefab_url || "http://127.0.0.1:5175",
        message: "Dashboard is live!"
      });
    }

    // Add to history — keep concise with properly formatted cost
    const cheapestCost = memory.estimateResult?.results?.[0]?.total_cost || 0;
    const formattedCost = cheapestCost < 0.000001
      ? `$${cheapestCost.toExponential(2)}`
      : `$${cheapestCost.toFixed(6)}`;

    const summaryResult = funcName === "estimate_tokens"
      ? `tokens=${result?.input_tokens}, cheapest=${result?.cheapest_model}, cost=${formattedCost}, status=${result?.status}`
      : resultStr.slice(0, 150);

    history.push(`Iteration ${iteration}: called ${funcName} → ${summaryResult}`);
  }

  log("ERROR", { message: "Max iterations reached without FINAL_ANSWER" });
}

// ── Message Listener ──────────────────────────────────────────
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {

  if (message.type === "OPEN_PANEL") {
    (async () => {
      try {
        const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
        if (!tabs.length || !tabs[0].id) { sendResponse({ ok: false, error: "No active tab" }); return; }
        const tabId = tabs[0].id;
        const url = tabs[0].url || "";
        const restricted = ["chrome://", "edge://", "about:", "chrome-extension://",
          "https://chrome.google.com/webstore", "https://chromewebstore.google.com/"]
          .some(p => url.startsWith(p));
        if (restricted) { sendResponse({ ok: false, error: "Open any normal website tab and try again." }); return; }
        try {
          await chrome.tabs.sendMessage(tabId, { type: "TOGGLE_PANEL" });
        } catch {
          await chrome.scripting.executeScript({ target: { tabId }, files: ["content.js"] });
          await chrome.scripting.insertCSS({ target: { tabId }, files: ["panel.css"] });
          await chrome.tabs.sendMessage(tabId, { type: "TOGGLE_PANEL" });
        }
        sendResponse({ ok: true });
      } catch (err) { sendResponse({ ok: false, error: err?.message || String(err) }); }
    })();
    return true;
  }

  if (message.type === "RUN_AGENT") {
    (async () => {
      try {
        const query = (message.query || "").trim();
        if (!query) { sendResponse({ started: false, error: "Query required" }); return; }
        let tabId = sender?.tab?.id;
        if (!tabId) {
          const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
          tabId = tabs?.[0]?.id;
        }
        if (!tabId) { sendResponse({ started: false, error: "No active tab" }); return; }
        runAgent(query, tabId).catch(err => console.error("[Agent error]", err));
        sendResponse({ started: true });
      } catch (err) { sendResponse({ started: false, error: err?.message || String(err) }); }
    })();
    return true;
  }

  if (message.type === "SAVE_KEY") {
    chrome.storage.sync.set(message.keys, () => sendResponse({ ok: true }));
    return true;
  }
});

console.log("[Background] Prompt Cost Calculator (LLM-Based) loaded ✓");
