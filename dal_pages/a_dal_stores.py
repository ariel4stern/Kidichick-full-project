"""Stores: compatible with the delivery project's store_number key."""

import sqlite3
from typing import Any, Dict, List, Optional
from database import get_connection
import re
from common import AppError
NUMBERS = [1, 3, 5, 6, 9, 10, 11, 12, 13, 14, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 29, 30, 31, 32, 33, 34, 35, 36, 37, 39, 43, 44, 701, 703, 704, 705, 706, 707, 708, 709, 710]
NAMES = ['עזרא', 'שמגר', 'ביתר', 'אורחות', 'צמרת', 'לב', 'ישועת חיים', 'מכבי', 'כיכר', 'רחובות', 'דובק', 'חיפה', 'הרובע', 'אלעד', 'בן דוד', 'קריית אתא', 'ברכפלד', 'כנפי נשרים', 'טבריה', 'נתניה', 'קסם', 'אלואל', 'נתיבות עודפים', 'אהליאב', 'שנלר', 'אמוראים', 'השדרה', 'חריש', 'נתיבות סנטר', 'רמות', 'בית שמש עודפים', 'הרצל', 'כהנמן', 'חפציבה', 'שפע', 'מלחה', 'רימונים', 'עקיבא', 'שמגר אווניו', 'השדרה מלאנז', 'אשדוד', 'ביתר מלאנז', 'מודיעין מלאנז']
AREAS = ['בני ברק', 'ירושלים', 'ביתר', 'בני ברק', 'בני ברק', 'בית שמש', 'דרום', 'בני ברק', 'ירושלים', 'דרום', 'בני ברק', 'צפון', 'בית שמש', 'דרום', 'ביתר', 'צפון', 'מודיעין', 'ירושלים', 'צפון', 'צפון', 'מודיעין', 'ביתר', 'דרום', 'ירושלים', 'ירושלים', 'בית שמש', 'בית שמש', 'צפון', 'דרום', 'ירושלים', 'בית שמש', 'צפון', 'בני ברק', 'בית שמש', 'ירושלים', 'ירושלים', 'בני ברק', 'בני ברק', 'ירושלים', 'בית שמש', 'דרום', 'ביתר', 'מודיעין']


def create_store_table(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        create_query = """
            CREATE TABLE IF NOT EXISTS stores (
                store_number INTEGER PRIMARY KEY,
                store_name TEXT UNIQUE NOT NULL,
                store_area TEXT NOT NULL
            )
        """
        conn.execute(create_query)


def initialize_stores(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        # An empty existing table may be the result of intentional deletions.
        # Never re-seed it during a restart.
        select_query = """
            SELECT 1
            FROM sqlite_master
            WHERE type='table' AND name='stores'
        """
        if conn.execute(select_query).fetchone():
            return
        create_store_table(conn=conn)
        insert_query = """
            INSERT INTO stores
            VALUES (?,?,?)
        """
        conn.executemany(insert_query, zip(NUMBERS, NAMES, AREAS))


def get_store_table(*, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT *
            FROM stores
            ORDER BY store_number
        """
        return [dict(r) for r in conn.execute(select_query)]


def get_store(store_number: int, *, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT *
            FROM stores
            WHERE store_number=?
        """
        r = conn.execute(select_query, (store_number,)).fetchone()
        return dict(r) if r else None


def insert_new_store(
    store_number_f: int,
    store_name_f: str,
    store_area_f: str,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    with get_connection(write=True, connection=conn) as conn:
        insert_query = """
            INSERT INTO stores
            VALUES (?,?,?)
        """
        conn.execute(insert_query, (store_number_f, store_name_f.strip(), store_area_f.strip()))
        return get_store(store_number_f, conn=conn)


def patch_store_table(
    store_number: int,
    store_name: Optional[str] = None,
    store_area: Optional[str] = None,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    with get_connection(write=True, connection=conn) as conn:
        update_query = """
            UPDATE stores
            SET store_name=COALESCE(?,store_name), store_area=COALESCE(?,store_area)
            WHERE store_number=?
        """
        cursor = conn.execute(update_query, (store_name, store_area, store_number))
        return get_store(store_number, conn=conn) if cursor.rowcount else None


def delete_store(store_number: int, *, conn: Optional[sqlite3.Connection] = None) -> bool:
    with get_connection(write=True, connection=conn) as conn:
        delete_query = """
            DELETE FROM stores
            WHERE store_number=?
        """
        return conn.execute(delete_query, (store_number,)).rowcount > 0


def resolve_store(raw: Any, *, conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    """Resolve against common delivery keys. Unknown numbers create a store; never coalesce unknown names."""
    with get_connection(write=True, connection=conn) as conn:
        raw = str(raw).strip()
        match = re.search('\\d+', raw)
        if match:
            number = int(match[0])
            store = get_store(number, conn=conn)
            if store:
                return store
            name = raw[:match.start()] + raw[match.end():]
            name = name.strip(' -_:/') or f'חנות {number}'
            select_query = """
                SELECT store_number
                FROM stores
                WHERE store_name=?
            """
            exists = conn.execute(select_query, (name,)).fetchone()
            if exists:
                name = f'{number} {name}'
            return insert_new_store(number, name, 'לא הוגדר', conn=conn)
        name = ' '.join(raw.replace('_', ' ').split())
        select_query_2 = """
            SELECT *
            FROM stores
            WHERE replace(store_name,'_',' ')=?
        """
        r = conn.execute(select_query_2, (name,)).fetchone()
        if r:
            return dict(r)
        raise AppError(f'חנות ללא מספר שאינה מוכרת: {raw}. יש להוסיף אותה במסך חנויות.')


# Compatibility with earlier project code using the generic initializer.
create_table = create_store_table
