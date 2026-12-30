# Learn A2A and MCP in six notebooks

Each lesson adds one idea to the last. The example is one customer, Maya, whose tent arrived broken. The saved output in every notebook is from a real run, so you can read them without running anything.

| Lesson | You build | The idea |
|---|---|---|
| [01 Two agents](01_two_agents.ipynb) | A support agent (LangGraph) and a refunds agent (ADK) | Two ways to build an agent, and why they need to talk |
| [02 A2A basics](02_a2a_basics.ipynb) | A courier agent with no model | Agent card, task, state, and the JSON on the wire |
| [03 Agents talk](03_agents_talk.ipynb) | The support agent asks the refunds agent | `input_required`, and resuming the same task |
| [04 MCP basics](04_mcp_basics.ipynb) | A tool server, called without a model | A server that describes its own tools |
| [05 Agents with MCP](05_agents_with_mcp.ipynb) | Both agents use the tool servers | Each agent gets only the tools its job needs |
| [06 The whole cycle](06_full_cycle.ipynb) | Everything together, with a person approving | The design of the full project, in one notebook |

## Run them

You need [uv](https://docs.astral.sh/uv/) and AWS credentials on your computer with access to **Claude Haiku 4.5 on Amazon Bedrock** (`us-east-1`). From the project folder:

```bash
uv run --project backend --with jupyterlab jupyter lab learn
```

Run the cells from the top. A model writes its own words, so yours will differ a little.

### Optional keys, for real payments and email (lesson 06)

Put these in `.env` in the project folder. Without them the payment and the email are pretend, and everything else is the same.

```
STRIPE_SECRET_KEY=sk_test_...     # test keys only; the code ignores any other kind
RESEND_API_KEY=...
MAIL_TO=you@example.com           # without a verified domain, Resend only delivers to your own account's address
```

To use another Bedrock model, set `LEARN_MODEL` to its id.

## Helper files

- `wire.py`: the A2A and MCP plumbing, so later notebooks stay short. Lessons 02 and 04 write it out by hand first.
- `shop.py`: the pretend shop and its three MCP servers, used by lessons 05 and 06.

The notebooks are for learning. They keep everything in memory, have no sign-in and no passwords between services. The project in `backend/` has those.
