"""Full backup; operational data restore never replaces or creates accounts."""
import json
import os
import re
from uuid import uuid4

from common import AppError, now, TYPE_CODES
from database import get_connection
import database

TABLES = ("stores", "users", "imports", "locations", "counters", "waves", "wave_items")
# Keep support for existing KLC-Python-1 JSON backups.
VERSION = "KLC-Python-1"
RESTORE_TABLES = tuple(table for table in TABLES if table != "users")


def snapshot(conn):
    return {"version": VERSION, "exported_at": now(), **{
        t: [dict(r) for r in conn.execute(f"SELECT * FROM {t}")] for t in TABLES
    }}


def export_backup():
    with get_connection() as conn:
        return snapshot(conn)


def user_reference_map(backup_users, current_users):
    """Only link to the same account; never re-create a deleted account.

    Match ID, name and creation time so a reused ID in a different DB is not
    silently granted ownership of another person's waves. Renamed/missing
    accounts are conservatively left unassigned.
    """
    identities = {(u["id"], u["username"].casefold(), u["created_at"]): u
                  for u in current_users}
    result = {}
    for u in backup_users:
        if not isinstance(u["id"], int) or isinstance(u["id"], bool) or u["id"] < 1:
            raise AppError("מזהה משתמש לא תקין בגיבוי.")
        if not isinstance(u["username"], str) or not isinstance(u["created_at"], str):
            raise AppError("פרטי משתמש לא תקינים בגיבוי.")
        if u["id"] in result:
            raise AppError("מזהה משתמש כפול בגיבוי.")
        result[u["id"]] = identities.get((u["id"], u["username"].casefold(), u["created_at"]))
    return result


def remap_user(mapping, user_id):
    if user_id is None:
        return None
    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id not in mapping:
        raise AppError("הגיבוי מכיל הפניה למשתמש שאינו קיים בו.")
    return mapping[user_id]


def restore_backup(data, user):
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise AppError("זה אינו גיבוי של KLC Python. גיבויי KLC Node הישן דורשים המרה נפרדת.")
    if any(not isinstance(data.get(t), list) for t in TABLES):
        raise AppError("חסרות טבלאות בגיבוי.")
    if sum(len(data[t]) for t in TABLES) > 500000:
        raise AppError("גיבוי גדול מדי.")

    with get_connection(write=True) as conn:
        columns = {}
        for t in TABLES:
            columns[t] = [r["name"] for r in conn.execute(f"PRAGMA table_info({t})")]
            if any(not isinstance(row, dict) or set(row) != set(columns[t]) for row in data[t]):
                raise AppError(f"מבנה טבלת {t} בגיבוי אינו מתאים.")
        if not any(r.get("role") == "admin" and r.get("active") == 1 for r in data["users"]):
            raise AppError("אין בגיבוי מנהל פעיל.")
        # Validate the old backup format; no password hashes from it are installed.
        for row in data["users"]:
            if not re.fullmatch(r"pbkdf2_sha256\$600000\$[0-9a-f]{32}\$[0-9a-f]{64}", str(row["password_hash"])):
                raise AppError("גיבוי מכיל קוד כניסה בפורמט לא תקין.")

        old = snapshot(conn)
        mapping = user_reference_map(data["users"], old["users"])
        restored = {t: [row.copy() for row in data[t]] for t in RESTORE_TABLES}
        old_names = {r["id"]: r["username"] for r in data["users"]}
        for wave in restored["waves"]:
            matched = remap_user(mapping, wave["assigned_to"])
            if wave["status"] not in ("completed", "pallet_full"):
                if not matched or not matched["active"] or matched["role"] != "worker":
                    wave["status"] = "open"
                    matched = None
            wave["assigned_to"] = matched["id"] if matched else None

        for item in restored["wave_items"]:
            old_id = item["picked_by"]
            matched = remap_user(mapping, old_id)
            if old_id is not None and not item["picked_by_name"]:
                item["picked_by_name"] = old_names[old_id]
            item["picked_by"] = matched["id"] if matched else None

        # Invalidate existing sessions after operational restore, but keep every
        # account, its ID, active status, role, password hash and creation time.
        conn.execute("DELETE FROM sessions")
        for t in reversed(RESTORE_TABLES):
            conn.execute(f"DELETE FROM {t}")
        for t in RESTORE_TABLES:
            cols = columns[t]
            conn.executemany(f"INSERT INTO {t} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                             [[r[c] for c in cols] for r in restored[t]])

        # Verify unique numbering continues safely after restore.
        for w in conn.execute("SELECT wave_no,store_number,source_type FROM waves"):
            key = f'{w["store_number"]:02d}-{TYPE_CODES[w["source_type"]]}'
            m = re.fullmatch(re.escape(key) + r"-(\d+)", w["wave_no"])
            if not m:
                raise AppError("מספר גל לא תקין בגיבוי.")
            n = int(m[1])
            conn.execute("INSERT INTO counters VALUES(?,?) ON CONFLICT(counter_key) DO UPDATE SET counter=MAX(counter,excluded.counter)", (key, n))

        # Preserve a full snapshot before committing; use unique filenames even
        # if multiple restores run in the same second.
        folder = database.DB_PATH.parent / "backups"
        folder.mkdir(exist_ok=True)
        stamp = now().replace(":", "-")
        path = folder / f"before_restore_{stamp}_{uuid4().hex[:8]}.json"
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink()
    return len(data["wave_items"])
