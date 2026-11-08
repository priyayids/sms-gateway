import logging
import logging.handlers
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import db
from app.settings import HOME, settings
from app.web import ensure_default_admin, router
from app.workers import Workers

(HOME / "logs").mkdir(parents=True, exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=[
    logging.handlers.RotatingFileHandler(HOME / "logs" / "gateway.log", maxBytes=5_000_000, backupCount=5,
                                         encoding="utf-8"),
    *([logging.StreamHandler()] if sys.stderr else []),  # the windowless exe has no stderr
])
log = logging.getLogger(__name__)


def start_workers(app: FastAPI) -> None:
    if settings.run_workers:
        app.state.workers = Workers()
        app.state.workers.start()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.workers = None
    db.init_db()
    ensure_default_admin()
    start_workers(app)
    yield
    if app.state.workers:
        app.state.workers.shutdown()


app = FastAPI(title="SMS Gateway", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, same_site="strict", max_age=12 * 3600)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
app.include_router(router)
