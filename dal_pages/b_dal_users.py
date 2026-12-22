"""Users — create, read and update the corresponding SQLite table."""
import sqlite3
from typing import Any, Dict, List, Optional
from database import get_connection
import hashlib, hmac, os, secrets
from common import now, AppError, require


def create_users_table(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        create_query = """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin','worker')),
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
                created_at TEXT NOT NULL
            )
        """
        conn.execute(create_query)


def hash_code(code: str) -> str:
    salt = secrets.token_hex(16)
    return 'pbkdf2_sha256$600000$' + salt + '$' + hashlib.pbkdf2_hmac('sha256', code.encode(), bytes.fromhex(salt), 600000).hex()


def verify_code(code: str, password_hash: str) -> bool:
    try:
        alg, n, salt, digest = password_hash.split('$')
        if alg != 'pbkdf2_sha256' or int(n) != 600000:
            return False
        return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256', code.encode(), bytes.fromhex(salt), int(n)).hex(), digest)
    except (ValueError, TypeError):
        return False


def validate_code(code: str, role: str) -> None:
    if not isinstance(code, str) or not (8 if role == 'admin' else 4) <= len(code) <= 128:
        raise AppError('קוד כניסה חייב להכיל לפחות ' + ('8' if role == 'admin' else '4') + ' תווים ועד 128 תווים.')


def initialize_admin(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        select_query = """
            SELECT id
            FROM users
            WHERE role='admin' AND active=1
        """
        if conn.execute(select_query).fetchone():
            return
        code = os.getenv('KLC_ADMIN_CODE') or secrets.token_urlsafe(13)
        validate_code(code, 'admin')
        select_query_2 = """
            SELECT 1
            FROM users
            WHERE username='admin'
        """
        if conn.execute(select_query_2).fetchone():
            raise RuntimeError('No active admin. Recover using a valid backup.')
        insert_user('admin', code, 'admin', conn=conn)
        print('נוצר משתמש admin. קוד ראשוני: ' + ('הקוד שהוגדר בקובץ .env' if os.getenv('KLC_ADMIN_CODE') else code), flush=True)


def get_user(user_id: int, *, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT id,username,role,active,created_at
            FROM users
            WHERE id=?
        """
        r = conn.execute(select_query, (user_id,)).fetchone()
        return dict(r) if r else None


def get_by_username(username: str, *, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT *
            FROM users
            WHERE username=?
        """
        r = conn.execute(select_query, (username,)).fetchone()
        return dict(r) if r else None


def get_users(*, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        select_query = """
            SELECT id,username,role,active,created_at
            FROM users
            ORDER BY username
        """
        return [dict(r) for r in conn.execute(select_query)]

#print(get_users())
#[{'id': 1, 'username': 'admin', 'role': 'admin', 'active': 1, 'created_at': '2026-12-22T12:12:46+02:00'},
# {'id': 2, 'username': 'אריאל', 'role': 'worker', 'active': 1, 'created_at': '2026-12-22T12:20:44+02:00'},
# {'id': 3, 'username': 'יהודה', 'role': 'worker', 'active': 1, 'created_at': '2026-12-22T12:20:58+02:00'}]

def insert_user(
    username: str,
    code: str,
    role: str,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    with get_connection(write=True, connection=conn) as conn:
        username = username.strip()
        if not username:
            raise AppError('שם משתמש חובה.')
        validate_code(code, role)
        insert_query = """
            INSERT INTO users(username,password_hash,role,created_at) VALUES(?,?,?,?)
        """
        cur = conn.execute(insert_query, (username, hash_code(code), role, now()))
        return get_user(cur.lastrowid, conn=conn)


def patch_user(
    user_id: int,
    changes: Dict[str, Any],
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    with get_connection(write=True, connection=conn) as conn:
        old = require(get_user(user_id, conn=conn), 'המשתמש לא נמצא')
        role = changes.get('role', old['role'])
        active = changes.get('active', old['active'])
        username = changes.get('username', old['username']).strip()
        if not username:
            raise AppError('שם משתמש חובה.')
        if old['username'].lower() == 'admin' and (role != 'admin' or not active or username != 'admin'):
            raise AppError('ניתן לשנות רק את הקוד של מנהל המערכת הראשי.')
        if old['role'] == 'admin' and old['active'] and (role != 'admin' or not active):
            select_query = """
                SELECT count(*)
                FROM users
                WHERE role='admin' AND active=1
            """
            if conn.execute(select_query).fetchone()[0] <= 1:
                raise AppError('חייב להישאר מנהל פעיל אחד לפחות.')
        if role != old['role'] and (not changes.get('code')):
            raise AppError('בעת שינוי תפקיד יש לקבוע קוד חדש.')
        if changes.get('code') is not None:
            validate_code(changes['code'], role)
            update_query = """
                UPDATE users
                SET password_hash=?
                WHERE id=?
            """
            conn.execute(update_query, (hash_code(changes['code']), user_id))
        update_query_2 = """
            UPDATE users
            SET username=?, role=?,active=?
            WHERE id=?
        """
        conn.execute(update_query_2, (username, role, int(active), user_id))
        return get_user(user_id, conn=conn)


def delete_user(user_id: int, *, conn: Optional[sqlite3.Connection] = None) -> bool:
    with get_connection(write=True, connection=conn) as conn:
        user = require(get_user(user_id, conn=conn), 'המשתמש לא נמצא')
        if user['username'].lower() == 'admin':
            raise AppError('אין למחוק את מנהל המערכת הראשי.')
        select_query = """
            SELECT count(*)
            FROM users
            WHERE role='admin' AND active=1
        """
        if user['role'] == 'admin' and user['active'] and (conn.execute(select_query).fetchone()[0] <= 1):
            raise AppError('חייב להישאר מנהל פעיל אחד לפחות.')
        delete_query = """
            DELETE FROM users
            WHERE id=?
        """
        return conn.execute(delete_query, (user_id,)).rowcount > 0


# Compatibility with earlier project code using the generic initializer.
create_table = create_users_table
