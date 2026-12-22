"""Counters — create, read and update the corresponding SQLite table."""
import sqlite3
import re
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


def recover_counters_from_waves(*, conn: Optional[sqlite3.Connection] = None) -> None:
    """Rebuild a missing counters table using the highest surviving wave numbers."""
    with get_connection(write=True, connection=conn) as conn:
        highest = {}
        for row in conn.execute("SELECT wave_no,store_number,source_type FROM waves"):
            key = f'{row["store_number"]:02d}-{TYPE_CODES[row["source_type"]]}'
            match = re.fullmatch(re.escape(key) + r"-(\d+)", row["wave_no"])
            if not match:
                raise RuntimeError("נמצא מספר גל לא תקין; לא ניתן להשלים את טבלת המונים בבטחה.")
            highest[key] = max(highest.get(key, 0), int(match[1]))
        conn.executemany(
            """INSERT INTO counters VALUES (?,?) ON CONFLICT(counter_key)
               DO UPDATE SET counter=MAX(counter,excluded.counter)""",
            highest.items(),
        )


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
