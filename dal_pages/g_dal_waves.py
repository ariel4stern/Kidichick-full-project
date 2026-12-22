"""Waves — create, read and update the corresponding SQLite table."""
import sqlite3
from typing import Any, Dict, List, Optional
from database import get_connection
from common import now, uid, TYPES, CLOSED, AppError, require
from dal_pages.f_dal_counters import next_wave_no


def create_waves_table(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        create_query = """
            CREATE TABLE IF NOT EXISTS waves (
                id TEXT PRIMARY KEY,
                wave_no TEXT UNIQUE NOT NULL,
                store_number INTEGER NOT NULL REFERENCES stores(store_number),
                source_type TEXT NOT NULL CHECK(source_type IN ('pants','daily','melange','tights')),
                status TEXT NOT NULL CHECK(status IN ('open','assigned','active','completed','pallet_full')),
                assigned_to INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL,
                closed_at TEXT,
                close_reason TEXT,
                parent_wave_no TEXT
            )
        """
        conn.execute(create_query)
        create_query_2 = """
            CREATE UNIQUE INDEX IF NOT EXISTS one_open_wave ON waves(store_number,source_type)
            WHERE status IN ('open','assigned','active')
        """
        conn.execute(create_query_2)
        create_query_3 = """
            CREATE INDEX IF NOT EXISTS waves_assignment ON waves(assigned_to,status)
        """
        conn.execute(create_query_3)


def get_wave(wave_id: str, *, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT *
            FROM waves
            WHERE id=?
        """
        r = conn.execute(select_query, (wave_id,)).fetchone()
        return dict(r) if r else None


def find_wave(
    store_number: int,
    kind: str,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT *
            FROM waves
            WHERE store_number=? AND source_type=? AND status NOT IN ('completed','pallet_full')
        """
        r = conn.execute(select_query, (store_number, kind)).fetchone()
        return dict(r) if r else None


def insert_wave(
    store_number: int,
    kind: str,
    assigned_to: Optional[int] = None,
    parent: Optional[str] = None,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    with get_connection(write=True, connection=conn) as conn:
        row = {'id': uid(), 'wave_no': next_wave_no(store_number, kind, conn=conn), 'store_number': store_number, 'source_type': kind, 'status': 'assigned' if assigned_to else 'open', 'assigned_to': assigned_to, 'created_at': now(), 'parent_wave_no': parent}
        insert_query = """
            INSERT INTO waves(id,wave_no,store_number,source_type,status,assigned_to,created_at,parent_wave_no) VALUES(:id,:wave_no,:store_number,:source_type,:status,:assigned_to,:created_at,:parent_wave_no)
        """
        conn.execute(insert_query, row)
        return row


def get_waves(user: Dict[str, Any], *, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        sql = """
            SELECT w.*,s.store_name,u.username assigned_username
            FROM waves w
            JOIN stores s ON s.store_number=w.store_number
            LEFT JOIN users u ON u.id=w.assigned_to
        """
        args = ()
        if user['role'] != 'admin':
            sql += " WHERE w.assigned_to=? AND w.status NOT IN ('completed','pallet_full')"
            args = (user['id'],)
        rows = [dict(r) for r in conn.execute(sql + ' ORDER BY w.store_number,w.created_at,w.wave_no', args)]
        for w in rows:
            w['store'] = f"{w['store_number']} {w['store_name']}"
            w['store_no'] = str(w['store_number']).zfill(2)
            w['source_label'] = TYPES[w['source_type']]
        return rows


def assign_wave(wave_id: str, user_id: int, *, conn: Optional[sqlite3.Connection] = None) -> bool:
    with get_connection(write=True, connection=conn) as conn:
        update_query = """
            UPDATE waves
            SET assigned_to=?,status='assigned'
            WHERE id=? AND assigned_to IS NULL AND status='open'
        """
        return conn.execute(update_query, (user_id, wave_id)).rowcount > 0


def unassign_wave(wave_id: str, *, conn: Optional[sqlite3.Connection] = None) -> bool:
    with get_connection(write=True, connection=conn) as conn:
        update_query = """
            UPDATE waves
            SET assigned_to=NULL,status='open'
            WHERE id=? AND status NOT IN ('completed','pallet_full') AND assigned_to IS NOT NULL
        """
        return conn.execute(update_query, (wave_id,)).rowcount > 0


def unassign_user(user_id: int, *, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        update_query = """
            UPDATE waves
            SET assigned_to=NULL,status='open'
            WHERE assigned_to=? AND status NOT IN ('completed','pallet_full')
        """
        conn.execute(update_query, (user_id,))


def mark_active(wave_id: str, *, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        update_query = """
            UPDATE waves
            SET status='active'
            WHERE id=? AND status IN ('open','assigned') AND assigned_to IS NOT NULL
        """
        conn.execute(update_query, (wave_id,))


def close_wave(wave_id: str, status: str, *, conn: Optional[sqlite3.Connection] = None) -> bool:
    with get_connection(write=True, connection=conn) as conn:
        if status not in CLOSED:
            raise ValueError('invalid final status')
        update_query = """
            UPDATE waves
            SET status=?,closed_at=?,close_reason=?
            WHERE id=? AND status NOT IN ('completed','pallet_full')
        """
        return conn.execute(update_query, (status, now(), 'משטח מלא' if status == 'pallet_full' else 'ליקוט הושלם', wave_id)).rowcount > 0


def delete_wave(wave_id: str, *, conn: Optional[sqlite3.Connection] = None) -> bool:
    with get_connection(write=True, connection=conn) as conn:
        delete_query = """
            DELETE FROM waves
            WHERE id=?
        """
        return conn.execute(delete_query, (wave_id,)).rowcount > 0


def cleanup_empty(wave_ids: List[str], *, conn: Optional[sqlite3.Connection] = None) -> None:
    """Only delete the specified waves that were emptied by an explicit import deletion."""
    with get_connection(write=True, connection=conn) as conn:
        delete_query = """
            DELETE FROM waves
            WHERE id=? AND NOT EXISTS(SELECT 1
            FROM wave_items
            WHERE wave_id=waves.id)
        """
        conn.executemany(delete_query, [(wave_id,) for wave_id in dict.fromkeys(wave_ids)])


def reopen_wave(wave_id: str, *, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        wave = require(get_wave(wave_id, conn=conn), 'גל לא נמצא')
        other = find_wave(wave['store_number'], wave['source_type'], conn=conn)
        if other and other['id'] != wave_id:
            raise AppError('קיים גל פתוח חדש לחנות ולסוג זה; אין לפתוח את הגל הסגור.')
        update_query = """
            UPDATE waves
            SET status=CASE WHEN assigned_to IS NULL THEN 'open' ELSE 'assigned' END,closed_at=NULL,close_reason=NULL
            WHERE id=?
        """
        conn.execute(update_query, (wave_id,))


# Compatibility with earlier project code using the generic initializer.
create_table = create_waves_table
