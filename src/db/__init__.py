from functools import lru_cache

from src.core import config


@lru_cache(maxsize=1)
def get_store():
    """MongoDB when configured (needed on hosts with a temporary disk), otherwise SQLite."""
    if config.MONGODB_URL:
        from src.db.mongo_store import MongoStore

        return MongoStore(config.MONGODB_URL, config.MONGODB_DB_NAME)
    from src.db.sqlite_store import SqliteStore

    return SqliteStore(config.SQLITE_PATH)
