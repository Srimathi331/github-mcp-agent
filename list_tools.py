import asyncio
import os

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Read the token from the .env file
load_dotenv()
token = os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN")
if not token:
    raise SystemExit("Token not found. Check your .env file.")

# How the client starts the server (same Docker command as before)
server_params = StdioServerParameters(
    command="docker",
    args=[
        "run", "-i", "--rm",
        "-e", "GITHUB_PERSONAL_ACCESS_TOKEN",
        "-e", "GITHUB_READ_ONLY=1",
        "ghcr.io/github/github-mcp-server",
    ],
    env={**os.environ, "GITHUB_PERSONAL_ACCESS_TOKEN": token},
)


async def main():
    # 1. Start the server and connect to it
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # 2. Ask: "What tools do you have?"
            result = await session.list_tools()

            # 3. Print the menu
            print(f"The server offers {len(result.tools)} tools:\n")
            for tool in result.tools:
                first_line = (tool.description or "").split("\n")[0]
                print(f"- {tool.name}: {first_line[:80]}")


asyncio.run(main())