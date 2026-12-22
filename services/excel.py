"""Read cached values from Excel reports using exact source sheets."""
from io import BytesIO
from zipfile import ZipFile, BadZipFile
from openpyxl import load_workbook
from common import AppError
import math
import re

MAX_FILE_BYTES=20*1024*1024
MAX_EXPANDED_BYTES=150*1024*1024
MAX_ROWS=150_000
def clean(v):
    if v is None:return ""
    if isinstance(v,float) and v.is_integer():return str(int(v))
    return str(v).strip()
def norm(v):
    return " ".join(re.sub(r'[\ufeff\u200e\u200f"׳״\']',"",clean(v)).split())
def valid(v):
    v=clean(v)
    return bool(v) and v.upper() not in ("#NAME?","#REF!","#VALUE!","#N/A","#DIV/0!","#NUM!","#NULL!","#SPILL!","#CALC!")
def quantity(v, *, filename="", model="", store=""):
    """KLC v2.9.2 compatibility: nonnumeric, missing and nonpositive -> 1.

    Picking units in the Python application must be positive integers.
    Permit small floating-point calculation artifacts near whole numbers,
    but never silently change a genuinely fractional positive quantity.
    """
    if not valid(v):
        return 1
    try:
        n = float(clean(v).replace(",", ".", 1))
    except (ValueError, OverflowError):
        return 1
    if not math.isfinite(n) or n <= 0:
        return 1

    nearest = round(n)
    if 1 <= nearest <= 1_000_000 and math.isclose(
        n, nearest, rel_tol=0.0, abs_tol=1e-8
    ):
        return nearest

    context = " | ".join(x for x in (
        filename, f"דגם: {model}" if model else "",
        f"חנות: {store}" if store else "",
    ) if x)
    reason = "כמות הליקוט חייבת להיות מספר שלם בין 1 ל-1,000,000"
    raise AppError(
        f"{context + ' | ' if context else ''}{reason}. הערך בדוח: {clean(v)}"
    )


def daily_header(row, first_row=False):
    """Do not import column labels as products, even for a repeated header."""
    model, mix, store, qty = (norm(v) for v in row)
    model_header = model in ("דגם", "קוד פריט", "מספר דגם", "דגם פריט")
    store_header = store in ("חנות", "שם חנות", "מספר חנות", "קוד חנות",
                             "מחסן", "קוד מחסן", "קוד ושם מחסן")
    mix_header = mix in ("מיקס", "מידה", "מיקס / מידה", "מיקס/מידה")
    qty_header = qty in ("כמות", "כמות לליקוט", "כמות ליקוט",
                         "כמות מומלצת", "ליקוט")
    # The Node version also skipped first lines containing report headers.
    return (model_header and (store_header or mix_header or qty_header)
            or store_header and (mix_header or qty_header)
            or first_row and (model_header or (qty_header and store_header)))
def open_book(data,filename):
    if not filename.lower().endswith((".xlsx",".xlsm")):
        raise AppError(f"{filename}: יש להשתמש בקובץ Excel מסוג xlsx או xlsm.")
    if not data or len(data)>MAX_FILE_BYTES: raise AppError(f"{filename}: קובץ ריק או גדול מדי (20MB).")
    try:
        with ZipFile(BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>MAX_EXPANDED_BYTES: raise AppError("קובץ Excel גדול מדי לאחר חילוץ.")
        return load_workbook(BytesIO(data),read_only=True,data_only=True)
    except AppError: raise
    except Exception as e: raise AppError(f"{filename}: לא ניתן לקרוא את קובץ Excel. יש לשמור אותו מחדש בפורמט xlsx.") from e
def sheet_rows(sheet):
    for index,row in enumerate(sheet.iter_rows(values_only=True)):
        if index>=MAX_ROWS: raise AppError("יותר מדי שורות בקובץ Excel.")
        yield list(row)
def header_rows(wb, required, sheets, limit=40):
    want={norm(x) for x in required}
    for name in sheets:
        if name not in wb.sheetnames: continue
        iterator=sheet_rows(wb[name])
        for i,row in enumerate(iterator):
            if i>=limit: break
            headers=[norm(x) for x in row]
            if want.issubset(headers):
                return ({h:row[c] if c<len(row) else None for c,h in enumerate(headers) if h} for row in iterator)
    return None
def field(row,*names):
    for name in names:
        v=row.get(norm(name))
        if valid(v): return clean(v)
    return ""
def pick_type(wb, filename):
    # Exact "ליקוט" worksheet and header structure take precedence, as in v2.9.2.
    if header_rows(wb,["קוד ושם מחסן","קוד פריט","צבע","מידה","כמות לליקוט"],["ליקוט"],20) is not None:return "tights"
    if header_rows(wb,["קוד ושם מחסן","סוג מכנסיים","צבע"],["ליקוט"],20) is not None:return "pants"
    if "ליקוט יומי" in wb.sheetnames:return "daily"
    if header_rows(wb,["קוד ושם מחסן","קוד פריט","ליקוט"],wb.sheetnames) is not None:return "melange"
    raise AppError(f"{filename}: לא זוהה מבנה של דוח ליקוט. בדוק את שם הגיליון והכותרות.")
def parse_picking(data,filename):
    wb=open_book(data,filename)
    try:
        kind=pick_type(wb,filename)
        rows=[]; skipped=0
        if kind=="daily":
            for i,r in enumerate(sheet_rows(wb["ליקוט יומי"])):
                r=(r+[None]*4)[:4]
                if not any(valid(v) for v in r):continue
                if daily_header(r, first_row=i==0):continue
                model,mix,store,qty=r
                if not valid(model) or not valid(store): skipped+=1;continue
                rows.append(dict(model=clean(model),mix=clean(mix) if valid(mix) else "A",store=clean(store),qty=quantity(qty, filename=filename, model=clean(model), store=clean(store))))
        else:
            req={"pants":["קוד ושם מחסן","סוג מכנסיים","צבע"],"tights":["קוד ושם מחסן","קוד פריט","צבע","מידה","כמות לליקוט"],"melange":["קוד ושם מחסן","קוד פריט","ליקוט"]}[kind]
            records=header_rows(wb,req,wb.sheetnames if kind=="melange" else ["ליקוט"],40 if kind=="melange" else 20)
            if records is None: raise AppError("כותרות הדוח אינן מתאימות.")
            for r in records:
                if not any(clean(v) for v in r.values()):continue
                store=field(r,"קוד ושם מחסן")
                item=field(r,"סוג מכנסיים" if kind=="pants" else "קוד פריט")
                if not store or not item:skipped+=1;continue
                color=field(r,"צבע"); size=field(r,"מידה")
                if kind=="melange":
                    model=item;mix="-".join(v for v in (color,size) if v) or "A";q=r.get(norm("ליקוט"))
                else:
                    model=" ".join(v for v in (item,color) if v);mix=size or "A"
                    q=r.get(norm("כמות לליקוט"))
                    if kind=="pants" and not valid(q):q=r.get(norm("כמות"))
                rows.append(dict(store=store,model=model,mix=mix,qty=quantity(q, filename=filename, model=model, store=store)))
        if not rows:raise AppError(f"{filename}: אין שורות ליקוט תקינות.")
        return kind,rows,skipped
    finally:wb.close()
def parse_locations(data,filename,kind):
    wb=open_book(data,filename)
    try:
        if kind=="melange":
            rows=header_rows(wb,["דגם","מיקום"],["מתעדכן קבוע"])
        elif kind=="daily":
            rows=None
            for desc in ("תאור","תיאור","מיקום","תא אחסון"):
                rows=header_rows(wb,["קוד פריט",desc],wb.sheetnames)
                if rows is not None:break
        else:raise AppError("סוג מיקומים לא חוקי.")
        if rows is None:raise AppError("גיליון או כותרות מיקומים לא מתאימים.")
        result={}
        for r in rows:
            m=field(r,"דגם" if kind=="melange" else "קוד פריט")
            l=field(r,"מיקום","תאור","תיאור","תא אחסון")
            if m and l:
                if m in result and result[m]!=l:raise AppError(f"מיקומים סותרים לפריט {m}; יש לתקן את הקובץ.")
                result[m]=l
        if not result:raise AppError("לא נמצאו מיקומים תקינים.")
        return list(result.items())
    finally:wb.close()
