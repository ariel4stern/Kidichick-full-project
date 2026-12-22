"""Cross-table transactions. Business rules live here, not in main_app.py."""
import hashlib
from typing import Any, Dict, List, Optional, Tuple
from common import AppError, require, TYPES, CLOSED, STATUSES, MIXES
from database import get_connection
from dal_pages import a_dal_stores as stores, b_dal_users as users, c_dal_sessions as sessions, d_dal_imports as imports, e_dal_locations as loc, g_dal_waves as waves, h_dal_wave_items as items


def import_picking(parsed_files: List[Tuple[str, bytes, str, List[Dict[str, Any]], int]]) -> Dict[str, Any]:
    total = dict(added=0, created=0, merged=0, files=[])
    with get_connection(write=True) as conn:
        for filename, data, kind, rows, skipped in parsed_files:
            digest = hashlib.sha256(data).hexdigest()
            if imports.find_digest(digest, conn=conn):
                total['files'].append(dict(filename=filename, label=TYPES[kind], rows=0, skipped=skipped, duplicate=True))
                continue
            import_id = imports.insert_import(filename, kind, len(rows), digest, conn=conn)
            grouped = {}
            for row in rows:
                store = stores.resolve_store(row['store'], conn=conn)
                grouped.setdefault(store['store_number'], []).append(row)
            for number, group in grouped.items():
                wave = waves.find_wave(number, kind, conn=conn)
                if wave:
                    total['merged'] += 1
                else:
                    wave = waves.insert_wave(number, kind, conn=conn)
                    total['created'] += 1
                for row in group:
                    items.insert_item(wave['id'], row, kind, filename, import_id, conn=conn)
                    total['added'] += 1
            total['files'].append(dict(filename=filename, label=TYPES[kind], rows=len(rows), skipped=skipped, duplicate=False))
    return total


def get_waves_with_items(user: Dict[str, Any]) -> List[Dict[str, Any]]:
    with get_connection(write=False) as conn:
        result = waves.get_waves(user, conn=conn)
        for w in result:
            w['items'] = items.get_items(w['id'], conn=conn)
        return result


def check_access(w: Dict[str, Any], user: Dict[str, Any], allow_closed: bool = False) -> None:
    if user['role'] != 'admin' and w['assigned_to'] != user['id']:
        raise AppError('אין הרשאה לגל זה.', 403)
    if w['status'] in CLOSED and (not allow_closed):
        raise AppError('גל זה כבר נסגר.', 409)


def assign_many(ids: List[str], user_id: int, strict: bool = False) -> Tuple[int, int]:
    with get_connection(write=True) as conn:
        worker = require(users.get_user(user_id, conn=conn), 'עובד לא נמצא')
        if worker['role'] != 'worker' or not worker['active']:
            raise AppError('יש לבחור עובד פעיל.')
        assigned = 0
        for id in dict.fromkeys(ids):
            if waves.assign_wave(id, user_id, conn=conn):
                assigned += 1
            elif strict:
                raise AppError('הגל לא קיים, סגור או כבר משויך.', 409)
        return (assigned, len(set(ids)) - assigned)


def save_item(
    user: Dict[str, Any], item_id: str, status: str, actual_mix: Optional[str],
    barcode: Optional[str], qty: Optional[int], correction: bool = False,
) -> Dict[str, Any]:
    with get_connection(write=True) as conn:
        item = require(items.get_item(item_id, conn=conn), 'פריט לא נמצא')
        w = require(waves.get_wave(item['wave_id'], conn=conn), 'גל לא נמצא')
        check_access(w, user, allow_closed=correction and user['role'] == 'admin')
        if status not in STATUSES:
            raise AppError('סטטוס לא תקין.')
        barcode = (barcode or '').strip()
        actual_mix = (actual_mix or '').strip().upper()
        scan_required = w['source_type'] in ('pants', 'tights')
        if scan_required and status == 'picked' and (not barcode):
            raise AppError('חובה לסרוק או להזין ברקוד לפני סימון לוקט.')
        if status == 'alt_mix':
            if scan_required:
                raise AppError('בגל מכנסיים או גרביונים יש לסרוק ברקוד או לסמן לא נמצא.')
            if len(actual_mix) != 1 or actual_mix not in MIXES:
                raise AppError('יש לבחור מיקס בפועל A–Z.')
        else:
            actual_mix = None
        if status != 'picked' or not scan_required:
            barcode = None
        if status in ('picked', 'alt_mix'):
            qty = qty if qty is not None else item['qty']
            if not isinstance(qty, int) or isinstance(qty, bool) or (not 1 <= qty <= 1000000):
                raise AppError('כמות הליקוט חייבת להיות מספר שלם וחיובי.')
        else:
            qty = 0 if status == 'not_found' else None
        if status == 'open' and w['status'] in CLOSED:
            waves.reopen_wave(w['id'], conn=conn)
        items.update_status(item_id, status, actual_mix, barcode, qty, user, conn=conn)
        if status != 'open':
            waves.mark_active(w['id'], conn=conn)
        return items.get_item(item_id, conn=conn)


def finish_wave(user: Dict[str, Any], wave_id: str, partial: bool = False) -> Optional[Dict[str, Any]]:
    with get_connection(write=True) as conn:
        w = require(waves.get_wave(wave_id, conn=conn), 'גל לא נמצא')
        check_access(w, user)
        remaining = items.open_count(wave_id, conn=conn)
        total = items.total_count(wave_id, conn=conn)
        if total == 0:
            raise AppError('אין שורות בגל.')
        if not partial:
            if remaining:
                raise AppError(f'נותרו {remaining} שורות פתוחות. יש לסמן את כולן או לבחור משטח מלא.')
            waves.close_wave(wave_id, 'completed', conn=conn)
            return None
        if not remaining:
            raise AppError('כל השורות טופלו. בחר ליקוט הושלם.')
        if remaining == total:
            raise AppError('יש לטפל לפחות בשורה אחת לפני סגירת משטח מלא.')
        waves.close_wave(wave_id, 'pallet_full', conn=conn)
        new = waves.insert_wave(w['store_number'], w['source_type'], w['assigned_to'], w['wave_no'], conn=conn)
        items.move_open_items(wave_id, new['id'], conn=conn)
        return new


def change_user(user_id: int, changes: Dict[str, Any]) -> Dict[str, Any]:
    with get_connection(write=True) as conn:
        require(users.get_user(user_id, conn=conn), 'משתמש לא נמצא')
        updated = users.patch_user(user_id, changes, conn=conn)
        if updated['role'] != 'worker' or not updated['active']:
            waves.unassign_user(user_id, conn=conn)
        if any((k in changes for k in ('code', 'role', 'active'))):
            sessions.revoke_user_sessions(user_id, conn=conn)
        return updated


def remove_user(user_id: int, confirm_username: str) -> bool:
    """Require an explicit matching confirmation before releasing assignments or deleting."""
    with get_connection(write=True) as conn:
        user = require(users.get_user(user_id, conn=conn), 'המשתמש לא נמצא')
        if user["role"] != "worker":
            raise AppError("ניתן למחוק עובדים בלבד. חשבונות מנהל מוגנים.", 403)
        if confirm_username != user["username"]:
            raise AppError("שם העובד שנבחר אינו תואם. יש לרענן את הרשימה ולבחור שוב.")
        waves.unassign_user(user_id, conn=conn)
        return users.delete_user(user_id, conn=conn)



def delete_picking_import(import_id: str) -> None:
    """Delete the import and remove its empty waves in one transaction."""
    with get_connection(write=True) as conn:
        affected_waves = items.get_import_wave_ids(import_id, conn=conn)
        if not imports.delete_import(import_id, conn=conn):
            raise AppError("קובץ לא נמצא.", 404)
        # Delete only waves emptied by the explicitly selected import.
        waves.cleanup_empty(affected_waves, conn=conn)



def save_locations(kind: str, rows: list[tuple[str, str]]) -> tuple[int, int]:
    """Save location data and refresh corresponding picking rows atomically."""
    with get_connection(write=True) as conn:
        count = loc.upsert_locations(kind, rows, conn=conn)
        updated = items.refresh_locations(kind, conn=conn)
        return count, updated



def remove_location(kind: str, model_key: str) -> None:
    with get_connection(write=True) as conn:
        if not loc.delete_location(kind, model_key, conn=conn):
            raise AppError("מיקום לא נמצא.", 404)
        items.refresh_locations(kind, conn=conn)



def delete_waves(ids: list[str]) -> int:
    with get_connection(write=True) as conn:
        return sum(waves.delete_wave(wave_id, conn=conn) for wave_id in dict.fromkeys(ids))



def open_login_session(username: str, password_hash: str, old_token: str | None) -> str:
    """Recheck credentials and replace the session within one write transaction."""
    with get_connection(write=True) as conn:
        current = users.get_by_username(username, conn=conn)
        if not current or not current["active"] or current["password_hash"] != password_hash:
            raise AppError("יש להתחבר מחדש.", 401)
        sessions.delete_session(old_token, conn=conn)
        return sessions.create_session(current["id"], conn=conn)
