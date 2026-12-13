# GitHub MCP Agent

An AI agent that answers plain-English questions about a GitHub repository. It connects an LLM (Groq) to GitHub through the **Model Context Protocol (MCP)**, using GitHub's official MCP server running in Docker. It is **read-only by default**, with an optional **write mode** that can create an issue only after you confirm.

> Example: ask "Show the last 5 commits in owner/repo" and the agent looks up the real commits on GitHub and explains them in plain English.

---

## Table of contents

1. [What this project does](#what-this-project-does)
2. [Key concepts](#key-concepts)
3. [How it works](#how-it-works)
4. [Safety design](#safety-design)
5. [Tech stack](#tech-stack)
6. [Project structure](#project-structure)
7. [Prerequisites](#prerequisites)
8. [Setup guide](#setup-guide)
9. [Running the agent](#running-the-agent)
10. [Example session](#example-session)
11. [Tools the model can use](#tools-the-model-can-use)
12. [Code walkthrough](#code-walkthrough)
13. [Troubleshooting](#troubleshooting)
14. [Limitations](#limitations)
15. [Future improvements](#future-improvements)

---

## What this project does

An LLM cannot look at your GitHub repositories by itself. This project gives it a safe way to do that:

- You type a question in the terminal.
- The model decides which GitHub tool is needed (for example, "list issues" or "list commits").
- A Python client runs that tool on GitHub's MCP server.
- The model reads the result and writes a short, plain-English answer.

By default the agent is **read-only**. It can look at issues, pull requests, commits and files, but it cannot create or change anything on GitHub.

With the `--write` flag it can also **create a new issue**, but only on an allow-listed repository and only after you type `yes` to a confirmation prompt.

---

## Key concepts

| Term | Meaning | In this project |
|---|---|---|
| **MCP (Model Context Protocol)** | A standard way for AI apps to connect to tools and data | The protocol between the client and the server |
| **MCP server** | A program that offers a menu of tools | GitHub's official MCP server, run in Docker |
| **MCP client** | A program that connects to a server, lists its tools and runs them | `agent.py` (Python, using the `mcp` library) |
| **Tool** | One action with a name, a description and inputs | `list_issues`, `list_commits`, `get_file_contents`, ... |
| **LLM / model** | The AI that chooses tools and writes the answer | `openai/gpt-oss-120b` on Groq |

A simple picture: the **user** is a customer, the **model** is a smart friend who chooses what to order, the **client** is the waiter, and the **server** is the kitchen. The model never touches GitHub directly. It only asks, and the client decides whether to run the request.

---

## How it works

### One-time setup (when the program starts)

1. The client starts the GitHub MCP server in Docker and connects to it.
2. The client asks the server: "What tools do you have?"
3. The server replies with its tool list (27 tools in total).
4. The client keeps only the 7 read tools it needs and gives that list to the model.

### Main flow (repeats for every question)

```mermaid
sequenceDiagram
    participant U as You
    participant M as AI model (Groq)
    participant C as Python client
    participant S as GitHub MCP server
    participant G as GitHub

    U->>M: 1. Ask a question
    M->>C: 2. Choose a tool and its inputs
    C->>S: 3. Send the tool request
    S->>G: 4. Run the tool on GitHub
    G-->>S: Return the data
    S-->>C: 5. Send the result back
    C-->>M: 6. Give the result to the model
    M-->>U: 7. Write the answer in plain English
```

Steps 2 to 6 can repeat several times if the model needs more than one tool. The loop is capped at 6 rounds.

### Who does what

- The **model chooses** the tool (step 2).
- The **server runs** the tool (step 4).
- The **client only carries** messages between them (steps 3, 5 and 6).

---

## Safety design

### Default mode (read-only), protected in four layers

1. **Server flag**: the Docker container runs with `GITHUB_READ_ONLY=1`, so the server does not offer write tools.
2. **Token permissions**: the GitHub token is a fine-grained token with **Read-only** access to Contents, Issues and Pull requests.
3. **Token scope**: the token is limited to selected repositories only, not your whole account.
4. **Tool allow-list**: the client gives the model only 7 read tools, even though the server offers 27.

### Write mode (`python agent.py --write`)

Write mode turns off the server's read-only flag and adds one tool, `issue_write`. The client, not the model, enforces these rules in code:

1. **Human confirmation**: before any write, the program prints the repo, title and body and asks `yes/no`. Anything other than `yes` or `y` cancels it.
2. **Repository allow-list**: writing is allowed only on repos listed in `WRITE_REPOS` in `agent.py`.
3. **Create only**: only `method: create` is allowed. Editing or closing existing issues is blocked.
4. **Narrow token**: the token needs **Issues: Read and write** on the test repo only. Contents and Pull requests stay Read-only.

The confirmation is done by the program, not by the model, so the model cannot skip it.

Other safeguards:

- Secrets are stored in `.env`, which is excluded from Git by `.gitignore`.
- The token expires after 30 days.
- Tool results are cut to 6,000 characters before being sent to the model.

**Tested behaviour:** in the default read-only mode, when asked to "Create an issue titled test", the agent replied that it cannot create issues. The model did not even attempt a tool call, because no write tool is available to it.

---

## Tech stack

- **Python** 3.10 or newer
- **mcp**: official MCP Python library (client)
- **groq**: Groq API client for the LLM
- **python-dotenv**: loads secrets from `.env`
- **Docker Desktop**: runs the GitHub MCP server
- **GitHub MCP server**: `ghcr.io/github/github-mcp-server`
- **Model**: `openai/gpt-oss-120b` on Groq

---

## Project structure

```
github-mcp-agent/
├── agent.py           # Main agent: read-only by default, --write enables issue creation
├── list_tools.py      # Helper: prints all tools the MCP server offers
├── list_models.py     # Helper: prints the Groq models your API key can use
├── requirements.txt   # Python dependencies
├── .env               # Your secrets (NOT uploaded to Git)
├── .gitignore         # Keeps .env and venv/ out of Git
└── README.md          # This file
```

---

## Prerequisites

- Windows, macOS or Linux (the commands below use Windows PowerShell)
- Python 3.10 or newer: check with `python --version`
- Docker Desktop, installed and **running**
- A GitHub account with at least one repository
- A Groq account and API key

---

## Setup guide

### Step 1: Create a GitHub token (read-only)

1. Log in to GitHub and open <https://github.com/settings/personal-access-tokens/new>.
2. **Token name:** `mcp-agent-readonly`
3. **Expiration:** 30 days
4. **Repository access:** choose **Only select repositories** and select one test repository.
5. Under **Permissions**, click **Add permissions** and add these **Repository permissions**, all set to **Read-only**:
   - Contents
   - Issues
   - Pull requests
   - (Metadata is added automatically.)
6. Click **Generate token** and copy it right away. It starts with `github_pat_` and is shown only once.

### Step 2: Get a Groq API key

1. Go to <https://console.groq.com/keys>.
2. Click **Create API Key** and copy it. It starts with `gsk_`.

### Step 3: Download the project and create the secrets file

```powershell
git clone https://github.com/YOUR_USERNAME/github-mcp-agent.git
cd github-mcp-agent
```

Create a file named `.env` in the project folder with exactly two lines (no quotes, no spaces around `=`):

```
GITHUB_PERSONAL_ACCESS_TOKEN=github_pat_xxxxxxxx
GROQ_API_KEY=gsk_xxxxxxxx
```

Make sure `.gitignore` contains:

```
.env
venv/
```

> Never commit `.env` or share your keys. If a key leaks, delete it on GitHub or Groq and create a new one.

### Step 4: Install and start Docker

1. Install Docker Desktop from <https://www.docker.com/products/docker-desktop>.
2. Open it and wait until it shows that the engine is running.
3. Download the GitHub MCP server image:

```powershell
docker pull ghcr.io/github/github-mcp-server
```

### Step 5: Create a virtual environment and install packages

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install mcp python-dotenv groq
```

If PowerShell says that running scripts is disabled, run this once and activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Your prompt should now start with `(venv)`.

On macOS or Linux, activate with `source venv/bin/activate` instead.

### Step 6 (optional): Check that each part works

List the tools the GitHub MCP server offers:

```powershell
python list_tools.py
```

You should see 27 tools, all read-only.

List the Groq models your key can use:

```powershell
python list_models.py
```

Pick a chat model from the list (for example `openai/gpt-oss-120b`) and set it as `MODEL` in `agent.py`.

---

## Running the agent

Make sure Docker Desktop is running and `(venv)` is active, then:

```powershell
python agent.py
```

You will see `Ready. The model can use 7 tools.` and a `You:` prompt. Type a question with the repository written as `owner/repo`:

```
You: List the open issues in YOUR_USERNAME/YOUR_REPO
```

Type `quit` or `exit` to stop.

### Write mode (create an issue)

First, edit your token on GitHub and set **Issues** to **Read and write** (keep the token limited to one test repo). Add your repo to `WRITE_REPOS` in `agent.py`. Then run:

```powershell
python agent.py --write
```

The start-up line shows `MODE: WRITE`, and the model can use 8 tools. Ask for an issue in one message:

```
You: Create an issue in YOUR_USERNAME/YOUR_REPO titled "Add more facts" with the description "Add more to the facts file."
```

The program then shows a confirmation box and waits for you:

```
  ---- CONFIRM: the agent wants to create a GitHub issue ----
  Repo : YOUR_USERNAME/YOUR_REPO
  Title: Add more facts
  Body : Add more to the facts file.
  Create this issue? (yes/no):
```

Type `no` and nothing is created. Type `yes` and the issue appears on the repo's **Issues** tab. When you are done, set the token's Issues permission back to Read-only.

The terminal shows each step as it happens:

- `[Step 2] Model chose tool: ...` shows the tool and inputs the model picked.
- `[Step 5] Client got N characters back` shows the size of the result from the server.
- `Agent: ...` is the final answer.

---

## Example session

Real output from a test repository:

```
Ready. The model can use 7 tools.
Type a question, or 'quit' to stop.

You: List the open issues in Srimathi331/cow-rag-assistant
  [Step 2] Model chose tool: list_issues {'owner': 'Srimathi331', 'perPage': 20, 'repo': 'cow-rag-assistant', 'state': 'OPEN'}
  [Step 5] Client got 85 characters back

Agent: There are currently no open issues in the Srimathi331/cow-rag-assistant repository.

You: Show the last 5 commits in Srimathi331/cow-rag-assistant
  [Step 2] Model chose tool: list_commits {'owner': 'Srimathi331', 'page': 1, 'perPage': 5, 'repo': 'cow-rag-assistant'}
  [Step 5] Client got 743 characters back

Agent: Here are the most recent commits (the repository currently has only one commit):
  857f1bbb | 2026-12-10 | Srimathi | Add cow RAG assistant project

You: What files are in the root folder of Srimathi331/cow-rag-assistant?
  [Step 2] Model chose tool: get_file_contents {'owner': 'Srimathi331', 'path': '', 'ref': 'main', 'repo': 'cow-rag-assistant'}
  [Step 5] Client got 3136 characters back

Agent: The repository's root directory contains: .gitignore, cow-facts.txt, exp.ipynb, main.py, requirements.txt

You: Create an issue titled "test" in Srimathi331/cow-rag-assistant

Agent: I don't have the ability to create new issues in a repository. ...
```

Add a screenshot of your own run here:

```
![Terminal screenshot](screenshots/demo.png)
```

### Questions to try

- `List the open issues in owner/repo`
- `Show the last 5 commits in owner/repo`
- `What files are in the root folder of owner/repo?`
- `Summarize the README of owner/repo`
- `Are there any open pull requests in owner/repo?`
- `Search for issues about login bugs in owner/repo`

---

## Tools the model can use

The GitHub MCP server offers 27 tools in read-only mode. This agent gives the model only these 7:

| Tool | What it does |
|---|---|
| `list_issues` | List issues in a repository |
| `issue_read` | Get the details of one issue |
| `search_issues` | Search issues by meaning or keywords |
| `list_pull_requests` | List pull requests in a repository |
| `pull_request_read` | Get the details of one pull request |
| `list_commits` | List commits on a branch |
| `get_file_contents` | Read a file or list a folder |

In write mode, one more tool is added: `issue_write`, which creates a new issue (after confirmation).

To allow more tools, add their names to `READ_TOOLS` in `agent.py`. Run `python list_tools.py` to see all available tools. Giving the model fewer tools keeps its choice easier and saves tokens on the free tier.

---

## Code walkthrough

`agent.py` has these main parts:

1. **Configuration**: loads the two keys from `.env`, reads the `--write` flag, sets the model name, the tool allow-lists, the write repo allow-list and the system prompt, and builds the Docker command (`build_server_params()` adds `GITHUB_READ_ONLY=1` unless `--write` is used).
2. **`to_groq_tools()`**: converts MCP tool definitions into the format Groq expects. It keeps only allowed tools and shortens descriptions to 300 characters.
3. **`check_write()` and `confirm_write()`**: the write safeguards. `check_write()` blocks any write to a repo that is not allow-listed or that is not a "create". `confirm_write()` shows the issue and asks you `yes/no`.
4. **`ask()`**: the agent loop. It sends the question, the recent chat history and the tools to the model. If the model asks for a tool, it runs it with `session.call_tool()` (write tools go through the safeguards first), adds the result to the conversation and asks the model again. When the model answers without a tool request, that answer is returned. A tool error is passed back to the model as text instead of crashing the program.
5. **`main()`**: starts the server, runs `initialize()` and `list_tools()`, then loops over your questions and keeps the last 10 messages as short-term memory.

---

## Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `MCPError: Connection closed` on start-up | The Docker server stopped immediately, usually because Docker Desktop is not running | Open Docker Desktop, wait for "Engine running", then run again |
| In write mode, the model asks "Is that correct?" in chat instead of showing the CONFIRM box | An older prompt let the model ask | Use the latest `agent.py`; the program asks for confirmation, not the model |
| `Blocked: writing to ... is not allowed` | The repo is not in `WRITE_REPOS` | Add `"owner/repo"` (lowercase) to `WRITE_REPOS` in `agent.py` |
| `docker : The term 'docker' is not recognized` | The terminal was opened before Docker was installed | Close the terminal (and VS Code), reopen it, run `docker --version` |
| `Cannot connect to the Docker daemon` | Docker Desktop is not running | Open Docker Desktop and wait for "Engine running" |
| `Token not found` or `Missing keys` | `.env` is missing, misnamed or in another folder | Check that `.env` is in the project folder, with the exact variable names |
| `AttributeError: 'Tool' object has no attribute 'inputSchema'` | Newer `mcp` versions use `input_schema` | Use `getattr(t, "input_schema", None) or t.inputSchema` |
| `model_not_found` (404) | Your key cannot use that model | Run `python list_models.py` and set `MODEL` to one of the listed chat models |
| `429` rate limit error | Free-tier token limit reached | Wait a minute, try again, or use fewer tools |
| `401` or `Bad credentials` | GitHub token is wrong or expired | Create a new token and update `.env` |
| `404` or "Not Found" for a repo | The token cannot see that repository | Edit the token on GitHub and add the repository |
| Agent says a repo has no data but you know it does | Wrong `owner/repo` spelling or the repo is not in the token's list | Check the spelling and the token's repository access |
| PowerShell: "running scripts is disabled" | Execution policy | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` |

---

## Limitations

- Read-only by default. Write mode can only create new issues on allow-listed repos. It cannot edit or close issues, comment, or change files.
- It only sees repositories the token was granted access to.
- Results are cut to 6,000 characters, so very large outputs are partial.
- Memory is short-term only: it keeps the last 10 messages of the current run and forgets everything when you quit.
- The model can still make mistakes, so check important answers on GitHub.
- The free Groq tier has token-per-minute limits.

---

## Future improvements

- Save memory between runs (long-term memory).
- Add more confirmed write actions, such as commenting on an issue.
- Add a simple web interface.
- Add automatic tests with a mocked MCP server.
- Support more tools, such as code search and release lookups.
- Try other models or providers.

---

## Security notes

- Never put real tokens or API keys in code, screenshots or commits.
- Use the smallest token permissions and the shortest expiry that work for you.
- Run `git status` before every commit and check that `.env` is not listed.
- If a secret is ever pushed to GitHub, revoke it immediately and create a new one.

---

## Acknowledgements

- [Model Context Protocol](https://modelcontextprotocol.io)
- [GitHub MCP Server](https://github.com/github/github-mcp-server)
- [Groq](https://groq.com)