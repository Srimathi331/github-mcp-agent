import asyncio
import json
import os

from dotenv import load_dotenv
from groq import AsyncGroq
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()
GITHUB_TOKEN = os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN")
GROQ_KEY = os.getenv("GROQ_API_KEY")
if not GITHUB_TOKEN or not GROQ_KEY:
    raise SystemExit("Missing keys. Check your .env file.")

MODEL = "openai/gpt-oss-120b"

# Only give the model the tools it needs (saves tokens, easier choice)
ALLOWED_TOOLS = {
    "list_issues", "issue_read", "search_issues",
    "list_pull_requests", "pull_request_read",
    "list_commits", "get_file_contents",
}

SYSTEM_PROMPT = (
    "You are a GitHub assistant. Use the tools to look up real data. "
    "Repos are written as owner/repo. If the user does not say which repo, ask. "
    "Never invent data. Answer in short, plain English."
)

server_params = StdioServerParameters(
    command="docker",
    args=[
        "run", "-i", "--rm",
        "-e", "GITHUB_PERSONAL_ACCESS_TOKEN",
        "-e", "GITHUB_READ_ONLY=1",
        "ghcr.io/github/github-mcp-server",
    ],
    env={**os.environ, "GITHUB_PERSONAL_ACCESS_TOKEN": GITHUB_TOKEN},
)


def to_groq_tools(mcp_tools):
    """Turn MCP tool definitions into the format Groq understands."""
    tools = []
    for t in mcp_tools:
        if t.name in ALLOWED_TOOLS:
            tools.append({
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": (t.description or "")[:300],
                    "parameters": getattr(t, "input_schema", None) or t.inputSchema,
                },
            })
    return tools


async def ask(session, client, tools, question):
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},          # Step 1
    ]

    for _ in range(6):  # the loop: model may use several tools
        response = await client.chat.completions.create(
            model=MODEL, messages=messages, tools=tools, tool_choice="auto"
        )
        msg = response.choices[0].message

        # No tool requested -> this is the final answer (Steps 6 and 7)
        if not msg.tool_calls:
            return msg.content

        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name,
                              "arguments": tc.function.arguments}}
                for tc in msg.tool_calls
            ],
        })

        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments or "{}")
            print(f"  [Step 2] Model chose tool: {tc.function.name} {args}")
            try:
                # Steps 3 and 4: client sends it, server runs it
                result = await session.call_tool(tc.function.name, args)
                text = "\n".join(
                    c.text for c in result.content if hasattr(c, "text")
                )
            except Exception as e:
                text = f"Tool error: {e}"
            print(f"  [Step 5] Client got {len(text)} characters back")
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": text[:6000],   # keep it small for the free tier
            })

    return "Sorry, I used too many steps without finding an answer."


async def main():
    client = AsyncGroq(api_key=GROQ_KEY)
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()                      # Step 0a
            listing = await session.list_tools()            # Step 0b
            tools = to_groq_tools(listing.tools)            # Step 0c
            print(f"Ready. The model can use {len(tools)} tools.")
            print("Type a question, or 'quit' to stop.\n")

            while True:
                question = input("You: ").strip()
                if question.lower() in ("quit", "exit"):
                    break
                if not question:
                    continue
                answer = await ask(session, client, tools, question)
                print(f"\nAgent: {answer}\n")


asyncio.run(main())