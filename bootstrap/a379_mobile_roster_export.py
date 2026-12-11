"""A379 BodyMind: minimal mobile roster download (PDF / Excel), READ ONLY.

Exports only surname and given name from the existing tesserati table.
No migration, DB update, consent change, payment/document query or new uploads.
Routes are protected by original BodyMind @admin_required AND admin role check.
"""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from datetime import date
from functools import lru_cache
from html import escape
from xml.sax.saxutils import escape as xml_escape

from flask import abort, make_response, request

EXPORT_ROUTE = "/tesserati/scarica-elenco"
BUTTON_ID = "bm379-mobile-roster-export"
BUTTON_PAGES = frozenset({"/tesserati", "/anagrafica", "/anagrafiche", "/atlete", "/mobile"})


def _clean(value):
    """Keep actual name text, never allow control characters into PDF or Office XML."""
    s = str(value or "")
    s = "".join(" " if unicodedata.category(c).startswith("C") else c for c in s)
    return " ".join(s.split()).strip()


def _sortkey(value):
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(x for x in normalized if not unicodedata.combining(x)).casefold()


def roster_from_connection(conn):
    """Read only the existing roster; every existing record appears exactly once."""
    conn.execute("PRAGMA query_only=ON")
    rows = conn.execute('SELECT cognome, nome FROM tesserati').fetchall()
    result = [(_clean(r[0]), _clean(r[1])) for r in rows]
    return sorted(result, key=lambda x: (_sortkey(x[0]), _sortkey(x[1]), x[0], x[1]))


def _pdf_font():
    """DejaVu is installed in the original application Docker image."""
    from pathlib import Path
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    name = "BodyMind379DejaVu"
    if name not in pdfmetrics.getRegisteredFontNames():
        path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
        if path.is_file():
            pdfmetrics.registerFont(TTFont(name, str(path)))
    return name if name in pdfmetrics.getRegisteredFontNames() else "Helvetica"


def _fit_pdf_text(text, font, max_width, size=9.7):
    from reportlab.pdfbase import pdfmetrics
    if pdfmetrics.stringWidth(text, font, size) <= max_width:
        return text
    # Long names are displayed with a visible ellipsis, not silently deleted.
    shortened = text
    while shortened and pdfmetrics.stringWidth(shortened + "...", font, size) > max_width:
        shortened = shortened[:-1]
    return shortened + "..."


def pdf_bytes(rows):
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4

    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=A4, pageCompression=1)
    pdf.setTitle("BodyMind - Elenco atlete")
    font = _pdf_font()
    width, height = A4
    page_num = 0

    def page_header():
        nonlocal page_num
        page_num += 1
        pdf.setFillColorRGB(.09, .18, .27)
        pdf.rect(0, height - 108, width, 108, fill=1, stroke=0)
        pdf.setFillColorRGB(.97, .94, .90)
        pdf.setFont(font, 11)
        pdf.drawString(43, height - 43, "BODYMIND AERIAL STUDIO")
        pdf.setFont(font, 18)
        pdf.drawString(43, height - 75, "Elenco atlete")
        pdf.setFillColorRGB(.18, .23, .28)
        pdf.setFont(font, 9.5)
        pdf.drawString(43, height - 130, f"Totale nominativi: {len(rows)}")
        pdf.setFillColorRGB(.12, .18, .23)
        pdf.rect(43, height - 168, width - 86, 26, fill=1, stroke=0)
        pdf.setFillColorRGB(1, 1, 1)
        pdf.setFont(font, 9.5)
        pdf.drawString(54, height - 158, "N.")
        pdf.drawString(90, height - 158, "Cognome")
        pdf.drawString(304, height - 158, "Nome")
        pdf.setFillColorRGB(.20, .22, .25)
        return height - 189

    y = page_header()
    for i, (last, first) in enumerate(rows, 1):
        if y < 54:
            pdf.setFillColorRGB(.44, .47, .51)
            pdf.setFont(font, 8)
            pdf.drawRightString(width - 43, 29, f"Pagina {page_num}")
            pdf.showPage()
            y = page_header()
        if i % 2 == 0:
            pdf.setFillColorRGB(.97, .97, .97)
            pdf.rect(43, y - 5, width - 86, 23, fill=1, stroke=0)
        pdf.setFillColorRGB(.18, .22, .27)
        pdf.setFont(font, 9.7)
        pdf.drawString(54, y + 3, str(i))
        pdf.drawString(90, y + 3, _fit_pdf_text(last, font, 201))
        pdf.drawString(304, y + 3, _fit_pdf_text(first, font, 240))
        y -= 24

    pdf.setFillColorRGB(.44, .47, .51)
    pdf.setFont(font, 8)
    pdf.drawRightString(width - 43, 29, f"Pagina {page_num}")
    pdf.save()
    return stream.getvalue()


def _xml_text(s):
    # XML 1.0 disallows control and surrogate codepoints.
    valid = "".join(ch for ch in str(s) if (ord(ch) in (9, 10, 13) or
                     0x20 <= ord(ch) <= 0xD7FF or
                     0xE000 <= ord(ch) <= 0xFFFD or
                     0x10000 <= ord(ch) <= 0x10FFFF))
    return xml_escape(valid, {'"': '&quot;', "'": '&apos;'})


def _cell(col, row, value, style=0, numeric=False):
    pos = f"{col}{row}"
    sf = f' s="{style}"' if style else ""
    if numeric:
        return f'<c r="{pos}"{sf}><v>{int(value)}</v></c>'
    return (f'<c r="{pos}" t="inlineStr"{sf}><is><t xml:space="preserve">'
            f'{_xml_text(value)}</t></is></c>')


def xlsx_bytes(rows):
    """Small valid XLSX using stdlib ZIP/XML, no new runtime packages needed.

    All names are literal inline strings, so an entered name beginning with
    '=','+','-' or '@' is NOT interpreted as an Excel formula.
    """
    header = (
        '<row r="1" ht="32" customHeight="1">' + _cell("A", 1, "BODYMIND · ELENCO ATLETE", 1) + '</row>'
        '<row r="2">' + _cell("A", 2, "Totale nominativi") +
        _cell("B", 2, len(rows), numeric=True) + '</row>'
        '<row r="3" ht="25" customHeight="1">' +
        _cell("A", 3, "N.", 1) + _cell("B", 3, "Cognome", 1) + _cell("C", 3, "Nome", 1) +
        '</row>'
    )
    body = []
    for idx, (last, first) in enumerate(rows, 1):
        i = idx + 3
        body.append(f'<row r="{i}">' +
                    _cell("A", i, idx, numeric=True) +
                    _cell("B", i, last) +
                    _cell("C", i, first) + "</row>")
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="3" topLeftCell="A4" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="19"/>'
        '<cols><col min="1" max="1" width="7" customWidth="1"/>'
        '<col min="2" max="2" width="33" customWidth="1"/>'
        '<col min="3" max="3" width="33" customWidth="1"/></cols>'
        '<sheetData>' + header + "".join(body) + '</sheetData>'
        '<autoFilter ref="A3:C' + str(max(3, len(rows) + 3)) + '"/>'
        '</worksheet>'
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="11"/><name val="Aptos"/></font>'
        '<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Aptos"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF183448"/>'
        '<bgColor indexed="64"/></patternFill></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>'
        '</styleSheet>'
    )
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>')
        z.writestr("_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>')
        z.writestr("xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Atlete" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '</Relationships>')
        z.writestr("xl/styles.xml", styles.encode('utf-8'))
        z.writestr("xl/worksheets/sheet1.xml", sheet.encode('utf-8'))
    return data.getvalue()


def export_buttons():
    return (
        '<section id="' + BUTTON_ID + '" aria-label="Scarica elenco atlete" '
        'style="box-sizing:border-box;max-width:820px;margin:18px auto 28px;'
        'padding:17px;border-radius:16px;border:1px solid #6f91a4;'
        'background:#172f43;color:#faf6f0;box-shadow:0 6px 21px rgba(0,0,0,.11)">'
        '<div style="font-size:18px;font-weight:800">Scarica elenco atlete</div>'
        '<p style="font-size:13px;margin:6px 0 14px;color:#d9e8ef">'
        'Solo cognome e nome, in ordine alfabetico. Nessun altro dato.</p>'
        '<nav style="display:flex;flex-wrap:wrap;gap:10px" aria-label="Formati di esportazione">'
        '<a href="' + EXPORT_ROUTE + '?formato=pdf" download="bodymind_elenco_atlete.pdf" '
        'style="display:inline-flex;align-items:center;justify-content:center;min-height:48px;'
        'padding:10px 19px;border-radius:11px;background:#f3e8da;'
        'color:#10283b;font-weight:800;text-decoration:none">Scarica PDF</a>'
        '<a href="' + EXPORT_ROUTE + '?formato=excel" download="bodymind_elenco_atlete.xlsx" '
        'style="display:inline-flex;align-items:center;justify-content:center;min-height:48px;'
        'padding:10px 19px;border-radius:11px;border:1px solid #c3d6e0;'
        'color:#fff;font-weight:800;text-decoration:none">Scarica Excel</a>'
        '</nav></section>'
    )


def inject_export_buttons(page):
    if BUTTON_ID in page:
        return page
    end = list(re.finditer(r"</main\s*>", page, re.IGNORECASE))
    body = list(re.finditer(r"</body\s*>", page, re.IGNORECASE))
    if not body:
        return page  # Unknown layout: never corrupt the original HTML.
    position = end[-1].start() if end else body[-1].start()
    return page[:position] + export_buttons() + page[position:]


def install(app):
    from asd_app.core import admin_required, auth, has_role, db

    @app.get(EXPORT_ROUTE, endpoint="bm379_roster_export")
    @admin_required
    def roster_export():
        if not auth() or not has_role("admin"):
            abort(403)
        fmt = request.args.get("formato", "pdf").lower()
        if fmt not in ("pdf", "excel"):
            abort(400)
        conn = None
        try:
            conn = db()
            rows = roster_from_connection(conn)
        except Exception as exc:
            # No personal names or record contents in the logs.
            print("BODYMIND A379 ROSTER EXPORT UNAVAILABLE " + type(exc).__name__, flush=True)
            out = make_response("Elenco momentaneamente non disponibile. Nessun dato modificato.", 503)
            out.headers["Cache-Control"] = "private, no-store"
            return out
        finally:
            if conn is not None:
                conn.close()

        if fmt == "pdf":
            content = pdf_bytes(rows)
            ext = "pdf"
            mimetype = "application/pdf"
        else:
            content = xlsx_bytes(rows)
            ext = "xlsx"
            mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        response = make_response(content)
        response.mimetype = mimetype
        response.headers["Content-Disposition"] = f'attachment; filename="bodymind_elenco_atlete.{ext}"'
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Vary"] = "Cookie"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-BodyMind-Export"] = "A379-readonly"
        return response

    @app.after_request
    def roster_export_mobile_buttons(response):
        if (request.method != "GET" or
                request.path.rstrip("/") not in BUTTON_PAGES or
                response.status_code != 200 or
                response.mimetype != "text/html" or
                response.direct_passthrough or
                not auth() or not has_role("admin")):
            return response
        before = response.get_data(as_text=True)
        after = inject_export_buttons(before)
        if after != before:
            response.set_data(after)
            response.headers.pop("ETag", None)
            response.headers["Cache-Control"] = "private, no-store, max-age=0"
            response.headers["Vary"] = "Cookie"
            response.headers["X-BodyMind-Mobile-Roster"] = "A379"
        return response

    print("BODYMIND A379 READONLY ROSTER EXPORT READY (PDF/XLSX, ADMIN ONLY, NO DATA WRITES)", flush=True)
