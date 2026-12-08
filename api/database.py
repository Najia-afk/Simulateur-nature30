from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def database_url(settings):
    explicit = settings.get("DATABASE_URL")
    if not isinstance(explicit, str) or not explicit:
        raise ValueError("DATABASE_URL is required")
    try:
        url = make_url(explicit)
    except (ArgumentError, ValueError):
        raise ValueError("Invalid DATABASE_URL") from None
    if url.drivername not in ("postgresql+psycopg", "sqlite"):
        raise ValueError("DATABASE_URL must use postgresql+psycopg or sqlite")
    return url
