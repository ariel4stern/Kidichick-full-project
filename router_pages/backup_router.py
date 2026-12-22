from typing import Dict, Any
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from common import ok, now
from services.backup import export_backup, restore_backup
from .dependencies import admin_user

router = APIRouter(prefix="/api", tags=["backup"])


class Restore(BaseModel):
    data: Dict[str, Any]
    overwrite: bool = False


@router.get("/backup")
def backup(user=Depends(admin_user)):
    return JSONResponse(
        export_backup(),
        headers={
            "Content-Disposition": f'attachment; filename="KLC_backup_{now()[:10]}.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/restore")
def restore(body: Restore, user=Depends(admin_user)):
    if not body.overwrite:
        raise HTTPException(status_code=400, detail="נדרש אישור מפורש לדריסת הנתונים.")
    count = restore_backup(body.data, user)
    return ok(f"הגיבוי שוחזר ({count} שורות). המשתמשים וקודי הכניסה נשמרו. יש להתחבר מחדש.")
