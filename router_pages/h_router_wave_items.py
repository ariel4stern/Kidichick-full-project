from typing import Literal, Optional
from io import BytesIO
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
import pandas as pd
from openpyxl import Workbook
from common import ok
from dal_pages.h_dal_wave_items import get_analytics, delete_item
from services.workflows import save_item
from .dependencies import current_user, admin_user

wave_items_router = APIRouter(prefix="/api", tags=["wave_items"])


class ItemStatus(BaseModel):
    itemId: str = Field(min_length=1, max_length=128)
    status: Literal["open", "picked", "alt_mix", "not_found"]
    actualMix: Optional[str] = Field(default=None, max_length=50)
    barcode: Optional[str] = Field(default=None, max_length=200)
    pickedQty: Optional[int] = Field(default=None, ge=0, le=1_000_000)


@wave_items_router.post("/item/status")
@wave_items_router.post("/item/status_barcode_v22", include_in_schema=False)
def set_status(data: ItemStatus, user=Depends(current_user)):
    row = save_item(user, data.itemId, data.status, data.actualMix, data.barcode, data.pickedQty)
    return ok("השורה נשמרה.", item=row)


@wave_items_router.post("/item/admin-correction-v28")
def correct_status(data: ItemStatus, user=Depends(admin_user)):
    row = save_item(user, data.itemId, data.status, data.actualMix, data.barcode, data.pickedQty, correction=True)
    return ok("התיקון נשמר.", item=row)


@wave_items_router.delete("/item/{item_id}")
def delete_selected_item(item_id: str, user=Depends(admin_user)):
    if not delete_item(item_id):
        raise HTTPException(status_code=404, detail="שורת ליקוט לא נמצאה.")
    return ok("שורת הליקוט שנבחרה נמחקה; הגל וקובץ המקור נשמרו.")


@wave_items_router.get("/analytics")
def analytics(
    worker: Optional[str] = None,
    store: Optional[int] = None,
    status: Optional[str] = None,
    kind: Optional[str] = None,
    date: Optional[str] = None,
    picked_date: Optional[str] = None,
    user=Depends(admin_user),
):
    return get_analytics(user, worker, store, status, kind, date, picked_date)


@wave_items_router.get("/my-performance")
def my_performance(picked_date: Optional[str] = None, user=Depends(current_user)):
    return get_analytics(user, picked_date=picked_date)


@wave_items_router.get("/analytics/export")
def export(
    worker: Optional[str] = None,
    store: Optional[int] = None,
    status: Optional[str] = None,
    kind: Optional[str] = None,
    date: Optional[str] = None,
    picked_date: Optional[str] = None,
    user=Depends(admin_user),
):
    rows = get_analytics(user, worker, store, status, kind, date, picked_date)
    columns = [
        ("גל", "wave_no"), ("סוג גל", "source_label"),
        ("מספר חנות", "store_number"), ("חנות", "store_name"),
        ("עובד משויך", "assigned_to"), ("דגם נדרש", "model"),
        ("ברקוד שנסרק", "picked_model"), ("מיקס", "mix"),
        ("כמות בדוח", "qty"), ("כמות ליקוט", "picked_qty"),
        ("מיקום", "location"), ("סטטוס", "status"),
        ("מיקס בפועל", "actual_mix"), ("בוצע ע״י", "picked_by"),
        ("תאריך ביצוע", "picked_at"), ("תאריך העלאה", "import_created_at"),
        ("קובץ מקור", "source_file"),
    ]
    book = Workbook()
    sheet = book.active
    sheet.title = "ניתוח נתונים"
    sheet.sheet_view.rightToLeft = True
    sheet.freeze_panes = "A2"
    sheet.append([title for title, key in columns])
    table = pd.DataFrame(
        [[row.get(key) for title, key in columns] for row in rows],
        columns=[title for title, key in columns],
        dtype=object,
    )
    for values in table.itertuples(index=False, name=None):
        sheet.append(list(values))
        # Do not convert codes to numbers or interpret imported text as formulas.
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    sheet.auto_filter.ref = sheet.dimensions
    buf = BytesIO()
    book.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="KLC_analytics.xlsx"'},
    )


router = wave_items_router  # Used by main_app.py (same API paths).
