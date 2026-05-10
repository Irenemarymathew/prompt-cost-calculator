# EAG v3 Assignment 4 — AI Model Pricing Dashboard

## Assignment Criteria → Tool Mapping

| Requirement | Tool | What it does |
|---|---|---|
| ✅ Internet | `fetch_model_pricing()` | Fetches live pricing JSON from LiteLLM GitHub DB |
| ✅ CRUD on local file | `save_calculation()` | create / read / delete on `calculations.json` |
| ✅ Prefab UI | `push_prefab_dashboard()` | Writes `generated_app.py` → Prefab hot-reloads it at localhost:5175 |

## How it works

```
User types in Chrome extension panel
        ↓
background.js → HTTP POST → bridge.py (port 8765)
        ↓
bridge.py calls tools in server.py
        ↓
  Tool 1: fetch_model_pricing()    → live prices from GitHub
  Tool 2: save_calculation()       → writes calculations.json
  Tool 3: push_prefab_dashboard()  → rewrites generated_app.py
        ↓
prefab serve generated_app.py --reload  ← watches the file, hot-reloads
        ↓
"Open Prefab Dashboard" button → localhost:5175 shows the live UI
```

## Demo Prompt (forces all 3 tools)

> "For the prompt "Explain the working behind transformer architecture", compute the cost across different available
>  models, save the results to a local file and show the dashboard." 

## Setup & Run

```bash
# 1. Install deps
pip install mcp httpx python-dotenv google-genai prefab-ui

# 2. Set API key
cp .env.example .env
# Edit .env → add GEMINI_API_KEY

# 3. Terminal 1 — bridge
python bridge.py

# 4. Terminal 2 — Prefab
prefab serve generated_app.py --reload

# 5. Load extension in chrome://extensions → Load unpacked → this folder
#    Enter Gemini API key in popup → Open Pricing Panel → type demo prompt

# OR: run without Chrome extension
python agent.py
```

## File Structure

```
eag-assignment4/
├── server.py           ← MCP server (3 tools)
├── agent.py            ← Terminal agent (alternative to Chrome ext)
├── bridge.py           ← HTTP bridge: Chrome ext ↔ MCP tools
├── generated_app.py    ← Written by push_prefab_dashboard(), served by Prefab
├── calculations.json   ← Written by save_calculation()
├── manifest.json       ← Chrome extension manifest
├── background.js       ← Extension agent loop
├── content.js          ← Injected side panel
├── panel.css           ← Panel styles
├── popup.html/js       ← Extension popup
├── icons/              ← Extension icons
├── .env                ← Your GEMINI_API_KEY
└── .env.example
```
