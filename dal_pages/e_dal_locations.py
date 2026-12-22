"""Locations — create, read and update the corresponding SQLite table."""
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from database import get_connection
from common import now


def create_locations_table(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        create_query = """
            CREATE TABLE IF NOT EXISTS locations (
                kind TEXT NOT NULL CHECK(kind IN ('daily','melange')),
                model_key TEXT NOT NULL,
                location TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(kind,model_key)
            )
        """
        conn.execute(create_query)


def upsert_locations(kind: str, rows: List[Tuple[str, str]], *, conn: Optional[sqlite3.Connection] = None) -> int:
    with get_connection(write=True, connection=conn) as conn:
        insert_query = """
            INSERT INTO locations VALUES(?,?,?,?) ON CONFLICT(kind,model_key)
            DO UPDATE SET location=excluded.location,updated_at=excluded.updated_at
        """
        conn.executemany(insert_query, [(kind, m, l, now()) for m, l in rows])
        return len(rows)


def location_for(model: str, kind: str, *, conn: Optional[sqlite3.Connection] = None) -> str:
    with get_connection(write=False, connection=conn) as conn:
        if kind not in ('daily', 'melange'):
            return ''
        keys = [model[3:9], model] if kind == 'melange' and len(model) >= 9 else [model]
        for key in keys:
            select_query = """
                SELECT location
                FROM locations
                WHERE kind=? AND model_key=?
            """
            row = conn.execute(select_query, (kind, key)).fetchone()
            if row:
                return row['location']
        return ''


def get_locations(kind: str, *, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT *
            FROM locations
            WHERE kind=?
            ORDER BY model_key
        """
        return [dict(r) for r in conn.execute(select_query, (kind,))]


def delete_location(kind: str, model_key: str, *, conn: Optional[sqlite3.Connection] = None) -> bool:
    with get_connection(write=True, connection=conn) as conn:
        delete_query = """
            DELETE FROM locations
            WHERE kind=? AND model_key=?
        """
        return conn.execute(delete_query, (kind, model_key)).rowcount > 0


# Compatibility with earlier project code using the generic initializer.
create_table = create_locations_table
