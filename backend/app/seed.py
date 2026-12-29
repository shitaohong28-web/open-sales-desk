"""Initialize an empty single-workspace database. There is no demonstration account."""
from sqlalchemy import inspect, text
from .database import Base, engine


def init_database() -> None:
    from . import models, profile, intake_store  # register the complete local schema
    with engine.begin() as connection:
        existing = set(inspect(connection).get_table_names())
        if existing and "desk_schema" not in existing:
            raise RuntimeError("Select a new data directory. Existing unrecognized database was not changed.")
        connection.execute(text("CREATE TABLE IF NOT EXISTS desk_schema (version INTEGER PRIMARY KEY)"))
        current = connection.scalar(text("SELECT MAX(version) FROM desk_schema"))
        if current not in (None, 1):
            raise RuntimeError("Incompatible workspace version. Back up before upgrading.")
        Base.metadata.create_all(connection)
        if current is None:
            connection.execute(text("INSERT INTO desk_schema(version) VALUES(1)"))


def database_health():
    with engine.connect() as connection:
        version = connection.scalar(text("SELECT MAX(version) FROM desk_schema"))
        check = connection.exec_driver_sql("PRAGMA quick_check(1)").scalar()
    return {"database":"connected","migration_version":version,"integrity_check":check}
