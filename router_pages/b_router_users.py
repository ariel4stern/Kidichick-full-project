from typing import Literal, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from common import ok
from dal_pages.b_dal_users import get_users, insert_user
from services.workflows import change_user, remove_user
from .dependencies import admin_user

users_router = APIRouter(prefix="/api/users", tags=["users"], dependencies=[Depends(admin_user)])


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    code: str = Field(min_length=4, max_length=128)
    role: Literal["admin", "worker"] = "worker"


class UserUpdate(BaseModel):
    username: Optional[str] = Field(default=None, min_length=1, max_length=80)
    code: Optional[str] = Field(default=None, min_length=4, max_length=128)
    role: Optional[Literal["admin", "worker"]] = None
    active: Optional[bool] = None


class UserDelete(BaseModel):
    # Name comes from the selected worker in the management dropdown.
    confirm_username: str = Field(min_length=1, max_length=80)


@users_router.get("")
def list_users():
    return get_users()


@users_router.post("")
def create_user(data: UserCreate):
    user = insert_user(data.username, data.code, data.role)
    return ok("המשתמש נוצר.", user=user)


@users_router.patch("/{user_id}")
def patch_user(user_id: int, data: UserUpdate):
    changes = data.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="לא הוזן שינוי.")
    user = change_user(user_id, changes)
    return ok("המשתמש עודכן.", user=user)


@users_router.delete("/{user_id}")
def delete_user(user_id: int, data: UserDelete, user=Depends(admin_user)):
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="לא ניתן למחוק את המשתמש המחובר.")
    remove_user(user_id, data.confirm_username)
    return ok("העובד שנבחר נמחק ושיוכיו הפעילים שוחררו.")


router = users_router  # Used by main_app.py (same API paths).
