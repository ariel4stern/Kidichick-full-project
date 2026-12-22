from typing import Literal
from fastapi import APIRouter, Depends, UploadFile, File
from common import ok
from dal_pages.e_dal_locations import get_locations
from services.excel import parse_locations, MAX_FILE_BYTES
from services.workflows import save_locations, remove_location
from .dependencies import admin_user

locations_router = APIRouter(prefix="/api", tags=["locations"], dependencies=[Depends(admin_user)])


@locations_router.post("/upload/locations/{kind}")
def upload(kind: Literal["daily", "melange"], file: UploadFile = File(...)):
    try:
        rows = parse_locations(file.file.read(MAX_FILE_BYTES + 1), file.filename or "", kind)
    finally:
        file.file.close()
    count, updated = save_locations(kind, rows)
    return ok(f"עודכנו {count} מיקומים ו-{updated} שורות ליקוט.", count=count, updated=updated)


@locations_router.get("/locations/{kind}")
def list_locations(kind: Literal["daily", "melange"]):
    return get_locations(kind)


@locations_router.delete("/locations/{kind}/{model_key:path}")
def delete_location(kind: Literal["daily", "melange"], model_key: str):
    remove_location(kind, model_key)
    return ok("המיקום נמחק.")


router = locations_router  # Used by main_app.py (same API paths).
