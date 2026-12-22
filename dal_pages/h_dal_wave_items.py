"""Wave items — create, read and update the corresponding SQLite table."""
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from database import get_connection
import re
from common import now, uid, TYPES
from dal_pages.e_dal_locations import location_for


def create_wave_items_table(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        create_query = """
            CREATE TABLE IF NOT EXISTS wave_items (
                id TEXT PRIMARY KEY,
                wave_id TEXT NOT NULL REFERENCES waves(id) ON DELETE CASCADE,
                model TEXT NOT NULL,
                mix TEXT NOT NULL DEFAULT 'A',
                qty INTEGER NOT NULL CHECK(qty>0),
                location TEXT,
                source_file TEXT,
                status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','picked','alt_mix','not_found')),
                actual_mix TEXT,
                picked_model TEXT,
                picked_qty INTEGER CHECK(picked_qty>=0),
                picked_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                picked_by_name TEXT,
                picked_at TEXT,
                created_at TEXT NOT NULL,
                import_id TEXT REFERENCES imports(id) ON DELETE CASCADE
            )
        """
        conn.execute(create_query)
        create_query_2 = """
            CREATE INDEX IF NOT EXISTS items_wave ON wave_items(wave_id)
        """
        conn.execute(create_query_2)
        create_query_3 = """
            CREATE INDEX IF NOT EXISTS items_import ON wave_items(import_id)
        """
        conn.execute(create_query_3)


def insert_item(
    wave_id: str,
    row: Dict[str, Any],
    kind: str,
    filename: str,
    import_id: str,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    with get_connection(write=True, connection=conn) as conn:
        insert_query = """
            INSERT INTO wave_items(id,wave_id,model,mix,qty,location,source_file,created_at,import_id) VALUES(?,?,?,?,?,?,?,?,?)
        """
        conn.execute(insert_query, (uid(), wave_id, row['model'], row['mix'], row['qty'], location_for(row['model'], kind, conn=conn), filename, now(), import_id))


def location_sort(row: Dict[str, Any]) -> Tuple[str, int, str]:
    loc = (row['location'] or '').upper()
    m = re.match('^([A-Z]+)[\\s_-]*(\\d+)', loc)
    return (m[1], int(m[2]), loc) if m else ('ZZZ', 999999, loc)


def get_items(wave_id: str, *, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT *
            FROM wave_items
            WHERE wave_id=?
        """
        return sorted((dict(r) for r in conn.execute(select_query, (wave_id,))), key=location_sort)


def get_import_wave_ids(import_id: str, *, conn: Optional[sqlite3.Connection] = None) -> List[str]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT DISTINCT wave_id FROM wave_items WHERE import_id=?
        """
        return [row["wave_id"] for row in conn.execute(select_query, (import_id,))]


def delete_item(item_id: str, *, conn: Optional[sqlite3.Connection] = None) -> bool:
    """Delete a single explicitly selected item, never its parent wave or import."""
    with get_connection(write=True, connection=conn) as conn:
        cursor = conn.execute("DELETE FROM wave_items WHERE id=?", (item_id,))
        return cursor.rowcount > 0


def get_item(item_id: str, *, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT *
            FROM wave_items
            WHERE id=?
        """
        r = conn.execute(select_query, (item_id,)).fetchone()
        return dict(r) if r else None


def update_status(
    item_id: str,
    status: str,
    actual_mix: Optional[str],
    barcode: Optional[str],
    qty: Optional[int],
    user: Dict[str, Any],
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    with get_connection(write=True, connection=conn) as conn:
        if status == 'open':
            update_query = """
                UPDATE wave_items
                SET status='open',actual_mix=NULL,picked_model=NULL,picked_qty=NULL,picked_by=NULL,picked_by_name=NULL,picked_at=NULL
                WHERE id=?
            """
            conn.execute(update_query, (item_id,))
        else:
            update_query_2 = """
                UPDATE wave_items
                SET status=?,actual_mix=?,picked_model=?,picked_qty=?,picked_by=?,picked_by_name=?,picked_at=?
                WHERE id=?
            """
            conn.execute(update_query_2, (status, actual_mix, barcode, qty, user['id'], user['username'], now(), item_id))


def open_count(wave_id: str, *, conn: Optional[sqlite3.Connection] = None) -> int:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT COUNT(*)
            FROM wave_items
            WHERE wave_id=? AND status='open'
        """
        return conn.execute(select_query, (wave_id,)).fetchone()[0]


def total_count(wave_id: str, *, conn: Optional[sqlite3.Connection] = None) -> int:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT COUNT(*)
            FROM wave_items
            WHERE wave_id=?
        """
        return conn.execute(select_query, (wave_id,)).fetchone()[0]


def move_open_items(old: str, new: str, *, conn: Optional[sqlite3.Connection] = None) -> int:
    with get_connection(write=True, connection=conn) as conn:
        update_query = """
            UPDATE wave_items
            SET wave_id=?
            WHERE wave_id=? AND status='open'
        """
        return conn.execute(update_query, (new, old)).rowcount


def refresh_locations(kind: str, *, conn: Optional[sqlite3.Connection] = None) -> int:
    with get_connection(write=True, connection=conn) as conn:
        select_query = """
            SELECT wi.id,wi.model
            FROM wave_items wi
            JOIN waves w ON w.id=wi.wave_id
            WHERE w.source_type=?
        """
        rows = conn.execute(select_query, (kind,)).fetchall()
        for r in rows:
            update_query = """
                UPDATE wave_items
                SET location=?
                WHERE id=?
            """
            conn.execute(update_query, (location_for(r['model'], kind, conn=conn), r['id']))
        return len(rows)


def get_analytics(
    user: Dict[str, Any],
    worker: Optional[str] = None,
    store: Optional[int] = None,
    status: Optional[str] = None,
    kind: Optional[str] = None,
    date: Optional[str] = None,
    picked_date: Optional[str] = None,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        sql = """
            SELECT w.id wave_id,w.wave_no,w.store_number,s.store_name,w.source_type, u.username assigned_to,w.assigned_to assigned_user_id,w.status wave_status,w.closed_at,w.close_reason, wi.id item_id,wi.model,wi.mix,wi.qty,wi.location,wi.status,wi.actual_mix,wi.picked_model,wi.picked_qty, COALESCE(p.username,wi.picked_by_name) picked_by,wi.picked_by picked_by_id,wi.picked_at,wi.source_file, im.created_at import_created_at,im.filename import_filename
            FROM wave_items wi
            JOIN waves w ON w.id=wi.wave_id
            JOIN stores s ON s.store_number=w.store_number
            LEFT JOIN users u ON u.id=w.assigned_to
            LEFT JOIN users p ON p.id=wi.picked_by
            LEFT JOIN imports im ON im.id=wi.import_id
            WHERE 1=1
        """
        args = []
        if user['role'] != 'admin':
            sql += ' AND (w.assigned_to=? OR wi.picked_by=?)'
            args += [user['id'], user['id']]
        if worker:
            sql += ' AND (u.username=? OR COALESCE(p.username,wi.picked_by_name)=?)'
            args += [worker, worker]
        if store is not None:
            sql += ' AND w.store_number=?'
            args.append(store)
        if status:
            sql += ' AND wi.status=?'
            args.append(status)
        if kind:
            sql += ' AND w.source_type=?'
            args.append(kind)
        if date:
            sql += ' AND substr(im.created_at,1,10)=?'
            args.append(date)
        if picked_date:
            sql += ' AND substr(wi.picked_at,1,10)=?'
            args.append(picked_date)
        rows = [dict(r) for r in conn.execute(sql + ' ORDER BY COALESCE(wi.picked_at,wi.created_at) DESC', args)]
        for r in rows:
            r['source_label'] = TYPES[r['source_type']]
            r['store'] = f"{r['store_number']} {r['store_name']}"
        return rows


# Compatibility with earlier project code using the generic initializer.
create_table = create_wave_items_table
