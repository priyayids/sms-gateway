"""Entry point of the Windows .exe (and `python run.py`): serve the admin console and run the workers."""

import uvicorn

from app.main import app
from app.settings import settings

if __name__ == "__main__":
    uvicorn.run(app, host=settings.web_host, port=settings.web_port, log_config=None)
