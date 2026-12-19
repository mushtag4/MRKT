"""Alembic environment configuration."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import get_settings
from app.core.database import Base
from app.modules.accounts import models as _accounts_models  # noqa: F401
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.execution import models as _execution_models  # noqa: F401
from app.modules.gifts import models as _gifts_models  # noqa: F401
from app.modules.ledger import models as _ledger_models  # noqa: F401
from app.modules.listings import models as _listings_models  # noqa: F401
from app.modules.marketplaces import models as _marketplaces_models  # noqa: F401
from app.modules.pricing import models as _pricing_models  # noqa: F401
from app.modules.rules import models as _rules_models  # noqa: F401
from app.modules.users import models as _users_models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
