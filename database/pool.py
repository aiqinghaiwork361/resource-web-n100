"""MySQL connection-pool construction, kept independent from Flask routes."""
import os


def build_database_pool(environ=None, pool_factory=None, driver=None):
    """Return (connection_config, pool) using the application environment.

    Pool sizing and session initialization intentionally match the legacy app
    configuration so this extraction does not change connection semantics.
    Imports are local to keep importing this module lightweight for tooling.
    """
    env = os.environ if environ is None else environ
    if driver is None:
        import pymysql as driver
        import pymysql.cursors  # ensure DictCursor is loaded on the driver module
    if pool_factory is None:
        from dbutils.pooled_db import PooledDB as pool_factory

    config = {
        "host": env.get("DB_HOST", "172.23.0.2"),
        "port": int(env.get("DB_PORT", 3306)),
        "user": env.get("DB_USER", "root"),
        "password": env.get("DB_PASSWORD"),
        "database": env.get("DB_NAME", "pan_resource"),
        "charset": "utf8mb4",
        "cursorclass": driver.cursors.DictCursor,
        "connect_timeout": 10,
        "read_timeout": 30,
        "write_timeout": 30,
    }
    pool = pool_factory(
        creator=driver,
        maxconnections=30,
        mincached=3,
        maxcached=8,
        blocking=True,
        maxusage=None,
        setsession=["SET NAMES utf8mb4", "SET time_zone = '+08:00'"],
        ping=1,
        **config,
    )
    return config, pool
