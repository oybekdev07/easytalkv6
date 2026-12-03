"""Alembic muhiti: baza manzili va jadvallar ilovaning o'zidan olinadi."""
from alembic import context

import models  # noqa: F401  (barcha jadvallar Base.metadata ga yuklanadi)
from db import DATABASE_URL, Base, engine

target_metadata = Base.metadata
IS_SQLITE = DATABASE_URL.startswith("sqlite")


def run_migrations_offline() -> None:
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=IS_SQLITE,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=IS_SQLITE,  # SQLite ALTER TABLE ni cheklaydi, batch rejim kerak
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
