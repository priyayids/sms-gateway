import os
import tempfile

# never touch a real config.json, logs or database from the tests: everything lives in a temp folder
os.environ["SMSGW_HOME"] = tempfile.mkdtemp(prefix="smsgw-test-")
os.environ.update(RUN_WORKERS="false", SITE_NAME="DJP", FLOOD_THRESHOLD="10", SESSION_SECRET="test", SEND_ON_NORMAL="true")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from sqlalchemy import create_engine, event, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import Base, configure_connection, engine, init_db  # noqa: E402
from app.settings import DB_FILE  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT.parent / "docs" / "samples"

# The tests' own session checks what the app did, so it must not hold the write lock between statements.
_inspect_engine = create_engine(f"sqlite:///{DB_FILE}", connect_args={"timeout": 30}, isolation_level="AUTOCOMMIT")
event.listen(_inspect_engine, "connect", configure_connection)


@pytest.fixture(scope="session", autouse=True)
def _schema():
    init_db()


@pytest.fixture
def s():
    with Session(_inspect_engine, expire_on_commit=False) as session:
        yield session
    with engine.begin() as c:
        for t in reversed(Base.metadata.sorted_tables):
            c.execute(text(f"DELETE FROM {t.name}"))  # ids restart at 1 once a table is empty
