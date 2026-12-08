import os

from alembic import context
from sqlalchemy import create_engine

from api.database import database_url
from api.models import Base

config = context.config
target_metadata = Base.metadata


def run(connection):
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    url = database_url(os.environ)
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    connection = config.attributes.get("connection")
    if connection is not None:
        run(connection)
    else:
        url = database_url(os.environ)
        engine = create_engine(url)
        with engine.connect() as connection:
            run(connection)
        engine.dispose()
