"""Readable Supply Chain reports.

* build_xlsx(tables)  -> formatted workbook (bold header, frozen row, filters, widths, number formats,
                         empty sections dropped, duplicate draft orders removed).
* build_pdf(tables, kind, company) -> compact PDF summary (key figures, what needs attention, risks,
                         purchase needs by supplier). Raw demand history stays in the Excel file.

`tables` is the dict produced by supply_chain._report_tables(): {section: [header_row, *data_rows]}.
"""
from __future__ import annotations

import io
import os
import re
import zipfile
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_SHEET_BAD = re.compile(r"[\[\]\*\?/\\:]")


# ----------------------------------------------------------------------------- helpers
def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def _col(header: list[Any], *names: str) -> int:
    lowered = [str(h).strip().lower() for h in header]
    for name in names:
        if name.lower() in lowered:
            return lowered.index(name.lower())
    return -1


def _get(row: list[Any], index: int, default: Any = "") -> Any:
    return row[index] if 0 <= index < len(row) else default


def fmt_num(value: Any, digits: int = 0) -> str:
    if not _is_num(value):
        return "" if value is None else str(value)
    text = f"{value:,.{digits}f}"
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", " ")


def fmt_money(value: Any) -> str:
    if not _is_num(value):
        return ""
    if abs(value) >= 1_000_000:
        return fmt_num(value / 1_000_000, 1) + " mln so‘m"
    return fmt_num(value, 0) + " so‘m"


def dedupe_orders(rows: list[list[Any]]) -> tuple[list[list[Any]], int]:
    """Remove repeated identical purchase orders (same product, supplier, quantity, price, date, status)."""
    if not rows:
        return rows, 0
    header = rows[0]
    keys = [_col(header, n) for n in ("SKU", "Yetkazib beruvchi ID", "Miqdor", "Birlik narxi", "Kutilgan sana", "Holat")]
    if any(k < 0 for k in keys[:3]):
        return rows, 0
    seen: set[tuple[Any, ...]] = set()
    unique = [header]
    removed = 0
    for row in rows[1:]:
        key = tuple(_get(row, k) for k in keys if k >= 0)
        if key in seen:
            removed += 1
            continue
        seen.add(key)
        unique.append(row)
    return unique, removed


def _clean_tables(tables: dict[str, list[list[Any]]]) -> dict[str, list[list[Any]]]:
    cleaned: dict[str, list[list[Any]]] = {}
    for name, rows in tables.items():
        if not rows or len(rows) < 2:
            continue
        if name == "Buyurtmalar":
            rows, _ = dedupe_orders(rows)
        cleaned[name] = rows
    return cleaned


# ----------------------------------------------------------------------------- XLSX
def _col_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _cell_xml(ref: str, value: Any, style: int | None = None) -> str:
    if value is None or value == "":
        return ""
    if _is_num(value):
        s_attr = f' s="{style}"' if style else ' s="2"'
        return f'<c r="{ref}"{s_attr}><v>{value!r}</v></c>'
    text = _CONTROL.sub("", str(value))
    s_attr = f' s="{style}"' if style else ""
    return f'<c r="{ref}"{s_attr} t="inlineStr"><is><t xml:space="preserve">{escape(text)}</t></is></c>'


_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.##"/></numFmts>'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FF10233F"/><bgColor indexed="64"/></patternFill></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="4">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
    '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
)


def _sheet_xml(rows: list[list[Any]]) -> str:
    width = max(len(r) for r in rows)
    widths = [8.0] * width
    for r_index, row in enumerate(rows):
        for c_index, value in enumerate(row):
            length = len(fmt_num(value, 2)) if _is_num(value) else len(str(value or ""))
            widths[c_index] = max(widths[c_index], min(60.0, length + 2.0 if r_index else length * 1.1 + 2.0))
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w:.1f}" customWidth="1"/>' for i, w in enumerate(widths))
    body = []
    for r_index, row in enumerate(rows, start=1):
        cells = []
        for c_index, value in enumerate(row):
            ref = f"{_col_letter(c_index)}{r_index}"
            if r_index == 1:
                cells.append(_cell_xml(ref, value, 1))
            elif isinstance(value, str) and len(value) > 60:
                cells.append(_cell_xml(ref, value, 3))
            else:
                cells.append(_cell_xml(ref, value))
        body.append(f'<row r="{r_index}">{"".join(cells)}</row>')
    last = f"{_col_letter(width - 1)}{len(rows)}"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="15"/>'
        f"<cols>{cols}</cols><sheetData>{''.join(body)}</sheetData>"
        f'<autoFilter ref="A1:{last}"/></worksheet>'
    )


def build_xlsx(tables: dict[str, list[list[Any]]]) -> bytes:
    sheets = _clean_tables(tables)
    if not sheets:
        sheets = {"Hisobot": [["Ma’lumot yo‘q"], ["—"]]}
    names: list[str] = []
    for name in sheets:
        clean = _SHEET_BAD.sub(" ", name).strip()[:31] or "Sheet"
        base, n = clean, 2
        while clean.lower() in (x.lower() for x in names):
            clean = f"{base[:28]} {n}"
            n += 1
        names.append(clean)
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                  for i in range(1, len(names) + 1))
        + "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
        + "".join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, start=1))
        + "</sheets></workbook>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                  for i in range(1, len(names) + 1))
        + f'<Relationship Id="rId{len(names) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        archive.writestr("xl/styles.xml", _STYLES)
        for index, rows in enumerate(sheets.values(), start=1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _sheet_xml(rows))
    return buffer.getvalue()


# ----------------------------------------------------------------------------- PDF
_FONTS_READY = False


def _ensure_fonts() -> tuple[str, str]:
    global _FONTS_READY
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import reportlab
    if not _FONTS_READY:
        folder = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
        pdfmetrics.registerFont(TTFont("SCVera", os.path.join(folder, "Vera.ttf")))
        pdfmetrics.registerFont(TTFont("SCVera-Bold", os.path.join(folder, "VeraBd.ttf")))
        _FONTS_READY = True
    return "SCVera", "SCVera-Bold"


def _pdf_text(value: Any) -> str:
    from reportlab.pdfbase import pdfmetrics
    text = _CONTROL.sub("", "" if value is None else str(value))
    text = text.replace("ʻ", "‘").replace("ʼ", "’")
    glyphs = pdfmetrics.getFont("SCVera").face.charToGlyph
    return "".join(ch if ord(ch) in glyphs or ch == "\n" else "?" for ch in text)


def build_pdf(tables: dict[str, list[list[Any]]], kind: str = "all", company: str = "") -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    regular, bold = _ensure_fonts()
    navy, grey, line = colors.HexColor("#10233F"), colors.HexColor("#5B6678"), colors.HexColor("#D8DEE8")
    red_bg, amber_bg, head_bg = colors.HexColor("#FDECEC"), colors.HexColor("#FFF4DE"), colors.HexColor("#EEF2F8")
    title_style = ParagraphStyle("t", fontName=bold, fontSize=17, leading=21, textColor=navy)
    sub_style = ParagraphStyle("s", fontName=regular, fontSize=8.5, leading=11, textColor=grey)
    h2_style = ParagraphStyle("h", fontName=bold, fontSize=11.5, leading=14, textColor=navy, spaceBefore=12, spaceAfter=5)
    cell = ParagraphStyle("c", fontName=regular, fontSize=8, leading=10)
    cell_r = ParagraphStyle("cr", parent=cell, alignment=2)
    head = ParagraphStyle("hd", fontName=bold, fontSize=8, leading=10, textColor=navy)
    head_r = ParagraphStyle("hdr", parent=head, alignment=2)
    note = ParagraphStyle("n", fontName=regular, fontSize=8, leading=10.5, textColor=grey, spaceBefore=4)

    def P(text: Any, style=cell) -> Paragraph:
        return Paragraph(escape(_pdf_text(text)), style)

    def table(rows: list[list[Any]], widths: list[float], right_cols: tuple[int, ...] = (), shade: dict[int, Any] | None = None):
        data = []
        for r_index, row in enumerate(rows):
            if r_index == 0:
                data.append([P(c, head_r if i in right_cols else head) for i, c in enumerate(row)])
            else:
                data.append([P(c, cell_r if i in right_cols else cell) for i, c in enumerate(row)])
        t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1, hAlign="LEFT")
        style = [("BACKGROUND", (0, 0), (-1, 0), head_bg), ("LINEBELOW", (0, 0), (-1, 0), 0.8, navy),
                 ("LINEBELOW", (0, 1), (-1, -1), 0.3, line), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                 ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
        for r_index, colour in (shade or {}).items():
            style.append(("BACKGROUND", (0, r_index), (-1, r_index), colour))
        t.setStyle(TableStyle(style))
        return t

    tables = {k: v for k, v in tables.items() if v}
    removed_orders = 0
    if "Buyurtmalar" in tables:
        tables["Buyurtmalar"], removed_orders = dedupe_orders(tables["Buyurtmalar"])

    products = tables.get("Mahsulotlar", [[]])
    p_head = products[0] if products else []
    p_sku, p_name, p_qty, p_unit = (_col(p_head, "SKU"), _col(p_head, "Nomi"), _col(p_head, "Miqdor"), _col(p_head, "Birlik"))
    p_rop, p_cost, p_value = _col(p_head, "Qayta buyurtma nuqtasi"), _col(p_head, "Birlik narxi"), _col(p_head, "Zaxira qiymati")
    names = {str(_get(r, p_sku)): str(_get(r, p_name)) for r in products[1:]}
    supplier_rows = tables.get("Yetkazuvchilar", [[]])
    s_name = {str(_get(r, 0)): str(_get(r, 1)) for r in supplier_rows[1:]}
    forecast = tables.get("Prognoz", [[]])
    f_head = forecast[0] if forecast else []
    cover = {str(_get(r, _col(f_head, "SKU"))): _get(r, _col(f_head, "Qoplash (kun)"), None) for r in forecast[1:]}

    titles = {"all": "Supply Chain hisoboti", "inventory": "Ombor hisoboti", "orders": "Xarid hisoboti", "shipments": "Logistika hisoboti"}
    stamp = datetime.now(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")
    story: list[Any] = [P(titles.get(kind, titles["all"]), title_style),
                        P(" · ".join(x for x in (company, "Yaratildi: " + stamp) if x), sub_style), Spacer(1, 6)]

    dash = {str(_get(r, 0)): _get(r, 1) for r in tables.get("Dashboard", [[]])[1:]}
    low = [r for r in products[1:] if _is_num(_get(r, p_qty)) and _is_num(_get(r, p_rop)) and _get(r, p_rop) > 0 and _get(r, p_qty) <= _get(r, p_rop)]
    total_value = dash.get("Ombor qiymati")
    unique_orders = max(0, len(tables.get("Buyurtmalar", [[]])) - 1)
    figures = [("Mahsulot turlari", fmt_num(max(0, len(products) - 1))), ("Ombor qiymati", fmt_money(total_value)),
               ("Kam qolgan mahsulot", fmt_num(len(low))), ("Xarid buyurtmalari", fmt_num(unique_orders)),
               ("Yetkazib beruvchilar", fmt_num(max(0, len(supplier_rows) - 1))), ("Risklar", fmt_num(max(0, len(tables.get("Risklar", [[]])) - 1)))]
    cards = [[Paragraph(f'<font size="8" color="#5B6678">{escape(_pdf_text(l))}</font><br/><b><font size="13" color="#10233F">{escape(_pdf_text(v))}</font></b>', ParagraphStyle("k", fontName=regular, leading=17))
              for l, v in figures[i:i + 3]] for i in (0, 3)]
    kt = Table(cards, colWidths=[60 * mm] * 3, hAlign="LEFT")
    kt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, line), ("INNERGRID", (0, 0), (-1, -1), 0.5, line),
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7F9FC")),
                            ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [kt]

    def attention_section():
        rows = [["Mahsulot", "Qoldiq", "Chegara", "Qoplash (kun)"]]
        ranked = sorted(low, key=lambda r: (cover.get(str(_get(r, p_sku))) if _is_num(cover.get(str(_get(r, p_sku)))) else 9e9))
        shade: dict[int, Any] = {}
        for i, r in enumerate(ranked[:15], start=1):
            days = cover.get(str(_get(r, p_sku)))
            rows.append([_get(r, p_name), f"{fmt_num(_get(r, p_qty))} {_get(r, p_unit)}", fmt_num(_get(r, p_rop)),
                         fmt_num(days, 1) if _is_num(days) else "—"])
            if _is_num(days):
                shade[i] = red_bg if days < 7 else amber_bg if days < 14 else None
        shade = {k: v for k, v in shade.items() if v is not None}
        if not ranked:
            return [P("Hozircha qayta buyurtma chegarasiga yetgan mahsulot yo‘q.", note)]
        out = [table(rows, [84, 36, 28, 32], (1, 2, 3), shade)]
        if len(ranked) > 15:
            out.append(P(f"Yana {len(ranked) - 15} ta mahsulot Excel hisobotda.", note))
        return out

    def risk_section():
        risks = tables.get("Risklar", [[]])
        if len(risks) < 2:
            return []
        h = risks[0]
        i_risk, i_level, i_score, i_reason = _col(h, "Xavf"), _col(h, "Daraja"), _col(h, "Ball"), _col(h, "Dalil")
        ordered = sorted(risks[1:], key=lambda r: -(_get(r, i_score) if _is_num(_get(r, i_score)) else 0))[:8]
        rows = [["Xavf", "Daraja", "Dalil"]]
        shade = {}
        for i, r in enumerate(ordered, start=1):
            reason = str(_get(r, i_reason))
            rows.append([_get(r, i_risk), _get(r, i_level), reason[:140] + ("…" if len(reason) > 140 else "")])
            level = str(_get(r, i_level)).lower()
            if level.startswith("yuqori"):
                shade[i] = red_bg
            elif level.startswith("o"):
                shade[i] = amber_bg
        return [table(rows, [62, 18, 100], (), shade)]

    def purchase_section():
        orders = tables.get("Buyurtmalar", [[]])
        if len(orders) < 2:
            return []
        h = orders[0]
        i_sup, i_total, i_date = _col(h, "Yetkazib beruvchi ID"), _col(h, "Jami"), _col(h, "Kutilgan sana")
        groups: dict[str, dict[str, Any]] = {}
        for r in orders[1:]:
            g = groups.setdefault(str(_get(r, i_sup)), {"count": 0, "total": 0.0, "date": ""})
            g["count"] += 1
            g["total"] += _get(r, i_total) if _is_num(_get(r, i_total)) else 0
            d = str(_get(r, i_date))
            g["date"] = min(x for x in (g["date"], d) if x) if g["date"] and d else (g["date"] or d)
        rows = [["Yetkazib beruvchi", "Buyurtma soni", "Jami summa", "Eng yaqin sana"]]
        for sup, g in sorted(groups.items(), key=lambda kv: -kv[1]["total"]):
            rows.append([s_name.get(sup, sup), fmt_num(g["count"]), fmt_money(g["total"]), g["date"]])
        out = [table(rows, [80, 28, 40, 32], (1, 2))]
        if removed_orders:
            out.append(P(f"{removed_orders} ta takroriy buyurtma qoralamasi hisobotdan yashirildi.", note))
        return out

    def capital_section():
        ranked = sorted((r for r in products[1:] if _is_num(_get(r, p_value))), key=lambda r: -_get(r, p_value))[:10]
        if not ranked:
            return []
        rows = [["Mahsulot", "Qoldiq", "Qiymati"]]
        for r in ranked:
            rows.append([_get(r, p_name), f"{fmt_num(_get(r, p_qty))} {_get(r, p_unit)}", fmt_money(_get(r, p_value))])
        return [table(rows, [100, 40, 40], (1, 2))]

    def inventory_full():
        rows = [["Mahsulot", "Qoldiq", "Chegara", "Narx", "Qiymati"]]
        shade = {}
        low_ids = {id(r) for r in low}
        ordered = sorted(products[1:], key=lambda r: (0 if id(r) in low_ids else 1, str(_get(r, p_name))))
        for i, r in enumerate(ordered, start=1):
            rows.append([_get(r, p_name), f"{fmt_num(_get(r, p_qty))} {_get(r, p_unit)}", fmt_num(_get(r, p_rop)),
                         fmt_num(_get(r, p_cost)), fmt_money(_get(r, p_value))])
            if id(r) in low_ids:
                shade[i] = amber_bg
        return [table(rows, [72, 32, 22, 22, 32], (1, 2, 3, 4), shade)]

    def orders_full():
        orders = tables.get("Buyurtmalar", [[]])
        if len(orders) < 2:
            return [P("Buyurtmalar yo‘q.", note)]
        h = orders[0]
        idx = {n: _col(h, n) for n in ("SKU", "Yetkazib beruvchi ID", "Miqdor", "Jami", "Kutilgan sana", "Holat")}
        rows = [["Mahsulot", "Yetkazib beruvchi", "Miqdor", "Jami", "Sana", "Holat"]]
        for r in orders[1:]:
            rows.append([names.get(str(_get(r, idx["SKU"])), _get(r, idx["SKU"])), s_name.get(str(_get(r, idx["Yetkazib beruvchi ID"])), ""),
                         fmt_num(_get(r, idx["Miqdor"])), fmt_money(_get(r, idx["Jami"])), _get(r, idx["Kutilgan sana"]), _get(r, idx["Holat"])])
        out = [table(rows, [48, 40, 18, 28, 20, 16], (2, 3))]
        if removed_orders:
            out.append(P(f"{removed_orders} ta takroriy buyurtma qoralamasi yashirildi.", note))
        return out

    def shipments_full():
        ship = tables.get("Transport", [[]])
        if len(ship) < 2:
            return [P("Hozircha transport yuklari yo‘q.", note)]
        return [table([[str(c) for c in r] for r in ship], [180 / max(1, len(ship[0]))] * len(ship[0]))]

    if kind == "inventory":
        story += [P("Ombor qoldig‘i", h2_style)] + inventory_full()
    elif kind == "orders":
        story += [P("Xarid buyurtmalari", h2_style)] + orders_full()
    elif kind == "shipments":
        story += [P("Jo‘natmalar", h2_style)] + shipments_full()
    else:
        story += [P("Diqqat talab qiladi", h2_style)] + attention_section()
        risks = risk_section()
        if risks:
            story += [P("Asosiy xavflar", h2_style)] + risks
        buy = purchase_section()
        if buy:
            story += [P("Xarid ehtiyoji (yetkazib beruvchi bo‘yicha)", h2_style)] + buy
        cap = capital_section()
        if cap:
            story += [P("Eng ko‘p pul yotgan mahsulotlar", h2_style)] + cap
        ship = tables.get("Transport", [[]])
        if len(ship) > 1:
            story += [P("Transport", h2_style)] + shipments_full()
        story += [P("Talab tarixi va barcha buyurtmalar to‘liq Excel hisobotda.", note)]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(grey)
        canvas.drawString(15 * mm, 9 * mm, _pdf_text("Navyblue Supply Chain"))
        canvas.drawRightString(195 * mm, 9 * mm, f"{doc.page}")
        canvas.restoreState()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
                            title=titles.get(kind, titles["all"]))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
