import logging
from urllib.parse import urlparse, unquote

import aiomysql

from app.config import get_config

logger = logging.getLogger(__name__)

_pool: aiomysql.Pool | None = None


def _parse_url(url: str) -> dict:
    parsed = urlparse(url.replace("mysql+aiomysql://", "mysql://"))
    return {
        "host": parsed.hostname or "localhost",
        "port": parsed.port or 3306,
        "user": unquote(parsed.username or "root"),
        "password": unquote(parsed.password or ""),
        "db": parsed.path.lstrip("/"),
    }


async def get_pool() -> aiomysql.Pool:
    global _pool
    if _pool is None or _pool.closed:
        cfg = get_config()["source_db"]
        params = _parse_url(cfg["url"])
        _pool = await aiomysql.create_pool(
            host=params["host"],
            port=params["port"],
            user=params["user"],
            password=params["password"],
            db=params["db"],
            pool_recycle=300,
            minsize=1,
            maxsize=cfg.get("pool_size", 5),
            charset="utf8mb4",
            autocommit=True,
        )
        logger.info("MySQL pool created: %s@%s:%d/%s", params["user"], params["host"], params["port"], params["db"])
    return _pool


async def close_pool():
    global _pool
    if _pool and not _pool.closed:
        _pool.close()
        await _pool.wait_closed()
        logger.info("MySQL pool closed")
    _pool = None
