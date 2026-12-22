"""Counters — create, read and update the corresponding SQLite table."""
import sqlite3
from typing import Any, Dict, List, Optional
from database import get_connection
from common import TYPE_CODES


def create_counters_table(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        create_query = """
            CREATE TABLE IF NOT EXISTS counters (
                counter_key TEXT PRIMARY KEY,
                counter INTEGER NOT NULL CHECK(counter>=0)
            )
        """
        conn.execute(create_query)


def next_wave_no(store_number: int, kind: str, *, conn: Optional[sqlite3.Connection] = None) -> str:
    with get_connection(write=True, connection=conn) as conn:
        key = f'{store_number:02d}-{TYPE_CODES[kind]}'
        select_query = """
            SELECT counter
            FROM counters
            WHERE counter_key=?
        """
        row = conn.execute(select_query, (key,)).fetchone()
        n = (row[0] if row else 0) + 1
        insert_query = """
            INSERT INTO counters
            VALUES (?,?) ON CONFLICT(counter_key)
            DO UPDATE SET counter=excluded.counter
        """
        conn.execute(insert_query, (key, n))
        return f'{key}-{n:05d}'


def get_counters(*, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT *
            FROM counters
            ORDER BY counter_key
        """
        return [dict(r) for r in conn.execute(select_query)]


# Compatibility with earlier project code using the generic initializer.
create_table = create_counters_table
