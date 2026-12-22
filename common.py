from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import uuid4
from fastapi import HTTPException

TYPES = {"pants":"השלמת מכנסיים","tights":"השלמת גרביונים","daily":"ליקוט יומי","melange":"מלאנז׳"}
TYPE_CODES = {"pants":"P","tights":"T","daily":"D","melange":"M"}
CLOSED = ("completed","pallet_full")
STATUSES = ("open","picked","alt_mix","not_found")
MIXES = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
def now():
    return datetime.now(ZoneInfo("Asia/Jerusalem")).isoformat(timespec="seconds")
def uid():
    return str(uuid4())
def ok(message, **data):
    return {"ok":True,"message":message,**data}
class AppError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status=status
def require(value, message, status=404):
    if value is None:
        raise AppError(message,status)
    return value
