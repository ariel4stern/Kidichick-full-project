"""Explicit full-data backup and atomic restore (sessions intentionally omitted)."""
import json, os, re
from pathlib import Path
from common import AppError,now,TYPE_CODES
from database import get_connection
import database
from dal_pages import a_dal_stores as stores,b_dal_users as users
from common import TYPES

TABLES=("stores","users","imports","locations","counters","waves","wave_items")
VERSION="KLC-Python-1"
def snapshot(conn):
    return {"version":VERSION,"exported_at":now(),**{t:[dict(r) for r in conn.execute(f"SELECT * FROM {t}")] for t in TABLES}}
def export_backup():
    with get_connection() as conn:return snapshot(conn)
def restore_backup(data,user):
    if not isinstance(data,dict) or data.get("version")!=VERSION:
        raise AppError("זה אינו גיבוי של KLC Python. גיבויי KLC Node הישן דורשים המרה נפרדת.")
    if any(not isinstance(data.get(t),list) for t in TABLES):raise AppError("חסרות טבלאות בגיבוי.")
    if sum(len(data[t]) for t in TABLES)>500000:raise AppError("גיבוי גדול מדי.")
    with get_connection(write=True) as conn:
        # Validate all column sets, passwords and existence of a working administrator.
        columns={}
        for t in TABLES:
            columns[t]=[r["name"] for r in conn.execute(f"PRAGMA table_info({t})")]
            if any(not isinstance(row,dict) or set(row)!=set(columns[t]) for row in data[t]):
                raise AppError(f"מבנה טבלת {t} בגיבוי אינו מתאים.")
        if not any(r.get("role")=="admin" and r.get("active")==1 for r in data["users"]):
            raise AppError("אין בגיבוי מנהל פעיל.")
        for row in data["users"]:
            if not re.fullmatch(r"pbkdf2_sha256\$600000\$[0-9a-f]{32}\$[0-9a-f]{64}",str(row["password_hash"])):
                raise AppError("גיבוי מכיל קוד כניסה בפורמט לא תקין.")
        old=snapshot(conn)
        conn.execute("DELETE FROM sessions")
        for t in reversed(TABLES):conn.execute(f"DELETE FROM {t}")
        for t in TABLES:
            cols=columns[t]
            conn.executemany(f"INSERT INTO {t} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",[[r[c] for c in cols] for r in data[t]])
        # Verify unique numbering continues safely after restore.
        for w in conn.execute("SELECT wave_no,store_number,source_type FROM waves"):
            key=f'{w["store_number"]:02d}-{TYPE_CODES[w["source_type"]]}'
            m=re.fullmatch(re.escape(key)+r"-(\d+)",w["wave_no"])
            if not m:raise AppError("מספר גל לא תקין בגיבוי.")
            n=int(m[1])
            conn.execute("INSERT INTO counters VALUES(?,?) ON CONFLICT(counter_key) DO UPDATE SET counter=MAX(counter,excluded.counter)",(key,n))
        # Keep old snapshot locally before committing the replacement.
        folder=database.DB_PATH.parent/"backups";folder.mkdir(exist_ok=True)
        stamp=now().replace(":","-")
        path=folder/f"before_restore_{stamp}.json";tmp=path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(old,ensure_ascii=False,indent=1),encoding="utf-8")
            os.replace(tmp,path)
        finally:
            if tmp.exists():tmp.unlink()
    return len(data["wave_items"])
