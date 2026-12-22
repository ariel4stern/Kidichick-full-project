"""Shared SQLite connection. Each DAL can work independently or in a transaction."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("KLC_DB_PATH", str(BASE_DIR / "klc.db"))).resolve()


@contextmanager
def get_connection(
    write: bool = False,
    connection: Optional[sqlite3.Connection] = None,
) -> Iterator[sqlite3.Connection]:
    """Commit/rollback/close only the connection opened by this function."""
    if connection is not None:
        # The transaction belongs to the caller (e.g. import, close wave).
        yield connection
        return

    conn = sqlite3.connect(DB_PATH, timeout=15)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database() -> None:
    from dal_pages import (
        a_dal_stores, b_dal_users, c_dal_sessions, d_dal_imports,
        e_dal_locations, f_dal_counters, g_dal_waves, h_dal_wave_items,
    )

    # Foreign keys require tables to be initialized in this order.
    with get_connection(write=True) as conn:
        a_dal_stores.create_store_table(conn=conn)
        b_dal_users.create_users_table(conn=conn)
        c_dal_sessions.create_sessions_table(conn=conn)
        d_dal_imports.create_imports_table(conn=conn)
        e_dal_locations.create_locations_table(conn=conn)
        f_dal_counters.create_counters_table(conn=conn)
        g_dal_waves.create_waves_table(conn=conn)
        h_dal_wave_items.create_wave_items_table(conn=conn)
        a_dal_stores.initialize_stores(conn=conn)
        b_dal_users.initialize_admin(conn=conn)

    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    finally:
        conn.close()
