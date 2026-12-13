# ============================================================================
# agent.py  -  the full GitHub MCP agent (the "waiter" from the flowchart)
#
# What this file does, in one picture:
#   You ask a question -> the AI model picks a GitHub tool -> this client runs
#   the tool on the MCP server -> the model turns the result into an answer.
# ============================================================================


# ---------------------------------------------------------------------------
# PART 1: IMPORTS (bring in the code libraries this file needs)
# ---------------------------------------------------------------------------

# asyncio lets the program wait for slow things (Docker, the network) without freezing.
import asyncio
# json converts text like '{"repo": "x"}' into a Python dictionary and back.
import json
# os lets us read environment variables (the keys loaded from .env).
import os

# load_dotenv reads the .env file and puts its lines into environment variables.
from dotenv import load_dotenv
# AsyncGroq is the Groq client that talks to the AI model (async version).
from groq import AsyncGroq
# ClientSession is the "conversation" with the MCP server; StdioServerParameters says how to start it.
from mcp import ClientSession, StdioServerParameters
# stdio_client starts the server as a program and connects to it through its input/output.
from mcp.client.stdio import stdio_client


# ---------------------------------------------------------------------------
# PART 2: CONFIGURATION (keys, model name, rules)
# ---------------------------------------------------------------------------

# Read the .env file so its secret values become available to this program.
load_dotenv()
# Get the GitHub token from the environment (None if it is missing).
GITHUB_TOKEN = os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN")
# Get the Groq API key from the environment (None if it is missing).
GROQ_KEY = os.getenv("GROQ_API_KEY")
# If either key is missing, there is no point continuing...
if not GITHUB_TOKEN or not GROQ_KEY:
    # ...so stop the program and show a clear message.
    raise SystemExit("Missing keys. Check your .env file.")

# The name of the AI model on Groq that will choose tools and write answers.
MODEL = "openai/gpt-oss-120b"

# Only give the model the tools it needs (saves tokens, easier choice)
# A set of the only tool names the model is allowed to use (7 of the server's 27).
ALLOWED_TOOLS = {
    # Read the issues list, read one issue, and search issues.
    "list_issues", "issue_read", "search_issues",
    # Read the pull requests list, and read one pull request.
    "list_pull_requests", "pull_request_read",
    # Read the commit history, and read a file or folder.
    "list_commits", "get_file_contents",
}

# The standing instructions that are sent to the model with every question.
SYSTEM_PROMPT = (
    # Tell the model its role and to use tools to get real data.
    "You are a GitHub assistant. Use the tools to look up real data. "
    # Tell the model the repo format, and to ask if the repo is missing.
    "Repos are written as owner/repo. If the user does not say which repo, ask. "
    # Tell the model not to make things up, and to keep answers short and simple.
    "Never invent data. Answer in short, plain English."
)

# Describes HOW to start the GitHub MCP server (the "kitchen").
server_params = StdioServerParameters(
    # The program to run is Docker.
    command="docker",
    # The words that follow "docker" on the command line:
    args=[
        # "run" starts a container, "-i" keeps its input open, "--rm" deletes it when done.
        "run", "-i", "--rm",
        # Pass the GitHub token into the container (the value is taken from env below).
        "-e", "GITHUB_PERSONAL_ACCESS_TOKEN",
        # Turn on read-only mode so the server cannot change anything on GitHub.
        "-e", "GITHUB_READ_ONLY=1",
        # The Docker image to run: GitHub's official MCP server.
        "ghcr.io/github/github-mcp-server",
    ],
    # Give the Docker process all normal environment variables plus the GitHub token.
    env={**os.environ, "GITHUB_PERSONAL_ACCESS_TOKEN": GITHUB_TOKEN},
)


# ---------------------------------------------------------------------------
# PART 3: CONVERT TOOLS (MCP format -> Groq format)
# ---------------------------------------------------------------------------

# Define a function that translates the server's tool list into what Groq expects.
def to_groq_tools(mcp_tools):
    """Turn MCP tool definitions into the format Groq understands."""
    # Start with an empty list that will hold the converted tools.
    tools = []
    # Go through every tool the server offered.
    for t in mcp_tools:
        # Keep the tool only if its name is on our allowed list.
        if t.name in ALLOWED_TOOLS:
            # Add one converted tool to the list.
            tools.append({
                # Groq calls every tool a "function".
                "type": "function",
                # The details of that function:
                "function": {
                    # The tool's name, such as "list_issues".
                    "name": t.name,
                    # The tool's description, cut to 300 characters to save tokens.
                    "description": (t.description or "")[:300],
                    # The inputs the tool accepts (newer mcp uses input_schema, older uses inputSchema).
                    "parameters": getattr(t, "input_schema", None) or t.inputSchema,
                },
            })
    # Hand back the finished list of tools.
    return tools


# ---------------------------------------------------------------------------
# PART 4: THE AGENT LOOP (answers ONE question; flowchart steps 1 to 7)
# ---------------------------------------------------------------------------

# Define the function that takes one question and returns the final answer.
async def ask(session, client, tools, question):
    # The conversation so far, as a list of messages.
    messages = [
        # First message: the standing instructions for the model.
        {"role": "system", "content": SYSTEM_PROMPT},
        # Second message: your question.
        {"role": "user", "content": question},          # Step 1
    ]

    # Repeat up to 6 times, because the model may need several tool calls.
    for _ in range(6):  # the loop: model may use several tools
        # Send the conversation and the tool list to the model and wait for its reply.
        response = await client.chat.completions.create(
            # Which model to use, the messages so far, the tools, and "choose tools automatically".
            model=MODEL, messages=messages, tools=tools, tool_choice="auto"
        )
        # Take the model's reply message out of the response.
        msg = response.choices[0].message

        # No tool requested -> this is the final answer (Steps 6 and 7)
        # If the model did not ask for any tool...
        if not msg.tool_calls:
            # ...then its text is the final answer, so return it and stop the loop.
            return msg.content

        # The model wants tools, so first record its request in the conversation.
        messages.append({
            # This message came from the assistant (the model).
            "role": "assistant",
            # Any text it wrote (empty text if none).
            "content": msg.content or "",
            # The list of tool requests it made:
            "tool_calls": [
                # For each request, keep its id, its type, and the tool name with its inputs.
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name,
                              "arguments": tc.function.arguments}}
                # Do this for every tool request in the reply.
                for tc in msg.tool_calls
            ],
        })

        # Now handle each tool request one by one.
        for tc in msg.tool_calls:
            # Turn the inputs from text into a dictionary (use an empty one if there are none).
            args = json.loads(tc.function.arguments or "{}")
            # Show you which tool the model chose and with what inputs.
            print(f"  [Step 2] Model chose tool: {tc.function.name} {args}")
            # Try to run the tool; if anything fails, jump to the except part below.
            try:
                # Steps 3 and 4: client sends it, server runs it
                # Send the tool name and inputs to the MCP server and wait for the result.
                result = await session.call_tool(tc.function.name, args)
                # Join the text parts of the result into one string.
                text = "\n".join(
                    # Take the text from every result piece that has text.
                    c.text for c in result.content if hasattr(c, "text")
                )
            # If the tool call failed for any reason...
            except Exception as e:
                # ...store the error as text so the model can see what went wrong.
                text = f"Tool error: {e}"
            # Show you how many characters came back from the server.
            print(f"  [Step 5] Client got {len(text)} characters back")
            # Add the tool's result to the conversation so the model can read it next round.
            messages.append({
                # This message is a tool result.
                "role": "tool",
                # Say which request this result answers.
                "tool_call_id": tc.id,
                # The result text, cut to 6000 characters so it stays small.
                "content": text[:6000],   # keep it small for the free tier
            })

    # If the loop ended without an answer after 6 rounds, give up politely.
    return "Sorry, I used too many steps without finding an answer."


# ---------------------------------------------------------------------------
# PART 5: MAIN (start everything, then chat with you)
# ---------------------------------------------------------------------------

# Define the main function that runs the whole program.
async def main():
    # Create the Groq client with your API key.
    client = AsyncGroq(api_key=GROQ_KEY)
    # Start the Docker server and connect to it (it is closed automatically at the end).
    async with stdio_client(server_params) as (read, write):
        # Open a conversation session with the server.
        async with ClientSession(read, write) as session:
            # Say hello to the server (setup step 0a).
            await session.initialize()                      # Step 0a
            # Ask the server "What tools do you have?" (setup step 0b).
            listing = await session.list_tools()            # Step 0b
            # Convert the allowed tools into the format the model needs (setup step 0c).
            tools = to_groq_tools(listing.tools)            # Step 0c
            # Tell you the agent is ready and how many tools the model can use.
            print(f"Ready. The model can use {len(tools)} tools.")
            # Explain how to stop the program.
            print("Type a question, or 'quit' to stop.\n")

            # Keep asking for questions until you quit.
            while True:
                # Wait for you to type a question and remove extra spaces around it.
                question = input("You: ").strip()
                # If you typed quit or exit...
                if question.lower() in ("quit", "exit"):
                    # ...leave the loop and finish the program.
                    break
                # If you pressed Enter without typing anything...
                if not question:
                    # ...skip and ask again.
                    continue
                # Run the agent loop on your question and wait for the answer.
                answer = await ask(session, client, tools, question)
                # Print the answer for you to read.
                print(f"\nAgent: {answer}\n")


# Start the program: run main() and keep it going until it finishes.
asyncio.run(main())
