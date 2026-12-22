"""Shared SQLite connection. Each DAL can work independently or in a transaction."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def resolve_db_path(configured_path: Optional[str] = None) -> Path:
    """Resolve relative paths from the project, not the terminal's working directory."""
    configured_path = (configured_path or "").strip()
    if not configured_path:
        return BASE_DIR / "klc.db"
    path = Path(configured_path).expanduser()
    if not path.is_absolute():
        path = BASE_DIR / path
    path = path.resolve()
    # An explicitly configured DB is an existing data file, not a request to create
    # another empty database. Fail rather than silently start with new users.
    if not path.is_file():
        raise RuntimeError(f"מסד הנתונים שהוגדר ב-KLC_DB_PATH לא נמצא: {path}")
    return path


DB_PATH = resolve_db_path(os.getenv("KLC_DB_PATH"))
# Keep the chosen configuration fixed for this process. Test suites may point
# DB_PATH at isolated temporary databases, never at live data.
CONFIGURED_DB_PATH = DB_PATH if os.getenv("KLC_DB_PATH", "").strip() else None


def database_marker() -> Path:
    """Local marker: this database has already been initialized by KLC."""
    return DB_PATH.with_name(DB_PATH.name + ".initialized")


def open_database(timeout: float = 15) -> sqlite3.Connection:
    # Explicit paths or previously initialized databases must already exist.
    # mode=rw cannot create an empty replacement if such a file disappears.
    if database_marker().exists() or (CONFIGURED_DB_PATH is not None and DB_PATH == CONFIGURED_DB_PATH):
        if not DB_PATH.is_file():
            raise RuntimeError(f"מסד הנתונים הקיים של KLC חסר: {DB_PATH}. יש לשחזר אותו מהגיבוי ולא ליצור מסד ריק.")
        return sqlite3.connect(DB_PATH.as_uri() + "?mode=rw", uri=True, timeout=timeout)
    return sqlite3.connect(DB_PATH, timeout=timeout)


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

    conn = open_database()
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

    # All DAL schemas are installed up front, in foreign-key dependency order.
    # Existing tables and records are never replaced or re-seeded at startup.
    table_creators = {
        "stores": a_dal_stores.create_store_table,
        "users": b_dal_users.create_users_table,
        "sessions": c_dal_sessions.create_sessions_table,
        "imports": d_dal_imports.create_imports_table,
        "locations": e_dal_locations.create_locations_table,
        "counters": f_dal_counters.create_counters_table,
        "waves": g_dal_waves.create_waves_table,
        "wave_items": h_dal_wave_items.create_wave_items_table,
    }
    with get_connection(write=True) as conn:
        existing_tables = {
            row["name"] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        existing_klc_tables = existing_tables & table_creators.keys()
        missing = table_creators.keys() - existing_tables
        initialized = database_marker().exists()
        if not existing_klc_tables and (initialized or existing_tables):
            # A different or replaced database is not an empty KLC table.
            raise RuntimeError(f"מסד הנתונים {DB_PATH} אינו מסד KLC תקין. יש לאתר את המסד המקורי.")
        if not existing_tables:
            # Initial installation retains the normal built-in stores.
            a_dal_stores.initialize_stores(conn=conn)
        for create_table in table_creators.values():
            create_table(conn=conn)  # CREATE TABLE IF NOT EXISTS

        # If the numbering table itself was missing, recover the highest
        # numbering still present in saved waves. Do not reset existing counters.
        if "counters" in missing and existing_klc_tables:
            f_dal_counters.recover_counters_from_waves(conn=conn)

        if conn.execute("SELECT 1 FROM users WHERE role='admin' AND active=1").fetchone():
            # Keep all existing accounts and credentials unchanged.
            pass
        elif (not initialized and
              not conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() and
              not any(conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                      for table in ("sessions", "imports", "locations", "counters", "waves", "wave_items"))):
            # First run, including the empty database template in v3.0/v3.1.
            b_dal_users.initialize_admin(conn=conn)
        else:
            raise RuntimeError(
                f"מסד הנתונים {DB_PATH} אינו כולל מנהל פעיל. "
                "יש לאתר את המסד המקורי; לא נוצר חשבון מנהל חדש."
            )

        violations = conn.execute("PRAGMA foreign_key_check").fetchone()
        if violations:
            raise RuntimeError(f"מסד הנתונים {DB_PATH} מכיל הפניות חסרות. לא נשמרו שינויים.")

    if missing and existing_klc_tables:
        print("KLC | טבלאות חסרות נוצרו: " + ", ".join(sorted(missing)) + ". רשומות שאבדו לא שוחזרו.", flush=True)

    conn = open_database()
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    finally:
        conn.close()

    database_marker().touch(exist_ok=True)
