from alembic import context
from sqlalchemy import create_engine

from app.core.config import get_settings

config = context.config


def run_migrations_online() -> None:
    # Migrations run as the owner role; the app itself connects as darkguard_app.
    engine = create_engine(get_settings().database_owner_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
