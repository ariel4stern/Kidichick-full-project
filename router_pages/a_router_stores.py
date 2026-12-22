from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from common import ok
from dal_pages.a_dal_stores import (
    get_store_table, get_store, insert_new_store, patch_store_table, delete_store,
)
from .dependencies import admin_user

stores_router = APIRouter(prefix="/api/stores", tags=["stores"], dependencies=[Depends(admin_user)])


class Store(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    store_number: int = Field(ge=0, le=999999)
    store_name: str = Field(min_length=1, max_length=100)
    store_area: str = Field(min_length=1, max_length=60)


class StoreUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    store_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    store_area: Optional[str] = Field(default=None, min_length=1, max_length=60)


@stores_router.get("")
def get_stores():
    return get_store_table()


@stores_router.get("/{number}")
def get_existing_store(number: int):
    store = get_store(number)
    if store is None:
        raise HTTPException(status_code=404, detail="חנות לא נמצאה")
    return store


@stores_router.post("")
def add_store(data: Store):
    store = insert_new_store(data.store_number, data.store_name, data.store_area)
    return ok("החנות נוספה.", store=store)


@stores_router.patch("/{number}")
def patch_store(number: int, data: StoreUpdate):
    if not data.model_dump(exclude_none=True):
        raise HTTPException(status_code=400, detail="לא הוזן שינוי.")
    store = patch_store_table(number, data.store_name, data.store_area)
    if store is None:
        raise HTTPException(status_code=404, detail="חנות לא נמצאה")
    return ok("החנות עודכנה.", store=store)


@stores_router.delete("/{number}")
def delete_existing_store(number: int):
    done = delete_store(number)
    if not done:
        raise HTTPException(status_code=404, detail="חנות לא נמצאה.")
    return ok("החנות נמחקה.")


router = stores_router  # Used by main_app.py (same API paths).
