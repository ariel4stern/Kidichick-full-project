"""Sessions — create, read and update the corresponding SQLite table."""
import sqlite3
from typing import Any, Dict, Optional
from database import get_connection
import hashlib, secrets, time
SESSION_SECONDS = 12 * 60 * 60


def create_sessions_table(*, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        create_query = """
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            )
        """
        conn.execute(create_query)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id: int, *, conn: Optional[sqlite3.Connection] = None) -> str:
    with get_connection(write=True, connection=conn) as conn:
        token = secrets.token_urlsafe(32)
        delete_query = """
            DELETE FROM sessions
            WHERE expires_at<=?
        """
        conn.execute(delete_query, (int(time.time()),))
        insert_query = """
            INSERT INTO sessions
            VALUES (?,?,?)
        """
        conn.execute(insert_query, (token_hash(token), user_id, int(time.time()) + SESSION_SECONDS))
        return token


def get_session_user(
    token: Optional[str],
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    with get_connection(write=False, connection=conn) as conn:
        if not token:
            return None
        select_query = """
            SELECT u.id,u.username,u.role
            FROM sessions s
            JOIN users u ON u.id=s.user_id
            WHERE token_hash=? AND expires_at>? AND u.active=1
        """
        r = conn.execute(select_query, (token_hash(token), int(time.time()))).fetchone()
        return dict(r) if r else None


def delete_session(token: Optional[str], *, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        if token:
            delete_query = """
                DELETE FROM sessions
                WHERE token_hash=?
            """
            conn.execute(delete_query, (token_hash(token),))


def revoke_user_sessions(user_id: int, *, conn: Optional[sqlite3.Connection] = None) -> None:
    with get_connection(write=True, connection=conn) as conn:
        delete_query = """
            DELETE FROM sessions
            WHERE user_id=?
        """
        conn.execute(delete_query, (user_id,))


# Compatibility with earlier project code using the generic initializer.
create_table = create_sessions_table
