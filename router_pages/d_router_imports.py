from typing import List
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from common import ok
from dal_pages.d_dal_imports import get_imports
from services.excel import parse_picking, MAX_FILE_BYTES
from services.workflows import import_picking, delete_picking_import
from .dependencies import admin_user

imports_router = APIRouter(prefix="/api", tags=["imports"], dependencies=[Depends(admin_user)])


@imports_router.post("/upload/picking")
def upload_picking(files: List[UploadFile] = File(...)):
    if not 1 <= len(files) <= 30:
        raise HTTPException(status_code=400, detail="יש לבחור בין 1 ל-30 קבצים.")
    parsed = []
    size = 0
    try:
        for file in files:
            filename = (file.filename or "report.xlsx").replace("\\", "/").split("/")[-1]
            data = file.file.read(MAX_FILE_BYTES + 1)
            size += len(data)
            if size > 60 * 1024 * 1024:
                raise HTTPException(status_code=400, detail="סה״כ קבצים גדול מדי (60MB).")
            kind, rows, skipped = parse_picking(data, filename)
            parsed.append((filename, data, kind, rows, skipped))
        result = import_picking(parsed)
    finally:
        for file in files:
            file.file.close()

    return ok(
        f'נטענו {result["added"]} שורות; נוצרו {result["created"]} גלים ואוחדו {result["merged"]}.',
        **result,
    )


@imports_router.get("/imports")
def list_imports():
    return get_imports()


@imports_router.get("/import-dates")
def get_dates():
    return sorted({row["created_at"][:10] for row in get_imports()}, reverse=True)


@imports_router.delete("/imports/{import_id}")
def delete_import(import_id: str):
    delete_picking_import(import_id)
    return ok("הייבוא ושורותיו נמחקו.")


router = imports_router  # Used by main_app.py (same API paths).
