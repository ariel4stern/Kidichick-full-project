"""KLC entry point: FastAPI, SQLite, HTML and an optional ngrok public tunnel.

Run python main_app.py from PyCharm or the terminal. Configuration is local .env.
"""
import os
import sqlite3
import logging
from pathlib import Path
from contextlib import asynccontextmanager
from dotenv import load_dotenv
BASE_DIR=Path(__file__).resolve().parent
load_dotenv(BASE_DIR/".env")
import uvicorn
from fastapi import FastAPI,Request,HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse,JSONResponse
from fastapi.staticfiles import StaticFiles
from common import AppError
from database import initialize_database
import database
from router_pages import a_router_stores,b_router_users,c_router_sessions,d_router_imports,e_router_locations,f_router_counters,g_router_waves,h_router_wave_items,backup_router

logger=logging.getLogger("klc")
@asynccontextmanager
async def lifespan(app):
    initialize_database()
    print(f"KLC | מסד הנתונים: {database.DB_PATH}",flush=True)
    yield
app=FastAPI(title="KLC • Kidichic Logistics Center",version="3.4-python",lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)

# Use one response shape for user-facing success and failure messages.
@app.exception_handler(AppError)
async def app_error(request,exc):
    return JSONResponse({"ok":False,"message":str(exc),"error":str(exc)},status_code=exc.status)
@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    fields={"username":"שם משתמש","code":"קוד כניסה","role":"תפקיד","store_number":"מספר חנות","store_name":"שם חנות","store_area":"אזור","pickedQty":"כמות ליקוט","status":"סטטוס","actualMix":"מיקס","user_id":"עובד","waveIds":"גלים","files":"קבצים"}
    names=list(dict.fromkeys(fields.get(str(e["loc"][-1]),str(e["loc"][-1])) for e in exc.errors()))
    msg="יש לבדוק את השדות: "+", ".join(names)
    return JSONResponse({"ok":False,"message":msg,"error":msg},status_code=422)
@app.exception_handler(sqlite3.IntegrityError)
async def integrity_error(request,exc):
    msg="הפעולה מתנגשת בנתון קיים או ברשומה מקושרת. לא נשמרו שינויים."
    return JSONResponse({"ok":False,"message":msg,"error":msg},status_code=409)
@app.exception_handler(HTTPException)
async def http_error(request,exc):
    msg=str(exc.detail)
    return JSONResponse({"ok":False,"message":msg,"error":msg},status_code=exc.status_code)
@app.exception_handler(Exception)
async def unexpected_error(request,exc):
    logger.exception("Unexpected KLC error",exc_info=exc)
    msg="אירעה שגיאה בביצוע הפעולה. יש לבדוק את הודעות השרת; הפעולה לא אושרה."
    return JSONResponse({"ok":False,"message":msg,"error":msg},status_code=500)

@app.middleware("http")
async def protect_requests(request:Request,call_next):
    # A custom header plus SameSite cookies prevents normal cross-origin form requests.
    if request.url.path.startswith("/api/") and request.method not in ("GET","HEAD","OPTIONS"):
        if request.headers.get("X-KLC-Request")!="1":
            return JSONResponse({"ok":False,"error":"בקשה לא מורשית.","message":"בקשה לא מורשית."},status_code=403)
        limit=70*1024*1024
        length=request.headers.get("content-length")
        if length:
            try:
                if int(length)>limit: return JSONResponse({"ok":False,"error":"הבקשה גדולה מדי.","message":"הבקשה גדולה מדי."},status_code=413)
            except ValueError:return JSONResponse({"ok":False,"error":"בקשה לא תקינה."},status_code=400)
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["Cache-Control"]="no-store"
    response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return response

for module in (a_router_stores,b_router_users,c_router_sessions,d_router_imports,e_router_locations,f_router_counters,g_router_waves,h_router_wave_items,backup_router):
    app.include_router(module.router)
app.mount("/static",StaticFiles(directory=BASE_DIR/"static"),name="static")
@app.get("/",include_in_schema=False)
def home():return FileResponse(BASE_DIR/"templates"/"desktop_screen.html")
@app.get("/admin",include_in_schema=False)
def desktop():return FileResponse(BASE_DIR/"templates"/"desktop_screen.html")
@app.get("/mobile",include_in_schema=False)
def mobile():return FileResponse(BASE_DIR/"templates"/"mobile_screen.html")

def start_ngrok(port):
    token=os.getenv("NGROK_AUTHTOKEN","").strip()
    if not token:
        print("NGROK_AUTHTOKEN לא הוגדר – הרצה מקומית בלבד.",flush=True);return None
    try:
        from pyngrok import ngrok
        from pyngrok.conf import PyngrokConfig
        domain=os.getenv("NGROK_DOMAIN","").strip().removeprefix("https://").removeprefix("http://").strip("/")
        options={"url":f"https://{domain}"} if domain else {}
        config=PyngrokConfig(auth_token=token)
        tunnel=ngrok.connect(port,"http",pyngrok_config=config,**options)
        public_url=tunnel.public_url
        if not public_url.startswith("https://"):
            ngrok.disconnect(public_url,pyngrok_config=config)
            print("ngrok לא סיפק קישור HTTPS; הרצה מקומית בלבד.",flush=True);return None
        return public_url,config
    except Exception:
        # Never log a token or exception body which might contain it.
        print("פתיחת ngrok נכשלה. בדוק את הטוקן, החיבור והדומיין; האתר יופעל מקומית.",flush=True)
        return None

def main():
    import sys
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8",errors="replace")
    host=os.getenv("HOST","127.0.0.1");port=int(os.getenv("PORT","8001"))
    # Initialize before public tunnel so the database and admin credentials exist.
    initialize_database()
    public=start_ngrok(port)
    print("="*65,flush=True)
    print(f"Local : http://localhost:{port}",flush=True)
    print(f"Admin : http://localhost:{port}/admin",flush=True)
    print(f"Mobile: http://localhost:{port}/mobile",flush=True)
    if public:
        print(f"Public admin : {public[0]}/admin\nPublic mobile: {public[0]}/mobile",flush=True)
    try:
        # Trust X-Forwarded-Proto from local ngrok agent only.
        uvicorn.run(app,host=host,port=port,proxy_headers=True,forwarded_allow_ips="127.0.0.1")
    finally:
        if public:
            try:
                from pyngrok import ngrok
                ngrok.disconnect(public[0],pyngrok_config=public[1]);ngrok.kill(pyngrok_config=public[1])
            except Exception:pass
if __name__=="__main__":main()
