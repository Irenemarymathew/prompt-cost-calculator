"""
Minimal MCP server for prompt cost calculator.
"""

import json
import re
import time
from datetime import datetime
from pathlib import Path

import httpx
from mcp.server.fastmcp import FastMCP

HERE = Path(__file__).parent
CALCULATIONS_DB = HERE / "calculations.json"
GENERATED_APP = HERE / "generated_app.py"
SERVER_LOG = HERE / "mcp_agent_logs.txt"

mcp = FastMCP("Prompt Cost Calculator (Minimal)")

DEFAULT_MODELS = [
    {"model": "gpt-4o-mini", "provider": "OpenAI", "input_per_1m": 0.15, "output_per_1m": 0.60, "context_window": 128000},
    {"model": "gpt-4o", "provider": "OpenAI", "input_per_1m": 2.50, "output_per_1m": 10.00, "context_window": 128000},
    {"model": "claude-4-5-haiku", "provider": "Anthropic", "input_per_1m": 1.00, "output_per_1m": 5.00, "context_window": 200000},
]
LITELLM_TARGETS = {
    "gpt-4o-mini": ["gpt-4o-mini"],
    "gpt-4o": ["gpt-4o"],
    "claude-4-5-haiku": [
        "claude-haiku-4-5",
        "claude-haiku-4-5-20251001"
    ],
}


def _log_event(event: str, data: dict):
    line = {
        "timestamp": datetime.now().isoformat(),
        "event": event,
        "data": data,
    }
    with open(SERVER_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def _load_db() -> dict:
    if CALCULATIONS_DB.exists():
        try:
            return json.loads(CALCULATIONS_DB.read_text(encoding="utf-8"))
        except Exception:
            return {"calculations": []}
    return {"calculations": []}


def _save_db(db: dict):
    db["last_updated"] = datetime.now().isoformat()
    CALCULATIONS_DB.write_text(json.dumps(db, indent=2), encoding="utf-8")


def _esc(s: str) -> str:
    return str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _pick_prompt_for_estimation(raw_prompt: str) -> tuple[str, str]:
    """
    Prefer the quoted user prompt when the input contains wrapper instructions.
    """
    text = (raw_prompt or "").strip()
    if not text:
        return "", "empty_input"

    quoted = re.findall(r'"([^"]{3,})"', text)
    if quoted:
        return quoted[0].strip(), "quoted_prompt"

    single_quoted = re.findall(r"'([^']{3,})'", text)
    if single_quoted:
        return single_quoted[0].strip(), "single_quoted_prompt"

    return text, "full_input"


async def _fetch_live_models() -> tuple[list, str]:
    """
    Internet tool behavior:
    Fetch live pricing JSON from LiteLLM's public GitHub endpoint.
    """
    url = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            raw = resp.json()
        live_by_alias = {}
        for alias, keys in LITELLM_TARGETS.items():
            entry = {}
            for key in keys:
                if raw.get(key):
                    entry = raw[key]
                    break
            if not entry:
                continue
            live_by_alias[alias] = {
                "model": alias,
                "provider": str(entry.get("litellm_provider", "unknown")).title(),
                "input_per_1m": round(float(entry.get("input_cost_per_token", 0)) * 1_000_000, 4),
                "output_per_1m": round(float(entry.get("output_cost_per_token", 0)) * 1_000_000, 4),
                "context_window": int(entry.get("max_input_tokens") or entry.get("max_tokens") or 0),
            }

        merged = []
        live_count = 0
        for model in DEFAULT_MODELS:
            alias = model["model"]
            live_model = live_by_alias.get(alias)
            if live_model:
                merged.append(live_model)
                live_count += 1
            else:
                merged.append(model)

        if live_count == len(DEFAULT_MODELS):
            return merged, "live_litellm_github"
        if live_count > 0:
            _log_event("internet_partial_live", {"live_count": live_count, "total": len(DEFAULT_MODELS)})
            return merged, "partial_live_fallback"
    except Exception as e:
        _log_event("internet_fetch_failed", {"error": str(e)})
    return DEFAULT_MODELS, "fallback_static"


@mcp.tool()
async def estimate_tokens(prompt: str, models: list = None) -> dict:
    if models:
        selected = models
        source = "client_provided"
    else:
        selected, source = await _fetch_live_models()
    analyzed_prompt, prompt_mode = _pick_prompt_for_estimation(prompt)
    input_tokens = max(1, len(analyzed_prompt) // 4)
    output_tokens = max(1, int(input_tokens * 0.75))
    total_tokens = input_tokens + output_tokens

    results = []
    for m in selected:
        input_cost = (input_tokens / 1_000_000) * float(m.get("input_per_1m", 0))
        output_cost = (output_tokens / 1_000_000) * float(m.get("output_per_1m", 0))
        exceeds = total_tokens > int(m.get("context_window", 0) or 0)
        results.append({
            "model": m.get("model", ""),
            "provider": m.get("provider", ""),
            "input_per_1m": m.get("input_per_1m", 0),
            "output_per_1m": m.get("output_per_1m", 0),
            "context_window": m.get("context_window", 0),
            "input_cost": round(input_cost, 8),
            "output_cost": round(output_cost, 8),
            "total_cost": round(input_cost + output_cost, 8),
            "exceeds_context": exceeds,
        })

    valid = [r for r in results if not r["exceeds_context"]]
    cheapest = min(valid or results, key=lambda x: x["total_cost"]) if results else None
    _log_event(
        "estimate_tokens_called",
        {
            "source": source,
            "prompt_mode": prompt_mode,
            "prompt_chars_raw": len(prompt),
            "prompt_chars_analyzed": len(analyzed_prompt),
            "model_count": len(selected),
        },
    )

    return {
        "status": "success",
        "timestamp": datetime.now().isoformat(),
        "source": source,
        "prompt_preview": prompt[:80],
        "analyzed_prompt_preview": analyzed_prompt[:120],
        "prompt_mode": prompt_mode,
        "raw_input_chars": len(prompt),
        "analyzed_chars": len(analyzed_prompt),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "results": sorted(results, key=lambda x: x["total_cost"]),
        "cheapest_model": cheapest["model"] if cheapest else None,
    }


@mcp.tool()
async def save_calculation(
    prompt_hash: str = "",
    results: dict = None,
    operation: str = "create",
    calc_id: str = "",
) -> dict:
    db = _load_db()
    _log_event("save_calculation_called", {"operation": operation})

    if operation == "read":
        history = db["calculations"]
        spending = round(sum(float(c.get("cheapest_total_cost", 0)) for c in history), 8)
        return {"status": "success", "count": len(history), "total_spend": spending, "history": history}

    if operation == "delete":
        before = len(db["calculations"])
        db["calculations"] = [c for c in db["calculations"] if c.get("id") != calc_id]
        _save_db(db)
        return {"status": "success", "removed": before - len(db["calculations"])}

    payload = results or {}
    ranked = payload.get("results", [])
    cheapest = ranked[0] if ranked else {}
    record = {
        "id": f"calc_{int(time.time() * 1000)}",
        "timestamp": datetime.now().isoformat(),
        "prompt_hash": prompt_hash,
        "prompt_preview": payload.get("prompt_preview", ""),
        "input_tokens": payload.get("input_tokens", 0),
        "output_tokens": payload.get("output_tokens", 0),
        "total_tokens": payload.get("total_tokens", 0),
        "cheapest_model": cheapest.get("model"),
        "cheapest_total_cost": cheapest.get("total_cost", 0),
        "results": ranked,
    }
    db["calculations"].append(record)
    _save_db(db)
    _log_event("save_calculation_created", {"id": record["id"], "prompt_hash": prompt_hash})
    return {"status": "success", "id": record["id"], "cheapest_model": record["cheapest_model"]}


@mcp.tool()
async def push_prefab_dashboard(current: dict, history: list) -> dict:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    total_spend = round(sum(float(h.get("cheapest_total_cost", 0)) for h in history), 8)
    avg_spend = round(total_spend / len(history), 8) if history else 0.0
    source = current.get("source", "unknown")

    rows = []
    for r in current.get("results", []):
        warn = 'Badge("Context Limit", variant="destructive")' if r.get("exceeds_context") else 'Badge("OK", variant="success")'
        best = 'Badge("Cheapest", variant="default")' if r.get("model") == current.get("cheapest_model") else 'Muted("-")'
        rows.append(
            f'''\
                with Row(gap=4):
                    Text("{_esc(r.get("model",""))}")
                    Muted("{_esc(r.get("provider",""))}")
                    Muted("In ${r.get("input_per_1m",0):.2f}/1M")
                    Muted("Out ${r.get("output_per_1m",0):.2f}/1M")
                    Text("${r.get("total_cost",0):.6f}")
                    {warn}
                    {best}'''
        )
    rows_block = "\n".join(rows) if rows else '                Muted("No model results.")'

    spark = "".join("▁▂▃▄▅▆▇█"[min(7, int(float(h.get("cheapest_total_cost", 0)) * 1000000))] for h in history[-20:]) or "-"

    recent_rows = []
    for h in reversed(history[-5:]):
        recent_rows.append(
            f'''\
                with Row(gap=3):
                    Muted("{_esc(str(h.get("timestamp",""))[:19].replace("T"," "))}")
                    Text("{_esc(h.get("cheapest_model","N/A"))}")
                    Muted("${float(h.get("cheapest_total_cost", 0)):.6f}")'''
        )
    recent_block = "\n".join(recent_rows) if recent_rows else '                Muted("No history yet.")'

    code = f'''\
from prefab_ui.app import PrefabApp
from prefab_ui.components import Badge, Card, CardContent, CardHeader, CardTitle, Column, H1, H3, Muted, Row, Text

with PrefabApp(css_class="max-w-5xl mx-auto p-6") as app:
    with Card():
        with CardHeader():
            CardTitle("Prompt Cost Calculator")
        with CardContent():
            with Column(gap=5):
                with Row(gap=2):
                    Badge("Live Source: {_esc(source)}", variant="success")
                    Badge("Updated: {now_str}", variant="default")
                    Badge("Mode: {_esc(current.get("prompt_mode","full_input"))}", variant="default")

                with Column(gap=1):
                    H3("Prompt Scope")
                    Muted("Analyzed prompt: {_esc(current.get("analyzed_prompt_preview", current.get("prompt_preview", "")))}")
                    Muted("Chars used for estimate: {current.get("analyzed_chars", 0)} / raw chars: {current.get("raw_input_chars", 0)}")

                with Row(gap=6):
                    with Column(gap=1):
                        Muted("Input Tokens")
                        H1("{current.get("input_tokens", 0)}")
                    with Column(gap=1):
                        Muted("Output Tokens")
                        H1("{current.get("output_tokens", 0)}")
                    with Column(gap=1):
                        Muted("Total Tokens")
                        H1("{current.get("total_tokens", 0)}")
                    with Column(gap=1):
                        Muted("Cheapest")
                        H1("{_esc(current.get("cheapest_model", "N/A"))}")

                H3("Model Comparison")
                with Row(gap=4):
                    Muted("Model")
                    Muted("Provider")
                    Muted("Input Price")
                    Muted("Output Price")
                    Muted("Est. Cost")
                    Muted("Status")
                    Muted("Rank")
{rows_block}

                H3("History")
                Muted("Sparkline: {spark}")
                Muted("Saved runs: {len(history)}")
                Muted("Total spend (cheapest path): ${total_spend:.6f}")
                Muted("Average spend per run: ${avg_spend:.6f}")

                with Column(gap=2):
                    H3("Recent Runs")
{recent_block}
'''

    GENERATED_APP.write_text(code, encoding="utf-8")
    _log_event("push_prefab_dashboard_called", {"saved_runs": len(history), "cheapest_model": current.get("cheapest_model")})
    return {"status": "success", "prefab_url": "http://127.0.0.1:5175", "saved_runs": len(history)}


if __name__ == "__main__":
    mcp.run(transport="stdio")
