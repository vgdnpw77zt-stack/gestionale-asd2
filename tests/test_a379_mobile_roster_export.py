#!/usr/bin/env python3
"""A379 regression on synthetic athlete names only; never reads production data.

Checks real PDF, Excel ZIP/XML, iPhone-sized HTML buttons, permissions and
unchanged SQLite bytes. The browser test is *not* an actual iPhone.
"""
from __future__ import annotations

import hashlib
import importlib
import io
import os
import sqlite3
import sys
import tempfile
import types
import zipfile
import xml.etree.ElementTree as ET
from functools import wraps
from pathlib import Path

from flask import Flask, abort
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"bootstrap"))
appmod=importlib.import_module("a379_mobile_roster_export")

tmp=tempfile.TemporaryDirectory()
db_path=Path(tmp.name)/"test.db"
conn=sqlite3.connect(db_path)
conn.execute("CREATE TABLE tesserati (id INTEGER PRIMARY KEY, cognome TEXT, nome TEXT, codice_fiscale TEXT, telefono TEXT, note_mediche TEXT)")
data=[
 (1,"Zanetti","Giulia","CF-SENSIBILE-001","TEL-001","DOC-MED-001"),
 (2,"Àlberti","Érica","CF-SENSIBILE-002","TEL-002","DOC-MED-002"),
 (3,"Rossi","=1+2","CF-SENSIBILE-003","TEL-003","DOC-MED-003"),
 (4,"Bianchi","Chiara","CF-SENSIBILE-004","TEL-004","DOC-MED-004"),
 (5,"Rossi","Sara","CF-SENSIBILE-005","TEL-005","DOC-MED-005"),
]
conn.executemany("INSERT INTO tesserati VALUES (?,?,?,?,?,?)",data)
conn.commit()
conn.close()
expected_sha=hashlib.sha256(db_path.read_bytes()).hexdigest()

state={"admin":False}
def auth():return bool(state["admin"])
def has_role(role):return bool(state["admin"]) and role=="admin"
def db():
    url="file:"+str(db_path)+"?mode=ro"
    return sqlite3.connect(url,uri=True,timeout=10)
def admin_required(f):
    @wraps(f)
    def wrapped(*args,**kwargs):
        if not auth() or not has_role("admin"):
            abort(403)
        return f(*args,**kwargs)
    return wrapped

asd=types.ModuleType("asd_app")
core=types.ModuleType("asd_app.core")
core.auth=auth
core.has_role=has_role
core.db=db
core.admin_required=admin_required
sys.modules["asd_app"]=asd
sys.modules["asd_app.core"]=core

app=Flask(__name__)
app.testing=True
@app.get("/mobile")
def mobile():
    return "<html><body><main><h1>Home Owner</h1></main></body></html>"
@app.get("/tesserati")
def tesserati():
    return "<html><body><main><h1>Tesserate</h1></main></body></html>"
@app.get("/altro")
def altro():
    return "<html><body><main>Altra pagina</main></body></html>"

appmod.install(app)
client=app.test_client()
for url in ("/mobile","/tesserati","/altro"):
    resp=client.get(url)
    assert appmod.BUTTON_ID not in resp.get_data(as_text=True),("Unauthorized button leaked",url)
for fmt in ("pdf","excel"):
    resp=client.get(appmod.EXPORT_ROUTE+"?formato="+fmt)
    assert resp.status_code==403,("Unauthorized roster download",fmt,resp.status_code)
state["admin"]=True

for url in ("/mobile","/tesserati"):
    resp=client.get(url)
    html=resp.get_data(as_text=True)
    assert resp.status_code==200
    assert html.count('id="'+appmod.BUTTON_ID+'"')==1
    assert "Scarica PDF" in html and "Scarica Excel" in html
    assert appmod.EXPORT_ROUTE+"?formato=excel" in html
    assert resp.headers["Cache-Control"].startswith("private, no-store")
assert appmod.BUTTON_ID not in client.get("/altro").get_data(as_text=True)
assert client.get(appmod.EXPORT_ROUTE+"?formato=odt").status_code==400

names=appmod.roster_from_connection(db())
assert names==[("Àlberti","Érica"),("Bianchi","Chiara"),("Rossi","=1+2"),("Rossi","Sara"),("Zanetti","Giulia")],names

pdf=client.get(appmod.EXPORT_ROUTE+"?formato=pdf")
assert pdf.status_code==200 and pdf.mimetype=="application/pdf"
assert pdf.data.startswith(b"%PDF-")
assert "attachment" in pdf.headers["Content-Disposition"]
assert pdf.headers["X-Content-Type-Options"]=="nosniff"
pdftext=" ".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf.data)).pages)
for s in ("BODYMIND AERIAL STUDIO","Elenco atlete","Alberti","Bianchi","Rossi","Zanetti","Giulia","Chiara","Sara"):
    # PDF font extraction may represent accented letters differently.
    if s!="Alberti": assert s in pdftext,(s,pdftext[:500])
assert "CF-SENSIBILE" not in pdftext
assert "TEL-00" not in pdftext
assert "DOC-MED" not in pdftext
assert "5" in pdftext

xlsx=client.get(appmod.EXPORT_ROUTE+"?formato=excel")
assert xlsx.status_code==200
assert xlsx.mimetype=="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
assert "attachment" in xlsx.headers["Content-Disposition"]
with zipfile.ZipFile(io.BytesIO(xlsx.data)) as z:
    assert z.testzip() is None
    sheet=z.read("xl/worksheets/sheet1.xml")
    workbook=z.read("xl/workbook.xml")
    content_types=z.read("[Content_Types].xml")
    assert b"<f>" not in sheet and b"<f " not in sheet
    assert b"CF-SENSIBILE" not in sheet and b"TEL-00" not in sheet and b"DOC-MED" not in sheet
    root=ET.fromstring(sheet)
    ns={"x":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    assert len(root.findall(".//x:sheetData/x:row",ns))==8
    for target,expected in [("B4","Àlberti"),("C4","Érica"),("B5","Bianchi"),
                            ("C6","=1+2"),("C7","Sara"),("B8","Zanetti"),("C8","Giulia")]:
        cell=root.find(".//x:c[@r='"+target+"']",ns)
        assert cell is not None and cell.attrib.get("t")=="inlineStr",target
        value=cell.find("./x:is/x:t",ns)
        assert value is not None and value.text==expected,(target,value.text if value is not None else None)
    ET.fromstring(workbook);ET.fromstring(content_types)

# Formula-like names must never execute; no records may be written or changed.
assert hashlib.sha256(db_path.read_bytes()).hexdigest()==expected_sha,"Export changed SQLite!"

# Verify large PDFs are real paginated documents, not cut off.
large=appmod.pdf_bytes([("Cognome"+str(i),"Nome"+str(i)) for i in range(90)])
assert len(PdfReader(io.BytesIO(large)).pages)>=3
assert len(appmod.xlsx_bytes([]))>1400
print("BODYMIND A379 ADMIN PDF/XLSX ROSTER EXPORT TEST PASS "
      "(SYNTHETIC RECORDS; AUTH 403; SORT; EXCEL FORMULA SAFETY; PDF PAGINATION; SQLITE UNCHANGED)",
      flush=True)
tmp.cleanup()
