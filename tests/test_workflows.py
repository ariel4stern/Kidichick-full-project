"""End-to-end API regression tests using isolated SQLite and synthetic Excel reports."""
import os,tempfile,unittest
from pathlib import Path
from io import BytesIO
from openpyxl import Workbook,load_workbook
from fastapi.testclient import TestClient
import database
from main_app import app
from router_pages.c_router_sessions import attempts

HEADERS={"X-KLC-Request":"1"}
ADMIN="test-admin-code-123"
MIME="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
def book(sheets):
    wb=Workbook();wb.remove(wb.active)
    for name,rows in sheets.items():
        ws=wb.create_sheet(name)
        for row in rows:ws.append(row)
    b=BytesIO();wb.save(b);return b.getvalue()
def upload(c,files):
    return c.post("/api/upload/picking",files=[("files",(name,content,MIME)) for name,content in files],headers=HEADERS)
def loc(c,kind,data):
    return c.post("/api/upload/locations/"+kind,files={"file":("loc.xlsx",data,MIME)},headers=HEADERS)
def post(c,path,body):
    return c.post(path,json=body,headers=HEADERS)
def login(c,name,code):
    r=post(c,"/api/login",{"username":name,"code":code})
    assert r.status_code==200,r.text
    return r.json()["user"]
def make_tights(qty=14,name="T-001"):
    h=["קוד ושם מחסן","קוד פריט","צבע","מידה","כמות לליקוט"]
    return book({"מקור":[h,["39 הרצל","WRONG","שחור","A",999]],"ליקוט":[["כותרת דוח"],h,["36 רמות",name,"שחור","12",qty],["#NAME?","BAD","לבן","10",7],["39 הרצל","T-002","לבן","10",2]]})
def make_pants(model="סלים"):
    return book({"ליקוט":[["קוד ושם מחסן","סוג מכנסיים","צבע","מידה","כמות לליקוט"],["36 רמות",model,"כחול","14",3]]})
def make_daily():
    return book({"ליקוט יומי":[["דגם","מיקס","חנות","כמות"],["DA001","B","36 רמות",2],["DA002",None,"36 רמות",None]]})
def make_melange():
    return book({"דוח":[["קוד ושם מחסן","קוד פריט","צבע","מידה","ליקוט"],["36 רמות","ABC123456XYZ","אפור","8",4]]})

class Workflows(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.original=database.DB_PATH
        database.DB_PATH=Path(self.temp.name)/"klc.db"
        self.old_admin=os.environ.get("KLC_ADMIN_CODE")
        os.environ["KLC_ADMIN_CODE"]=ADMIN
        attempts.clear()
        self.client=TestClient(app);self.client.__enter__()
        self.admin=login(self.client,"admin",ADMIN)
    def tearDown(self):
        self.client.__exit__(None,None,None)
        database.DB_PATH=self.original
        if self.old_admin is None:os.environ.pop("KLC_ADMIN_CODE",None)
        else:os.environ["KLC_ADMIN_CODE"]=self.old_admin
        self.temp.cleanup()
    def worker(self,name="worker"):
        r=post(self.client,"/api/users",{"username":name,"code":"9876","role":"worker"})
        self.assertEqual(r.status_code,200,r.text)
        uid=r.json()["user"]["id"]
        c=TestClient(app)
        login(c,name,"9876")
        return uid,c
    def waves(self):
        return self.client.get("/api/waves").json()
    def test_all_import_formats_exact_sheet_and_merge(self):
        pants=make_pants()
        r=upload(self.client,[("renamed.xlsx",make_tights()),("pants.xlsx",pants),("daily.xlsx",make_daily()),("mel.xlsx",make_melange())])
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["added"],6)
        self.assertEqual(r.json()["created"],5)
        self.assertEqual(r.json()["files"][0]["skipped"],1)
        waves=self.waves()
        self.assertEqual([w["store_number"] for w in waves],[36,36,36,36,39])
        tight=next(w for w in waves if w["source_type"]=="tights" and w["store_number"]==36)
        self.assertEqual(tight["items"][0]["model"],"T-001 שחור")
        self.assertEqual(tight["items"][0]["qty"],14)
        self.assertEqual(tight["wave_no"],"36-T-00001")
        self.assertFalse(any(i["model"].startswith("WRONG") for w in waves for i in w["items"]))
        self.assertEqual(upload(self.client,[("same.xlsx",pants)]).json()["added"],0)
        r=upload(self.client,[("second.xlsx",make_pants("רגיל"))])
        self.assertEqual(r.json()["merged"],1)
        self.assertEqual(len(next(w for w in self.waves() if w["source_type"]=="pants")["items"]),2)
        daily=next(w for w in waves if w["source_type"]=="daily")
        self.assertEqual(next(i for i in daily["items"] if i["model"]=="DA002")["mix"],"A")
        self.assertEqual(next(i for i in daily["items"] if i["model"]=="DA002")["qty"],1)
    def test_locations_before_and_after(self):
        self.assertEqual(loc(self.client,"daily",book({"loc":[["קוד פריט","תאור"],["DA001","A-10"]]})).status_code,200)
        self.assertEqual(upload(self.client,[("day.xlsx",make_daily()),("mel.xlsx",make_melange())]).status_code,200)
        self.assertEqual(loc(self.client,"daily",book({"loc":[["קוד פריט","תאור"],["DA002","A-2"]]})).status_code,200)
        self.assertEqual(loc(self.client,"melange",book({"מקור":[["דגם","מיקום"],["123456","WRONG"]],"מתעדכן קבוע":[["דגם","מיקום"],["123456","B-3"]]})).status_code,200)
        waves=self.waves()
        daily=next(w for w in waves if w["source_type"]=="daily")
        self.assertEqual([i["location"] for i in daily["items"]],["A-2","A-10"])
        self.assertEqual(next(w for w in waves if w["source_type"]=="melange")["items"][0]["location"],"B-3")
    def test_transaction_on_import_error(self):
        bad=book({"ליקוט יומי":[["דגם","מיקס","חנות","כמות"],["A","A","חנות לא ידועה",1]]})
        r=upload(self.client,[("good.xlsx",make_daily()),("bad.xlsx",bad)])
        self.assertEqual(r.status_code,400,r.text)
        self.assertEqual(self.waves(),[])
        self.assertEqual(self.client.get("/api/imports").json(),[])
    def test_permission_completion_and_pallet_continuation(self):
        uid,worker=self.worker("one");uid2,other=self.worker("two")
        upload(self.client,[("daily.xlsx",make_daily())])
        w=self.waves()[0];wid=w["id"]
        self.assertEqual(post(self.client,"/api/assign",{"user_id":uid,"waveId":wid}).status_code,200)
        self.assertEqual(post(self.client,"/api/assign",{"user_id":uid2,"waveId":wid}).status_code,409)
        self.assertEqual(len(worker.get("/api/waves").json()),1)
        self.assertEqual(other.get("/api/waves").json(),[])
        self.assertEqual(worker.get("/api/users").status_code,403)
        self.assertEqual(post(other,"/api/wave/complete",{"waveId":wid}).status_code,403)
        self.assertEqual(post(worker,"/api/wave/complete",{"waveId":wid}).status_code,400)
        self.assertEqual(post(worker,"/api/wave/pallet-full",{"waveId":wid}).status_code,400)
        first=w["items"][0]
        self.assertEqual(post(other,"/api/item/status",{"itemId":first["id"],"status":"picked"}).status_code,403)
        self.assertEqual(post(worker,"/api/item/status",{"itemId":first["id"],"status":"alt_mix"}).status_code,400)
        self.assertEqual(post(worker,"/api/item/status",{"itemId":first["id"],"status":"alt_mix","actualMix":"C"}).status_code,200)
        r=post(worker,"/api/wave/pallet-full",{"waveId":wid})
        self.assertEqual(r.status_code,200,r.text)
        new_id=r.json()["newWaveId"]
        old,new=self.waves()
        self.assertEqual(old["status"],"pallet_full")
        self.assertEqual(new["id"],new_id)
        self.assertEqual(new["parent_wave_no"],w["wave_no"])
        self.assertEqual(len(new["items"]),1)
        self.assertEqual(new["items"][0]["id"],w["items"][1]["id"])
        self.assertEqual(post(worker,"/api/item/status",{"itemId":first["id"],"status":"open"}).status_code,409)
        self.assertEqual(post(worker,"/api/item/status",{"itemId":new["items"][0]["id"],"status":"not_found"}).status_code,200)
        self.assertEqual(post(worker,"/api/wave/complete",{"waveId":new_id}).status_code,200)
        self.assertEqual(worker.get("/api/waves").json(),[])
        imported=self.client.get("/api/imports").json()[0]
        self.assertEqual(imported["percent"],100)
        self.assertTrue(imported["completed"])
        self.assertEqual(self.client.get("/api/analytics?status=not_found").json()[0]["picked_qty"],0)
        # New content gets a new wave, never merges into a closed wave.
        self.assertEqual(upload(self.client,[("another.xlsx",book({"ליקוט יומי":[["DA003","A","36 רמות",2]]}))]).json()["created"],1)
        self.assertEqual(self.waves()[-1]["wave_no"],"36-D-00003")
    def test_barcode_and_correction_quantity(self):
        uid,worker=self.worker()
        upload(self.client,[("tights.xlsx",make_tights())])
        w=self.waves()[0];i=w["items"][0]
        post(self.client,"/api/assign",{"user_id":uid,"waveId":w["id"]})
        self.assertEqual(post(worker,"/api/item/status",{"itemId":i["id"],"status":"picked"}).status_code,400)
        r=post(worker,"/api/item/status",{"itemId":i["id"],"status":"picked","barcode":"001234567890123"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["item"]["picked_qty"],14)
        self.assertEqual(r.json()["item"]["picked_model"],"001234567890123")
        self.assertEqual(post(worker,"/api/item/status",{"itemId":i["id"],"status":"open"}).json()["item"]["picked_model"],None)
        self.assertEqual(post(worker,"/api/item/status",{"itemId":i["id"],"status":"picked","barcode":"123456789","pickedQty":13}).status_code,200)
        self.assertEqual(post(worker,"/api/wave/complete",{"waveId":w["id"]}).status_code,200)
        r=post(self.client,"/api/item/admin-correction-v28",{"itemId":i["id"],"status":"not_found","barcode":"123","pickedQty":13})
        self.assertEqual(r.status_code,200,r.text)
        self.assertIsNone(r.json()["item"]["picked_model"])
        self.assertEqual(r.json()["item"]["picked_qty"],0)
        self.assertEqual(post(self.client,"/api/item/admin-correction-v28",{"itemId":i["id"],"status":"picked","barcode":"000123","pickedQty":12}).status_code,200)
        out=self.client.get("/api/analytics/export?kind=tights")
        self.assertEqual(out.status_code,200)
        rows=list(load_workbook(BytesIO(out.content)).active.values)
        self.assertTrue(any("000123" in row for row in rows))
    def test_users_and_import_deletion(self):
        uid,worker=self.worker()
        self.assertNotIn("password_hash",self.client.get("/api/users").json()[0])
        upload(self.client,[("pants.xlsx",make_pants())])
        w=self.waves()[0]
        post(self.client,"/api/assign",{"user_id":uid,"waveId":w["id"]})
        r=self.client.patch("/api/users/"+str(uid),json={"active":False},headers=HEADERS)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(worker.get("/api/waves").status_code,401)
        self.assertIsNone(self.waves()[0]["assigned_to"])
        im=self.client.get("/api/imports").json()[0]
        self.assertEqual(self.client.delete("/api/imports/"+im["id"],headers=HEADERS).status_code,200)
        self.assertEqual(self.waves(),[])
    def test_backup_restore_and_validation(self):
        upload(self.client,[("daily.xlsx",make_daily())])
        backup=self.client.get("/api/backup").json()
        self.assertEqual(backup["version"],"KLC-Python-1")
        self.assertNotIn("sessions",backup)
        self.assertEqual(post(self.client,"/api/restore",{"data":backup,"overwrite":False}).status_code,400)
        bad={**backup,"wave_items":[{**backup["wave_items"][0],"wave_id":"absent"}]}
        self.assertEqual(post(self.client,"/api/restore",{"data":bad,"overwrite":True}).status_code,409)
        self.assertEqual(len(self.waves()[0]["items"]),2)
        self.assertEqual(post(self.client,"/api/restore",{"data":backup,"overwrite":True}).status_code,200)
        self.assertEqual(self.client.get("/api/waves").status_code,401)
        login(self.client,"admin",ADMIN)
        self.assertEqual(len(self.waves()),1)
    def test_http_guards_and_pages(self):
        self.assertEqual(self.client.post("/api/users",json={"username":"x","code":"1234","role":"worker"}).status_code,403)
        self.assertEqual(TestClient(app).get("/api/waves").status_code,401)
        for path in ("/","/admin","/mobile","/static/common.js","/static/style.css"):
            self.assertEqual(self.client.get(path).status_code,200)
        self.assertEqual(self.client.get("/.env").status_code,404)
        self.assertEqual(self.client.get("/klc.db").status_code,404)

if __name__=="__main__":unittest.main()
