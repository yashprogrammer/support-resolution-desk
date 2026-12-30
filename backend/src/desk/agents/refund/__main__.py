import os

from a2a.server.tasks import DatabaseTaskStore
from sqlalchemy.ext.asyncio import create_async_engine

from desk import config
from desk.agents.refund.executor import Refunds
from desk.integrations import a2a

url = os.getenv("REFUND_PUBLIC_URL", config.REFUND_AGENT_URL)
engine = create_async_engine(config.DATABASE_URL.replace("postgresql://", "postgresql+psycopg://"), pool_pre_ping=True)
a2a.serve(a2a.card("refunds-team", "Opens and pays refunds under the shop's rules.", url, "refund"),
          Refunds(), DatabaseTaskStore(engine), config.REFUND_AGENT_KEY, 8203)
