"""
Prompt Cost Calculator - LLM-Based Agent Runner
=================================================
LLM decides which MCP tools to call, just like the instructor's AgenticMCPUse.py
The model picks tools from the MCP server and we execute them, feeding results
back into the prompt until it emits FINAL_ANSWER.

Run:
    python agent.py

Env:
    GEMINI_API_KEY in a .env file
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import TimeoutError
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()

# ── Config ─────────────────────────────────────────────────────
GEMINI_API_KEY    = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL      = os.getenv("GEMINI_MODEL", "gemini-2.0-flash-lite")
MAX_ITERATIONS    = 8
LLM_SLEEP_SECONDS = 3   # respect free tier rate limits
LLM_TIMEOUT       = 20

HERE          = Path(__file__).parent
MCP_SERVER    = HERE / "server.py"
GENERATED_APP = HERE / "generated_app.py"
LOG_FILE      = HERE / "agent_logs.txt"

if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY not set in .env file")

client = genai.Client(api_key=GEMINI_API_KEY)


# ── LLM call with timeout (same as instructor) ─────────────────
async def generate_with_timeout(prompt: str, timeout: int = LLM_TIMEOUT):
    """Run Gemini call in a thread with timeout — same as instructor's code."""
    loop = asyncio.get_event_loop()
    return await asyncio.wait_for(
        loop.run_in_executor(
            None,
            lambda: client.models.generate_content(
                model=GEMINI_MODEL, contents=prompt
            ),
        ),
        timeout=timeout,
    )


# ── Describe tools for system prompt (same as instructor) ───────
def describe_tools(tools) -> str:
    lines = []
    for i, t in enumerate(tools, 1):
        props  = (t.inputSchema or {}).get("properties", {})
        params = ", ".join(
            f"{n}: {p.get('type', '?')}" for n, p in props.items()
        ) or "no params"
        lines.append(f"{i}. {t.name}({params}) — {t.description or ''}")
    return "\n".join(lines)


# ── Type coercion for tool args (same as instructor) ────────────
def coerce(value: str, schema_type: str):
    if schema_type == "integer": return int(value)
    if schema_type == "number":  return float(value)
    if schema_type == "boolean": return value.lower() in ("true", "1", "yes")
    if schema_type == "object":
        try:    return json.loads(value)
        except: return value
    if schema_type == "array":
        try:    return json.loads(value)
        except: return value
    return value


# ── Logger ──────────────────────────────────────────────────────
class Logger:
    def __init__(self, path: Path):
        self.path = path
        path.write_text("", encoding="utf-8")

    def log(self, section: str, content: str = "", data=None):
        line = f"\n{'='*60}\n{section}\n{'='*60}"
        if content:          line += f"\n{content}"
        if data is not None: line += f"\n{json.dumps(data, indent=2)}"
        print(line)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


# ── Prefab Server ───────────────────────────────────────────────
class PrefabServer:
    def __init__(self):
        self._proc = None
        self._log  = None

    def start(self):
        self._log  = open(HERE / "prefab_server.log", "a")
        self._proc = subprocess.Popen(
            ["prefab", "serve", str(GENERATED_APP)],
            cwd=HERE, stdout=self._log, stderr=subprocess.STDOUT,
        )
        print("🚀 Prefab started — http://127.0.0.1:5175")

    def restart(self):
        if self._proc:
            self._proc.terminate()
            try:   self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired: self._proc.kill()
        self._proc = subprocess.Popen(
            ["prefab", "serve", str(GENERATED_APP)],
            cwd=HERE, stdout=self._log, stderr=subprocess.STDOUT,
        )
        time.sleep(1.5)

    def stop(self):
        if self._proc:
            self._proc.terminate()
            try:   self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired: self._proc.kill()
        if self._log: self._log.close()


# ── LLM-based Agent Loop (instructor pattern) ───────────────────
async def run_agent(task: str, logger: Logger, prefab: PrefabServer):
    logger.log("USER TASK", task)

    async with stdio_client(StdioServerParameters(
        command=sys.executable, args=[str(MCP_SERVER)], env=None
    )) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools      = (await session.list_tools()).tools
            tools_desc = describe_tools(tools)
            tool_names = [t.name for t in tools]
            logger.log("MCP TOOLS", f"Available: {tool_names}")
            print(f"\nLoaded {len(tools)} tools: {tool_names}\n")

            # ── System prompt (instructor style) ───────────────
            system_prompt = f"""You are a Prompt Cost Calculator Agent.
            You help users understand how much their AI prompts cost across different models.

            You solve tasks by calling tools ONE AT A TIME and observing their results.

            Available tools:
            {tools_desc}

            Respond with EXACTLY ONE line, in one of these two formats:
            FUNCTION_CALL: tool_name|arg1_value|arg2_value|...
            FINAL_ANSWER: <short summary of what you did and the results>

            TOOL USAGE RULES:
            - Always call estimate_tokens FIRST with the user's prompt text
            - Always call save_calculation SECOND with operation=create to save results
            - Always call save_calculation AGAIN with operation=read to get history
            - Always call push_prefab_dashboard LAST with current results and history
            - For push_prefab_dashboard: pass current as JSON dict, history as JSON list

            ARGUMENT FORMAT:
            - estimate_tokens: prompt_text
            - save_calculation for create: prompt_hash|results_json|create
            - save_calculation for read: ||read
            - push_prefab_dashboard: current_json|history_json

            IMPORTANT:
            - Pipe | separates arguments
            - JSON arguments must be valid JSON strings
            - Do not invent tools not listed above
            - After each FUNCTION_CALL you will receive the result
            - When all 3 tools have been called, emit FINAL_ANSWER
            """

            history: list[str] = []

            for iteration in range(1, MAX_ITERATIONS + 1):
                print(f"\n--- Iteration {iteration} ---")
                logger.log(f"ITERATION {iteration}", f"{len(history)} steps in history")

                # Build prompt with full history (conversation memory)
                context = "\n".join(history) if history else "(no prior steps)"
                prompt  = (
                    f"{system_prompt}\n"
                    f"Task: {task}\n\n"
                    f"Previous steps:\n{context}\n\n"
                    f"What is your next single action?"
                )

                # Sleep to respect free tier rate limits
                print(f"  Sleeping {LLM_SLEEP_SECONDS}s (rate limit)...")
                await asyncio.sleep(LLM_SLEEP_SECONDS)

                # Call LLM
                try:
                    response = await generate_with_timeout(prompt)
                except (TimeoutError, asyncio.TimeoutError):
                    logger.log("ERROR", "LLM timed out")
                    break
                except Exception as e:
                    logger.log("ERROR", f"LLM error: {e}")
                    break

                text = (response.text or "").strip().splitlines()[0].strip()
                print(f"  LLM: {text}")
                logger.log(f"LLM RESPONSE ({iteration})", text)

                # ── Final answer ───────────────────────────────
                if text.startswith("FINAL_ANSWER:"):
                    answer = text.split(":", 1)[1].strip()
                    logger.log("FINAL ANSWER", answer)
                    print(f"\n✅ Agent done: {answer}")
                    return answer

                # ── Function call ──────────────────────────────
                if not text.startswith("FUNCTION_CALL:"):
                    logger.log("WARNING", f"Unexpected format: {text}")
                    history.append(f"Iteration {iteration}: unexpected format, try again with FUNCTION_CALL or FINAL_ANSWER")
                    continue

                _, call   = text.split(":", 1)
                parts     = [p.strip() for p in call.split("|")]
                func_name = parts[0]
                raw_args  = parts[1:]

                # Find tool
                tool = next((t for t in tools if t.name == func_name), None)
                if tool is None:
                    msg = f"Unknown tool {func_name!r}. Available: {tool_names}"
                    logger.log("ERROR", msg)
                    history.append(f"Iteration {iteration}: {msg}")
                    continue

                # Build arguments
                props = (tool.inputSchema or {}).get("properties", {})
                arguments = {}
                for (name, info), val in zip(props.items(), raw_args):
                    arguments[name] = coerce(val, info.get("type", "string"))

                print(f"  → {func_name}({list(arguments.keys())})")
                logger.log(f"TOOL CALL → {func_name}", "", arguments)

                # Execute tool
                try:
                    result  = await session.call_tool(func_name, arguments=arguments)
                    payload = (
                        result.content[0].text
                        if result.content and hasattr(result.content[0], "text")
                        else str(result)
                    )
                except Exception as e:
                    payload = f"ERROR: {e}"

                print(f"  ← {payload[:200]}")
                logger.log(f"TOOL RESULT ← {func_name}", payload[:500])

                # Restart Prefab if dashboard was pushed
                if func_name == "push_prefab_dashboard":
                    logger.log("PREFAB", "Restarting with new dashboard...")
                    prefab.restart()

                # Add to history — LLM sees ALL previous steps
                history.append(
                    f"Iteration {iteration}: called {func_name} → {payload[:300]}"
                )

            else:
                logger.log("ERROR", "Reached MAX_ITERATIONS without FINAL_ANSWER")

    return None


# ── Main ────────────────────────────────────────────────────────
async def main():
    print("\n" + "="*60)
    print("  PROMPT COST CALCULATOR — LLM-Based Agent")
    print("  Gemini decides which MCP tools to call")
    print("="*60)

    logger = Logger(LOG_FILE)
    prefab = PrefabServer()

    # Write placeholder Prefab app
    GENERATED_APP.write_text(
        "from prefab_ui.app import PrefabApp\n"
        "from prefab_ui.components import Card, CardContent, CardHeader, CardTitle, Muted\n\n"
        'with PrefabApp(css_class="max-w-md mx-auto p-6") as app:\n'
        "    with Card():\n"
        "        with CardHeader():\n"
        '            CardTitle("💰 Prompt Cost Calculator")\n'
        "        with CardContent():\n"
        '            Muted("Paste any prompt — agent will estimate cost across all AI models!")\n',
        encoding="utf-8",
    )

    prefab.start()
    time.sleep(2)

    print("\nExamples:")
    print('  "How does attention mechanism work in transformers?"')
    print('  "Write a Python function to sort a list"')
    print('  "Explain the difference between RAG and fine-tuning"\n')

    try:
        while True:
            prompt = input("\n💬 Paste your prompt (or 'quit'): ").strip()
            if not prompt or prompt.lower() in {"quit", "exit"}:
                break

            # Build the full task description for the LLM
            prompt_hash = hashlib.sha256(prompt.encode()).hexdigest()[:16]
            task = (
                f"The user wants to know the cost of this prompt across AI models:\n"
                f'"{prompt}"\n\n'
                f"Prompt hash: {prompt_hash}\n\n"
                f"Steps to complete:\n"
                f"1. Call estimate_tokens with the prompt text\n"
                f"2. Call save_calculation with operation=create to save the results\n"
                f"3. Call save_calculation with operation=read to get full history\n"
                f"4. Call push_prefab_dashboard with current results and history\n"
                f"5. Give a FINAL_ANSWER summarizing the cheapest model and estimated cost"
            )

            answer = await run_agent(task, logger, prefab)
            if answer:
                print(f"\n✅ {answer}")

            print(f"\n📋 Full logs: {LOG_FILE}")
            print("🌐 Dashboard: http://127.0.0.1:5175")

    except KeyboardInterrupt:
        pass
    finally:
        prefab.stop()
        print(f"\nLogs saved to {LOG_FILE}")


if __name__ == "__main__":
    asyncio.run(main())
