# A2A and MCP Crash Course

One notebook, one story: Maya wants to cancel a $249 order and get her money back. You go from a single LLM call to two agents that settle it together.

**[A2A_and_MCP_Crash_Course.ipynb](A2A_and_MCP_Crash_Course.ipynb)** · [Open in Colab](https://colab.research.google.com/github/yashprogrammer/support-resolution-desk/blob/main/learn/A2A_and_MCP_Crash_Course.ipynb)

| Module | You add |
|---|---|
| 1 | One LLM call |
| 2 | A support agent with a tool (LangGraph) |
| 3 | A refunds agent (Google ADK) |
| 4 | A2A: its actors and building blocks, then one agent asks another |
| 5 | MCP: tools in their own servers |
| 6 | The whole cycle, with a person approving |

| File | What it is |
|---|---|
| `servers.py` | the refunds agent (A2A) and two tool servers (MCP), run in their own terminal |
| `shop.py` | the pretend shop: orders, the refund rule and a tiny JSON database |

The saved output is from a real run, so you can read it without running anything.

## Run it

You need one key, from [Groq](https://console.groq.com/keys). Payments are pretend.

**In Colab:** add `GROQ_API_KEY` under 🔑 Secrets, turn on notebook access, and run the cells. The notebook fetches the two files and starts the servers itself.

**On your computer:** put `GROQ_API_KEY=...` in `.env` in the project folder. Give the notebook its own environment, because it installs its own package versions and must not change the app's:

```bash
uv venv --seed --python 3.12 learn/.venv
```

```bash
uv pip install --python learn/.venv jupyterlab
```

```bash
learn/.venv/bin/jupyter lab learn
```

Run the cells from the top. When Module 4 asks, open a **second terminal** and start the servers:

```bash
learn/.venv/bin/python learn/servers.py
```

Stop them with Ctrl+C when you finish. A model writes its own words, so yours will differ a little.
