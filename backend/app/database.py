from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


def db_url() -> str:
    """Managed Postgres hosts hand out postgres:// or postgresql:// URLs; send both to psycopg 3."""
    url = settings.database_url
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


IS_SQLITE = db_url().startswith("sqlite")
# prepare_threshold=None: hosted Postgres is usually reached through a
# transaction-mode pooler, where a server-side prepared statement made on one
# backend connection is gone on the next.
CONNECT_ARGS = {"check_same_thread": False} if IS_SQLITE else {"prepare_threshold": None}

# pool_pre_ping: a hosted Postgres closes idle connections, and a serverless
# function can wake up holding one that is already dead.
engine = create_engine(db_url(), connect_args=CONNECT_ARGS, pool_pre_ping=not IS_SQLITE)

if IS_SQLITE:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
