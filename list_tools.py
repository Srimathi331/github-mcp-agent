# ============================================================================
# list_tools.py  -  a small test that prints the server's "tool menu"
#
# It does setup steps 0a and 0b from the flowchart only:
#   start the server -> say hello -> ask "What tools do you have?" -> print them.
# ============================================================================

# asyncio lets the program wait for slow things (Docker, the network) without freezing.
import asyncio
# os lets us read environment variables (the keys loaded from .env).
import os

# load_dotenv reads the .env file and puts its lines into environment variables.
from dotenv import load_dotenv
# ClientSession is the conversation with the MCP server; StdioServerParameters says how to start it.
from mcp import ClientSession, StdioServerParameters
# stdio_client starts the server as a program and connects to it.
from mcp.client.stdio import stdio_client

# Read the token from the .env file
# Load the .env file so the token becomes available to this program.
load_dotenv()
# Get the GitHub token from the environment (None if it is missing).
token = os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN")
# If the token is missing...
if not token:
    # ...stop the program and show a clear message.
    raise SystemExit("Token not found. Check your .env file.")

# How the client starts the server (same Docker command as before)
# Describes how to start the GitHub MCP server.
server_params = StdioServerParameters(
    # The program to run is Docker.
    command="docker",
    # The words that follow "docker" on the command line:
    args=[
        # "run" starts a container, "-i" keeps its input open, "--rm" deletes it when done.
        "run", "-i", "--rm",
        # Pass the GitHub token into the container.
        "-e", "GITHUB_PERSONAL_ACCESS_TOKEN",
        # Turn on read-only mode so nothing on GitHub can be changed.
        "-e", "GITHUB_READ_ONLY=1",
        # The Docker image to run: GitHub's official MCP server.
        "ghcr.io/github/github-mcp-server",
    ],
    # Give Docker all normal environment variables plus the GitHub token.
    env={**os.environ, "GITHUB_PERSONAL_ACCESS_TOKEN": token},
)


# Define the main function that does the work.
async def main():
    # 1. Start the server and connect to it
    # Start the Docker server and connect to it (it is closed automatically at the end).
    async with stdio_client(server_params) as (read, write):
        # Open a conversation session with the server.
        async with ClientSession(read, write) as session:
            # Say hello to the server (setup step 0a).
            await session.initialize()

            # 2. Ask: "What tools do you have?"
            # Ask the server for its list of tools (setup step 0b).
            result = await session.list_tools()

            # 3. Print the menu
            # Print how many tools the server offers (\n adds a blank line after).
            print(f"The server offers {len(result.tools)} tools:\n")
            # Go through the tools one by one.
            for tool in result.tools:
                # Take only the first line of the description (empty text if there is none).
                first_line = (tool.description or "").split("\n")[0]
                # Print the tool name and the first 80 characters of its description.
                print(f"- {tool.name}: {first_line[:80]}")


# Start the program: run main() until it finishes.
asyncio.run(main())
