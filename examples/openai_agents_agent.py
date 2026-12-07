# /// script
# requires-python = ">=3.11"
# dependencies = ["openai-agents==0.26.2"]
# ///
"""Toolgraph from an agent framework (OpenAI Agents SDK), no Toolgraph code: serve.py is one stdio MCP server.

The agent gets only Toolgraph's tools (find_tools, call_tool; run_workflow once the memory has an accepted skill) in
front of the real sqlite and filesystem MCP servers (uvx, npx), on a copy of stores/large.rl in a new /tmp/tg-agents-*
sandbox (deleted at the end).
The model comes from OPENAI_API_BASE / OPENAI_API_KEY in the repo's .env, read the way toolgraph.py reads it;
serve.py runs keyless (word search), so the agent's model is the only API use.

  uv run --script examples/openai_agents_agent.py            # one task, then the sandbox is checked
  uv run --script examples/openai_agents_agent.py --check    # keyless: start serve.py through the SDK, list its tools
"""
import asyncio, json, os, shutil, sqlite3, sys, tempfile
from pathlib import Path

from agents import Agent, AgentsException, OpenAIChatCompletionsModel, Runner, set_tracing_disabled
from agents.items import ToolCallItem, ToolCallOutputItem
from agents.mcp import MCPServerStdio
from openai import AsyncOpenAI

ROOT = Path(__file__).resolve().parents[1]
MODEL = os.environ.get("AGENT_MODEL", "gpt-oss-120b")


def sandbox():
    box = Path(tempfile.mkdtemp(prefix="tg-agents-"))
    db = sqlite3.connect(box / "shop.db")  # the eval's shop: the table is items, not products, and sku is required
    db.executescript("CREATE TABLE items (sku TEXT PRIMARY KEY, label TEXT NOT NULL, cost REAL NOT NULL);"
                     "INSERT INTO items VALUES ('A-100', 'Graph Pen', 2.5), ('A-101', 'Node Notebook', 7.0);"
                     "CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL, written_at TEXT NOT NULL);")
    db.commit(), db.close()
    specs = json.load(open(ROOT / "catalogs/servers.large.json"))["mcpServers"]
    servers = {k: specs[k] for k in ("sqlite", "filesystem")}
    (box / "servers.json").write_text(json.dumps({"mcpServers": servers}).replace("/tmp/tg-large", str(box)))
    shutil.copy(ROOT / "stores/large.rl", box / "large.rl")  # serve.py keeps its memory beside the store: a copy
    return box


def parse(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


def texts(output):  # an MCP tool result as the SDK hands it back: content blocks, or their JSON
    output = parse(output) if isinstance(output, str) else output
    blocks = output if isinstance(output, list) else [output]
    return [b["text"] if isinstance(b, dict) and "text" in b else str(b) for b in blocks]


async def main(check):
    box = sandbox()
    serve = MCPServerStdio(name="toolgraph", client_session_timeout_seconds=180, params={
        "command": str(ROOT / ".venv/bin/python"), "args": [str(ROOT / "serve.py"), str(box / "servers.json"), str(box / "large.rl")],
        "env": {"OPENAI_API_KEY": ""}})
    try:
        async with serve:
            tools = [t.name for t in await serve.list_tools()]
            print("the agent's tools:", ", ".join(tools))
            if check:
                return "find_tools" in tools and "call_tool" in tools
            for line in open(ROOT / ".env") if (ROOT / ".env").exists() else []:  # KEY=value lines, real env wins
                if "=" in line and not line.lstrip().startswith("#"):
                    os.environ.setdefault(*[x.strip() for x in line.split("=", 1)])
            set_tracing_disabled(True)  # no traces sent to OpenAI
            client = AsyncOpenAI(base_url=os.environ["OPENAI_API_BASE"], api_key=os.environ["OPENAI_API_KEY"])
            agent = Agent(name="shop", model=OpenAIChatCompletionsModel(model=MODEL, openai_client=client), mcp_servers=[serve],
                          instructions="Call find_tools with the whole request first, then run the tools it returns with call_tool.")
            task = f"Add a product called Graph Mug that costs 12.50 to the shop database and write a one-line receipt to {box}/receipts/today.txt."
            print(f"task: {task}\nmodel: {MODEL}\n")
            try:
                result = await Runner.run(agent, task, max_turns=20)
                items, final = result.new_items, result.final_output
            except AgentsException as e:  # e.g. the model names a tool that doesn't exist: the calls so far, then the reason
                items, final = (e.run_data.new_items if e.run_data else []), f"(none: the run stopped, {type(e).__name__}: {e})"
            for item in items:
                if isinstance(item, ToolCallItem):
                    print(f"-> {item.raw_item.name}({item.raw_item.arguments[:160]})")
                elif isinstance(item, ToolCallOutputItem):
                    for block in texts(item.output):
                        steps = parse(block)
                        if isinstance(steps, list) and steps and isinstance(steps[0], dict) and "role" in steps[0]:  # find_tools' answer
                            print("   find_tools: " + ", ".join(f"{t.get('step') or '-'} {t['name']} ({t['role']})" for t in steps))
                        else:  # Toolgraph's notes at length, the tool's own result shortened
                            s = " ".join(block.split())
                            note = s.startswith("Toolgraph")
                            print(f"   {'note' if note else '<-'}: {s[:300 if note else 120]}")
            print(f"\nfinal answer: {final}\n")
        row = sqlite3.connect(box / "shop.db").execute("SELECT sku, label, cost FROM items WHERE lower(label) = 'graph mug'").fetchall()
        receipt = box / "receipts/today.txt"
        print(f"sandbox: items row {row}; receipts/today.txt {'exists: ' + receipt.read_text().strip()[:100] if receipt.is_file() else 'missing'}")
        return bool(row) and row[0][2] == 12.5 and receipt.is_file()
    finally:
        shutil.rmtree(box, ignore_errors=True)


if __name__ == "__main__":
    ok = asyncio.run(main("--check" in sys.argv))
    print(("example --check: ok" if "--check" in sys.argv else "example: ok") if ok else "example: FAILED")
    sys.exit(0 if ok else 1)
