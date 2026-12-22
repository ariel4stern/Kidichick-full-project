from fastapi import APIRouter, Depends
from dal_pages.f_dal_counters import get_counters
from .dependencies import admin_user

counters_router = APIRouter(prefix="/api/counters", tags=["counters"], dependencies=[Depends(admin_user)])


@counters_router.get("")
def list_counters():
    return get_counters()

# Counters are updated only within wave-creation transactions; no unsafe manual reset.


router = counters_router  # Used by main_app.py (same API paths).
