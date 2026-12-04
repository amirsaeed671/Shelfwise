"""Alembic environment. Migrations are plain SQL; no ORM models."""

from alembic import context
from sqlalchemy import create_engine, pool

from shelfwise.config import get_settings


def _url() -> str:
    url = get_settings().database_url
    # SQLAlchemy needs the driver named; the app itself uses psycopg directly.
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def run_migrations_offline() -> None:
    context.configure(url=_url(), literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
