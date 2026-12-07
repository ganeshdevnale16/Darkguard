"""PDF / Excel report for a compliance checklist review."""
import io
from datetime import UTC, datetime
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#000000")  # Deloitte black
STATUS_COLOR = {"compliant": "#1E8449", "gap": "#C0392B", "not_applicable": "#7F8C8D", "in_review": "#D68910",
                "not_started": "#5D6D7E"}
DISCLAIMER = ("This checklist records the organisation's own compliance review. Statuses are set by named reviewers "
              "on the evidence listed; automated page observations are hints only. Regulatory references marked "
              "'to verify' are not legal advice and must be confirmed by qualified counsel.")


def _p(t, st):
    return Paragraph(escape(str(t if t not in (None, "") else "—")).replace("\n", "<br/>"), st)


def build_checklist_pdf(ctx: dict) -> bytes:
    r, org = ctx["review"], ctx["org"]
    ss = getSampleStyleSheet()
    small = ParagraphStyle("s", parent=ss["BodyText"], fontSize=7.5, leading=9.5)
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], textColor=NAVY, fontSize=16)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=NAVY, fontSize=12)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=12 * mm, title=f"Compliance review — {r['name']}")
    c = r["counts"]
    from app.reports.builders import logo_flowable

    story = [logo_flowable(), _p("DarkGuard AI — Product compliance review", small), _p(r["name"], h1),
             _p(f"{org['legal_name']} · product: {r.get('product_name') or '—'} · brand: {r.get('brand') or '—'} · "
                f"SKU: {r.get('sku') or '—'} · product types: {', '.join(r['product_types'])}", small),
             _p(f"Checklist pack {r['pack']} {r['pack_version']} ({ctx['pack']['status']}) · status: {r['status']}"
                f"{' · signed off ' + str(r['signed_off_at'])[:10] if r.get('signed_off_at') else ''} · generated "
                f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC", small), Spacer(1, 4),
             _p(f"{c['total']} items: {c['compliant']} compliant, {c['gap']} gaps, {c['not_applicable']} not applicable, "
                f"{c['in_review']} in review, {c['not_started']} not started ({c['progress']}% decided).", ss["BodyText"]),
             Spacer(1, 4), _p(DISCLAIMER, small), Spacer(1, 6)]
    by_fw: dict[str, list] = {}
    for it in r["items"]:
        by_fw.setdefault(it["checkpoint"]["framework"], []).append(it)
    widths = [14 * mm, 38 * mm, 62 * mm, 52 * mm, 22 * mm, 45 * mm, 40 * mm]
    for fw, items in by_fw.items():
        story.append(_p(ctx["pack"]["frameworks"].get(fw, fw), h2))
        rows = [[_p(h, small) for h in ("ID", "Requirement", "Checkpoints", "Reference (submitted / suggested)",
                                        "Status", "Evidence (SHA-256)", "Notes / automated observation")]]
        styles = [("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9CED6")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                  ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
        for n, it in enumerate(items, start=1):
            cp = it["checkpoint"]
            ref = f"Submitted: {cp['reference_submitted']}\nSuggested (to verify): {cp['reference_suggested']}"
            ev = "\n".join(f"{e.get('filename') or e['type']}: {e['sha256'][:16]}…" for e in it["evidence"]) or "none"
            auto = it.get("auto_result") or {}
            obs = "; ".join(f"{v['label']}: {v['result'].replace('_', ' ')}" for v in (auto.get("checks") or {}).values())
            note = (it.get("notes") or "") + (f"\nAuto: {obs}" if obs else "")
            reviewer = f"\nby {it['reviewer_name']}" if it.get("reviewer_name") else ""
            rows.append([_p(cp["id"], small), _p(cp["requirement"], small), _p(cp["details"], small), _p(ref, small),
                         _p(it["status"].replace("_", " ") + reviewer, small), _p(ev, small), _p(note, small)])
            styles.append(("BACKGROUND", (4, n), (4, n), colors.HexColor(STATUS_COLOR.get(it["status"], "#FFFFFF"))))
            styles.append(("TEXTCOLOR", (4, n), (4, n), colors.white))
        t = Table(rows, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle(styles))
        story += [t, Spacer(1, 6)]
    doc.build(story)
    return buf.getvalue()


def build_checklist_xlsx(ctx: dict) -> bytes:
    r = ctx["review"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Checklist"
    head = ["ID", "Framework", "Regulatory pillar", "Section", "Requirement", "Details / checkpoints", "Evidence required",
            "Reference (submitted)", "Reference (suggested, to verify)", "Reference note", "Status", "Owner", "Reviewer",
            "Due", "Notes", "Evidence files (SHA-256)", "Automated observation"]
    ws.append(head)
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="000000")
    for it in r["items"]:
        cp = it["checkpoint"]
        auto = it.get("auto_result") or {}
        ws.append([cp["id"], ctx["pack"]["frameworks"].get(cp["framework"], cp["framework"]), cp["pillar"], cp["section"],
                   cp["requirement"], cp["details"], cp["evidence_required"], cp["reference_submitted"],
                   cp["reference_suggested"], cp["reference_note"], it["status"], it.get("owner_name"),
                   it.get("reviewer_name"), str(it["due_date"] or "")[:10], it.get("notes"),
                   "\n".join(f"{e.get('filename') or e['type']}: {e['sha256']}" for e in it["evidence"]),
                   "; ".join(f"{v['label']}: {v['result']}" for v in (auto.get("checks") or {}).values())])
    for col, w in zip("ABCDEFGHIJKLMNOPQ", (8, 22, 26, 18, 26, 50, 30, 40, 45, 40, 14, 18, 18, 12, 30, 40, 40)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    info = wb.create_sheet("About")
    for row in [["Review", r["name"]], ["Product", r.get("product_name")], ["Brand", r.get("brand")],
                ["Product types", ", ".join(r["product_types"])], ["Pack", f"{r['pack']} {r['pack_version']}"],
                ["Status", r["status"]], ["Disclaimer", DISCLAIMER]]:
        info.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
