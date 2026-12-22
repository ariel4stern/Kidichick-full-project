from fastapi import Request, Depends, HTTPException
from dal_pages.c_dal_sessions import get_session_user

COOKIE = "klc_session"


def current_user(request: Request):
    user = get_session_user(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(status_code=401, detail="נדרשת כניסה למערכת.")
    return user


def admin_user(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="פעולה זו מותרת למנהל בלבד.")
    return user
