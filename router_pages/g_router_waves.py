from typing import List
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from common import ok
from dal_pages.g_dal_waves import unassign_wave, delete_wave
from services.workflows import get_waves_with_items, assign_many, finish_wave, delete_waves
from .dependencies import current_user, admin_user

waves_router = APIRouter(prefix="/api", tags=["waves"])


class WaveId(BaseModel):
    waveId: str = Field(min_length=1, max_length=128)


class Assign(WaveId):
    user_id: int


class BulkAssign(BaseModel):
    waveIds: List[str] = Field(min_length=1, max_length=1000)
    user_id: int


class BulkDelete(BaseModel):
    waveIds: List[str] = Field(min_length=1, max_length=1000)


@waves_router.get("/waves")
def get_waves(user=Depends(current_user)):
    return get_waves_with_items(user)


@waves_router.post("/assign")
def assign(data: Assign, user=Depends(admin_user)):
    assign_many([data.waveId], data.user_id, strict=True)
    return ok("הגל שויך בהצלחה.")


@waves_router.post("/assign/bulk")
def assign_bulk(data: BulkAssign, user=Depends(admin_user)):
    assigned, skipped = assign_many(data.waveIds, data.user_id)
    return ok(f"שויכו {assigned} גלים. דולגו {skipped} גלים.", assigned=assigned, skipped=skipped)


@waves_router.post("/wave/unassign")
def unassign(data: WaveId, user=Depends(admin_user)):
    if not unassign_wave(data.waveId):
        raise HTTPException(status_code=409, detail="לא ניתן להסיר שיוך מגל זה.")
    return ok("השיוך הוסר.")


@waves_router.delete("/waves/{wave_id}")
def delete_existing_wave(wave_id: str, user=Depends(admin_user)):
    if not delete_wave(wave_id):
        raise HTTPException(status_code=404, detail="גל לא נמצא.")
    return ok("הגל ושורותיו נמחקו.")


@waves_router.post("/waves/bulk-delete")
def delete_many(data: BulkDelete, user=Depends(admin_user)):
    count = delete_waves(data.waveIds)
    return ok(f"נמחקו {count} גלים.", deleted=count)


@waves_router.post("/wave/complete")
def complete(data: WaveId, user=Depends(current_user)):
    finish_wave(user, data.waveId)
    return ok("ליקוט הושלם – סגור משטח.")


@waves_router.post("/wave/pallet-full")
def pallet_full(data: WaveId, user=Depends(current_user)):
    new = finish_wave(user, data.waveId, partial=True)
    return ok(f'משטח נסגר; נוצר גל המשך {new["wave_no"]}.', newWaveNo=new["wave_no"], newWaveId=new["id"])


router = waves_router  # Used by main_app.py (same API paths).
