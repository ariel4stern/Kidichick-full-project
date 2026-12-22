"""Imports — create, read and update the corresponding SQLite table."""
import sqlite3
from typing import Any, Dict, List, Optional
from database import get_connection
from common import now, uid, TYPES


def create_imports_table(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        create_query = """
            CREATE TABLE IF NOT EXISTS imports (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                source_type TEXT NOT NULL,
                rows_count INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                sha256 TEXT UNIQUE
            )
        """
        conn.execute(create_query)


def insert_import(
    filename: str,
    kind: str,
    rows_count: int,
    digest: str,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> str:
    with get_connection(write=True, connection=conn) as conn:
        id = uid()
        insert_query = """
            INSERT INTO imports VALUES(?,?,?,?,?,?)
        """
        conn.execute(insert_query, (id, filename, kind, rows_count, now(), digest))
        return id


def find_digest(digest: str, *, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT id,filename
            FROM imports
            WHERE sha256=?
        """
        row = conn.execute(select_query, (digest,)).fetchone()
        return dict(row) if row else None


def get_imports(*, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT i.*,COUNT(wi.id) total_items, COALESCE(SUM(CASE WHEN wi.status!='open' THEN 1 ELSE 0 END),0) done_items
            FROM imports i
            LEFT JOIN wave_items wi ON wi.import_id=i.id
            GROUP BY i.id
            ORDER BY i.created_at DESC
        """
        rows = conn.execute(select_query)
        out = []
        for row in rows:
            r = dict(row)
            r['source_label'] = TYPES[r['source_type']]
            r['percent'] = round(r['done_items'] / r['total_items'] * 100) if r['total_items'] else 0
            r['completed'] = r['total_items'] > 0 and r['done_items'] == r['total_items']
            out.append(r)
        return out


def delete_import(import_id: str, *, conn: Optional[sqlite3.Connection] = None) -> bool:
    with get_connection(write=True, connection=conn) as conn:
        delete_query = """
            DELETE FROM imports
            WHERE id=?
        """
        return conn.execute(delete_query, (import_id,)).rowcount > 0


# Compatibility with earlier project code using the generic initializer.
create_table = create_imports_table
