"""Settings, all from environment variables. Local defaults work with docker compose."""
import os
import pathlib


def env(name: str, default: str = "") -> str:
    return os.environ.get(name) or default


APP_ENV = env("APP_ENV", "local")                      # local | aws
DATABASE_URL = env("DATABASE_URL", "postgresql://desk:desk@localhost:5440/desk")
REDIS_URL = env("REDIS_URL", "redis://localhost:6390/0")
AWS_REGION = env("AWS_REGION", "us-east-1")

MODEL_MODE = env("MODEL_MODE", "bedrock")              # bedrock | fake
ROUTER_MODEL = env("ROUTER_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
AGENT_MODEL = env("AGENT_MODEL", "us.anthropic.claude-sonnet-4-6")
ADK_MODEL = env("ADK_MODEL", "bedrock/converse/us.anthropic.claude-haiku-4-5-20251001-v1:0")
COURIER_MODEL = env("COURIER_MODEL", ROUTER_MODEL)
EMBED_MODEL = env("EMBED_MODEL", "amazon.titan-embed-text-v2:0")
GUARDRAIL_ID = env("GUARDRAIL_ID")
GUARDRAIL_VERSION = env("GUARDRAIL_VERSION", "DRAFT")

PAYMENTS_MODE = env("PAYMENTS_MODE", "stripe" if env("STRIPE_SECRET_KEY") else "fake")
STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY")

# Help articles: an S3 bucket on AWS, the ./knowledge folder of the repository on a laptop.
KNOWLEDGE_BUCKET = env("KNOWLEDGE_BUCKET")
KNOWLEDGE_DIR = env("KNOWLEDGE_DIR", str(pathlib.Path(__file__).resolve().parents[3] / "knowledge"))

# Refund emails. MAIL_TO, when set, receives every mail instead of the customer (the demo's customers are invented).
RESEND_API_KEY = env("RESEND_API_KEY")
MAIL_MODE = env("MAIL_MODE", "resend" if RESEND_API_KEY else "off")     # resend | fake | off
MAIL_TO = env("MAIL_TO")
MAIL_FROM = env("MAIL_FROM", "Support desk <onboarding@resend.dev>")
MAIL_DAILY_LIMIT = int(env("MAIL_DAILY_LIMIT", "30"))


def secret(name: str) -> str:
    """A shared secret between our own services. A development value exists only on a laptop."""
    value = env(name)
    if value:
        return value
    if APP_ENV != "local":
        raise RuntimeError(f"{name} must be set")
    return f"local-dev-{name.lower()}-not-a-real-secret"


# Looked up only when used, so each service needs only its own keys.
#   INTERNAL_SECRET signs the identity passed between services
#   TOOLS_KEY       workers -> orders, help, tickets, notify
#   PAYMENTS_KEY    held by the refund agent only
_SECRETS = {"INTERNAL_SECRET", "TOOLS_KEY", "PAYMENTS_KEY", "REFUND_AGENT_KEY", "COURIER_KEY"}


def __getattr__(name: str) -> str:
    if name in _SECRETS:
        return secret(name)
    raise AttributeError(name)


# Which "Try as ..." buttons exist. On AWS this is the list of Cognito users Terraform made.
DEMO_PERSONAS = env("DEMO_PERSONAS", "maya,leo,sam,priya").split(",")

TOOLS_URL = env("TOOLS_URL", "http://127.0.0.1:8201")
PAYMENTS_URL = env("PAYMENTS_URL", "http://127.0.0.1:8202")
REFUND_AGENT_URL = env("REFUND_AGENT_URL", "http://127.0.0.1:8203")
COURIER_URL = env("COURIER_URL", "http://127.0.0.1:8204")

AUTH_MODE = env("AUTH_MODE", "local")                  # local | cognito
COGNITO_USER_POOL_ID = env("COGNITO_USER_POOL_ID")
COGNITO_CLIENT_ID = env("COGNITO_CLIENT_ID")

RATE_PER_MINUTE = int(env("RATE_PER_MINUTE", "15"))
DAILY_MODEL_BUDGET = int(env("DAILY_MODEL_BUDGET", "2000"))
CACHE_DISTANCE = float(env("CACHE_DISTANCE", "0.12"))
