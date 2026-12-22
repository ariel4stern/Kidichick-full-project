import time
from threading import Lock
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from common import ok
from dal_pages.b_dal_users import get_by_username, verify_code
from dal_pages.c_dal_sessions import SESSION_SECONDS, delete_session, get_session_user
from services.workflows import open_login_session
from .dependencies import COOKIE

sessions_router = APIRouter(prefix="/api", tags=["sessions"])
lock = Lock()
attempts = {}


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    code: str = Field(min_length=1, max_length=128)


def throttle(ip: str, name: str) -> None:
    now = time.monotonic()
    with lock:
        for key, value in list(attempts.items()):
            if now - value[0] > 300:
                attempts.pop(key, None)
        # Rate limits per username and peer.
        for key, limit in ((("name", name.casefold()), 8), (("peer", ip), 35)):
            t, n = attempts.get(key, (now, 0))
            if n >= limit:
                raise HTTPException(status_code=429, detail="יותר מדי ניסיונות כניסה. נסה שוב בעוד חמש דקות.")
            attempts[key] = (t, n + 1)


@sessions_router.post("/login")
def login(data: Login, req: Request, response: Response):
    name = data.username.strip()
    peer = req.client.host if req.client else "unknown"
    throttle(peer, name)
    user = get_by_username(name)
    if not user or not user["active"] or not verify_code(data.code, user["password_hash"]):
        raise HTTPException(status_code=401, detail="שם משתמש או קוד שגויים.")

    token = open_login_session(name, user["password_hash"], req.cookies.get(COOKIE))
    with lock:
        attempts.pop(("name", name.casefold()), None)
        key = ("peer", peer)
        if key in attempts:
            t, n = attempts[key]
            if n <= 1:
                attempts.pop(key, None)
            else:
                attempts[key] = (t, n - 1)

    response.set_cookie(
        COOKIE, token, httponly=True, secure=req.url.scheme == "https",
        samesite="strict", max_age=SESSION_SECONDS, path="/",
    )
    return ok("התחברת בהצלחה.", user={"id": user["id"], "username": user["username"], "role": user["role"]})


@sessions_router.get("/me")
def me(req: Request):
    return {"user": get_session_user(req.cookies.get(COOKIE))}


@sessions_router.post("/logout")
def logout(req: Request, response: Response):
    delete_session(req.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return ok("התנתקת מהמערכת.")


router = sessions_router  # Used by main_app.py (same API paths).
