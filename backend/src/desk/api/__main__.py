import logging

import uvicorn

from desk import config
from desk.api.app import app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
uvicorn.run(app, host="0.0.0.0", port=int(config.env("PORT", "8200")), log_level="warning")
