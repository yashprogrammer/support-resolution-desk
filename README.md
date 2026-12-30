# Support Resolution Desk

AI agents that finish the job, not just answer: order tracking, policy questions, refunds, cancellations,
address changes, returns and exchanges, for two invented online shops. Code sets the limits, and a person
approves large refunds.

Built to show **LangGraph**, **MCP** (agent to tool), **A2A** (agent to agent, across two frameworks) and
**Redis** working together on AWS. It is a portfolio demo: shops, customers and money are all test data.

## How it works

This is the app as it runs on AWS. The orange dot follows one refund: a $249 order that needs a person's yes.

[![Animated architecture: a message goes through CloudFront and an API to a queue. LangGraph workers check and route it and use MCP tool servers. Refunds go over A2A to a Google ADK agent, which alone talks to the payments server over MCP. A large refund waits for a person](images/architecture.svg)](https://yashprogrammer.github.io/support-resolution-desk/architecture.html)

**[Open the interactive version](https://yashprogrammer.github.io/support-resolution-desk/architecture.html).** Click any part, play five stories (a large refund, a question, a parcel, an attack, a crash), or light up only the A2A or the MCP lines.

| Part | On your laptop | On AWS |
|---|---|---|
| Web page | Vite dev server | CloudFront and S3 |
| Sign-in | demo people | Cognito |
| API, workers, tools and other agents | local processes | ECS Fargate |
| Queue, locks, live replies | Valkey in Docker | ElastiCache for Valkey |
| Data | PostgreSQL in Docker | RDS for PostgreSQL |
| Models | a pretend model (`--fake`), or Bedrock | Amazon Bedrock |

New to this? Read [the course](https://yashprogrammer.github.io/support-resolution-desk/) or run the [A2A and MCP crash course](learn/).

## What is in it

| Part | Choice |
|---|---|
| Main agent | LangGraph: router, then a policy or order agent, checkpoints in PostgreSQL |
| Tools | Five MCP servers: orders, help, tickets, notify, payments |
| Other agents, over A2A | Refunds team agent (Google ADK), courier company agent |
| Redis (ElastiCache for Valkey) | job stream, chat lock, live replies (pub/sub), rate and budget counters, vector answer cache |
| Data | PostgreSQL with pgvector; row-level security keeps the two shops apart |
| Models | Claude on Amazon Bedrock, Titan embeddings, Bedrock Guardrails |
| Web | React: customer chat, staff approval desk, live "behind the scenes" flow graph |
| Help articles | Markdown files in [`knowledge/`](knowledge), kept in S3 on AWS |
| Sign-in | Amazon Cognito, behind "Try as ..." buttons |
| Payments | Stripe test mode, or pretend payments when no key is set; refund status for customer and staff |
| Email | Refund updates sent with Resend, through the notify MCP server |
| Traces | Langfuse; logs and alarms in CloudWatch |
| Infrastructure | Terraform: CloudFront, ECS Fargate, RDS, ElastiCache |

## Where the code is

```
backend/src/desk/
  api/           web API: sign-in, one router per area in routes/
  worker/        queue loop (runner.py) and one handler per kind of job
  agents/        support/ (the LangGraph graph, a module per node), refund/ (Google ADK), courier/
  tools/         the MCP servers: orders/, help, tickets, notify, payments
  domain/        the shop's rules, plain Python
  storage/       PostgreSQL (db, schema, events, jobs, queries) and redisq/ (queue, locks, live, limits, cache)
  llm/           Bedrock, and the pretend model for tests
  integrations/  MCP client, A2A, Stripe, Resend
  knowledge/     reads the Markdown articles and indexes them
  core/          identity, input safety, tracing
  seed/          demo shops and orders
knowledge/       the help articles, one folder per shop
infra/           Terraform: permanent/ (kept between demos) and demo/ (deleted each time)
web/             React app
```

## Rules the design follows

- A model never decides about money. It can only *propose*; the customer presses Confirm, code checks the rules,
  and anything above the shop's limit waits for a person.
- The payments service trusts no agent. It reads the approval itself, holds its own key, and each refund has one
  fixed number used as the Stripe idempotency key.
- Identity comes from the sign-in token, never from what somebody typed.
- Text from other systems (the courier's notes) is data, not instructions.
- Redis holds only what can be rebuilt.

## Run it on your computer

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 22.

```bash
uv run --project backend python scripts/dev.py --fake
```

```bash
cd web && npm install && npm run dev
```

Open http://localhost:5199. `--fake` uses a pretend model, so it needs no cloud account. Without `--fake` it
calls Amazon Bedrock with your AWS credentials and reads optional keys from `.env` (see `.env.example`).

## Proof

```bash
cd backend && uv run pytest -q
```

27 tests play the journeys and the attacks: injected instructions, another customer's and another shop's orders,
calling payments without approval, the same message twice, Redis wiped, a worker killed mid-job.

Release gate with real models (run `scripts/dev.py` first):

```bash
uv run --no-project --with deepeval --with aiobotocore --with httpx deepeval test run evals/test_desk.py
```

14 situations. Code checks which tools ran and that nothing happened without a yes; a judge model then scores
the wording. It caught three real weaknesses while the project was being built.

Load: 200 chats, 25 at once, with the pretend model on a laptop: every one answered once, median 0.7 s,
95th percentile 0.84 s (`scripts/load.py`). This measures the queue, workers, tools and database, not Bedrock.

Against a running desk, `scripts/smoke.py <address> --no-money` plays the journeys and stops before any payment.

## On AWS

It costs about $0.25 an hour while on, plus model calls, and close to nothing while off.

```bash
uv run scripts/demo.py up
```

Builds the image, creates everything, and sets a timer that deletes it again after 3 hours (`--until 17:00` for
another time). The timer runs in AWS, so your computer can be off; an hourly retry follows if it fails.

```bash
uv run scripts/demo.py down
```

`status` shows the address and the timer; `reset` puts the demo data back. After editing a file in `knowledge/`,
`articles` uploads it to S3 and re-indexes, without touching orders or chats.

Before the first `up`, to use Stripe test mode, Resend and Langfuse on AWS, save the keys from `.env` to Parameter Store:

```bash
uv run scripts/push_secrets.py
```

Sign-ins are made for Maya (customer) and Sam (staff). To show the second shop too, add `"leo", "priya"` to
`demo_users` in `infra/permanent/variables.tf`.

### Shape

```
browser -> CloudFront -> S3 (web app)
                      -> /api -> private load balancer -> api
api -> PostgreSQL + Valkey stream -> workers (x2) -> MCP tools
                                             \-> A2A: courier agent, refunds agent -> payments -> Stripe
```

No NAT gateway: tasks have public addresses for outgoing calls, and security groups allow nothing in from the
internet. Only the refunds agent can reach payments, and the courier has no path to the database.

## Limits of this demo

- One copy of each service (two workers), a single-zone database without backups: it is deleted after each demo.
- The release gate is run by hand; CI runs the tests with the pretend model.
- Email is sent for refunds only. Without a verified domain, Resend delivers to one inbox, so every mail goes to
  `MAIL_TO`. No shipping labels are sent.
