from logging.config import fileConfig

from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, make_url

from alembic import context
from app.db.models import Base

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    # Tests and the backend pass an explicit URL; otherwise use the app settings (.env /
    # environment), which also fall back to SQLite when an old .env still names PostgreSQL.
    if url := config.attributes.get("database_url"):
        return url
    from app.config import get_settings

    return get_settings().database_url


def _sync_url() -> str:
    """Migrations use the plain sqlite driver: no event loop, so they run from any thread."""
    return make_url(_database_url()).set(drivername="sqlite").render_as_string(hide_password=False)


def _run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_as_batch=True,  # SQLite cannot alter most things in place
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=_sync_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(_sync_url())
    with engine.connect() as connection:
        _run_migrations(connection)
    engine.dispose()
