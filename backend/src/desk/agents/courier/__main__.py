import os

from a2a.server.tasks import InMemoryTaskStore

from desk import config
from desk.agents.courier.executor import Courier
from desk.integrations import a2a

url = os.getenv("COURIER_PUBLIC_URL", config.COURIER_URL)
a2a.serve(a2a.card("courier-tracking", "Where is a parcel?", url, "track_parcel"), Courier(), InMemoryTaskStore(), config.COURIER_KEY, 8204)
